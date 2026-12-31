# Dataset Studio extraction on Windows x64

On 2026-12-31, sampling a **2.64 GB, one-hour H.264 MP4** once per minute
took 14.82 s after registration. Sampling every 15 s took 41.94 s.
After a forced process exit, all 60 samples in the one-minute plan matched
the uninterrupted run by frame ID and image SHA-256.

**Resource targets remain open.** The owner has not approved throughput,
memory or disk thresholds. These observations carry no performance verdict.

## Results

The [raw JSON Lines](../tools/dataset-studio/docs/extraction-windows-x64.jsonl)
record one run per setting, in execution order. The host ran Windows 11
build 26300 x64 with an Intel Core i5-11400H (6 cores, 12 logical processors),
16,911,622,144 bytes of physical memory and an IM2P33F8A-512GD NVMe drive
(NTFS, about 261 GB free before testing). Studio used CPython 3.13.9 x64,
the locked FFmpeg 7.1 build and extraction code from `7155337`.
The normal cache quota was 800,000,000 bytes. MB below means 1,000,000 bytes.

| MP4 | Duration | Source bytes | Interval | Samples | Register (s) | Extract (s) | Samples/s | Peak memory (MB) | Project peak / end (MB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| HEVC | 1 min | 25,560,449 | 1 s | 60 | 0.057 | 10.09 | 5.948 | 75.33 | 165.927 / 165.908 |
| H.264 | 1 min | 44,002,800 | 1 s | 60 | 0.065 | 7.39 | 8.119 | 74.10 | 165.927 / 165.908 |
| H.264 | 1 hour | 2,640,117,866 | 15 s | 240 | 5.622 | 41.94 | 5.723 | 79.26 | 663.700 / 663.628 |
| H.264 | 1 hour | 2,640,117,866 | 60 s | 60 | 4.792 | 14.82 | 4.048 | 74.96 | 165.928 / 165.909 |

For 60 H.264 samples, increasing source duration sixtyfold added 0.85 MB
of peak committed memory. Time through the final verification block rose
from 0.07 to 6.65 s. This fixed read cost per attempt helps explain why
the denser hour plan achieved higher sample throughput while taking longer.
That plan needed 3,303,817,406 bytes at peak including the source.

### Recovery on the one-hour file

Each row starts a new process on the same job with the 60 s interval.
The initial project was copied immediately after registration. The harness
reopened the workspace and checked the committed indices, ready images,
source, times, job links, progress and file counts after every attempt.
Every committed prefix matched the clean run by ID and image digest.

| Action | Reopened state | Seconds | Ready / PPM files | Next index |
| --- | --- | ---: | ---: | ---: |
| Cancel after first commit | cancelled | 7.25 | 1 / 1 | 1 |
| Retry with quota of 5,529,632 bytes | failed, quota exhausted | 6.83 | 2 / 2 | 1,501 |
| Restore quota, inject ENOSPC at fourth image sync | failed, pending image removed | 7.20 | 3 / 3 | 3,001 |
| Exit after fourth image rename, before checkpoint | interrupted | 7.23 | 3 / 4 | 3,001 |
| Resume with orphan image present | completed, 57 new records | 14.78 | 60 / 60 | 88,501 |
| Flip one bit at source byte offset 4096 | failed, digest mismatch | 6.35 | 60 / 60 | 88,501 |
| Restore byte and replay | completed, zero new records | 13.12 | 60 / 60 | 88,501 |

The disk fault reached 11,062,264 project bytes and fell to 8,297,447
after cleanup. The crash left the same peak on disk. Only the three
checkpointed images appeared in the catalog until resume.

This exercise used a repeated synthetic pattern on a single host with
uncontrolled background load. The OS file cache was left intact between
attempts. The long run covers
an hour of source time. Sustained multi-hour wall time, large HEVC inputs,
power loss, a physically full volume and failure to save the failure status
remain untested. The injected sync error allows subsequent metadata writes.
The corruption case tests identity verification before decoding.

## Storage and restart guidance

For an initial review of a one-hour 720p recording, try a 60 s interval
if one sample per minute is useful. A 15 s interval quadruples the image
count and cache requirement. Use explicit timestamps for closer inspection.
Sparse sampling can miss short events.

Plan for **2,764,816 bytes per distinct 1280 × 720 image** (three bytes per
pixel and a 16-byte PPM header). For 60 images the cache alone needs
165,888,960 bytes. For 240 it needs 663,555,840 bytes, beyond the 512 MiB
quota in the [extraction example](dataset-studio-extraction.md).
Set `--quota-bytes` high enough for the entire existing cache plus the new
images. Keep the source, current project metadata and at least 16 MiB of
additional snapshot headroom on disk. Allow extra room for filesystem
allocation and other writers.

After interruption, reopen the [catalog](dataset-studio-catalog.md).
Preserve any pending metadata as described in the
[workspace guide](dataset-studio-workspace.md). Free space or raise the quota
as appropriate. Restore the exact source if its digest changed. Retry the
same job ID with the original source, decoder and plan. Budget for another
full source read and redecoding already selected frames. Confirm the expected
count of ready images and their job links after reopening.

## Reproduce the measurements

Use the [isolated Studio environment](../tools/dataset-studio/README.md)
and the [approved external FFmpeg 7.1 executable](015-studio-packaging.md).
Allow at least 5 GB free on a trusted local temporary volume outside Git.
From the checkout root in PowerShell, with `$dev` pointing at the environment's
Python and `$ff` at the absolute executable path, run

```powershell
& $dev -I -B tools/dataset-studio/tests/measure_extraction.py $ff |
    Set-Content -Encoding ascii (Join-Path $env:TEMP 'studio-results.jsonl')
if ($LASTEXITCODE -ne 0) { throw 'Incomplete measurement run' }
```

The [harness](../tools/dataset-studio/tests/measure_extraction.py) checks the
locked executable digest. It generates ten seconds of FFmpeg `testsrc2` at
1280 × 720, 25 fps, with one encoder thread, ultrafast preset, CRF 25,
GOP 25 and no B pictures, audio or edit lists. Stream copy repeats the seed
6 or 360 times. The hour contains 90,000 pictures. Generation and all
project files stay in a temporary directory removed on normal exit.
The final JSON line confirms the consistency checks ran to completion.

### Measurement boundaries

- Registration includes the header probe, a full digest and the project save.
  Each extraction starts in a fresh Python process. Wall time covers
  `Extraction.run`, including disk instrumentation, a new source digest,
  decoder checks, replay and checkpoint writes. It excludes generation,
  registration, interpreter startup and the subsequent catalog audit.
  `through_read_seconds` runs from worker call to final verification block,
  before the digest comparison. Throughput counts newly committed samples
  per wall second. A replay can do considerable work with zero new samples.
- A fresh Windows Job Object includes the worker and its sequential FFmpeg
  children. `PeakJobMemoryUsed` measures peak combined committed memory
  in bytes. It excludes the parent harness, generation and the OS file cache.
  The counter requires permission to assign the worker to a Windows job.
- Disk values sum logical file lengths in the project and frame cache at
  start, each flushed write (before sync) and exit. This includes pending
  files and both snapshots during replacement. Add the source size separately
  for total working storage. Filesystem allocation, journal, generator seed
  and executable sizes are excluded. The output quota covers PPMs only.
- The [extraction limits](dataset-studio-extraction.md#limits-checkpoints-and-cleanup)
  apply, including 16 MiB per snapshot and a 60 s timeout per decoded picture.
  The harness allows 120 s per seed encode and 180 s per stream copy.
