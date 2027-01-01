# Local Dataset Studio projects

Use the [offline setup](../tools/dataset-studio/README.md) first. Choose
a private, existing directory per project on a local disk outside Git.
Keep source media in a separate directory. Use absolute directory paths.
The commands below run from the checkout with the provisioned `$dev` and
`$studio` variables. Substitute your own existing directories.

```powershell
$project = 'D:\Studio\Review'
$copy = 'D:\Studio\Second review'
& $dev -I -B $studio project create $project 'Review'
& $dev -I -B $studio project open $project
& $dev -I -B $studio project open $project --media-root 'D:\Clips'
& $dev -I -B $studio project duplicate $project $copy
```

The command returns a JSON summary with IDs, revision, counts, cursor and
job states. A nonzero exit indicates failure. Neither names nor private
paths, checkpoints or annotation text appear in the summary. A new
project is empty. Media ingestion and editing are separate services.

## Editing and resuming

Both entry points can use `Workspace(LocalStore(directory))` from
[the application service](../tools/dataset-studio/dataset_studio/services/workspace.py)
and [the local adapter](../tools/dataset-studio/dataset_studio/adapters/local.py).
Start with `project = workspace.create(name)` or `project = workspace.open()`.
Edit the returned records, then use `project = workspace.save(project)`.
Retain that returned revision for the next edit. Each successful save
commits all records and checkpoints together and increments the project
revision. A stale revision or wrong project ID fails. Reopen and reconcile
your edits before retrying. Keep a single active editing session per project.

