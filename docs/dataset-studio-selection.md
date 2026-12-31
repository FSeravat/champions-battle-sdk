# Review duplicates and frame quality

After [extraction](dataset-studio-extraction.md), review a single authorized
source using the [Studio environment](../tools/dataset-studio/README.md).
The [selection service](../tools/dataset-studio/dataset_studio/services/selection.py)
checks retention permission before reading cached pixels. Reports contain
private fingerprints and relative image paths. Keep them with the project.

```powershell
$page = & $dev -I -B $studio project review-frames $project $sourceId --offset 0 --limit 64 --max-distance 4 --min-sharpness 8 | ConvertFrom-Json
$page.frames | Format-Table frame_id,time_ms,sharpness,signals,included,override
$page.exact_groups
$page.near_groups | ConvertTo-Json -Depth 5
```

Review is read-only. Every frame starts included. To reproduce a comparison,
keep the JSON report with its project ID, revision, ordered frame IDs,
RGB hashes and `settings`. Use the same cache contents and settings on replay.
Reopen after cache repairs or edits. The project saves only manual decisions.

## Reading the report

- A page covers 1 to 64 requested [catalog](dataset-studio-catalog.md)
  positions, including excluded, missing and unavailable frames. Follow
  `next_offset` until null. Comparisons stay within the same page, source,
  stream and dimensions. Overlap pages to inspect a boundary. Distant
  repeats and matches on separate pages can be missed.
- `exact_groups` lists IDs with the same SHA-256 over decoded RGB bytes.
  Compare later `exact-repeat` rows to the first ID. Check timing and
  sequence context before excluding a repeat.
- `near_groups` compares the first occurrence of each distinct image to
  earlier anchors in catalog order. It joins the closest anchor within
  `--max-distance` (0 to 255 inclusive, default 4). The first anchor wins
  a tie. Otherwise the frame starts a new group. Singletons are omitted.
  A match never extends the group through a chain of weaker similarities.
- For each `review-pixel-change`, open both original PPMs via the rows'
  `image_path` relative to the project. Zoom into `changed_box`, the union
  bounds of all tiles with different RGB hashes. Coordinates are decoded
  pixels in left, top, right, bottom order with exclusive right and bottom.
  Check digits, punctuation and small labels even at distance zero. Keep
  uncertain variations. Compression noise can also flag large regions.
- `empty` means one uniform RGB color. `possible-blur` means a nonuniform
  frame scored strictly below `--min-sharpness` (0 to 510, default 8).
  Zero disables this blur warning. Sparse text and smooth backgrounds can
  score low. Noise can score high. Neither signal establishes text content.
- `missing` and `unavailable` rows lack scores. Repair and rerun extraction.
  Invalid PPM headers or failed reads stop the review without saving.
  A same-size pixel edit can change the result. Replay extraction to
  verify cached content against the source.

### Scoring

`rgb-grid-v1` divides each axis into up to 16 nonempty spans. Inside each
tile it samples up to 4 by 4 subcell centers. Luma is the integer part of
`(77R + 150G + 29B) / 256`. Distance is the rounded-up mean absolute
difference between integer tile means. Lower the limit for fewer matches.
Different colors, local changes or unsampled details can have identical
means. Full-resolution tile hashes still locate differences for review.

Sharpness averages the absolute second differences in luma at sampled
points along each axis with two immediate neighbors. It rounds down and
returns zero without eligible samples. The service reads one RGB image at
a time within the import limits of 16,384 pixels per side and 67,108,864
pixels total. A page requires at most 2,016 anchor comparisons.

In the [synthetic tests](../tools/dataset-studio/tests/test_selection.py)
the 128 by 128 zero and eight differ at one pixel. Distance was zero and
the reported box was `[8, 8, 16, 16]`. The stripe pair scored 61 before
and 1 after two horizontal box blurs. These examples measure only those
fixtures. The defaults have no measured accuracy on recordings.

## Record or reverse a decision

Choose an ID after inspection. The following example uses the second
member of the first exact group and requires that group to exist.

```powershell
$id = $page.exact_groups[0][1]
$edit = & $dev -I -B $studio project select-frame $project $page.project_id $page.revision $id exclude confirmed-repeat | ConvertFrom-Json
& $dev -I -B $studio project inspect-frame $project $id
& $dev -I -B $studio project select-frame $project $edit.project_id $edit.revision $id include keep-context
```

Use `reset` with a reason to clear an override and restore default inclusion.
Supply a reason code of 1 to 64 lowercase ASCII letters, digits, underscores
or hyphens starting with a letter. Avoid personal details or transcripts.
Each edit appends `frame_id`, `choice` and `reason` to the private
[workspace](dataset-studio-workspace.md) and returns the next revision.
On conflict, reopen and check the latest decisions before retrying.

`inspect-frame` shows the frame's full decision history. Catalog rows expose
the effective `included` flag and active `override` after restart, even
without images. Changing thresholds never overrides a choice. No operation
deletes pixels, assigns a portable `duplicate_group`, changes labels or
grants export permission.
