# Headless Dataset Studio workflow

Use the [Windows x64 setup](../tools/dataset-studio/README.md#windows-x64-quick-start)
to set `$dev` and `$studio` in PowerShell. Skip `launch`. Run from the repository
root with one writer and trusted absolute local directories outside Git.
All commands work offline. Keep input, reports, caches and packages private.
Use `& $dev -I -B $studio project --help` to list commands and append
`-h` or `--help` to any command for its arguments.

## Publish an existing reviewed workspace

Start with human-verified OCR, current [source and label grants](dataset-studio-provenance.md)
and cached frames. Choose the holdout boundary before the first split.
This example needs two independent eligible source groups and an existing
private parent directory for the new package.

```powershell
$project = 'D:\Studio\reviewed'
$target = 'D:\Packages\evaluation-3'
$state = & $dev -I -B $studio project open $project | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Cannot open workspace.' }
$key = $state.project_id
$use = @('--distribution', 'local')
$limits = @('--min-category', '2', '--min-language', '1', '--min-layout', '0', '--min-split', '2')
& $dev -I -B $studio project stats $project $key $state.revision @use @limits
if ($LASTEXITCODE) { throw 'Check the workspace and settings.' }
$plan = & $dev -I -B $studio project split $project $key $state.revision @use --seed 42 --development 1 --holdout 1 | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Check grants, groups and weights.' }
$rev = $plan.snapshot_revision
& $dev -I -B $studio project check-split $project $key $rev
if ($LASTEXITCODE) { throw 'Check the saved plan.' }
$approval = & $dev -I -B $studio project validate $project $key $rev @use @limits
if ($LASTEXITCODE) { $approval; throw 'Validation failed.' }
$receipt = $approval | & $dev -I -B $studio project export $project $key $rev $target @use --dataset-id evaluation --dataset-revision 3 --quota-bytes 1073741824 | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Check approval, space and destination.' }
$receipt
```

The first three arguments after each workflow command above except `open`
are the workspace directory, expected project ID and current snapshot revision.
[Open](dataset-studio-workspace.md) returns `project_id` and `revision`.
Use the revision **returned by split** for subsequent commands. After a
conflict reopen and inspect the changes before retrying.

| Command | Arguments, defaults and result |
| --- | --- |
| [stats](dataset-studio-statistics.md) | Returns readiness, blocked sample IDs, coverage and advisory gaps. Works before splitting. No writes. |
| [split](dataset-studio-splitting.md) | Required nonnegative `--seed` and at least one positive integer weight from `--development`, `--validation`, `--holdout`, `--training`. Omit unused sets. For example, `--seed 7 --development 6 --validation 1 --holdout 2 --training 1`. Optionally append confirmed links like `--exact frame-a frame-b --near frame-c frame-d`. Repeat either pair flag as needed. Links accumulate. Returns memberships, counts, skipped rows, warnings and `snapshot_revision`. An unchanged plan keeps its revision. Too few groups or incompatible protected boundaries fail. |
| check-split | No extra options. Recomputes the saved settings and returns the same plan report. Missing or stale plans fail. |
| [validate](dataset-studio-validation.md) | Returns JSON including `approved`, errors and warnings. To inspect findings separately, run `& $dev -I -B $studio project validate $project $key $rev @use @limits --human`. Human text cannot authorize export. Missing reviews, insufficient grants, missing images and leakage block approval. |
| [export](dataset-studio-export.md) | Append a new absolute destination, required `--dataset-id` and positive `--dataset-revision`. Use a new revision for changed contents. Optional positive `--quota-bytes` limits staged file contents to 8 GiB by default. Returns `dataset_id`, `revision` and `manifest_sha256` after publication. Store this receipt separately. |

Use `--distribution local` (default) or `--distribution redistributable`
consistently for stats, split, validate and export. Redistribution requires
explicit rights for media and labels. For stats and validate each of
`--min-category`, `--min-language`, `--min-layout` and `--min-split` defaults to
one ready crop per value. Zero disables the corresponding warning.

Pipe one complete UTF-8 approval object to export on stdin (up to 16 MiB,
then EOF). Keep the original JSON string. Export repeats validation with
the report's minimums and checks the report, snapshot, pixels, UTC day
and permissions again. A stale or edited report, an existing destination,
or insufficient quota fails without replacing a package.

## Import and extract before review

For new inputs start with an existing workspace and authorized media.
The following example assumes an existing retention decision for a
synthetic clip. Use the actual decision and expiry for your files.

```powershell
$project = 'D:\Studio\incoming'
$clips = 'D:\Clips'
$ff = 'D:\Tools\ffmpeg-win-x86_64-v7.1.exe'
$batch = & $dev -I -B $studio project import $project --media-root $clips demo.mp4 --origin synthetic --created 2026-12-30 --retain-decision synthetic-test --expires never | ConvertFrom-Json
if ($LASTEXITCODE) { $batch.results; throw 'Check each import result.' }
$source = $batch.results[0].source_id
$cache = @('--media-root', $clips, '--ffmpeg', $ff, '--quota-bytes', '536870912')
& $dev -I -B $studio project extract $project $source periodic @cache --interval-ms 1000
if ($LASTEXITCODE) { throw 'Check extraction status.' }
& $dev -I -B $studio project extract $project $source selected @cache --timestamps-ms 0 40 120
if ($LASTEXITCODE) { throw 'Check extraction status.' }
```

- [import](dataset-studio-video.md) requires the workspace, absolute
  `--media-root`, one or more relative paths with forward slashes,
  `--origin recording` or `synthetic`, `--created YYYY-MM-DD`,
  `--retain-decision ID` and `--expires` with a future UTC date or `never`.
  Read `results` in order. Both `imported` and `duplicate` include a source ID.
  Successful items persist even if other files are missing or unsupported.
  Retention alone is insufficient for annotation or export.
- [extract](dataset-studio-extraction.md) requires the workspace, source ID,
  job ID, `--media-root`, absolute approved `--ffmpeg` executable and
  nonnegative cache `--quota-bytes`. Choose exactly one positive
  `--interval-ms` from time zero or `--timestamps-ms` with 1 to 4096
  nonnegative millisecond offsets within the clip. Verification and frame
  progress are JSON lines on stderr. Read `jobs` and `results` on stdout.
  Check the source, decoder build and quota on failure. Resume with the
  same source, job ID, decoder and sampling settings.

Use opaque job, decision and dataset IDs matching `[a-z][a-z0-9_-]{0,63}`.
Complete [human review](dataset-studio-browser.md) before publishing.

## Automation contract

Read one JSON object from stdout when a report is available, except for
help and `validate --human`. Keep stderr separate. Check the exit code
before consuming output. Permission checks never grant new rights.

| Exit | Meaning |
| --- | --- |
| 0 | Success or help. Advisory warnings and coverage gaps are allowed. |
| 1 | Blocked validation, partial import, failed extraction, invalid settings or workspace, permission or publication failure. Inspect the report if present, otherwise the diagnostic on stderr. |
| 2 | Command syntax or environment error. Check usage, setup and the dependency lock. |
| 130 | Ctrl+C cancellation. Extraction saves its checkpoint and reports `cancelled`. Export cleans staging when cancelled before publication. Other commands can stop without a report. Reopen to check any already committed changes before retrying. |
