# Local video metadata in Dataset Studio

Use the [Studio setup](../tools/dataset-studio/README.md) and an existing
[local project](dataset-studio-workspace.md). Only inspect synthetic or
authorized files. Select an absolute media root on a trusted local disk
outside the checkout. Keep the tree stable while inspecting it. Pass
relative names with forward slashes. No links, network drives, URLs,
device names, traversal or secondary file access.

```powershell
$clips = 'D:\Clips'
& $dev -I -B $studio project probe $project --media-root $clips a.mp4 folder/b.mkv
```

Read the JSON `results` in argument order. A probe leaves the project
unchanged. Neither the media root nor filenames appear in the report.
A mixed batch returns exit code 1 and includes the successful items.
An invalid root or unavailable project fails the whole command.

## Metadata support

The [header adapter](../tools/dataset-studio/dataset_studio/adapters/headers.py)
uses the Python standard library and a read-only handle. It inspects the
first video track in file order. The following subset comes from the
[synthetic evaluation](../tools/dataset-studio/docs/feasibility.md).
File extensions are case insensitive. The header must match the extension.

| Container | Video sample type | Supported headers |
| --- | --- | --- |
| MP4 | H.264 (avc1), HEVC (hev1 or hvc1) | isom, iso2, mp41, mp42 or avc1 major brand |
| MOV | H.264 (avc1) | QuickTime major brand |
| MKV | H.264, HEVC, VP9 | Matroska with known sizes, Info, Duration and Tracks before the first Cluster |
| AVI | MJPEG | Single AVI RIFF with MJPG stream format |

MP4 and MOV require one self-contained data reference and one sample
description. Exclude edit lists due to unresolved timing in the evaluation.
WebM, fragmented timelines and multi-part OpenDML AVI are outside the
matrix. Header checks cannot establish payload integrity, playback,
frame timestamps, rotation or HDR handling. No frames are decoded.

Each result with metadata includes `container`, `codec`, zero-based
`stream` including non-video tracks, coded pixel `width` and `height`,
`duration_ms` rounded to the nearest millisecond and `time_base` as
[numerator, denominator] seconds per tick. Duration uses MP4/MOV media
duration, Matroska segment duration or AVI stream length. The capability
`decoder: metadata_only` records how the source was inspected. Existing
MP4 registrations can use the separate [extraction command](dataset-studio-extraction.md)
with the approved external executable. Other formats remain metadata-only.

## Registration and relocation

[ADR 015](015-studio-packaging.md) allows the
[service](../tools/dataset-studio/dataset_studio/services/videos.py) to
register metadata and relocate sources without a decoder. Import the
files first. If you later move a file within the media root, use its
returned source ID and new relative path to update the project.

```powershell
$report = & $dev -I -B $studio project import $project --media-root $clips a.mp4 folder/b.mkv `
    --origin synthetic --created 2026-12-30 --retain-decision synthetic-test --expires never
$first = ($report | ConvertFrom-Json).results[0]
if (-not $first.source_id) { throw $first.message }
$sourceId = $first.source_id
# After moving a.mp4 to new/a.mp4 on disk
& $dev -I -B $studio project relocate $project --media-root $clips $sourceId new/a.mp4
```

Group untransformed inputs by origin (`synthetic` or `recording`), creation
date and verified retention grant. Supply its redacted decision ID and
first prohibited UTC day (YYYY-MM-DD or `never`). Use the example grant only for
your own synthetic tests. The caller attests to retention permission.
No other scope is granted. Keep evidence privately outside the project.
Follow the [source review workflow](dataset-studio-provenance.md) before
further use. Verify dates entered under the earlier inclusive convention.

For files over 1 GB, probe first. The adapter seeks across media payloads
and reads at most 128 KiB of headers per file. It limits dimensions to
16,384 per side and 67,108,864 pixels. Registration and relocation then
require a separate sequential SHA-256 pass over all bytes to meet the
[source contract](dataset-studio-format.md). Allow time proportional to
file size. Memory stays bounded and media is never copied.

The service commits valid new sources together in one workspace revision.
A write conflict or interrupted scan publishes no partial batch. Reopen
and retry. Private format 2 stores relative locations in `paths` and
metadata in the optional `videos` map keyed by source ID. Neither map
enters the portable snapshot. Older Studio builds reject the new field.
Moving the entire tree only changes the selected root. For individual
moves, relocation rechecks the digest and preserves the original ID.

| Status | Action |
| --- | --- |
| probed, imported | Check the metadata. Keep the returned source ID after import. |
| duplicate | Same bytes already registered. Reuse the ID or relocate explicitly. |
| missing, unreadable | Check the root, path and read permissions. |
| unsafe | Remove links or select a safe relative path. |
| unsupported | Check the matrix and track layout. |
| corrupt | Restore the original and verify its container headers. |
| limit | Check geometry and header complexity. |
| changed | Stop concurrent writes. Keep changed bytes at a separate path with a new ID. |

## Synthetic reproduction

Run `& $dev -I -B $studio test` for the
[header and transaction tests](../tools/dataset-studio/tests/test_videos.py).
They include truncated headers and a virtual 5 GiB MP4 payload with
metadata at the end. The test fails on payload reads.

For independent clips use a separate authorized evaluation environment
and an explicit verified generator path in `$ff`. Choose an empty local
directory for `$clips`. Studio never launches the generator. Keep all
outputs outside the checkout.

```powershell
foreach ($pair in 'mp4 libx264','mp4 libx265','mov libx264','mkv libx264',
                  'mkv libx265','mkv libvpx-vp9','avi mjpeg','mp4 mpeg4') {
    $ext,$codec = $pair.Split(' ')
    $extra = @()
    if ($ext -in 'mp4','mov') { $extra = @('-use_editlist','0') }
    & $ff -nostdin -loglevel error -f lavfi -i testsrc2=size=64x64:rate=25 `
        -frames:v 25 -c:v $codec -threads 1 @extra "$clips\$codec.$ext"
    if ($LASTEXITCODE) { throw 'Generation failed' }
}
$inputs = (Get-ChildItem -File $clips).Name
& $dev -I -B $studio project probe $project --media-root $clips @inputs
```

Expect seven 64 by 64 results at 1,000 ms and one unsupported MPEG-4
Part 2 clip. The mixed batch exits with code 1. For a corrupt case
write seven zero bytes to a new MP4 in the same directory and repeat
the probe with its relative name and one valid clip.
