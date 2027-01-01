# Inspect OCR coverage before export

Use the [Studio environment](../tools/dataset-studio/README.md) and a
[local project](dataset-studio-workspace.md). Set `$project` to its directory.
This read-only command works before the first split and on empty projects.

```powershell
$state = & $dev -I -B $studio project open $project | ConvertFrom-Json
$report = & $dev -I -B $studio project stats $project $state.project_id $state.revision --min-category 10 --min-language 5 --min-layout 0 --min-split 20 | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Check settings and reopen the project.' }
$report.readiness
$report.blocked
$report.gaps | Format-Table
```

The example requests ten ready crops per category, five per language and
twenty per requested split. Layout counts remain visible with alerts off.
Every minimum defaults to **one**, accepts a nonnegative integer and
applies independently across the whole dataset. Zero disables that rule.
Counts equal to the minimum meet the target. Gaps and blocked rows are
advisory and return success. A revision conflict or invalid setting fails.

## Counts and denominators

The [service](../tools/dataset-studio/dataset_studio/services/statistics.py)
returns one JSON object. Version 1 uses `report_version`, `project_id`,
`snapshot_revision`, `distribution` and `permission_day` (UTC) to identify
the inputs. The CLI sorts keys. Repeating the same revision, settings and
permission day gives the same output. Rights can expire without a save.
Use `--distribution redistributable` to require redistribution rights
in addition to the default local export permissions.

| Field | What to count |
| --- | --- |
| `totals` | All current source and frame records. Each annotation row counts as one crop, including deleted, unsupported and excluded rows. |
| `sources` | Authorized and unauthorized sources for the requested use, even those with no frames. Missing evidence blocks use. |
| `frames` | Included and excluded frames, even those without crops. The latest decision wins. Reset or no decision means included. |
| `decisions` | Recorded events by frame choice, OCR review state and source permission status. Includes superseded events. Initial source records without a review contribute no event. |
| `exclusion_reasons` | Current excluded frames and excluded OCR crops by reason code, counted separately. |
| `readiness` | Counts across all crops. Each row contributes once, at its first applicable state below. |
| `blocked` | Sorted sample IDs grouped by first blocker. Empty groups are omitted. |

Readiness follows [split eligibility](dataset-studio-splitting.md#eligibility-and-evidence)
in this order.

1. `unsupported` covers other annotation types and unknown OCR versions.
2. `pending` covers unreviewed OCR and `excluded` covers explicit crop exclusions.
3. `excluded_frame` covers verified crops on excluded frames.
4. `permission` covers the remaining verified crops without current
   [media and label rights](dataset-studio-provenance.md#check-eligibility).
5. `ready` covers the rest, including verified empty strings.

For example, an unreviewed crop on a denied source counts as pending.
The source still counts as unauthorized. Decision history never increases
the number of crops.

## Coverage and gaps

Each map in `coverage` sums to **readiness.ready**. A ready crop contributes
once to each of `categories`, `languages`, `layouts` and `splits`.

- Active [taxonomy IDs](dataset-studio-workspace.md#ocr-taxonomy) appear
  even at zero. The reserved `unknown` represents missing information.
  Unknown and retired values appear when used and have no minimum.
- `split_distribution` identifies the saved plan or is null. Only a plan
  matching the requested distribution supplies split targets and saved
  memberships. Ready crops without such a membership count as `unassigned`,
  which has no minimum. A project without a matching plan has no split gaps.
  Edits can leave old assignments in place. Run `check-split` before using
  them for export.
- `minimums` records all four thresholds. `gaps` lists values below target
  in dimension and ID order. For example,
  `{"dimension":"categories","value":"message","count":2,"minimum":10}`
  means eight more ready message crops would meet the target.

Keep reports private. They contain IDs and reason codes. Use neutral codes.
The report omits paths, display labels, text, notes and permission references.
It reads metadata only. Validation, media integrity and leakage checks are
separate. Run [project validate](dataset-studio-validation.md) before export.
Use the [checked split statistics](dataset-studio-splitting.md#assignment-and-regeneration)
for the portable manifest.
