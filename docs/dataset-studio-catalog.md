# Dataset Studio frame catalog

After [setup](../tools/dataset-studio/README.md) and
[extraction](dataset-studio-extraction.md), use the same project directory
and source ID. These offline queries need neither a media root nor a decoder.
Keep the results private.

```powershell
$page = & $dev -I -B $studio project frames $project --source-id $sourceId --start-ms 0 --end-ms 3000 --limit 25 | ConvertFrom-Json
if ($page.frames.Count) {
    & $dev -I -B $studio project inspect-frame $project $page.frames[0].frame_id
}
& $dev -I -B $studio project frames $project --state missing
```

## Paging and inspection

Each command opens a new view. In a long-running process, reuse the
[service](../tools/dataset-studio/dataset_studio/services/catalog.py)
for all pages of a single view.

```python
from dataset_studio.adapters.frames import FrameCache
from dataset_studio.adapters.local import LocalStore
from dataset_studio.services.catalog import FrameCatalog
from dataset_studio.services.workspace import Workspace

catalog = FrameCatalog(Workspace(LocalStore(project)), FrameCache(project))
page = catalog.page(source_id=source_id, start_ms=40, end_ms=40, limit=25)
if page["frames"]:
    detail = catalog.inspect(page["frames"][0]["frame_id"])
```

Both responses identify the project and snapshot revision. All filters
are optional and combine by intersection. Times are inclusive nonnegative
integer milliseconds. Equal endpoints select one rounded time. Results
sort by elapsed time, source ID, stream and presentation index, even for
frames with identical rounded timestamps. Use `--offset` (default 0) to
skip matching rows and `--limit` (1–256, default 50) to bound the page.
The result contains `frames`, the full match count `total` and
`next_offset`. Keep the same filters until that offset is null. Unknown
sources yield no matches. An unknown frame ID fails inspection.

Opening reads the [bounded workspace](dataset-studio-workspace.md#recovery)
and sorts its metadata once. In-memory lists for each source and asset
state reference the same rows. Binary searches bound the requested time
range before slicing the page. Inspection looks up the frame and linked
jobs directly. Reopen after edits, relocation or cache changes. Restart
paging if the project revision or files change between commands. Cache
changes alone do not increment the revision.

## Identity and extraction history

| Field | Meaning |
| --- | --- |
| `frame_id`, `source_id`, `sequence_id` | Stable [snapshot](dataset-studio-format.md) identities. A frame belongs to one source and sequence. |
| `stream`, `index`, `time_ms` | Zero-based stream and presentation index, plus elapsed time rounded to milliseconds. The unique position is source, stream and index. |
| `width`, `height`, `image_path` | Coded pixel dimensions and original-resolution PPM relative to the project at `studio-frames/image-<frame_id>.ppm`. |
| `duplicate_group`, `state` | Snapshot grouping if assigned and current local asset state. |
| `included`, `override` | Effective manual selection and latest active [review choice](dataset-studio-selection.md), or null for the default. |

Inspection returns this row as `frame`, the current `source_sha256` and
`source_revision`, manual `decisions` in commit order and `extractions`
sorted by job ID. Each extraction entry gives
the job ID, latest job status and saved `config` with decoder identity,
video metadata, source digest and sampling plan. A failed or interrupted
job can already have committed images. A later overlapping job adds its
own link to the existing frame. [Relocation](dataset-studio-video.md)
checks the digest before updating the private source location.

The private format 2 extraction checkpoint stores `frame_indices` as
an increasing list of committed presentation indices for its source and
configured stream. Each link commits with the frame and checkpoint.
Retry verifies existing pictures and preserves the linked prefix. Legacy
jobs lack this list. Their frames stay visible with no inferred links.
Replay the original job to establish links as each picture is verified.
The portable schema stays at 0.1.0.

## Reconciliation and recovery

Every catalog open checks file metadata for the expected paths without
opening images, scanning source media or modifying the project. Untracked
files never create records. A missing cache directory is valid after
[duplication](dataset-studio-workspace.md#storage-and-relocation).

| `--state` | Meaning and action |
| --- | --- |
| `ready` | Regular file of the expected size. Replay to verify header and pixel contents. |
| `missing` | File or cache directory absent. Inspect the frame and repeat a linked job with the same source, decoder and plan and sufficient quota. |
| `unavailable` | Unsafe path, inaccessible metadata, unexpected file type or wrong size. Check permissions and preserve damaged files elsewhere before retrying. |

Keep the project tree stable during use. Reopen the catalog after recovery
and confirm the same frame ID is ready. Catalog metadata alone grants no
permission to use or export the pixels.
