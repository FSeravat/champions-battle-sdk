"""Exact OCR editing for the selected crop, on the dialog thread."""

from time import monotonic

from dataset_studio.desktop import win32 as native
from dataset_studio.domain.project import OCR_EXCLUSIONS, TAXONOMY_FIELDS
from dataset_studio.services.annotations import can_verify

IDLE_SECONDS = 1.5
MAX_INTERVAL = 5


def transcription_layout(form, field, button):
    def label(key, text, x, y, width, height=12):
        form.add(key, native.STATIC, text, x, y, width, height, 0x80, "Transcription")

    def choices(key, text, x, y, width):
        label(key + "Label", text, x, y, width)
        # CBS_DROPDOWNLIST | WS_VSCROLL. Height includes the open list.
        form.add(key, native.COMBOBOX, "", x, y + 14, width, 106,
                 native.TABSTOP | 0x200003, "Transcription")

    label("ocrTitle", "OCR transcription", 14, 43, 195)
    label("ocrStatus", "", 14, 60, 195)
    label("ocrHint", "Keep case, spaces and line breaks. Changes autosave. "
          "Check the saved text against the crop before verifying.", 14, 230, 195, 42)
    button("verify", "Verify saved text", 14, 275, 195)
    label("exactLabel", "Exact text    |    Leave blank for missing text", 217, 43, 303)
    # ES_WANTRETURN | ES_MULTILINE with horizontal and vertical scrolling.
    field("exact", 57, height=56, style=0x3010C4, x=217, width=303)
    button("emptyText", "Treat a blank field as an empty string", 217, 114, 303, 3)
    choices("category_id", "Category", 217, 135, 148)
    choices("language", "Language", 372, 135, 148)
    choices("layout_id", "Layout", 217, 169, 148)
    choices("exclusion", "On edit", 372, 169, 148)
    label("notesLabel", "Private notes", 217, 205, 303)
    field("notes", 219, height=49, style=0x3010C4, x=217, width=303)
    button("saveText", "Save and close", 217, 275, 146)
    button("cancelText", "Discard unsaved edits", 374, 275, 146)


