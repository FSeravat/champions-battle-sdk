# Export a versioned OCR dataset

Use the [Studio development environment](../tools/dataset-studio/README.md).
The [service](../tools/dataset-studio/dataset_studio/services/export.py)
runs offline on the calling thread. It needs a saved [split](dataset-studio-splitting.md)
and the complete private [validation report](dataset-studio-validation.md).
Keep that report outside the package.
For the [headless workflow](dataset-studio-cli.md), pipe the unmodified
JSON from `project validate` to `project export`.

## Synthetic example

From the repository root in PowerShell, with `$dev` set to the Studio
interpreter, generate a local package in a fresh directory outside Git.

```powershell
$target = Join-Path $env:TEMP ([guid]::NewGuid())
$receipt = & $dev -I -B tools/dataset-studio/tests/example_export.py $target | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Export failed.' }
$actual = Get-FileHash -Algorithm SHA256 (Join-Path $target 'manifest.json')
if ($actual.Hash -ne $receipt.manifest_sha256) { throw 'Manifest mismatch.' }
$receipt
```

The [generator](../tools/dataset-studio/tests/example_export.py) creates
two synthetic RGB frames, simulates review and exports three labels across
development and holdout. The temporary workspace is removed on exit. Each
new workspace has independent decision IDs. Repeating the export of the
same approved snapshot with the same dataset identity and encoder produces
identical files. A new review or validation day can change the digest.

## Service integration

In a Studio caller, supply an absolute project directory, its expected
project ID and snapshot revision, and a new absolute destination path.

```python
from dataset_studio.adapters.frames import FrameCache
from dataset_studio.adapters.local import LocalStore
from dataset_studio.adapters.package import LocalPackage
from dataset_studio.services.export import export_dataset
from dataset_studio.services.validation import validate_dataset
from dataset_studio.services.workspace import Workspace

workspace = Workspace(LocalStore(project_directory))
images = FrameCache(project_directory)
report = validate_dataset(workspace, images, project_id, snapshot_revision,
                          distribution="local")
receipt = export_dataset(workspace, images, LocalPackage(destination), report,
                         dataset_id="reviewed-ocr", revision=1)
```

Use an opaque dataset ID and a positive, immutable dataset revision.
Keep the returned `dataset_id`, `revision` and `manifest_sha256` together
in a trusted external record. Assign a new revision for changed content.
The caller manages that history across destinations. The workspace revision
and schema versions are independent.

The service repeats validation with the same settings and compares the
entire report, including its digest over project metadata and decoded
frames. It checks each frame again before encoding, reads back every
staged file and rechecks the locked snapshot, UTC day and grants before
publication. Only current human-verified OCR assignments are exported.
Source recordings, private paths, notes, reviewer identities and evidence
references stay out. Use neutral IDs and transformation codes. Review
pixels and transcriptions for sensitive content before approval.

## Destination and recovery

Choose a new folder name under an existing, access-controlled local
directory outside Git. Keep the parent private to the exporter during the
operation. Links, junctions, traversal and existing targets are rejected.
The [local adapter](../tools/dataset-studio/dataset_studio/adapters/package.py)
writes a sibling `.studio-pending-*` directory, flushes files and publishes
by a single same-volume directory rename. Allow space for the whole package.
The default staging limit is 8 GiB of file contents. Override it with
`LocalPackage(destination, quota=bytes_limit)`.

Pass `cancelled=event.is_set` to request cancellation. A failed check,
cancellation, quota or storage error raises `WorkspaceError`. Studio removes
staging on ordinary failures and keyboard interruption. A hard stop or
cleanup failure can leave private pending files. Never consume them.
After confirming no writer is active, discard the interrupted staging
directory and retry with fresh validation. If publication completed,
verify the receipt before use. Never overwrite a published directory.

## File handoff

Follow the [0.1.0 format](dataset-studio-format.md#package-layout-and-checks)
after moving the entire directory. No workspace or source recording is needed.

- Verify `manifest.json` against the external SHA-256 over exact bytes.
  Check dataset identity, versions, redacted source decisions, frames,
  grouped split rule and seed, inline validation and counts by split.
- Verify the manifest checksums for `README.md`, `samples.jsonl` and
  `samples.csv`. Read exact UTF-8 strings including empty text, whitespace
  and embedded newlines. Disable spreadsheet formula evaluation.
- Use JSONL as authoritative. Each row carries its split and the SHA-256 of
  `images/crop-<sample_id>.png`. Resolve only these relative paths inside
  the package, reject links and verify encoded bytes before decoding.
  RGB8 crops use original half-open pixel coordinates without scaling.
- Follow the [permission policy](dataset-studio-provenance.md). Local
  packages stay local. Redistribution requires a new validation for
  `redistributable` and explicit grants for both media and labels. Check
  current rights before use and stop on expiry or withdrawal.

For [FCT-29](https://linear.app/felipe-tavares-consulting/issue/FCT-29)
and [FCT-270](https://linear.app/felipe-tavares-consulting/issue/FCT-270),
provide the authorized package and its external retrieval key through
controlled storage. Select only `holdout` rows for the held-out comparison.
Keep them out of training and tuning. Pin split, scoring configuration
and model identity beside results. The synthetic example demonstrates
interchange only. Representative collection, benchmark execution and
measured evidence for [FCT-57](https://linear.app/felipe-tavares-consulting/issue/FCT-57)
remain separate SDK work.
