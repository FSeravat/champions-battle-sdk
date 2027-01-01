"""Controls for the Browser page. All media and storage work runs in Session."""

from itertools import islice

from dataset_studio.desktop import win32 as native
from dataset_studio.desktop.canvas import Canvas
from dataset_studio.desktop.preview import Viewport
from dataset_studio.desktop.transcription import TranscriptionControls
from dataset_studio.services.annotations import history_index, regions
from dataset_studio.services.browser import FILTERS, HISTORY, PAGE, history

FRAME_CONTROLS = [f"row{i}" for i in range(PAGE)] + [
    "priorPage", "nextPage", "match", "reasonLabel", "reason", "include", "exclude", "reset"]
BOX_CONTROLS = ("boxLabel", "crop", "newBox", "nextBox", "deleteBox", "boxHint", "legend",
                "transcribe", "undo", "redo")


def browser_layout(form, field, button):
    button("priorSource", "< Video", 14, 38, 54)
    button("nextSource", "Video >", 71, 38, 54)
    form.add("video", native.STATIC, "", 131, 39, 389, 18, 0x8080, "Browser")
    button("filter", "Filter", 14, 61, 89)
    form.add("range", native.STATIC, "", 108, 65, 102, 14, 0x80, "Browser")
    for index in range(PAGE):
        button(f"row{index}", "", 14, 84 + index * 19, 195, 0x1102)
    button("priorPage", "< Page", 14, 238, 61)
    button("nextPage", "Page >", 78, 238, 61)
    button("match", "Match (D)", 142, 238, 67)
    form.add("reasonLabel", native.STATIC, "Reason code for review", 14, 260, 195, 12, 0, "Browser")
    field("reason", 274, width=195)

    form.add("boxLabel", native.STATIC, "", 14, 84, 195, 26, 0x80, "Browser")
    form.add("crop", native.STATIC, "", 14, 111, 195, 113, 0x0D, "Browser")
    button("newBox", "New (N)", 14, 228, 61)
    button("nextBox", "Next (C)", 78, 228, 61)
    button("deleteBox", "Delete", 142, 228, 67)
    button("undo", "Undo (Ctrl+Z)", 14, 250, 95)
    button("redo", "Redo (Ctrl+Y)", 114, 250, 95)
    form.add("boxHint", native.STATIC, "Drag to draw, move or resize. Release to save. Esc cancels.",
             14, 273, 195, 25, 0, "Browser")

    form.add("preview", native.STATIC, "", 217, 61, 303, 142, 0x10D, "Browser")  # OWNERDRAW | NOTIFY
    for key, text, x, width in [
            ("smaller", "-", 217, 24), ("larger", "+", 243, 24), ("fit", "Fit", 269, 31),
            ("actual", "1:1", 302, 31), ("boxes", "Boxes", 414, 51), ("older", "History", 468, 52)]:
        button(key, text, x, 205, width)
    form.add("zoom", native.STATIC, "", 337, 209, 76, 13, 0, "Browser")
    field("details", 226, height=44, style=native.READONLY | 0x3000C4, x=217, width=303)
    button("include", "&Include", 217, 274, 97)
    button("exclude", "E&xclude", 319, 274, 97)
    button("reset", "Clear override", 421, 274, 99)
    button("transcribe", "Transcribe (T)", 217, 274, 101)
    form.add("legend", native.STATIC, "", 325, 278, 195, 16, 0, "Browser")


