# Champions Battle SDK security policy

## Private reporting and disclosure

Use [GitHub private vulnerability reporting](https://github.com/fseravat/champions-battle-sdk/security/advisories/new)
when available. If the form is unavailable, email the repository owner
using the author address returned by `git show -s --format=%ae 5f721fa`
in a full clone. Ask for a private reporting channel before sending sensitive
details. Keep reports out of public issues, pull requests and CI logs.

Include the tag or commit, platform, build options, affected component,
impact, and minimal steps showing expected and observed behavior. Prefer
synthetic inputs. Remove secrets, player identifiers and private footage
from logs and samples. Arrange a private transfer before sharing any
necessary authorized recording.

Maintainers review reports privately, request missing details and coordinate
a fix or mitigation and disclosure date with the reporter. Please wait for
coordinated disclosure before publishing details. The advisory should identify
affected versions, available fixes or workarounds and any remaining risk.
Credit reporters only with their consent.

## Supported versions

There is no released SDK yet. Report problems in the default branch with
the exact commit. Once releases begin, security fixes target the latest
stable release on [Windows x64 and Android ARM64](PLATFORMS.md).
Older versions, previews and evaluation platforms have no guaranteed
backports. Reports affecting shared code are welcome from any platform.

## Offline defaults

Normal Live and Batch extraction must work locally without internet access,
an external account, an API key or a backend. The SDK must never automatically
upload media, recognized text, player data or diagnostics. Export defaults
to off. Host applications control any separate sharing and should obtain
permission before transmitting data. Live-only builds must work without FFmpeg.

## Untrusted media and configuration

Treat frames, recordings, metadata, configuration and recognized text as
untrusted. Validate dimensions, strides, buffer lengths and arithmetic before
copying or allocating. Bound decoded frame sizes and queue capacity. Treat
text as data and escape it for its destination. Keep optional decoders patched.

The following examples follow the [proposed API contract](docs/002-public-api.md).
The repository currently provides build scaffolding only.

- With valid inputs and omitted options, allow one pending frame and no
  automatic retry or frame dropping. A full Live queue returns `would_block`
  without consuming the frame. Batch pauses decoding.
- Reject unknown options and zero capacity with `invalid_argument`, and
  requests above published limits with `resource_limit`. Failed starts
  create no handle and schedule no callbacks.
- Finishing Live with no frames succeeds. An empty file without a valid
  container or a corrupt stream gives `decode_error`. An unreadable file
  gives `io_error`. Preserve results already delivered on failure.
- Preserve raw observations locally and mark unavailable interpretations
  as unknown. Never invent a label to fill a gap.
