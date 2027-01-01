# Split reviewed OCR samples by source

Use the [Studio environment](../tools/dataset-studio/README.md) with a
[local project](dataset-studio-workspace.md). Decide the evaluation
boundary **before the first split**. Saving a plan protects both sides,
including sources assigned to development during an initial one-set run.

```powershell
$state = & $dev -I -B $studio project open $project | ConvertFrom-Json
$plan = & $dev -I -B $studio project split $project $state.project_id $state.revision --seed 42 --development 7 --validation 1 --holdout 2 | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Check split requirements.' }
$plan.statistics
$plan.group_counts
$plan.skipped
& $dev -I -B $studio project check-split $project $state.project_id $plan.snapshot_revision
```

Supply positive integer weights for the sets you need. The example targets
70%, 10% and 20% of eligible **samples**. Omit unused sets. Use a nonnegative
integer seed and retain the complete settings for replay.

| Option | Intended use |
| --- | --- |
| `--development` | Development, inspection and calibration |
| `--validation` | Optional validation during iteration |
| `--holdout` | Independent final evaluation |
| `--training` | Reservation for future training, subject to separate permission |

## Eligibility and evidence

Only verified 0.1.0 OCR rows on included frames qualify. A confirmed empty
string qualifies. The latest frame choice wins and reset restores inclusion.
The [permission check](dataset-studio-provenance.md#check-eligibility)
requires current media and label rights for local export by default.
Use `--distribution redistributable` to require redistribution too. Check
`skipped` for counts of unsupported, pending, excluded, excluded-frame and
permission-blocked rows. Use `check-export` to investigate individual grants.
Splitting uses metadata only. Run [project validate](dataset-studio-validation.md)
to check cached media, crops, rights and leakage before export.
A training assignment grants no training rights.

Each source stays intact. The generator connects sources with identical
source SHA-256, a shared sequence ID or a shared non-null duplicate group.
It follows these links transitively through **all** frames, even if an
intermediate frame has no eligible samples. Keep IDs consistent across clips.

[Frame review](dataset-studio-selection.md) compares only within a page
of one source. Compare decoded RGB hashes at the same dimensions for exact
matches and inspect candidate near matches manually. Pass confirmed frame
pairs, including across sources, on the split command. For example, append
`--exact frame-a frame-b --near frame-b frame-c` for three related frames.
Repeat either flag for more edges. These links persist across regeneration
and are cumulative. Review evidence carefully before committing. Missing
links can hide leakage. Over-grouping can reduce the number of usable sets.

## Assignment and regeneration

The [grouped rule](../tools/dataset-studio/dataset_studio/domain/splitting.py)
at version 0.1.0 ranks equal-size groups by SHA-256 of the ASCII decimal
seed, a colon and the smallest source ID. It keeps existing holdout groups,
then takes the largest unassigned groups that fit the remaining holdout
target, reserving one group per other requested set. It takes the smallest
overshoot if closer or needed to populate holdout. Remaining groups go
largest first to the greatest sample deficit, reserving groups for empty
sets. Deficit ties prefer development, validation, then training.

Weights are targets. This greedy rule can miss an exact solution and does
not balance label categories. `grouped-proportions` indicates a difference
between requested and actual ratios. Check sample and independent group
counts before accepting results. Too few eligible groups or conflicting
boundaries stop the command without saving. Review links and permissions,
add independent sources or request fewer compatible sets.

The [service](../tools/dataset-studio/dataset_studio/services/splitting.py)
saves a private `split_plan` with weights, distribution, links, protected
source sides, memberships and counts. New sources linked to an assigned
group inherit its side. Regeneration cannot move a previously exposed source
into holdout or release a holdout source, even after exclusion or withdrawal.
Project copies inherit this history. Independent projects cannot coordinate
boundaries automatically.

After edits, reopen for the current revision and run `check-split`. It
recomputes eligibility, links, assignments and counts. If stale, rerun
`split` with the full policy and any additional pairs. An unchanged plan
keeps the current revision. Replay with identical records, effective
permissions, protected sides and settings gives identical memberships
regardless of input order. Changing the seed can reorder tied groups.

For the [0.1.0 manifest](dataset-studio-format.md#authorization-and-reports)
use only `splitting` and `statistics` in their matching fields. Look up
each row's `split` by sample ID in `memberships`. Keep the remaining plan
metadata private. The [deterministic fixtures](../tools/dataset-studio/tests/test_splitting.py)
exercise grouped assignments, protection and failure cases.
