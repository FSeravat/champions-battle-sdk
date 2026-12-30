# ADR 014 - Standalone Dataset Studio and benchmark interchange

## Approval status

Accepted on 2026-12-30 by Felipe Costa Tavares (owner and reviewer) in the
[FCT-278](https://linear.app/felipe-tavares-consulting/issue/FCT-278) discussion.
The [decision recorded in PR #46](https://github.com/FSeravat/champions-battle-sdk/pull/46)
covers tool and documentation placement, service boundaries, schema ownership
and file-only benchmark interchange. [ADR 015](015-studio-packaging.md)
covers dependency isolation and Windows provisioning.

## Context

Reviewers need to turn authorized local recordings over 1 GB into reproducible
OCR inputs on Windows x64. [ADR 001](architecture.md) keeps capture in the
application. The proposed [offline pipeline](003-offline-pipeline.md) shares
Live and Batch recognition. Neither needs an editor, database or dataset reader.

## Options

| Approach | Headless use and isolation | Cost |
| --- | --- | --- |
| Embed editing in an SDK module | Native builds acquire tool dependencies | Couples editor changes to SDK releases |
| Let a desktop app and benchmark share a database | Benchmark needs workspace access and matching migrations | Exposes private paths and mutable labels |
| Share services between UI and CLI, publish files | Each consumer runs independently | Requires a versioned contract and extra disk for snapshots |

## Decision

Choose shared services and immutable exports. Keep Studio source, tests,
setup README, locks and packaging recipes under `tools/dataset-studio/`.
Keep probe evidence in its `docs/` directory. Put numbered ADRs and
`dataset-studio-*.md` user, developer and format guides directly in
repository `docs/` for link checking. This decision supersedes no prior ADR.

### Components and data flow

```text
Desktop UI and headless CLI -> shared services --+
                                                +-> domain records and interfaces
Local storage and decoder adapters -------------+

Local video -> provenance check -> ingestion -> frame selection
                                                    |
                                                    v
                         annotation and review <-> workspace
                                                    |
                                    reviewed snapshot and lineage
                                                    v
                           export <- validation <- splitting
                              |
                     immutable package files
                              v
                 standalone benchmark reader
```

The first three lines show dependency direction. The rest trace data
through the services. Both entry points assemble adapters.
Services depend only on domain records and interfaces they define for
storage, decoding, local files and progress. Adapters implement those
interfaces. Domain code imports no adapters. Only the desktop entry point
loads GUI libraries. No service calls the UI, CLI or benchmark.

### Interface ownership

| Component | Owns | Input and result |
| --- | --- | --- |
| Workspace | Single writer, transactions, migrations and asset catalog | Commit edits and checkpoints against the expected revision, return stable IDs or conflict |
| Provenance | Permission checks and private evidence references | Source digest, transformations, consent, scope and expiry yield a use decision and redacted lineage |
| Ingestion | Read-only source handle, decoder worker and bounded frame queue | Verified source and stream yield owned pixels, dimensions, presentation index and elapsed time |
| Frame selection | Sampling, quality and duplicate review | Timed frames yield retained frame IDs, duplicate groups and reversible exclusions with reasons |
| Annotation | Region edits, history and human review | Frame ID and decoded-pixel box yield a typed revision with exact Unicode, language, layout and review state |
| Splitting | Deterministic assignment | Reviewed IDs, seed and policy yield one split for all samples connected by source, sequence or duplicate group |
| Validation | Schema, integrity, authorization and leakage checks | Snapshot and assignment yield blocking errors or a report bound to that revision and policy |
| Export | Staging and publication | Rechecked snapshot and report yield a verified local package or no new publication |
| UI | View state and user intent | Submit commands and marshal worker progress to the UI thread |
| CLI | Argument parsing, cancellation and exit status | Invoke the same commands without a display, emit redacted reports and fail on blocking errors |

Keep raw observations and available confidence separate from reviewed
labels. Preserve whitespace, confirmed empty regions and explicit unknowns.
Follow [fixture conventions](../fixtures/README.md) for presentation order,
milliseconds and half-open boxes. Unresolved samples cannot become ground
truth automatically.

### Contract and access

[FCT-279](https://linear.app/felipe-tavares-consulting/issue/FCT-279) owns
workspace migrations and portable schemas in `tools/dataset-studio/schemas/`.
Version each independently of SDK events in `schemas/`, the SDK ABI and
immutable dataset revisions. Coordinate identity and compatibility with
[FCT-19](https://linear.app/felipe-tavares-consulting/issue/FCT-19).
Apply proposed [ADR 005](005-versioning.md) rules for optional additions
and breaking changes. Back up before migration and reject unsupported versions
without rewriting the original.

Only open explicitly selected local sources. Deny network, nested media
references and access outside authorized roots, including link escapes.
Resolve schema references locally. Keep media, workspaces, derivatives,
temporary files and evidence in access-controlled storage outside the checkout.
No media in Git. Use synthetic records for CI. No accounts, uploads or
telemetry. Log IDs and error codes without paths, text or identities.
Block use on missing, expired or disputed rights. On withdrawal, stop jobs,
remove controlled copies and notify maintainers per the fixture policy.

Export only on request with separate permission for the intended use.
Include reviewed samples, permitted images, relative paths, stable IDs,
hashes, grouped splits, redacted provenance and validation metadata.
Exclude source video, private evidence and database files.
[FCT-301](https://linear.app/felipe-tavares-consulting/issue/FCT-301) owns a
standalone reader under `tools/` outside Studio. It reads only package files,
pins manifest digest, version, split and scoring configuration, and rejects
unsafe paths, missing or corrupt samples and wrong splits before scoring.
Normalize only for scoring. No Studio imports, workspace connection or
SDK runtime changes. Keep [the synthetic probe](../tools/measure_ocr.py)
separate. Representative comparisons remain with
[FCT-270](https://linear.app/felipe-tavares-consulting/issue/FCT-270).

## Evidence

At `30f30ba`, the [survey](../tools/dataset-studio/docs/discovery-report.md)
and [PR #44](https://github.com/FSeravat/champions-battle-sdk/pull/44)
identify the fixed synthetic workflow. Review the following paths against
the interfaces above. These are design checks for future tests, with no
Studio implementation or authorized dataset required.

| Scenario | Expected boundary or recovery |
| --- | --- |
| Run CLI with no GUI installed | Same validation result and revision as the UI for identical inputs |
| Cancel, lose power or exhaust disk mid-import | Stop worker, release handles, discard uncommitted files on reopen. Verify source hash, decoder settings and permissions before replay from the last committed checkpoint. Deduplicate by source, stream and presentation index |
| Missing timestamp or changed source | Stop with an explicit error. Never invent timing or attach edits to replacement pixels |
| Edit after validation or interrupt export | Reject stale report. Recheck rights and hashes before atomic rename on the same volume. Discard incomplete staging on restart and preserve prior packages |
| Add an object box or numeric label | Reuse region and revision with a versioned type and payload validator. Preserve unknown payloads read-only and block unsupported export or scoring. Round-trip existing OCR records unchanged |
| Classify a frame, UI element, interval or battle state | Evaluate frame, region or sequence references in [FCT-300](https://linear.app/felipe-tavares-consulting/issue/FCT-300). Defer new editors and plugin loading |

## Consequences

Bound pixel dimensions, queue bytes, cache and staging space before work.
Pause decoding at capacity. Workers own buffers until transfer and report
progress and a single terminal outcome to the caller. Snapshot storage
costs disk but lets the benchmark run after Studio closes. Live stays
usable without FFmpeg. The native API and ABI are unchanged.

## Licensing

No dependencies or media added. Apply [license review](../LICENSE-REVIEW.md)
and the [inventory](../THIRD-PARTY.md) to each asset and derivative before
use or redistribution. ADR 015 covers candidate software.

## Reversibility

Change paths or interfaces freely before the first published contract.
If interchange loses evidence, stop publication, restore the workspace
backup and retain the last compatible reader. After publication, migrate
copies to a new version and verify IDs, raw labels, hashes and splits
against the originals. Repeat the synthetic probe and SDK isolation checks.
