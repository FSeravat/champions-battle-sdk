# SDK license review (FCT-3)

**Decision on 2026-12-29 — approval pending.** Recommend Apache-2.0 for SDK
code once the questions below are resolved. The repository at `553ffdf`
contained only README.md. Neither that tree nor FCT-3 recorded authorization
to license contributions or distribute third-party content.

## Why Apache-2.0

Sections 2–3 of the [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0)
allow redistribution in source and compiled form and include a contributor
patent grant limited to qualifying claims, with a patent litigation termination
condition. This suits a C++ library embedded in applications that may use
different licenses.

Under section 4, distributors must supply the license, mark modified files,
retain applicable notices in distributed derivative source, and reproduce
relevant NOTICE attributions when required. Account for these obligations in
both Windows and Android packages. Section 6 provides no general trademark
permission.

## Questions blocking approval

1. Who can authorize Apache-2.0 for the repository, and which files and
   contributions can they cover? Confirm provenance and contributor authority
   before identifying any rights holder.
2. Can the project use its current name and references to Pokémon with the
   [README disclaimer](README.md#license-and-affiliation), or must they change?
   [Pokémon Support](https://support.pokemon.com/hc/en-us/articles/360000634094-Can-I-use-Pok%C3%A9mon-images-or-materials)
   asks projects to avoid using or associating with its IP. The disclaimer
   clarifies independence but cannot establish permission.
3. Which materials, if any, may be distributed alongside the code? Keep game
   screenshots, recordings, artwork, and extracted datasets out of examples,
   fixtures, and packages unless separately cleared. Use synthetic fixtures
   in the meantime. Review dependency licenses separately for each build.

## Recording approval

Have the authorized decision-maker record the date, scope, and answers here,
including any exclusions and required notices. Until then, leave the proposal
out of package license metadata. If approved, add the unmodified license text
as LICENSE, include applicable notices, and update the README and package
metadata together.
