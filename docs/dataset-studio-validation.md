# Validate an OCR dataset before export

Run this read-only check after [splitting](dataset-studio-splitting.md).
Use the [Studio environment](../tools/dataset-studio/README.md) and set
`$project` to the local project directory.

```powershell
$state = & $dev -I -B $studio project open $project | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Check the workspace.' }
$check = @('project', 'validate', $project, $state.project_id, $state.revision)
& $dev -I -B $studio @check --human
$report = & $dev -I -B $studio @check | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { $report.errors | Format-Table }
$report.warnings | Format-Table
```

Each invocation reads the project once and checks the selected revision.
Use `--distribution redistributable` for a redistribution plan. The default
is `local`. The command writes no dataset and grants no rights.

## Approval policy

The [validator](../tools/dataset-studio/dataset_studio/services/validation.py)
uses policy `reviewed-ocr` version `0.1.0`. Zero errors means approved
(exit 0). Warnings are advisory. A blocked dataset exits 1. A bad request,
revision conflict or inaccessible project directory fails without approval.
Fix the problem, reopen for the current revision and rerun.

- Check the entire workspace against the built-in [0.1.0 record rules](dataset-studio-format.md).
  If it cannot be opened safely, stop at the first structural error. Such
  reports omit untrusted snapshot identity and contain no approval.
- Include every frame unless its latest decision excludes it or every
  annotation on it is explicitly excluded. A frame without any labels
  needs annotation or explicit exclusion. Require at least one eligible row.
  Every included annotation needs supported OCR, a string (including a
  verified empty string) and a human verification event for that exact
  annotation revision. Editing only private notes preserves that revision.
- Check current [media and label grants](dataset-studio-provenance.md)
  on one UTC day before reading pixels. Read only the project cache.
  Validate the canonical PPM header, size and decoded dimensions and
  derive crops from the checked boxes. Original videos are never opened.
- Recompute eligibility, counts and assignments for the requested use.
  Follow source hashes, sequence IDs, duplicate groups and saved links
  transitively through all frames, including excluded bridges. Protect
  both historical sides of the holdout boundary.
- Compare assigned frames against frames and crops against crops across
  the entire dataset, including different streams. Compare equal dimensions
  only. Exact matches use SHA-256 of RGB bytes. Other matches use the
  [frame review](dataset-studio-selection.md) luma grid with rounded-up
  mean absolute difference at most 4. A matching pair across splits blocks
  approval even without a saved link. Within one split it warns. The report
  gives representative pairs. Review the images, since this heuristic can
  flag different text on similar backgrounds and miss resized or edited copies.

## Findings

Each finding includes a stable `code`, record `kind`, safe `ids` when
available and a `fix`. For crop pairs look up each sample's frame ID before
using the split link options. Never move a protected holdout source to
resolve a conflict.

| Blocking error | Corrective action |
| --- | --- |
| `invalid-metadata` | Check workspace access, versions, closed fields, references, taxonomy and ID syntax. Restore a valid backup if necessary. |
| `duplicate-id` | Restore one current record per identity. |
| `duplicate-position` | Keep one frame per source, stream and presentation index. |
| `invalid-box` | Restore or redraw the half-open box in original dimensions and review again. |
| `invalid-provenance` | Restore the source digest, origin, creation day and frame links. Check for future dates. |
| `invalid-authorization` | Restore consistent audit history and record current evidence, scope, expiry and label rights for the requested use. |
| `empty-dataset` | Include at least one eligible OCR crop. |
| `missing-label` | Annotate or exclude the frame. Resolve null text or exclude the crop. |
| `unsupported-annotation` | Exclude the frame or use a compatible reader for the type and version. |
| `unreviewed` | Compare saved text with the crop and use **Verify saved text**. This also works on legacy verified rows missing a current review event. |
| `missing-image` | Replay extraction to restore the cache. |
| `invalid-image` | Check file access, header and dimensions, then replay extraction. |
| `missing-split` | Generate a grouped split. |
| `invalid-split` | Restore valid memberships, settings and protected boundaries. |
| `stale-split` | Recheck rights and eligibility, then regenerate for the selected distribution. |
| `split-leakage` | Keep the entire connected group together. Remove conflicting examples from the candidate dataset. |
| `exact-leakage` | Exclude repeated images or group the frames with `--exact` and regenerate. |
| `visual-leakage` | Inspect similar images, exclude repeats or group the frames with `--near` and regenerate. |

| Advisory warning | Corrective action |
| --- | --- |
| `coverage-gap` | Compare `count` with `minimum`. Add reviewed samples or revisit the target. |
| `grouped-proportions` | Compare actual split counts with the requested weights. Add independent groups if needed. |
| `exact-duplicate` | Inspect identical images in one split and exclude redundant examples. |
| `visual-duplicate` | Check similar images in one split for redundancy. |

Coverage uses the same ready counts and active targets as
[project stats](dataset-studio-statistics.md). The report includes
`coverage` and `minimums`. Each of `--min-category`, `--min-language`,
`--min-layout` and `--min-split` defaults to one. Zero disables only that
advisory target. Counts at the minimum pass. Coverage alone cannot establish
review, image integrity, independence or authorization.

## Report lifetime

Keep the version 1 JSON report private. Use neutral IDs. Paths, notes, text,
display labels and evidence references are omitted. An approved report adds
`input_sha256` over the encoded project, report settings and counts, and
the ordered decoded frame fingerprints. Only the nested `validation` object
fits the [manifest field](dataset-studio-format.md#authorization-and-reports).
It carries the revision, policy, version, check date, zero errors and unique
warning codes. Blocked reports omit both fields.

Approval describes the inputs read during this run. The cache is mutable
and has no independent reference digest for first-time validation. Revalidate
and compare the project ID, revision, distribution, policy, date and input
digest before consuming the result. Recheck permissions and actual bytes at
export. Pass the complete approved report to the
[export service](dataset-studio-export.md). See the
[synthetic regressions](../tools/dataset-studio/tests/test_validation.py)
for rejection, redaction and boundary cases.
