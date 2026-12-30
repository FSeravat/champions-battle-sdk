# ADR 009 - FFmpeg for offline Batch decoding

## Approval status

Proposed for FCT-42 on 2026-12-30. **Hold adoption and redistribution.**
Owner review, release builds, runtime comparison and license approval remain open.

## Context

[ADR 001](architecture.md) reserves local recordings for Batch. Live accepts
caller frames. Both use the [same recognition pipeline](003-offline-pipeline.md)
and preserve raw observations and explicit unknowns. The decoder must deliver
ordered frames offline without capture, network access, credentials or uploads.

## Options

| Option | Coverage and cost | Distribution |
| --- | --- | --- |
| Windows Media Foundation and Android MediaExtractor/MediaCodec | Avoid bundling a decoder. Verify available profiles, color conversion and presentation order independently on each OS and device. | No FFmpeg payload. Two adapters to maintain. |
| Full FFmpeg builds | Broad codec coverage, extra protocols, encoders and transitive inputs. See measured sizes below. | Reject the reference packages. Their configurations exceed the required scope. |
| Restricted FFmpeg software decoding | One demux and decode path. CPU cost, memory and output parity need measurement. | Prefer a separate shared build for evaluation. Static embedding adds relinking work for downstream apps. |

## Decision

### Decoder configuration

