# Progressive frame extraction in Dataset Studio

## Scope

[FCT-283](https://linear.app/felipe-tavares-consulting/issue/FCT-283)
adds a [synchronous worker](../tools/dataset-studio/dataset_studio/services/extraction.py)
and a [restricted MOV reader](../tools/dataset-studio/dataset_studio/adapters/raw_mov.py)
for synthetic evaluation on Windows x64. Production activation requires owner
review under [ADR 015](015-studio-packaging.md). The [import commands](dataset-studio-video.md)
remain metadata-only. No external decoder, download, SDK dependency or GUI is involved.

The reader accepts the first video track of a self-contained QuickTime MOV
with one `mdat`, one `raw ` description, packed RGB24, width divisible by four,
constant sample size, a single samples-per-chunk rule and ordered, disjoint
`stco` or `co64` chunks. Use one RGB image per sample. It rejects edit lists,
composition offsets, fragmented movies and compressed codecs. Coded pixels
are kept as stored. No display transform, pixel aspect correction, field
processing, color conversion, HDR handling or repair is attempted.

## Worker contract

See the [generated recording check](../tools/dataset-studio/tests/check_large_extraction.py)
for the complete setup. Use a private disposable [workspace](dataset-studio-workspace.md)
and an independent local media root outside Git. Register the generated MOV
through `Videos` with the same reader as probe. Only grant retention for
authorized material. Keep both trees stable and use a single writer.

```python
decoder = RawMov()
worker = Extraction(workspace, media, decoder, FrameCache(project_directory))
project, result = worker.run(source_id, "seek", timestamps_ms=[0, 40, 120],
                             quota=45_000_000, progress=report_progress,
                             cancelled=stop_event.is_set)
project, result = worker.run(source_id, "interval", interval_ms=3000,
                             quota=45_000_000)
```

Supply a nonblocking callback that consumes or coalesces events on the
worker thread. Avoid collecting an unbounded history. The caller owns
threading and cancellation. Verification emits `bytes_read` and `total_bytes`
with phase `verify`. Each committed picture emits `next_index`, `ticks` and
`duration` in phase `extract`. Times use the source clock. The terminal
result contains `job_id`, `status` (completed, cancelled or failed) and
an optional recovery message. Invalid requests, permission failures,
conflicts and inability to persist status can raise `WorkspaceError`.
Reopen and inspect the job before retrying.

### Timing and identity

- Choose a positive integer interval starting at zero and stopping before
  the exact duration, or 1 to 4096 nonnegative integer millisecond targets.
  Explicit requests are sorted and deduplicated. A request at the exact
  end is valid only for a final picture starting there.
- Read presentation times from `stts` in media ticks. Require positive
  deltas except for a possible zero-duration final picture. Verify the
  sample count, duration and byte ranges before publishing any pictures.
  Missing timing fails the job. No frame rate estimate is used.
- Select the nearest presentation start, with midpoint ties going to the
  earlier frame. Compare on the exact clock before rounding. Multiple
  requests for a single picture yield one frame. Round elapsed time to
  integer milliseconds, half to even, for the [snapshot](dataset-studio-format.md).
  Preserve the original width, height, stream and zero-based presentation
  index. Distinct indices can share a rounded time.
- Reuse the frame ID by source, stream and index across jobs. New frames
  share a sequence for the stream. The snapshot holds geometry and timing.
  Private files under `studio-frames/image-<frame_id>.ppm` contain the ASCII
  header `P6\n<width> <height>\n255\n` (LF separators), then top-down RGB
  bytes, three per pixel. These are disposable local derivatives subject
  to the source retention policy. They are never an export package.

### Limits, checkpoints and cleanup

Each run checks retention and the entire SHA-256 before using the media.
The reader scans tables in batches of up to 4096 rows and seeks to selected
pixel ranges. Verification and RGB transfers use at most 1 MiB per block.
There is one pending image and no producer queue. Snapshot and job growth
remain subject to the 16 MiB workspace limit. Per-frame snapshot saves
favor recovery over throughput.

The required byte quota counts existing PPMs across the project and each
new header plus payload. Free disk must also cover one maximum snapshot.
The cache holds an OS worker lock. Writes use an exclusive pending file,
flush and sync, then rename in the same directory. A failed checkpoint
rolls back a new image. Cancellation is cooperative between verification
blocks, table batches, frame scans and RGB writes. Completed frames remain.

Each save commits the frame and job checkpoint together. Repeat the same
job ID, source and sampling arguments after cancellation, interruption or
quota failure. Increase the quota or free space as needed. A new decoder,
source digest, metadata or plan cannot resume the same job. The checkpoint
records those settings, the first uncommitted index and the last committed
tick. Restart replays timing and compares selected cached bytes to the source,
restoring missing files without duplicating records. A complete file left
between rename and commit can be adopted after comparison. Preserve damaged
files elsewhere before retrying. The worker discards its own leftover
`frame.pending` under lock. Follow the workspace recovery guide separately
for interrupted metadata writes. Duplicating a project copies records only.
Repeat the job in the copy to rebuild its cache.

## Reproduce the large recording check

Use the isolated [Studio environment](../tools/dataset-studio/README.md)
and a trusted local temporary directory with at least 1.3 GB free.
For the opt-in test only, supply the absolute path to the verified
[feasibility generator](../tools/dataset-studio/docs/feasibility.md)
as `$ff`. The harness checks the recorded executable digest and invokes it
only to generate synthetic data. No generator is included or installed.

```powershell
& $dev -I -B tools/dataset-studio/studio.py test
& $dev -I -B tools/dataset-studio/tests/check_large_extraction.py $ff
```

On Windows x64 with CPython 3.13.9 the generator produced a 1,119,746,853
byte MOV with 180 pictures at 1920 × 1080. The independent timeline for
picture `i` is `40 * (i + floor(i / 2))` ms. Explicit targets and a 3000 ms
interval yielded seven unique pictures at indices 0, 1, 2, 50, 100, 150
and 179. All matched the expected times and RGB bytes regenerated directly
by ordinal without reading the MOV. The last picture at 10720 ms has zero
duration. The harness prints SHA-256 per PPM and removes its temporary tree.
This is functional evidence for the stated subset only.
