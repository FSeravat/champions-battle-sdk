# OCR benchmark inputs

The [reader](../tools/ocr_dataset.py) runs offline with CPython 3.13 and
its standard library. It consumes a completed [0.1.0 package](dataset-studio-format.md)
and a trusted external configuration. It needs no Studio installation,
workspace, model or native SDK. The SDK build and install exclude both tools.

## Reproduce the interchange checks

From the repository root in PowerShell, set `$dev` to the Python executable.
For the static grayscale fixture, use the
[checked-in config](../tools/ocr_dataset.example.json). Expect the IDs
`label-a` and `label-b` in order.

```powershell
$dir = Join-Path $env:TEMP ([guid]::NewGuid())
& $dev -I -B tools/dataset-studio/tests/example_packages.py $dir
& $dev -I -B tools/ocr_dataset.py "$dir\local" tools/ocr_dataset.example.json --split development
```

For a fresh RGB [synthetic export](dataset-studio-export.md#synthetic-example),
continue in the same shell. The exporter returns a new receipt for each
independent review. Keep the config outside the package.

```powershell
$target = Join-Path $dir export
$receipt = & $dev -I -B tools/dataset-studio/tests/example_export.py $target | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Export failed.' }
$config = Join-Path $dir benchmark.json
@{
  benchmark_version = 1
  dataset_id = $receipt.dataset_id
  revision = $receipt.revision
  manifest_sha256 = $receipt.manifest_sha256
  split = 'holdout'
  normalization = 'NFC'
  unicode_version = '15.1.0'
} | ConvertTo-Json | Set-Content -Encoding ascii $config
& $dev -I -B tools/ocr_dataset.py $target $config --split holdout
```

Expect the pinned config and only `region`. Saving and reusing this config
with a relocated copy gives the same ordered IDs. A conflicting `--split`
or an absent split fails. On failure the command exits nonzero with a
diagnostic on stderr and no inputs on stdout. Check the receipt, restore
the complete approved package or request a new validated revision. Never
repair a published package in place or derive a replacement pin from it.

## Input contract

Obtain the dataset ID, immutable positive revision and exact manifest
SHA-256 from the trusted export receipt. Record these with benchmark version
1, one explicit split (`development`, `validation`, `training` or `holdout`),
normalization (`none` or `NFC`) and the Unicode database version. Use UTF-8
JSON without a BOM. Preserve this config with results. The manifest digest
also pins sample ordering, grouped assignments, seed, metadata and pixels
through the table and encoded image hashes.

Before each use, confirm [current media and label permissions](dataset-studio-provenance.md)
including withdrawal and expiry. Keep local packages and results private.
Use an immutable local directory with no concurrent writers. A manifest
cannot detect a later withdrawal. The reader verifies recorded grants,
UTC expiry, validation revision and zero errors. It accepts `reviewed-ocr`
and synthetic-only `contract` validation with grouped splitting, all at 0.1.0.
Review advisory warnings and gaps separately.

The reader verifies the complete package before returning any samples.
It checks exact filenames, ordinary files without links, checksums, UTF-8
JSONL and matching quoted CSV, unique ordered IDs, verified OCR labels,
frame references, boxes and split counts. Source bytes, sequences and
duplicate groups cannot cross splits. No split fallback or partial scoring.
The reader allows 4 KiB for the config, 64 MiB per metadata file and
256 MiB per encoded crop. Frames are limited to 16,384 pixels per axis
and 67,108,864 pixels total.

In a benchmark driver running from the repository root, pass the package
and config paths and the intended split. Supply the candidate's decoder
and recognizer as `recognize_png`.

```python
from tools.ocr_dataset import load_inputs

inputs = load_inputs(package, config_path, split="holdout")
score_text = inputs.config.scoring_text
for sample, encoded in inputs.images():
    raw = recognize_png(encoded)
    reference, prediction = score_text(sample.expected), score_text(raw)
    # Retain sample.sample_id, sample.expected and raw with the comparison.
    exact = reference == prediction
```

Each iteration rechecks SHA-256 and returns the original encoded PNG.
Inputs are non-interlaced grayscale (`L`) or RGB, 8 bits per channel, with
only IHDR, IDAT and IEND chunks. Width and height match the half-open box.
The reader verifies chunk CRCs and filtered scanlines. It performs no
resizing, channel conversion or model preprocessing. Associate observations
by sample ID. Keep category, language (including `unknown`) and layout
as exported for reporting. Keep verified empty strings as blank controls.
Apply the same normalization to both scoring copies before exact matching
or code-point edit distance. Preserve whitespace, punctuation, case, line
endings and raw observations. Record missing predictions separately.

## Evidence and handoff

The [ADR 013 synthetic comparison](013-ocr-models.md) still uses
`python tools/measure_ocr.py prepare` and `collect` with its own fixed
20 strips, models and verbatim scoring. Follow that procedure separately.
The examples above prove interchange only. Neither establishes gameplay
accuracy or completes [FCT-57](https://linear.app/felipe-tavares-consulting/issue/FCT-57).

For [FCT-270](https://linear.app/felipe-tavares-consulting/issue/FCT-270),
use an authorized representative corpus and the same frozen holdout config
and IDs on Windows x64 and physical Android ARM64. Keep holdout out of
training and tuning. Pin candidate ID, version, model and dictionary hashes,
preprocessing, runtime, hardware and commands. Report counts, exclusions,
accuracy by language and layout, latency, peak memory and package cost
with controlled raw evidence and limitations. Model evaluation remains with
[FCT-81](https://linear.app/felipe-tavares-consulting/issue/FCT-81).