def describe(frame, entries, start, more):
    state = "Completed" if frame["completed"] else "Pending"
    choice = "Included" if frame["included"] else "Excluded"
    signals = ", ".join(frame["signals"]) or ("clear" if "sharpness" in frame else "unscored")
    lines = [
        f"{state}   |   {choice} ({frame['choice']})   |   {frame['time_ms']} ms",
        f"Sharpness {frame.get('sharpness', '-')}   |   {signals}",
    ]
    for kind, indices in frame["groups"].items():
        lines.append(kind + " rows   " + ", ".join(str(i + 1) for i in indices))
    if "change" in frame:
        match = frame["change"]
        lines.append(f"Distance {match['distance']}   |   Changed pixels {match['changed_box']}")
    if frame["duplicate_group"]:
        lines.append(f"Duplicate group   {frame['duplicate_group']}")
    lines.extend([f"Frame   {frame['frame_id']}   |   Stream {frame['stream']}   |   Index {frame['index']}",
                  f"Source   {frame['source_id']}", frame["image_path"]])
    lines.append("History (newest first)" if entries else "No manual reviews.")
    lines.extend(f"{i}. {item['choice']}   {item['reason']}" for i, item in enumerate(entries, start + 1))
    if more:
        lines.append("Use History for older entries.")
    return "\r\n".join(lines)


