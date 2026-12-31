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
