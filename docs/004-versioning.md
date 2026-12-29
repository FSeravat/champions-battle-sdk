# ADR 004 - Semantic versioning and compatibility

## Approval status

Proposed for FCT-27. Owner review is pending. No SDK release, artifact
format or runtime version negotiation ships with this decision.

## Context

An application may upgrade the SDK while retaining exported observations,
layout profiles or recognition models. Both modes of the [offline pipeline](003-offline-pipeline.md)
need to interpret those inputs consistently across releases.

## Options

One shared version simplifies packaging but forces unrelated assets to
change with every SDK fix. Independent versions let users pin recognition
inputs and require maintainers to publish which combinations work.

## Decision

### Release numbers

Use MAJOR.MINOR.PATCH independently for the SDK, each schema and each
identified profile and model. Never replace published contents under the
same identity and version. Apply the highest impact across affected public
contracts. Reset lower components to zero on each increment.

| Change | From | To | Example |
| --- | --- | --- | --- |
| Patch | 1.2.3 | 1.2.4 | Restore documented timestamp rounding |
| Minor | 1.2.3 | 1.3.0 | Add an opt-in operation with existing defaults |
| Major | 1.2.3 | 2.0.0 | Change timestamp units |
| Pre-1.0 break | 0.2.3 | 0.3.0 | Remove an experimental operation |

Before 1.0, reserve patches for compatible fixes and announce breaks in
minor releases using the process below. Start stable guarantees at 1.0.0.
Prereleases such as 1.3.0-rc.1 require explicit opt-in and exact pins.
Build metadata does not affect precedence. [Security support](../SECURITY.md)
is separate from compatibility.

### Public API

Within a stable major, existing C and C++20 callers and bindings must still
build and behave as documented with the same features enabled. Preserve
[ADR 002](002-public-api.md) defaults, limits, numeric codes, ownership,
callback threads and lifetimes, ordering, cancellation and error semantics.
Treat ambiguous overloads and new values in closed enums as breaks.
Private implementation changes alone impose no migration.

### Binary ABI

Rebuild and relink static consumers and C++ wrappers on upgrade. For a
published shared C ABI, older clients must run against newer libraries in
the same stable major on the same target and supported runtime configuration.
Keep symbols, calling conventions, widths, alignment, layouts and handle
release functions intact. Add a new entry point for a changed struct.
New clients must declare the minimum SDK supplying their symbols.

### Schemas

New readers must accept older records in the same stable major. Writers
may add optional fields in a minor only if old readers can ignore them
and absence preserves prior meaning. Required additions, changed types,
units or unknown semantics require a major. Preserve raw text and explicit
unknowns through migration. Never infer missing confidence as zero.

### Profiles

Pin the profile ID and version with its layout schema, supported SDK
range and compatible model IDs and ranges. A corrected region within the
declared coordinate system is a patch. An optional layout is a minor.
Changing the coordinate origin or dropping a supported layout is a break.

### Models

Pin model ID, version and content digest. Declare engine requirements,
input shape, preprocessing, output labels and their mapping. New weights
require a new version even when the interface is unchanged. A compatible
accuracy fix is a patch. Reordering label indices is a break. Publish
fixture differences since compatible revisions can change predictions.

### Compatibility checks

Publish tested combinations with inclusive minimum and exclusive upper
bounds. For example, SDK [1.2.0, 2.0.0) includes 1.2.0 and excludes 2.0.0.
Record exact resolved versions with results. Check all declared constraints
locally before starting an operation or importing a record.

* Accept a supported combination. Omitted optional assets use only a
  documented bundled default or remain disabled.
* Missing required metadata, empty or malformed versions and digest
  mismatches give `invalid_argument`. Unreadable assets give `io_error`.
* Well-formed but unsupported versions, pairs or engine requirements give
  `unsupported`. Never silently substitute or download another asset.

On failure leave existing data intact and create no handle or callbacks.
Dropping a promised combination requires a breaking SDK release even if
the asset itself already has a new major.

### Deprecation

Announce deprecation in a minor release. Mark headers and binding docs,
name the replacement, show a migration example and publish the earliest
removal version. Keep the old path working for at least one published
minor including the announcement. Remove only at the next breaking
release or later.

### Breaking changes

1. List affected callers, artifacts and platforms in an ADR. Explain why
   an additive alternative fails and obtain owner approval before merging.
2. Follow deprecation for removals. Publish a versioned migration guide,
   including before and after examples, data conversion and rollback.
3. Test old and migrated consumers and fixtures on both release targets.
   Attach results and expected incompatibilities to review. Block release
   on unexplained regressions or missing approval.
4. Publish the new version, compatibility ranges and breaking release
   notes together. Keep prior artifacts available for rollback.

## Evidence

Run `python tests/check_structure.py` and
`python -B -m unittest discover -s tests` to check sections, links and
release examples. Runtime compatibility remains unverified. For releases,
record revisions, commands and outcomes on [both targets](../PLATFORMS.md)
using old source, applicable C binaries and pinned synthetic fixtures.
Exercise both range boundaries and each rejection above.

## Consequences

Maintainers retain fixtures and migration paths. Applications own capture.
Live stays usable without FFmpeg. Both modes work offline without accounts,
keys or automatic uploads of media, text or player data.

## Licensing

This policy adds no dependencies or assets. Future engines and models
require feasibility and [license review](../LICENSE-REVIEW.md).

## Reversibility

Revise this proposal before publication. Before converting data, retain
original records and pin the previous SDK and assets. If verification
fails, restore that set and replay the same fixtures. After publication,
revise guarantees through the breaking-change process.
