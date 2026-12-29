# ADR NNN - Short decision title

## Approval status

Proposed. Record the owner, reviewers, decision date and review link.
For a stack choice, link both feasibility and license approvals before
acceptance or any irreversible commitment.

## Context

What problem needs a decision now? Identify affected callers, modules,
approved interfaces and prior decisions, including [ADR 001](architecture.md).
State measurable constraints and what stays out of scope.

## Options

Compare the current approach and alternatives against the same constraints.
Which trade-offs rule out each rejected option?

## Decision

Name the preferred option, explain why it fits and identify any ADR it replaces.
Distinguish proposed changes from guarantees callers already rely on.

## Evidence

Link reproducible results for Windows x64 and Android ARM64 where applicable.
Record revisions, configuration, authorized inputs, commands, expected and
observed results, failures and untested cases. Follow the
[platform matrix](../PLATFORMS.md) for evaluation targets.

## Consequences

Describe benefits, costs, risks and API/ABI compatibility. Address ownership,
callback threads, resource limits, errors and cancellation where affected.
Explain how Live and Batch share offline recognition, retain raw observations
and explicit unknowns, and avoid automatic uploads, accounts and network
requirements. Keep capture in the application and Live usable without FFmpeg.

## Licensing

List affected dependencies and assets, versions, licenses, redistribution
obligations and review outcomes. Follow the [license review](../LICENSE-REVIEW.md)
and link the [inventory](../THIRD-PARTY.md). Explain any claim of no impact.

## Reversibility

What would trigger rollback? Specify migration steps, the last reversible
point, remaining costs and how to verify that callers still work.