class TranscriptionControls:
    transcribing = False

    def selected_annotation(self):
        annotations = self.session.project.data["snapshot"]["annotations"]
        return next(a for a in annotations if a["sample_id"] == self.canvas.selected)

    def open_transcription(self):
        item = self.selected_annotation()
        project = self.session.project.data
        text = item["payload"]["text"]
        for key, value in (("exact", text if text is not None else ""),
                           ("notes", project.get("ocr_notes", {}).get(item["sample_id"], ""))):
            native.send(self.handles[key], 0xC5, 0, 0)  # EM_SETLIMITTEXT, maximum native length
            self.write(key, value)
            if self.read(key) != value:
                self.write("status", "Cannot display this text exactly. No changes saved.")
                return
        native.send(self.handles["emptyText"], native.BM_SETCHECK, int(text == ""), 0)
        self.options = {}
        for group, field in TAXONOMY_FIELDS.items():
            entries = project["taxonomy"][group]
            self.options[field] = [key for key, entry in entries.items()
                                   if not entry["retired"] or key == item[field]]
            labels = [f"{key}   {entries[key]['label']}" + (" (retired)" if entries[key]["retired"] else "")
                      for key in self.options[field]]
            if not self.set_choices(field, labels, self.options[field].index(item[field])):
                self.write("status", "Could not load taxonomy choices.")
                return
        self.options["exclusion"] = (None, *OCR_EXCLUSIONS)
        selected = item["reason"] if item["review"] == "excluded" else None
        labels = ["Pending"] + [f"Exclude - {reason}" for reason in OCR_EXCLUSIONS]
        if not self.set_choices("exclusion", labels, self.options["exclusion"].index(selected)):
            self.write("status", "Could not load review choices.")
            return
        self.show_transcription(True)
        self.saved_fields = self.transcription_fields()
        self.observed_fields = self.saved_fields
        self.dirty_since = None
        self.autosave_failed = False
        self.update_review()
        self.write("status", "Saved   |   Changes autosave after a short pause.")
        self.focus("exact")

    def show_transcription(self, active):
        self.transcribing = active
        for key, owner in self.pages.items():
            if owner == "Transcription":
                native.show(self.handles[key], 5 if active else 0)
            if owner == "Browser" and key not in ("boxLabel", "crop"):
                native.show(self.handles[key], 0 if active else 5)
        for key in self.session.pages:
            native.enable(self.handles[key], not active)
        if not active:
            self.show_panel()
            self.write("exact", "")
            self.write("notes", "")

    def transcription_fields(self):
        values = {}
        for key, choices in self.options.items():
            index = native.send(self.handles[key], native.CB_GETCURSEL, 0, 0)
            if index < 0:
                return None
            values[key] = choices[index]
        text = self.read("exact")
        if text == "" and not native.send(self.handles["emptyText"], 0xF0, 0, 0):  # BM_GETCHECK
            text = None
        return dict(values, text=text, notes=self.read("notes"))

    def update_review(self):
        item = self.selected_annotation()
        status = item["review"].capitalize()
        if item["reason"]:
            status += " - " + item["reason"]
        self.write("ocrStatus", status)
        native.enable(self.handles["verify"], self.observed_fields == self.saved_fields and
                      can_verify(self.session.project.data, item))

    def check_transcription(self):
        if self.session.pending or self.autosave_failed:
            return
        now = monotonic()
        if self.form_changed:
            self.form_changed = False
            values = self.transcription_fields()
            if values != self.observed_fields:
                self.observed_fields = values
                self.update_review()
                if values == self.saved_fields:
                    self.dirty_since = None
                    self.write("status", "Saved   |   No unsaved changes.")
                else:
                    if self.dirty_since is None:
                        self.dirty_since = now
                    self.last_change = now
                    self.write("status", "Unsaved changes   |   Autosave pending.")
        if self.dirty_since is not None and (now - self.last_change >= IDLE_SECONDS or
                                             now - self.dirty_since >= MAX_INTERVAL):
            if self.observed_fields is None:
                self.write("status", "Unsaved changes   |   Choose all metadata and a review state.")
                return
            self.session.transcribe(self.canvas.selected, automatic=True, **self.observed_fields)
            self.refresh()

    def transcription_result(self):
        if self.session.failed:
            self.autosave_failed = True
            self.write("status", "Unsaved changes   |   " + self.session.status + " Use Save and close to retry.")
            return
        self.saved_fields = self.observed_fields
        self.dirty_since = None
        self.update_review()
        # Keystrokes during the write belong to the next transaction.
        self.form_changed = True
        self.check_transcription()

    def finish_transcription(self):
        session = self.session
        self.show_transcription(False)
        session.view = session.view.refresh_regions(session.project)
        if session.view:
            self.update_crop()
            self.redraw()
            self.focus("transcribe")
            session.status = "Showing saved transcription."
            session.failed = False
        else:
            session.browse()
        self.refresh()

    def transcription_command(self, command):
        if self.session.pending:
            return
        if command == "cancelText":
            self.finish_transcription()
        elif command in ("saveText", "verify"):
            values = self.transcription_fields()
            if values is None:
                self.write("status", "Choose all metadata and a review state.")
                return
            if command == "verify":
                if values != self.saved_fields:
                    self.write("status", "Unsaved changes. Wait for autosave before verifying.")
                    self.focus("exact")
                    return
                self.session.verify(self.canvas.selected)
            elif values == self.saved_fields:
                self.finish_transcription()
                return
            else:
                self.session.transcribe(self.canvas.selected, **values)
            self.refresh()
        elif command == "emptyText":
            self.form_changed = True
        elif command == "Close":
            self.write("status", "Save or discard unsaved edits before closing.")