Evaluate a private `champions-batch` adapter using libavformat for demuxing,
libavcodec for software decoding, libavutil for frames and time bases, and
libswscale for pixel conversion. This starting profile uses the
[7.1 configure options](https://github.com/FFmpeg/FFmpeg/blob/n7.1/configure).
The profile has not been built. No release revision is selected.

```text
--disable-all --disable-autodetect --disable-network --disable-static --enable-shared
--disable-gpl --disable-version3 --disable-nonfree
--enable-avutil --enable-avcodec --enable-avformat --enable-swscale
--enable-demuxer=mov,matroska --enable-parser=h264,hevc,vp8,vp9
--enable-decoder=h264,hevc,vp8,vp9
```

Use bounded custom AVIO on one SDK-opened local file. Reject nested opens,
URLs and external references. This path needs no FFmpeg protocol, device, encoder,
filter or CLI. Check the resolved component list and binary imports for
implicit dependencies. For example, VP9 selects a superframe splitter.
Test compressed tracks separately since optional compression libraries
are outside this profile.

### Container and codec coverage

Probe content and track metadata. An extension alone cannot establish support.
Select a video track, skip audio, subtitles and attachments, and exclude
encrypted inputs. These are evaluation cases, with no SDK support claim.

| Container | Demuxer | Proposed video decoders | Windows reference result |
| --- | --- | --- | --- |
| MP4 | mov | H.264, HEVC | Both passed with edit lists disabled during generation |
| MKV | matroska | H.264, HEVC, VP8, VP9 | All four passed |
| WebM | matroska | VP8, VP9 | Both passed. AV1 also passed via libaom, outside the profile. |

Native H.264 and HEVC decoding needs neither x264 nor x265. Defer AV1
until its software implementation, cost and transitive terms are reviewed.
Other combinations, bit depths, HDR, rotation and hardware paths are unknown.

### Linking and distribution

Keep [CHAMPIONS_BUILD_BATCH](../CMakeLists.txt) OFF by default. ON currently
adds an empty module. Neither configuration finds, links or installs FFmpeg.
Keep Live buildable and runnable with no decoder files or loader references.
No change to the manifest, public headers, API, ABI or recognition layouts.

After approval, offer an opt-in Batch package with matching shared libraries.
The SDK is static, so its final consumer must resolve the adapter's imports
even when FFmpeg headers are private. Test the installed consumer in isolation.

- **Windows x64** — build for VS 2022 with the matching dynamic CRT, supply
  import libraries and application-local DLLs, inspect imports and test
  replacement by an ABI-compatible rebuild.
- **Android ARM64** — target NDK r27c, API 24 and `arm64-v8a`. Inspect the
  final APK's shared objects and dependencies. Demonstrate user replacement
  through a reproducible rebuild, signing and install path on device. If
  signing or store terms prevent compliance, withhold that variant.

## Evidence

At SDK revision `b130ad9`, reviewed the [presets](../CMakePresets.json),
[native CI](../.github/workflows/native.yml) and [manifest](../vcpkg.json).
On Windows x64, `python tests/check_build.py -G "Visual Studio 18 2026" -A x64`
passed with CMake 4.3.1 and MSVC 19.52. Both Batch settings built and installed
without FFmpeg. The installed consumer compiles to a static library. This
checks packaging only. The VS 2022 and Android presets remain CI checks.

The following unmodified FFmpeg 7.1 inputs are test references only.

| Archive | SHA-256 | Uncompressed bytes for the four libraries above |
| --- | --- | ---: |
| [Bytedeco 7.1-1.5.11 windows-x86_64](https://repo.maven.apache.org/maven2/org/bytedeco/ffmpeg/7.1-1.5.11/ffmpeg-7.1-1.5.11-windows-x86_64.jar) | `63205da750f3fbb7fa0e5d23b9e00fc1257e478c33d02dcee9299268309d594b` | 53,656,064 |
| [Bytedeco 7.1-1.5.11 android-arm64](https://repo.maven.apache.org/maven2/org/bytedeco/ffmpeg/7.1-1.5.11/ffmpeg-7.1-1.5.11-android-arm64.jar) | `a292d7ac25eda14b1a2b0b2b9cadf3e0627e02b0a1f859c1e5f733aac735808c` | 37,247,304 |
| [imageio-ffmpeg 0.6.0 win_amd64 wheel](https://pypi.org/project/imageio-ffmpeg/0.6.0/#files) | `02fa47c83703c37df6bfe4896aab339013f62bf02c5ebf2dce6da56af04ffc0a` | N/A, static generator |

Inspect ZIP entries with `python -m zipfile -l ARCHIVE` and sum only
avcodec, avformat, avutil and swscale DLLs or corresponding `lib*.so` files.
These totals exclude JNI and other dependencies. Both sets contain the
LGPL v3 or later string and configure flags for shared libraries, version3,
libsrt and libopenh264. The Windows build uses MinGW. Android libavcodec
is AArch64 ELF targeting API 24. Android inspection was static only.

On Windows 11 x64 build 26300 with Python 3.13.9, extract the wheel under
`build/reference` and the Windows JAR under `build/shared` as ZIP files.
Verify hashes before running. Check each executable with `-version` and
`-hide_banner -L`. The generator enables static, GPL, version3, libx264
and libx265. Keep it separate from the shared decoder.

```sh
python tests/check_ffmpeg.py build/reference/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe build/shared/org/bytedeco/ffmpeg/windows-x86_64/ffmpeg.exe
```

The [offline probe](../tests/check_ffmpeg.py) passed nine combinations.
Each synthetic 64×64 YUV420P clip yielded three 6,144-byte frames at elapsed
0, 40 and 120 ms. Empty MP4 and invalid WebM failed with `Invalid data found`.
Missing MKV failed with `No such file or directory`. Each failed input
produced no frame output. The probe uses temporary files, a 30-second limit
per command and a nonzero exit on unexpected results.

**Open timing risk.** Omitting `-use_editlist 0` during MP4 generation
yielded only 0 and 40 ms for H.264. `ffprobe -v error -show_packets -of compact`
on that file marked the 120 ms packet for discard. Investigate edit lists
against known presentation timelines before promising MP4 coverage.
Do not globally ignore edits in playback.

## Consequences

Follow [ownership](006-native-memory.md), [ordering](002-public-api.md)
and [failure handling](004-errors-and-logging.md) in a future adapter.
Keep packets, frames and decoder contexts scoped to the operation. Retain
or copy pixels through recognition. Bound probe bytes, dimensions, decoded
bytes, threads and queued work. Pause at capacity (default one pending frame).
Drain delayed frames, subtract the first presentation timestamp and round
down to milliseconds. Reject invalid timelines with `invalid_argument`.

A disabled mode returns `unsupported` at start. Distinguish unreadable
files (`io_error`), empty files or corrupt streams (`decode_error`) and
limit violations (`resource_limit`). A valid zero-frame drain succeeds.
Interrupt reads on cancellation, discard pending work on failure or cancellation,
preserve delivered results and serialize callbacks on the operation worker.
First terminal outcome wins. Complete once, join on release and free resources.

These contracts remain untested in an SDK decoder. Before adoption run both
[platform gates](../PLATFORMS.md) with Batch off and on. Compare identical
fixtures through software and platform decoders and equivalent Live frames.
Measure timing, pixel and event parity, peak memory, throughput and package
delta. Exercise malformed tracks, limit boundaries, cancellation during reads,
callback ordering and cleanup. No benchmark or device results are available.

## Licensing

Use the [upstream checklist](https://ffmpeg.org/legal.html) and
[source license notes](https://github.com/FFmpeg/FFmpeg/blob/n7.1/LICENSE.md)
for engineering review. Record approval in the [inventory](../THIRD-PARTY.md)
and follow the [SDK review](../LICENSE-REVIEW.md) before distribution.

1. Pin a maintained revision per target. Archive hashes, toolchains, flags,
   generated configuration, changes, enabled libraries and all transitive
   notices. Verify the effective license against the actual artifact.
2. For the proposed LGPL-2.1-or-later build, follow
   [LGPL 2.1 §§1–2, 4 and 6](https://github.com/FFmpeg/FFmpeg/blob/n7.1/COPYING.LGPLv2.1).
   Include license text, copyrights, warranty disclaimers, dated modification
   notices and prominent FFmpeg attribution. Publish exact corresponding
   source with patches and build scripts alongside binaries. Carry notices
   and source links into downstream apps and download pages.
3. Allow modification for personal use and reverse engineering for debugging
   changes. Verify shared replacement under §6(b). A static route under
   §6(a) would also need relinkable application objects or source and the
   tools and instructions to rebuild. Review downstream terms and signing.
4. Reject `--enable-nonfree` as nonredistributable. `--enable-gpl` changes
   FFmpeg to GPL v2 or later. A covered combined work would require compatible
   licensing and corresponding source under the
   [GPL](https://github.com/FFmpeg/FFmpeg/blob/n7.1/COPYING.GPLv2).
   Shared linking alone does not settle that question. `--enable-version3`
   shifts the applicable LGPL or GPL to v3 or later. Exclude both reference
   configurations from the proposed profile. Review codec patent exposure
   separately by jurisdiction and use.

## Reversibility

Keep FFmpeg outside the build until both targets pass review. If a later
adapter fails, withdraw its package, remove private imports and rerun clean
Live and Batch consumer checks. Preserve source and notices for past releases.
