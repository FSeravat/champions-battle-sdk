"""Controls for the Browser page. All media and storage work runs in Session."""

from dataset_studio.desktop import win32 as native
from dataset_studio.desktop.preview import Viewport
from dataset_studio.services.browser import FILTERS, HISTORY, PAGE, history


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

    form.add("preview", native.STATIC, "", 217, 61, 303, 142, 0x0D, "Browser")  # SS_OWNERDRAW
    for key, text, x, width in [
            ("smaller", "-", 217, 24), ("larger", "+", 243, 24), ("fit", "Fit", 269, 31),
            ("actual", "1:1", 302, 31), ("older", "History", 468, 52)]:
        button(key, text, x, 205, width)
    form.add("zoom", native.STATIC, "", 337, 209, 130, 13, 0, "Browser")
    field("details", 226, height=44, style=native.READONLY | 0x3000C4, x=217, width=303)
    button("include", "&Include", 217, 274, 97)
    button("exclude", "E&xclude", 319, 274, 97)
    button("reset", "Clear override", 421, 274, 99)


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


class BrowserControls:
    history_start = 0

    def shortcut(self, message):
        if self.session.page != "Browser" or message.hWnd in (
                self.handles["details"], self.handles["reason"]):
            return None
        key = message.wParam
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
        self.redraw()

    def redraw(self):
        native.invalidate(self.handles["preview"], None, False)
        label = "No preview"
        if self.viewport:
            v = self.viewport
            label = f"{v.width} x {v.height}   |   {v.scale:.0%}"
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
        self.write("details", details)
        if not page or session.pending:
            return
        for key, enabled in (
                ("priorSource", page.source > 0), ("nextSource", page.source + 1 < len(sources)),
                ("priorPage", page.offset > 0), ("nextPage", page.offset + len(page.rows) < page.total),
                ("match", frame and frame["groups"]), ("older", frame and entries)):
            native.enable(self.handles[key], bool(enabled))
        for key in ("reason", "include", "exclude", "reset"):
            native.enable(self.handles[key], bool(frame))
        for key in ("smaller", "larger", "fit", "actual"):
            native.enable(self.handles[key], self.bitmap is not None)

    def browser_command(self, command):
        session = self.session
        if not session.view:
            return
        page = session.view.page
        frame = page.current
        if command in ("priorSource", "nextSource"):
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
