# ADR 013 - Offline PP-OCR recognition comparison

## Approval status

Proposed for FCT-57 on 2026-12-30. No model selection or distribution
approval. Owner review, fixture review and physical device results are pending.

## Context

[ADR 001](architecture.md) and the [offline pipeline](003-offline-pipeline.md)
place OCR behind a shared private interface. The [runtime experiment](012-onnx-runtime.md)
tested a small synthetic graph. Can the same CPU runtime execute real line
recognizers, and what information survives recognition? This spike starts
with a known crop. Detection, layout selection and interpretation are outside
the measurement.

## Options

Compare the Chinese/English PP-OCRv3 and PP-OCRv4 recognition exports from
[RapidOCR](https://huggingface.co/SWHL/RapidOCR/tree/1cfba2e90fc938db55889873735088de210cc173)
using their embedded dictionaries. Both accept identical fixed-size inputs.
Japanese and mixed strings probe coverage gaps. Neither graph is a dedicated
Japanese recognizer. Keeping OCR unselected remains an option.

## Decision

Defer adoption. For each model, all 20 raw readings agreed across targets.
On both targets v3 had a lower warm median and one more exact match.
v4 used less peak memory and correctly read the spaced HP field and
Japanese result where v3 failed. Both lost the Japanese selection label
entirely. v3 read `HP128/160` with confidence above 0.95 despite the missing
space. Confidence here cannot establish correctness. Before selection, test
language-specific models on a larger independently reviewed corpus with
authorized gameplay crops, then repeat on physical ARM64 hardware.

### Synthetic corpus

FCT-57 revision 1, generated and labeled on 2026-12-30 by the
[comparison script](../tools/measure_ocr.py) following the
[fixture strategy](../fixtures/README.md). The ordered labels in the
[evidence](ocr-spike-evidence.json) give the case ID and ground truth at
each index of every warm array.
These are original test phrases, with no people, game assets or observations
of actual battles. Game version and random seed are inapplicable. No private
input is required. Only the code, synthetic strings and results are published.

One 320 by 48 grayscale strip per ID. Draw from (8, 24) with left-middle
anchor, black on white, 30 px Arial Bold, switching to Yu Gothic Bold for
the three Japanese cases and one mixed case. Twelve English or numeric
baselines include preview, selection, switch, action, faint, result and HUD
fields. Repeat the selection with inverted colors, 15 px type or reduced
contrast (128 on 160). One white strip tests false positives. No full-frame
layouts, motion, compression, occlusion or real UI fonts are represented.
Repeated selection text gives that phrase extra weight.

Use local Windows fonts with these SHA-256 digests and Pillow 12.2.0
(FreeType 2.14.3, no libraqm). The generator checks the combined pixel
digest before accepting input. No font files or rendered images ship.

| Font file | SHA-256 |
| --- | --- |
| arialbd.ttf | 4d59199834e7439c67ea4949407639961060b21b173833f566eb60ac6fd8f5af |
| YuGothB.ttc | d923a57f781f06198167da4f58287be7ac64a954a47aff4295e078a42b4b68b2 |

### Measurements

The [native probe](../tests/ocr_probe.cpp) repeats each strip across three
channels, scales bytes to [-1, 1] and feeds float32 NCHW [1, 3, 48, 320].
Greedy CTC decoding collapses adjacent identical class indices then drops
blank index 0. The last class is space. Keep case, whitespace and punctuation
verbatim. Confidence is the mean winning probability at emitted positions,
or null (unknown) when none were emitted. No corrections or thresholding.

Exact matches and character error rate (edits / reference code points) use
19 nonempty labels. Sum unit-cost Levenshtein distances per strip. Count a
missed label as deletions and report a nonempty blank prediction separately
as one false positive (FP). Times are nanoseconds and sizes are bytes.

| Target | Model | Exact | Edits/chars | Blank FP | Init | First | Warm p50 | Warm p95 | Peak | Model bytes |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| windows-x64 | v3 | 11/19 | 16/172 | 0 | 321381000 | 23670200 | 18944300 | 22339200 | 54767616 | 10690752 |
| windows-x64 | v4 | 10/19 | 17/172 | 0 | 351495600 | 27844500 | 26641800 | 34245500 | 49786880 | 10857958 |
| android-arm64 | v3 | 11/19 | 16/172 | 0 | 10192898496 | 91466598704 | 86869837104 | 93825731904 | 48906240 | 10690752 |
| android-arm64 | v4 | 10/19 | 17/172 | 0 | 10070743200 | 95295568400 | 91728631104 | 96327805792 | 44691456 | 10857958 |

One fresh process per model and target. Init includes environment and
file-backed session creation with all graph optimizations enabled. First
uses the selection baseline. Warm p50 and p95 use nearest ranks 10 and 19
of one ordered pass over all 20 strips including blank. The steady clock
covers synchronous Run and output allocation, excluding preprocessing,
decoding and destruction. Peak process memory after sampling uses the
[same counters](../tests/ort_probe.hpp) as ADR 012. Add the runtime library
(12,418,080 bytes Windows or 18,214,224 Android) to the graph for raw
payload size. Package overhead and incremental SDK memory are unknown.

Windows build 26300, Intel Core i5-11400H, MSVC 19.52.37029 x64 dynamic
CRT. The ARM64 emulator was running on the same host. Android API 24,
arm64-v8a default r09 image, emulator 31.3.14, two cores and 1536 MiB,
NDK r27c Clang 18.0.3 static libc++. Software emulation had no completed
boot and system_server restarted in libart. The linker warned about
DT_FLAGS_1=0x8000001. Treat these as diagnostic shell observations only.
The emulated medians were 86.9 and 91.7 seconds per crop. Allow extended
time for software emulation. Host activity, scheduling and cache state are
uncontrolled. No phone budget, real-time throughput, speed guarantee or
accuracy target follows from this run.

### Ownership and failures

One synchronous CPU session, sequential execution, intra-op and inter-op
thread counts of one, telemetry disabled. No worker queue, callbacks or
retained caller resources. RAII owns inputs, dictionary and session. One
tensor borrows 46,080 floats for the loop. Release each output before the
next call. Runtime allocations have no enforced ceiling. Use only the
verified graphs. The executable checks sizes, the script verifies hashes.

After sampling, each probe requires ORT_FAIL on pre-cancellation, clears
termination and checks the first observation again. Mid-kernel cancellation
latency is unknown. Invalid arguments, wrong model length, missing or
mis-sized crops, runtime errors, malformed outputs and recovery mismatches
exit 1 with `ocr-probe:` on stderr and no report. A loader failure can
precede main. The collector rejects missing inputs, digest mismatches,
incompatible runs, invalid observations and nonpositive samples with
`ocr evidence:` and a nonzero exit. Discard stale outputs after any failure.

## Evidence

From the repository root use an x64 MSVC developer PowerShell, Python
3.12+ (tested with 3.14), and a disposable environment. Stage and verify
the [ADR 012 archives](012-onnx-runtime.md#evidence) in build/ort and
extract the headers and libraries as there. Set ANDROID_NDK_HOME to r27c
and put adb on PATH. Downloads are setup only. Stop on any failure.

```powershell
python -m pip install pillow==12.2.0
New-Item -ItemType Directory -Force build/ocr
$ort = (Resolve-Path build/ort).Path
Copy-Item "$ort/runtimes/win-x64/native/onnxruntime.dll" build/ocr
$base = 'https://huggingface.co/SWHL/RapidOCR/resolve/1cfba2e90fc938db55889873735088de210cc173'
foreach ($v in 3,4) {
    curl.exe -fLsS -o build/ocr/v$v.onnx "$base/PP-OCRv$v/ch_PP-OCRv${v}_rec_infer.onnx"
}
python tools/measure_ocr.py prepare
Set-Location build/ocr
cl /std:c++20 /EHsc /MD /O2 "/I$ort/build/native/include" ../../tests/ocr_probe.cpp "$ort/runtimes/win-x64/native/onnxruntime.lib" psapi.lib /Fe:ocr.exe
$bin = "$env:ANDROID_NDK_HOME/toolchains/llvm/prebuilt/windows-x86_64/bin"
& "$bin/clang++.exe" --target=aarch64-linux-android24 -std=c++20 -O2 -static-libstdc++ "-I$ort/headers" ../../tests/ocr_probe.cpp "-L$ort/jni/arm64-v8a" -lonnxruntime '-Wl,-z,max-page-size=16384' -o ocr
Set-Location ../..
python tests/check_ocr_probe.py
```

The [Windows check](../tests/check_ocr_probe.py) exercises invalid options,
truncated models and empty, short and long crop files before capturing both
UTF-8 reports. Select a dedicated ARM64 emulator with a fresh staging directory.
Record the ABI, API and boot state. Pull the actual inputs back for digest
checks. For restricted inputs follow the fixture policy instead. This
procedure only accepts the synthetic corpus.

```powershell
Set-Location build/ocr
$serial = 'emulator-5576'
adb -s $serial shell 'getprop ro.product.cpu.abi; getprop ro.build.version.sdk; getprop sys.boot_completed; mkdir /data/local/tmp/fct57'
adb -s $serial push ocr crops.bin v3.onnx v4.onnx "$ort/jni/arm64-v8a/libonnxruntime.so" /data/local/tmp/fct57/
adb -s $serial shell 'cd /data/local/tmp/fct57 && chmod 755 ocr && LD_LIBRARY_PATH=. ./ocr v3 > v3.json && LD_LIBRARY_PATH=. ./ocr v4 > v4.json'
New-Item -ItemType Directory android-arm64
foreach ($name in "crops.bin","v3.onnx","v4.onnx","libonnxruntime.so","v3.json","v4.json") {
    adb -s $serial pull "/data/local/tmp/fct57/$name" android-arm64/
}
Set-Location ../..
python tools/measure_ocr.py collect
python tests/check_structure.py
python -B -m unittest discover -s tests
```

Collection prints UTF-8 JSON to stdout. The repository checks validate the
published records, scores, timings, links and table offline without
downloading models, installing Pillow or executing native inference.

## Consequences

The SDK, manifests, public API and ABI remain unchanged. Live and Batch
retain a shared offline recognition boundary. The probe has no capture,
FFmpeg, network, accounts, uploads or battle interpretation.

## Licensing

See the [inventory](../THIRD-PARTY.md#candidate-ocr-models) and
[license review](../LICENSE-REVIEW.md). No rights to redistribute the
graphs, dictionaries, fonts or runtime are assumed.

## Reversibility

Remove the standalone OCR probe, generator, results and related checks
and references. The shared test header still supports the runtime probe.
No application migration is required.