| Private format 2 field | Meaning |
| --- | --- |
| `format`, `name` | Integer storage version and private project title |
| `snapshot` | [Logical workspace 0.1.0](dataset-studio-format.md) with project ID, revision, sources, frames and current annotations |
| `paths` | One relative path per source ID, for example `clips/a.raw` |
| `videos` | Optional [local video metadata](dataset-studio-video.md) indexed by registered source ID. Older Studio builds reject projects with this field. |
| `frame_decisions` | Optional append-only [frame review history](dataset-studio-selection.md) in commit order. Older builds reject projects with this field. |
| `permissions` | Optional private [review history](dataset-studio-provenance.md) keyed by source ID. Older Studio builds reject projects with this field. |
| `taxonomy` | Private [OCR choices](#ocr-taxonomy) for this revision, including retired IDs. Older Studio builds reject projects with this field. |
| `ocr_notes` | Optional private notes by OCR sample ID. Older Studio builds reject projects with this field. Keep a backup before editing. |
| `ocr_history` | Optional private undo and redo stacks with up to 32 prior crop states and notes in total. |
| `ocr_reviews` | Optional append-only list of changes to OCR review state or reason, with sample ID and annotation revision. |
| `progress` | Last `frame_id` and optional `sample_id` on that frame. Both null starts without a selection. Review progress is recorded per annotation in the snapshot. |
| `jobs` | Map from job ID to `source_id`, `status` and an object `checkpoint` owned by that worker. Extraction checkpoints include [frame catalog links](dataset-studio-catalog.md#identity-and-extraction-history). |

For a populated project, save the cursor with the ID and revision from
the last open. Replace the example frame and sample with existing IDs.
Omit the last argument for a frame without a selected region.

```powershell
& $dev -I -B $studio project save-progress $project $projectId $revision frame-a label-a
```

Keep assigned identities and use exclusions. Increment source and annotation
revisions on edits. Changing a box or OCR text requires pending review
or an [explicit OCR exclusion](dataset-studio-browser.md#transcribe-a-crop).
Older builds reject the new OCR history fields. Back up projects before
editing. Duplicating a project copies this private history, including
previous transcriptions and notes. History counts toward the 16 MiB limit.
See [autosave and recovery](dataset-studio-browser.md#autosave-and-recovery).
Unknown annotation types and versions remain read-only. Storage checks
record structure and references. Validation for publication is separate.

Persist worker configuration and the next safe position in the checkpoint.
Job states are queued, running, interrupted, paused, completed, cancelled
and failed. Open presents running jobs as interrupted in memory. No worker
starts automatically. Before replay, recheck authorization, media digest
and decoder configuration against the checkpoint. Resume only after those
checks and deduplicate by source, stream and presentation index.

## OCR taxonomy

Run `project taxonomy` to list all choices, including their private display
labels and retirement flags. Only this command includes them in its JSON
report. Each edit requires the project ID and current revision. Use the
returned revision for the next edit. For example, start with a new project
from the setup above and run these commands once.

```powershell
$state = & $dev -I -B $studio project taxonomy $project | ConvertFrom-Json
$state.taxonomy
$id = $state.project_id
$state = & $dev -I -B $studio project taxonomy $project add $id $state.revision categories turn 'Turn' |
    ConvertFrom-Json
$state = & $dev -I -B $studio project taxonomy $project rename $id $state.revision categories turn 'Round' |
    ConvertFrom-Json
$state = & $dev -I -B $studio project taxonomy $project add $id $state.revision languages pt-BR 'Portuguese (Brazil)' |
    ConvertFrom-Json
$state = & $dev -I -B $studio project taxonomy $project add $id $state.revision layouts tall 'Portrait' |
    ConvertFrom-Json
$state = & $dev -I -B $studio project taxonomy $project retire $id $state.revision categories turn |
    ConvertFrom-Json
```

The [configuration service](../tools/dataset-studio/dataset_studio/services/taxonomy.py)
stores each group as an ID-to-record map, for example
`"turn": {"label": "Round", "retired": true}`. Labels must contain
non-whitespace text. IDs are unique within their group. Every group
reserves the active ID `unknown` for unavailable information. Supply it
explicitly. Studio never infers a value from the host, recording or OCR.

| Group | Annotation field | Initial choices besides `unknown` |
| --- | --- | --- |
| `categories` | `category_id` | `name` (character or creature), `action` (action or move), `message` (battle message), `number` (numeric value), `status` (status indicator), `interface` (interface label), `other` (other text) |
| `languages` | `language` | `mul` (multiple languages) |
| `layouts` | `layout_id` | `wide` (wide layout) |

Category and layout IDs match `[a-z][a-z0-9_-]{0,63}`. Language tags use
the [0.1.0 syntax](dataset-studio-format.md) with two or three lowercase
ASCII letters, an optional title-case four-letter script and an optional
two-letter uppercase or three-digit region, separated by hyphens. Examples
include `ja`, `zh-Hant-TW` and `es-419`. Validation checks syntax and project
membership. It does not consult a language registry.

Rename changes the display label only. For a different meaning, add a new
ID and retire the old one. Retirement is permanent. Existing OCR annotations
retain their values, revisions, review states and exact text. New assignments
require active choices. Changing metadata on an annotation requires a new
annotation revision and pending review or explicit exclusion. Unsupported annotation versions
remain opaque and read-only.

Opening a format 2 project without a taxonomy seeds it in memory. Explicit
format 1 migration seeds it in the upgraded copy. Both retain additional
IDs and tags from supported OCR annotations as active entries with the
literal value as their initial label. Back up older projects before the
first save with this version. Saving persists the taxonomy, and duplication
copies it independently. Keep the private project snapshot and taxonomy
for each published revision together. Portable 0.1.0 schemas and tables
still carry the original IDs and tags. No operation rewrites past exports.

## Desktop session

After setup, run `& $dev -I -B $studio launch` in a Windows desktop session.
For a hidden startup check that exits automatically, add `--smoke`.
Use Tab and Shift+Tab to move between controls and Space to activate
buttons. Alt+P, Alt+B, Alt+R, Alt+J and Alt+S select the five pages.

In **Projects**, paste the absolute path of an existing private folder.
Enter a name and select **Create**, or select **Open** for a saved project.
To make a copy, replace the path with another existing folder and select
**Duplicate**. Check the active name, path and revision above the form.
Save applies to that active project even if the destination field changes.
Wait for the status line to report completion before closing. On a
conflict, note your pending IDs, reset the fields and reopen the project
to inspect the committed revision before making another edit.

| Page | Session controls |
| --- | --- |
| Projects | Create a named project, open a project or duplicate the active project into a different existing folder. Only a successful operation switches the active project. |
| [Browser](dataset-studio-browser.md) | Inspect videos, compare extracted frames and record inclusion decisions. The selected frame saves on exit. |
| Progress | Set a frame ID and optional sample ID, save a new revision or reset to the last saved position. Save or reset pending edits before switching projects or closing. |
| Jobs | Inspect job IDs, states and source IDs. Navigation stays available during local work. A failed operation preserves the project, pending progress and current page. |
| Storage | Set a default local folder for relative project paths. |

Under [ADR 014](014-dataset-studio.md) and [ADR 015](015-studio-packaging.md),
the [Win32 view](../tools/dataset-studio/dataset_studio/desktop/window.py)
owns controls and keyboard focus. A message timer calls
[`Session.poll()`](../tools/dataset-studio/dataset_studio/desktop/session.py)
on the event thread to collect results from a single worker. The worker
uses the same workspace service and local adapter as the CLI. Neither
the service nor the CLI imports desktop code.

## Storage and relocation

The desktop session can save a default project folder under **Storage**.
Choose an existing local directory outside the checkout. A relative
project folder such as `Review` then selects an existing directory below
that default. Absolute paths still work. Changing the default leaves the
active project and all source files in place. It never grants media access.

The private `studio-folder.txt` file in the provisioned Studio environment
holds only the default folder path. Keep that environment private. A fresh
environment starts without a default. If the folder becomes unavailable,
choose another one in Storage. Projects do not reopen automatically.

Move the closed project directory as a unit. Select the new path on open.
The media root is supplied explicitly each time availability is checked.
Moving that tree keeps relative paths intact. For individual moves, update
`paths[source_id]` and save. Use forward slashes, no drive, traversal,
links or network locations. The local adapter rejects Windows reparse
points and network drives. Use trusted directories with no concurrent
external modifications. The optional media check inspects file metadata
only. Missing or inaccessible files appear in `missing_sources` by ID.
Existence cannot verify identity. Check SHA-256 before use and assign new
source IDs for changed bytes.

Duplicate reads the latest committed state and creates an independent
project at revision 1 with a fresh project ID. It preserves records,
progress, checkpoints and relative source references. Select the same
media root to share read-only inputs. No media files are opened or copied.
An existing project at the destination blocks creation.

## Recovery

- `project.studio.json` is the committed UTF-8 metadata file. Reads and
  writes use a whole snapshot capped at 16 MiB per project. Keep binary
  assets outside this file and split work before reaching the limit.
  Reserve space for the old and new snapshots and any migration backup.
- `project.studio.lock` holds a short OS lock during each operation.
  Process exit releases the lock. The file can remain. On a busy error,
  wait for the writer to finish and retry.
- Writes flush and sync `project.studio.pending` before replacing the
  committed file in the same directory. On interruption reopen the
  committed file. A leftover pending file blocks writes. With all sessions
  closed, preserve it elsewhere before retrying. Never promote it
  automatically. If creation was interrupted without a committed file,
  create again in a fresh directory.
- For disk errors check space and permissions, reopen and compare the
  revision before retrying. Preserve unreadable or unsupported projects
  and restore a known good backup into a separate directory.
- For private format 1 only, run
  `& $dev -I -B $studio project migrate $project`. This validates the old
  records, adds empty progress and jobs on a copy, verifies the result
  and saves the exact original in `project.studio.v1.bak` before replacement.
  A retry requires an identical backup or a free backup path. To roll back,
  copy the backup into a separate directory as `project.studio.json`.
  The [synthetic fixture](../tools/dataset-studio/tests/storage-v1.json)
  exercises storage migration. No older portable schema is accepted.
