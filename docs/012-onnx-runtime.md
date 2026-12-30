# ADR 012 - Offline ONNX Runtime inference on Windows and Android

## Approval status

Proposed for FCT-41. Hold adoption pending device evidence, review of the
intended OCR model and [license approval](../LICENSE-REVIEW.md).

## Context

[ADR 003](003-offline-pipeline.md) places recognition behind one private
adapter shared by Live and Batch. We need to know whether a CPU-only native
consumer can execute the same graph locally on both [targets](../PLATFORMS.md).
This experiment measures inference overhead. OCR accuracy and integration
belong to FCT-57 and FCT-79.

## Options

Test the full prebuilt CPU runtime first. A reduced operator build could
save space once the model is fixed. Enabling platform accelerators would
require separate fallback, numerical parity and memory measurements.

## Decision

Keep ONNX Runtime 1.22.0 as a candidate. Both native processes produced
the same output. Emulator performance cannot establish a phone budget.
Leave the [dependency manifest](../vcpkg.json), SDK build and packages unchanged.

### Model and operators

The [generator](../tools/make_onnx_probe.py) creates a 795-byte ONNX IR 9,
opset 17 model with synthetic weights. A 32 by 128 grayscale checkerboard
represents a cropped strip, with shape [1, 1, 32, 128] and float32 values
0 and 1. Eight directional difference filters feed a three-class head.
Classes have no game meaning. No training data or media is involved.

Both CPUs executed Conv, Relu, MaxPool, GlobalAveragePool, Flatten, Gemm
and Softmax with graph optimization disabled. Coverage is limited to these
shapes, attributes and types. Other operators and providers remain unknown.
Every successful call matched the ONNX reference evaluator within 0.00001
absolute error per component. Both reported [0.285197109, 0.331351757, 0.383451164].

### Measurements

[Raw observations and SHA-256 digests](onnx-spike-evidence.json) from
2026-12-30, one fresh process per target. Times are nanoseconds, sizes
are bytes. These observations set no thresholds.

| Target | Initialization | First run | Warm p50 | Warm p95 | Process peak | Runtime library |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| windows-x64 | 213105000 | 423900 | 37400 | 62300 | 25645056 | 12418080 |
| android-arm64 | 3377184704 | 73626000 | 31839104 | 62434608 | 21995520 | 18214224 |

Initialization covers environment, options and in-memory session creation
after library loading and version lookup. A steady clock times synchronous
Run calls including output allocation, excluding input creation, validation
and output destruction. The first call is separate. Warm percentiles use
nearest ranks 25 and 48 of 50. After those calls and before error tests,
read the process high-water mark from PeakWorkingSetSize on Windows or
getrusage(RUSAGE_SELF) ru_maxrss in KiB on Android. This includes process
and library pages. Incremental SDK cost and sustained throughput are unknown.

* Windows build 26300, Intel Core i5-11400H, MSVC 19.52.37029 x64,
  Visual Studio 2026 dynamic CRT. The local host lacks CI's VS 2022 v143.
  The 121402697-byte NuGet archive includes multiple platforms. The CPU
  probe ran with just onnxruntime.dll alongside it. The DLL imports the
  MSVC 140 runtime, universal CRT and Windows components including DXGI.
* Android 7.0 ARM64 API 24, Google default arm64-v8a-24_r09 image
  (build 8695085), emulator 31.3.14 on the same host, software CPU emulation,
  two configured cores, 1536 MiB RAM. NDK r27c Clang 18.0.3, static libc++.
  The native shell probe succeeded while Android framework processes were
  restarting in libart. Boot completion was absent. Treat these timings as
  noisy diagnostic observations only. The linker warned about the probe's
  DT_FLAGS_1=0x8000001 (NOW PIE). The 28515295-byte multi-ABI AAR declares
  minimum API 24. Its arm64-v8a libonnxruntime.so imports libdl, liblog,
  libm and libc. ELF LOAD segments have 16 KiB alignment. A 16 KiB device
  run is outstanding.

Library sizes are uncompressed payloads, excluding the model, probe, system
libraries, JNI, optional providers and notices. Add 795 bytes for the raw
model. Installed app size and final SDK package deltas remain unknown.

As a separate correctness check, the rebuilt probe passed on the default
arm64-v8a-25_r02 image during startup with the same probabilities and
linker warning. An API 27 attempt failed before Android started because
the emulator could not attach its HDA device. No API 27 result is claimed.

### Ownership and failures

The [C++20 probe](../tests/onnx_probe.cpp) owns one session, a 4096-float
array and one output at a time. The tensor borrows the array for the
session calls. Local RAII handles release results on return or exception.
CPU execution is sequential with intra-op and inter-op thread counts set
to one. There are no callbacks, queues or background submissions. Runtime
internal allocations have no hard cap here. Only the compiled fixture runs.
Telemetry is disabled. Inference needs no network, keys or account.

