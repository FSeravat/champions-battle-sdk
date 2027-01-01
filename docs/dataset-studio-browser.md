# Browse videos and frames in Dataset Studio

[Import a video](dataset-studio-video.md) and [extract frames](dataset-studio-extraction.md)
in a private project. Launch the [Windows desktop](dataset-studio-workspace.md#desktop-session),
open the project in **Projects** and press **Alt+B**. Save or reset any
edits in **Progress** first. Use the **Video** buttons to step through
registered sources, including videos without extracted frames. The header
shows the relative path and, when available, codec and duration.

## Move and inspect

The list shows eight frames at a time in [catalog order](dataset-studio-catalog.md).
Click a row to see its cached image. Times are elapsed milliseconds.
Scroll the details below the preview for IDs, stream, frame index, image
path and review history. Tab and Shift+Tab move focus. Space activates
the focused button. In the reason and details fields, navigation keys
work on text. Tab out of those fields to resume frame shortcuts.

| Key or control | Effect |
| --- | --- |
| Left or Up, Right or Down | Select the previous or next frame across pages. |
| Page Up, Page Down or Page buttons | Select the last frame of the previous page or the first of the next. |
| D or Match | Jump to a related row in an exact or near group. |
| + and - | Double or halve magnification around the center. |
| 0 or Fit, 1 or 1:1 | Fit the image or show one decoded pixel per display pixel. |
| Shift+arrow | Pan by 48 display pixels, stopping at the image edges. |
| Alt+I, Alt+X | Save an inclusion or exclusion with the entered reason code. |

The same zoom and pan carry across equal-sized previews. View changes
leave original pixels and decoded coordinates intact. An asterisk marks
a comparison candidate. Details show sharpness, quality warnings, exact
and near row numbers and any stored duplicate group. A near match also
shows distance and the changed region in original pixels, with exclusive
right and bottom edges. Inspect both images before deciding.

Comparisons use the [review defaults](dataset-studio-selection.md) within
the visible filtered page. Matches can change with filters, and repeats
across page boundaries can be missed. Use overlapping CLI review pages
to check boundaries. The desktop scans the open workspace metadata
(16 MiB storage limit) without constructing a full frame catalog. It
checks cache entries and scores images one at a time for the current
page, then builds a display bitmap only for the selection.

## Edit text regions

Open a ready frame and choose **Boxes** or press **B** outside a text
field. The crop panel replaces the frame list. To save changes the
source needs a current [permission review](dataset-studio-provenance.md)
covering capture, retention and annotation. Return with **Frames** or **B**.

| Gesture or key | Effect |
| --- | --- |
| Drag on empty image space | Draw from either corner. A click or a line creates nothing. |
| New or N, then drag | Start a new box even inside another one. |
| Click a box | Select it in gold and preview its crop. Other active OCR boxes are cyan. |
| Next or C | Cycle through all active boxes, including identical or overlapping ones. |
| Drag inside the selection | Move the whole box without changing its size. |
| Drag a gold corner | Resize against the opposite corner, down to one pixel per axis. |
| Esc | Cancel the current gesture and clear the selection. |
| Delete | Remove the selection from the canvas immediately. Its ID and data remain as an excluded annotation with reason `deleted`. |
| Ctrl+Z or Undo, Ctrl+Y or Redo | Undo or redo the latest saved edit on this frame, including a transcription. |

Release the mouse to save a changed box and refresh the crop. Edges
stop at the frame boundary. Each new box gets a separate pending OCR
sample with unknown taxonomy, null text and reason `untranscribed`.
Moving or resizing preserves its ID, text and taxonomy, increments its
revision and returns it to pending unless explicitly excluded for OCR.
If the frame stops matching the
current review filter, the browser returns to **All**. On a save error
the previous boxes remain in place. Reopen after a project conflict.

The panel shows width and height followed by `(left, top, right, bottom)`
in original decoded pixels. The top left is (0, 0). Right and bottom
are exclusive and may equal the image width and height. For example,
`(2, 1, 5, 3)` includes columns 2 through 4 and rows 1 and 2. Pointer
positions snap to the nearest decoded boundary after removing zoom,
pan and margins. Zoom in for finer placement. The preview copies those
pixels from the unmarked frame and scales only the display to fit the
panel. Zoom, pan and overlays never modify the crop or cached file.

## Transcribe a crop

In **Boxes**, select the region and press **T** or **Transcribe**.
Compare the crop with the multiline **Exact text** field. Type what you
see using your keyboard or Windows input method. Preserve spelling, case,
punctuation, leading and trailing spaces, line breaks and combining marks.
For example, a single `é` and an `e` followed by U+0301 remain distinct.
Browser shortcuts are suspended while the form is open.

Choose the [project category, language and layout](dataset-studio-workspace.md#ocr-taxonomy).
Keep an existing retired choice or select an active one. Use `unknown`
when metadata is unavailable and `mul` for multiple languages. Record
context or ambiguous characters in **Private notes**, outside the label.

| On edit | Result |
| --- | --- |
| Pending | A human draft awaiting review. A blank field saves missing text (`null`, reason `untranscribed`) unless you explicitly select the empty-string checkbox. Spaces alone are literal text. |
| Exclude - ambiguous | More than one reading fits. Describe the alternatives in notes. |
| Exclude - uncertain | You cannot confirm the transcription. Preserve any draft without guessing. |
| Exclude - unreadable | The crop cannot be read. Leave text missing if appropriate. |

Excluded crops remain selectable with their reason visible. Moving a box
preserves its exclusion. To resume work, explicitly choose **Pending** and
save. This decision affects the crop independently of frame inclusion.

## Verify and revise

In **Transcribe**, compare the exact text and metadata with the crop.
Wait for the saved indicator and choose **Verify saved text** to confirm
that revision and return to **Boxes**. Verify a saved pending string
without an unresolved reason. If [validation](dataset-studio-validation.md)
reports a verified row without a current review event, use the same
button to confirm it again. An explicitly empty string
can be verified. Missing text, exclusions and unresolved predictions
cannot. Enter your own transcription to resolve a suggestion.

Changing text, category, language, layout or geometry returns a verified
sample to pending. Private notes alone preserve approval. Select a crop
to see its current state and the ten latest recorded review changes
in the details field, newest first. The private decision log survives
undo, redo and restart.

In **Boxes**, Undo and Redo work across crops on the current frame.
Each saved edit including an autosave is one step. Undoing creation
retires the ID and redoing it reuses that ID. Each replay saves a new
revision and restores the recorded notes and reason. Restoring old
content always requires fresh verification. Verification itself is a
separate decision outside the edit stack. A new edit or verification
clears redo across the project. The last 32 edit steps are shared across
all frames and persist when you reopen. While typing, text fields keep
their native shortcuts. Close the form to undo committed changes.

The [portable annotation](dataset-studio-format.md#tables) stores the
literal string in `payload.text`. Only verified rows qualify for export.
Saving a draft or restoring history never grants approval.
Any benchmark normalization applies to a separate copy under the scoring
configuration. It must never overwrite the human transcription.

## Autosave and recovery

Box edits save on release. Transcription edits queue a save after 1.5
seconds of inactivity or about 5 seconds of continuous changes. You can
keep typing during a write. Later edits belong to the next save.
**Save and close** commits remaining changes immediately. **Discard
unsaved edits** drops only changes since the last successful save.
The current review filter refreshes when the form closes.

The status line distinguishes unsaved changes, a write in progress,
success and failure. After a failure the draft stays open and automatic
retries pause. Use **Save and close** to retry. For a conflict, copy
unsaved text and notes before discarding and reopening. A failed undo
or redo leaves both stacks unchanged.

The sample, notes, review log, edit history and position commit together
when Studio replaces the project file. On interruption, reopen the
project, press **Alt+B** and then **B** to inspect the last committed
crop. An unfinished drag and changes since the last commit can be lost.
The timer thresholds exclude time waiting for the UI or storage, so
slow or failed writes can extend that window. A leftover pending file
blocks further writes. Close Studio and preserve it elsewhere as
described in [workspace recovery](dataset-studio-workspace.md#recovery).

## Filter, decide and resume

Click **Filter** to cycle through **All**, **Pending**, **Completed**,
**Included** and **Excluded**. Each filter starts at its first match.
A frame is pending if it has no annotations or any pending annotation.
It is completed when all its annotations are verified or excluded.
Manual frame inclusion is independent of annotation review.

Enter a reason code such as `confirmed-repeat` or `keep-context`. Use
1 to 64 lowercase ASCII letters, digits, hyphens or underscores, starting
with a letter. Choose **Include**, **Exclude** or **Clear override**.
Clearing restores default inclusion. Each action immediately saves the
position and appends a decision, then shows that frame under **All**.
Scroll the details for the newest ten entries. **History** cycles through
older batches and back to the newest. No images or labels are deleted.

Leaving **Browser** or closing the window saves a changed position.
Reopen the project and press Alt+B to resume under **All**. Selecting a
different frame clears the previous sample selection. On a conflict,
check the IDs in **Progress**, reset pending edits and reopen the project
before retrying. Use a single writer per project.

## Missing previews

- **No matching frames** can mean an empty filter or a source with no
  extraction yet. Return to **All**, check the video and inspect **Jobs**.
- **Missing** means the expected PPM is absent. Copies preserve metadata
  only. **Unavailable** can indicate a damaged image, unsupported size,
  inaccessible cache or unsafe link. Check local access and free space,
  replay the original extraction and reopen the project. Keep the
  `studio-frames` directory beside the project when moving it.
- For a permission warning, check the source's current
  [retention approval](dataset-studio-provenance.md) and expiry. Reopen
  after a project change. Metadata and saved decisions remain independent
  of preview availability.