class BrowserControls(TranscriptionControls):
    history_start = 0
    editing = False

    def shortcut(self, message):
        if self.transcribing or self.session.page != "Browser" or message.hWnd in (
                self.handles["details"], self.handles["reason"]):
            return None
        key = message.wParam
        if native.key_state(0x11) < 0:
            return {ord("Z"): "undo", ord("Y"): "redo"}.get(key) if self.canvas else None
        if self.canvas and self.canvas.box and key == ord("T"):
            return "transcribe"
        shortcuts = {ord("N"): "newBox", ord("C"): "nextBox", 0x2E: "deleteBox", 0x1B: "cancelBox"}
        if self.canvas and key in shortcuts:
            return shortcuts[key]
        if key == ord("B"):
            return "boxes"
        if native.key_state(0x10) < 0 and 0x25 <= key <= 0x28:
            return ("panLeft", "panUp", "panRight", "panDown")[key - 0x25]
        return {0x25: "back", 0x26: "back", 0x27: "ahead", 0x28: "ahead",
                0x21: "priorPage", 0x22: "nextPage", 0xBD: "smaller", 0x6D: "smaller",
                0xBB: "larger", 0x6B: "larger", ord("0"): "fit", ord("1"): "actual",
                ord("D"): "match"}.get(key)

    def display_preview(self):
        view = self.session.view
        self.history_start = 0
        self.bitmap = view.bitmap if view else None
        if not self.bitmap:
            self.viewport = None
        elif not self.viewport or (self.viewport.width, self.viewport.height) != (
                self.bitmap.width, self.bitmap.height):
            self.viewport = Viewport(self.bitmap.width, self.bitmap.height,
                                     *native.dimensions(self.handles["preview"]))
        self.editing = self.editing and self.viewport is not None
        self.load_boxes()
        self.redraw()

    def show_panel(self):
        for group, visible in ((FRAME_CONTROLS, not self.editing), (BOX_CONTROLS, self.editing)):
            for key in group:
                native.show(self.handles[key], 5 if visible else 0)
        self.write("boxes", "Frames" if self.editing else "Boxes")

    def load_boxes(self):
        self.canvas = None
        if self.editing:
            frame, sample = self.session.cursor
            self.canvas = Canvas(self.viewport, regions(self.session.project.data, frame), sample)
        self.show_panel()
        self.update_crop()

    def update_crop(self):
        self.crop = self.crop_view = None
        canvas = self.canvas
        if not canvas:
            return
        count = len(canvas.boxes)
        hint = "Drag to draw" if canvas.drawing else "Select or draw"
        label = f"{count} {'box' if count == 1 else 'boxes'}     |     {hint}"
        status = "Gold = selection    |    B = frames"
        if canvas.box:
            self.crop = self.bitmap.crop(canvas.box)
            w, h = self.crop.width, self.crop.height
            self.crop_view = Viewport(w, h, *native.dimensions(self.handles["crop"]))
            index = list(canvas.boxes).index(canvas.selected) + 1
            label = f"Crop {index} / {count}     |     {w} x {h} px\r\n{canvas.box}"
            item = self.selected_annotation()
            status = item["review"].capitalize()
            if item["reason"]:
                status += " - " + item["reason"]
        self.write("legend", status)
        self.write("ocrStatus", status)
        self.write("boxLabel", label)
        self.show_details()
        self.enable_box_buttons()
        native.invalidate(self.handles["crop"], None, False)

    def show_details(self):
        details = self.frame_details
        if self.canvas and self.canvas.selected:
            reviews = self.session.project.data.get("ocr_reviews", [])
            events = (event for event in reversed(reviews) if event["sample_id"] == self.canvas.selected)
            lines = [f"Crop   {self.canvas.selected}   |   Recent review changes"]
            for event in islice(events, HISTORY):
                reason = " - " + event["reason"] if event["reason"] else ""
                lines.append(f"Revision {event['revision']}   {event['review']}{reason}")
            details = "\r\n".join([*lines, details])
        self.write("details", details)

    def enable_box_buttons(self):
        for action in ("undo", "redo"):
            available = history_index(self.session.project.data, self.session.cursor[0], action)
            native.enable(self.handles[action], available is not None)
        native.enable(self.handles["transcribe"], bool(self.canvas.box))
        native.enable(self.handles["nextBox"], bool(self.canvas.boxes))
        native.enable(self.handles["deleteBox"], bool(self.canvas.box))

    def cancel_drag(self):
        if self.canvas and self.canvas.anchor:
            if native.captured() == self.handles["preview"]:
                native.release()
            self.canvas.cancel()
            self.update_crop()
            self.redraw()

    def pointer(self, event, x, y):
        canvas = self.canvas
        handle = self.handles["preview"]
        if event == native.WM_DOWN:
            self.focus("boxes")
            if canvas.begin(x, y):
                native.capture(handle)
                self.update_crop()
        elif native.captured() != handle:
            self.cancel_drag()
        elif event == native.WM_MOVE_MOUSE:
            canvas.drag(x, y)
        else:
            native.release()
            change = canvas.finish(x, y)
            if change:
                self.session.edit_region(*change)
            else:
                self.update_crop()
        native.invalidate(handle, None, False)

    def redraw(self):
        native.invalidate(self.handles["preview"], None, False)
        label = "No preview"
        if self.viewport:
            label = f"{self.viewport.scale:.0%}"
        self.write("zoom", label)

    def refresh_browser(self):
        session = self.session
        view = session.view
        page = view.page if view else None
        frame = page.current if page else None
        sources = session.project.data["snapshot"]["sources"] if session.project else []
        for key, owner in self.pages.items():
            if owner == "Browser":
                native.enable(self.handles[key], bool(page and not session.pending))
            elif owner == "Transcription":
                typing = session.status == "Autosave" and key not in ("saveText", "cancelText", "verify")
                native.enable(self.handles[key], not session.pending or typing)
        video = "Open a project in Projects to browse its frames."
        if page and sources:
            data = session.project.data
            key = sources[page.source]["source_id"]
            video = f"{page.source + 1} / {len(sources)}     {data['paths'][key]}"
            metadata = data.get("videos", {}).get(key)
            if metadata:
                video += f"     |     {metadata['codec']}    {metadata['duration_ms']} ms"
        self.write("video", video)
        self.write("filter", f"Filter   {page.mode}" if page else "Filter")
        self.write("range", f"{page.offset + 1} - {page.offset + len(page.rows)} of {page.total}"
                   if frame else "0 frames")
        for i in range(PAGE):
            key = f"row{i}"
            label = ""
            if page and i < len(page.rows):
                row = page.rows[i]
                state = "Done" if row["completed"] else "Pending"
                flag = "Excluded" if not row["included"] else "Included"
                if row["groups"]:
                    flag += " *"
                if row["state"] != "ready":
                    flag += "   " + row["state"]
                label = f"  {i + 1}     {row['time_ms']} ms     {state}     {flag}"
            self.write(key, label)
            native.enable(self.handles[key], bool(label and not session.pending))
            native.send(self.handles[key], native.BM_SETCHECK, int(bool(label and i == page.index)), 0)
        details = view.notice if view else video
        if frame:
            entries, more = history(data, frame["frame_id"], self.history_start)
            details = (details + "\r\n" if details else "") + describe(frame, entries, self.history_start, more)
            details += f"\r\nImage   {frame['width']} x {frame['height']} px"
        self.frame_details = details
        self.show_details()
        if not page or session.pending:
            return
        for key, enabled in (
                ("priorSource", page.source > 0), ("nextSource", page.source + 1 < len(sources)),
                ("priorPage", page.offset > 0), ("nextPage", page.offset + len(page.rows) < page.total),
                ("match", frame and frame["groups"]), ("older", frame and entries)):
            native.enable(self.handles[key], bool(enabled))
        for key in ("reason", "include", "exclude", "reset"):
            native.enable(self.handles[key], bool(frame))
        for key in ("smaller", "larger", "fit", "actual", "boxes"):
            native.enable(self.handles[key], self.bitmap is not None)
        if self.canvas:
            self.enable_box_buttons()

    def browser_command(self, command):
        session = self.session
        if not session.view:
            return
        page = session.view.page
        frame = page.current
        if isinstance(command, tuple):
            self.pointer(*command)
        elif self.canvas and command in ("undo", "redo"):
            if history_index(session.project.data, session.cursor[0], command) is not None:
                session.replay(command)
        elif command == "transcribe" and self.canvas and self.canvas.box:
            self.open_transcription()
        elif command == "boxes" and self.viewport:
            self.editing = not self.editing
            self.load_boxes()
            self.refresh_browser()
            self.focus("boxes")
            self.redraw()
        elif self.canvas and command in ("newBox", "nextBox", "deleteBox", "cancelBox"):
            if command == "deleteBox" and self.canvas.selected:
                session.edit_region(self.canvas.selected, None)
            elif command == "nextBox":
                self.canvas.cycle()
            else:
                self.canvas.selected = None
                self.canvas.drawing = command == "newBox"
            self.update_crop()
            self.redraw()
        elif command in ("priorSource", "nextSource"):
            session.browse(source=page.source + (1 if command == "nextSource" else -1))
        elif command == "filter":
            mode = FILTERS[(FILTERS.index(page.mode) + 1) % len(FILTERS)]
            session.browse(source=page.source, mode=mode)
        elif not frame:
            return
        elif command in ("include", "exclude", "reset"):
            session.decide(command, self.read("reason"))
        elif command == "older":
            _, more = history(session.project.data, frame["frame_id"], self.history_start)
            self.history_start = self.history_start + HISTORY if more else 0
            self.refresh_browser()
            native.send(self.handles["details"], 0xB1, -1, -1)  # EM_SETSEL
            native.send(self.handles["details"], 0x115, 7, 0)  # SB_BOTTOM
            return
        elif command.startswith("row"):
            session.browse(index=int(command[3:]))
        elif command in ("priorPage", "nextPage", "back", "ahead"):
            forward = command in ("nextPage", "ahead")
            target = page.move(1 if forward else -1)
            if target and command in ("back", "ahead"):
                session.browse(index=target.index)
            elif (page.offset + len(page.rows) < page.total if forward else page.offset > 0):
                session.browse(forward=forward)
        elif command == "match" and frame["groups"]:
            peers = sorted({i for group in frame["groups"].values() for i in group} - {page.index})
            session.browse(index=next((i for i in peers if i > page.index), peers[0]))
        elif self.viewport:
            v = self.viewport
            scales = dict(smaller=v.scale / 2, larger=v.scale * 2, actual=1, fit=v.fit)
            if command in scales:
                v.zoom(scales[command])
            else:
                v.pan(*dict(panLeft=(-48, 0), panRight=(48, 0), panUp=(0, -48),
                            panDown=(0, 48)).get(command, (0, 0)))
            self.redraw()
            return
        if session.pending:
            self.focus("Browser")
            self.refresh()