Each process checks these cases before emitting any JSON.

| Case | Expected result |
| --- | --- |
| Truncated one-byte model | ORT_INVALID_PROTOBUF |
| Empty height or transposed height and width | ORT_INVALID_ARGUMENT |
| Width 129 with storage for 128 | ORT_INVALID_ARGUMENT |
| SetTerminate before Run | ORT_FAIL |
| UnsetTerminate on the same options and retry | Original probabilities |

This checks pre-cancellation and recovery. Mid-kernel interruption and
cross-thread cancellation latency remain unmeasured. A failed expectation,
wrong output, version mismatch or runtime exception produces an
`onnx-probe:` diagnostic on stderr and exit 1. A missing shared library
can fail in the OS loader before main. Success prints one JSON record.

## Evidence

Use Python 3.12+ (tested with 3.14), an x64 MSVC developer shell, tar,
Android platform tools and ANDROID_NDK_HOME pointing to NDK r27c.
In PowerShell at the repository root, activate a disposable virtual
environment. Stage the two upstream archives under build/ort and compare
Get-FileHash SHA-256 with the evidence before extracting. Downloads and
Python dependencies are setup only. The hashes identify local downloads.

```powershell
python -m pip install onnx==1.20.1 numpy==2.6.0
python tools/make_onnx_probe.py
Set-Location build/ort
curl.exe -fLsS -o windows.zip https://api.nuget.org/v3-flatcontainer/microsoft.ml.onnxruntime/1.22.0/microsoft.ml.onnxruntime.1.22.0.nupkg
curl.exe -fLsS -o android.aar https://repo.maven.apache.org/maven2/com/microsoft/onnxruntime/onnxruntime-android/1.22.0/onnxruntime-android-1.22.0.aar
Get-FileHash windows.zip,android.aar
```

Continue in build/ort. Select a dedicated ARM64 target in adb and replace
the serial below when necessary.

```powershell
tar.exe -xf windows.zip build/native/include runtimes/win-x64/native LICENSE ThirdPartyNotices.txt
tar.exe -xf android.aar headers jni/arm64-v8a AndroidManifest.xml
cl /std:c++20 /EHsc /MD /O2 /I. /Ibuild\native\include ..\..\tests\onnx_probe.cpp runtimes\win-x64\native\onnxruntime.lib psapi.lib /Fe:probe.exe
Copy-Item runtimes/win-x64/native/onnxruntime.dll .
.\probe.exe | Set-Content -Encoding ascii windows.json
$bin = "$env:ANDROID_NDK_HOME/toolchains/llvm/prebuilt/windows-x86_64/bin"
& "$bin/clang++.exe" --target=aarch64-linux-android24 -std=c++20 -O2 -static-libstdc++ -I. -Iheaders ../../tests/onnx_probe.cpp -Ljni/arm64-v8a -lonnxruntime '-Wl,-z,max-page-size=16384' -o probe
$serial = 'emulator-5576'
adb -s $serial shell 'getprop ro.product.cpu.abi; getprop ro.build.version.sdk; getprop sys.boot_completed; mkdir -p /data/local/tmp/ort'
adb -s $serial push probe jni/arm64-v8a/libonnxruntime.so /data/local/tmp/ort/
adb -s $serial shell 'cd /data/local/tmp/ort && chmod 755 probe && LD_LIBRARY_PATH=. ./probe' | Set-Content -Encoding ascii android.json
Set-Location ../..
python tools/measure_onnx.py
```

Stop on any failed command. The [collector](../tools/measure_onnx.py)
checks local package hashes, target identities, fixture, outputs and
positive measurements before printing the combined report. Missing or
invalid data exits nonzero with an `onnx evidence:` diagnostic. Record
host, device, boot state, toolchain and warnings separately. To inspect
linkage use `dumpbin /dependents onnxruntime.dll` and NDK
`llvm-readelf -d -l jni/arm64-v8a/libonnxruntime.so` in build/ort.

From the root run `python tests/check_structure.py` and
`python -B -m unittest discover -s tests` to verify links, evidence and
summary calculations offline without installing the generator dependencies.
These checks do not execute native inference.

## Consequences

No public API, ABI, capture, FFmpeg or Live/Batch behavior changes. Before
adoption repeat on physical ARM64 hardware after boot, measure repeated
session creation and sustained inference with a reviewed OCR model, and
check the release toolchains and packaged consumers.

## Licensing

The [inventory](../THIRD-PARTY.md) records the MIT candidate, synthetic
fixture provenance and unresolved transitive notices. No approval is granted.

## Reversibility

Remove the standalone generator, probe, collector and associated evidence,
tests and references. No installed target needs rebuilding.
