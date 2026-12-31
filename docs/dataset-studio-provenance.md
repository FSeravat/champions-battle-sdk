# Source permissions in Dataset Studio

## Reviewer duties

Follow the [fixture policy](../fixtures/README.md) before collecting or
using media. Verify the contributor, permission to capture, participant
consent, retention period, processing, evaluation, publication, notices
and any conditions on derived images and labels. Public availability
establishes none of these. Studio records the reviewer's decision and
cannot verify the evidence or grant rights.

Use [local import](dataset-studio-video.md) for authorized inputs.
An import attests only to retention. Recheck source bytes, transformations
and current evidence before approving a revision. Group related excerpts
with one opaque sequence ID before extraction. Existing frame assignments
are immutable. A different recording needs a new source ID and digest.

Keep evidence and the private mapping of references to people and documents
in restricted local storage outside Git and the workspace. Keep the project,
its copies and backups private too. Supply two opaque local references on
one UTF-8 JSON line of at most 4096 bytes on standard input. Use lowercase
ASCII letters, digits, underscores or hyphens, starting with a letter, up
to 64 characters. Reserve `unknown` for missing data. Never put names, URLs,
paths, consent text or secrets in IDs, transformation codes or arguments.

## Record or replace a decision

Use the [Studio environment](../tools/dataset-studio/README.md) and a
[project](dataset-studio-workspace.md) with an imported source. This
PowerShell example uses synthetic references. For real reviews pipe a
single line from your private local record instead of typing it into shell
history. Use the latest project revision for every operation.

```powershell
$state = & $dev -I -B $studio project open $project | ConvertFrom-Json
$id = $state.project_id
$refs = '{"reviewer":"test-reviewer","evidence":"synthetic-record"}'
$state = $refs | & $dev -I -B $studio project review-source $project $id $state.revision $sourceId granted `
    --scope capture retain annotate evaluate export --labels evaluate export `
    --expires never --sequence-id sequence-a --transformations crop | ConvertFrom-Json
```

- Supply the complete media scope and separate derived label permissions.
  Each review replaces both lists. Omitted lists are empty. Use `--expires`
  with the **first prohibited UTC day** in YYYY-MM-DD or an explicit
  `never`. Missing or `unknown` expiry blocks use. This also corrects the
  previous inclusive date check on import, relocation and extraction.
  Review existing dates against evidence before extending them.
- Use `--transformations` for ordered, public operation codes. Omission
  preserves existing codes. A sequence ID groups future extracted frames
  across sources. Omission preserves the current group or the normal
  per-stream assignment.
- A successful review assigns a new opaque decision ID and advances the
  source and project revisions together. The optional private format 2
  `permissions[source_id]` list preserves the initial source with a null
  review, then every revised source with its reviewer, evidence reference,
  UTC decision day, label permissions and sequence choice. Workspace saves
  reject history rewrites. This is a local audit trail in a trusted file.
  Older projects remain readable. Even a legacy snapshot marked granted
  needs an evidence-backed review for export.

## Check eligibility

Use existing sample IDs. For the [synthetic example](dataset-studio-format.md)
these are `label-a` and `label-b`.

```powershell
& $dev -I -B $studio project check-export $project $id $state.revision local label-a label-b
```

The [service](../tools/dataset-studio/dataset_studio/services/provenance.py)
exposes `require_use(project, source_id, purpose)` on a freshly opened
project and `export_lineage(workspace, project_id, revision, sample_ids,
distribution=...)` for validation. Both raise `WorkspaceError` on failure.

| Purpose | Required media permissions | Required label permissions |
| --- | --- | --- |
| Capture or retain | Corresponding permission | None |
| Annotate | Capture, retain, annotate | None |
| Evaluate | Annotation requirements and evaluate | Evaluate |
| Local export | Evaluation requirements and export | Evaluate, export |
| Redistributable export | Local export requirements and redistribute | Evaluate, export, redistribute |

For publication use `redistributable` and require explicit `redistribute`
in **both** lists. Each check reopens the expected revision and follows
each sample through its frame to the current source decision. Any missing
link or insufficient grant fails the whole command with nonzero status.
Success returns only the distribution, snapshot revision and referenced
0.1.0 sources and frames, including digest, sequence, transformations and
redacted decision ID. Combined permissions omit any use lacking the
required label grant. Paths, evidence, reviewer references, audit history
and label text stay out of the result.

This checks permissions only. Validate label review, redaction, integrity
and splits separately before packaging. Recheck at validation, publication
and use. A previous successful report cannot override a later decision.

## Disputes and withdrawal

Stop jobs and use immediately. Record `disputed`, `revoked`, `denied` or
`unknown` with a private incident reference and no scopes. For example,
after refreshing the current revision, record a synthetic withdrawal.

```powershell
'{"reviewer":"test-reviewer","evidence":"withdrawal-record"}' |
    & $dev -I -B $studio project review-source $project $id $state.revision $sourceId revoked
```

All linked derivatives now fail permission checks. Apply the decision to
independent copies too. Remove affected media, caches, derivatives, backups
and packages under your control as required and notify maintainers to
withdraw releases. Studio does not synchronize copies or delete files.
Resolve disputes with the rights holder before recording a new grant.
Run `& $dev -I -B $studio test` for synthetic workflow checks and the
[contract tests](dataset-studio-format.md#reproduce-the-examples) for
manifest compatibility.
