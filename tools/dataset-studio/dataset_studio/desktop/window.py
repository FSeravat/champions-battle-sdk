"""Dataset Studio desktop view. All control access stays on the message thread."""

import sys

from dataset_studio.adapters.preferences import Preferences
from dataset_studio.desktop import win32 as native
from dataset_studio.desktop.browser import BrowserControls, browser_layout
from dataset_studio.desktop.session import Session
from dataset_studio.desktop.transcription import transcription_layout

JOB_ROWS = 6


def layout():
    form = native.Layout()
    page = None

    def label(key, text, y, height=12, style=0x80):  # SS_NOPREFIX
        form.add(key, native.STATIC, text, 14, y, 506, height, style, page)

    def field(key, y, height=16, style=0x80, x=14, width=506):
        form.add(key, native.EDIT, "", x, y, width, height,
                 native.TABSTOP | native.BORDER | style, page)

    def button(key, text, x, y=220, width=80, style=0):
        form.add(key, native.BUTTON, text, x, y, width, 19, native.TABSTOP | style, page)

    titles = ("&Projects", "&Browser", "P&rogress", "&Jobs", "&Storage")
    for i, (key, title) in enumerate(zip(Session.pages, titles, strict=True)):
        button(key, title, 14 + i * 103, 12, 97, 0x1002)  # Push-like checkbox
    label("title", "No active project", 40, 18, 0x4080)  # SS_ENDELLIPSIS
    label("location", "Create a project in an empty folder or open an existing project.", 59,
          style=0x8080)  # SS_PATHELLIPSIS
    label("summary", "", 74)
    label("divider", "", 93, 1, 0x10)
    label("footer", "", 300, 1, 0x10)
    label("status", "", 306, 24)

    page = "Projects"
    label("folder-label", "Project folder or destination for a copy", 106)
    field("folder", 120)
    label("folder-hint", "Use a local folder outside the checkout, e.g. D:\\Studio\\Review.", 141,
          style=0x8080)
    label("name-label", "Name for a new project", 165)
    field("name", 179)
    button("Create", "&Create", 14)
    button("Open", "&Open", 101)
    button("Duplicate", "&Duplicate", 188)

    page = "Browser"
    browser_layout(form, field, button)

    page = "Transcription"
    transcription_layout(form, field, button)

    page = "Progress"
    label("progress-hint", "Use existing IDs to save your position. Clear both fields to start over.", 106)
    label("frame-label", "Frame ID", 130)
    field("frame", 144)
    label("sample-label", "Sample ID on this frame (optional)", 171)
    field("sample", 185)
    button("Save", "Sa&ve", 14)
    button("Reset", "Rese&t", 101)

    page = "Jobs"
    label("jobs-label", "Job   |   Status   |   Source", 106)
    # Read-only multiline text with horizontal and vertical scrolling.
    field("jobs", 120, height=92, style=native.READONLY | 0x3000C4)
    button("Previous", "Pre&vious", 14)
    button("Next", "&Next", 101)

    page = "Storage"
    label("storage-label", "Default project folder", 106)
    field("default", 120)
    label("storage-hint", "Enter an existing absolute path on a local disk outside the checkout.\r\n"
          "Relative project folders will open below this folder. Existing files stay in place.", 148, 32)
    button("Apply", "&Apply", 14)
    return form


class Window(BrowserControls, native.Dialog):
    def __init__(self, environment, *, visible=True):
        super().__init__(layout())
        self.heading = native.heading_font(self.handles["title"])
        self.session = Session(Preferences(environment))
        self.offset = 0
        self.leaving = None
        self.session.load_storage()
        self.refresh()
        if visible:
            native.show(self.hwnd, 5)
        self.navigate("Projects")

    def navigate(self, page):
        session = self.session
        if page == "Browser" and session.page != page:
            if not session.can_leave_project():
                self.refresh()
                return
            session.browse()
            self.refresh()
        focus = self.session.navigate(page)
        for key in ("title", "location", "summary", "divider"):
            native.show(self.handles[key], 0 if page == "Browser" else 5)
        for key, owner in self.pages.items():
            if owner:
                native.show(self.handles[key], 5 if owner == page else 0)
        if page == "Browser":
            self.show_panel()
            if self.editing:
                focus = "boxes"
        for key in self.session.pages:
            native.send(self.handles[key], native.BM_SETCHECK, int(key == page), 0)
        self.focus(focus)

    def refresh(self):
        session = self.session
        active = session.project is not None
        idle = session.pending is None
        for key in ("folder", "name", "Open", "Create", "default", "Apply"):
            native.enable(self.handles[key], idle)
        for key in ("frame", "sample", "Save", "Reset", "Duplicate"):
            native.enable(self.handles[key], idle and active)
        prefix = "Error   |   " if session.failed else "Offline   |   "
        self.write("status", prefix + session.status + ("" if idle else " in progress..."))
        self.refresh_jobs()
        self.refresh_browser()

    def refresh_jobs(self):
        project = self.session.project
        count = len(project.data["jobs"]) if project else 0
        rows = project.job_page(self.offset, JOB_ROWS) if count else []
        self.write("jobs", "\r\n".join(rows) or "No recorded jobs.")
        native.enable(self.handles["Previous"], self.offset > 0)
        native.enable(self.handles["Next"], self.offset + JOB_ROWS < count)

    def show_cursor(self):
        frame, sample = self.session.cursor
        self.write("frame", frame)
        self.write("sample", sample)

    def collect(self):
        session = self.session
        previous = session.project
        operation = session.status
        if not session.poll():
            return
        if operation == "Autosave":
            if not session.failed:
                self.write("summary", session.project.summary)
                self.show_cursor()
            self.refresh()
            self.transcription_result()
            return
        if previous is not session.project:
            if self.transcribing:
                self.show_transcription(False)
            project = session.project
            self.write("title", project.data["name"][:256])
            self.write("location", str(project.folder))
            self.write("summary", project.summary)
            self.show_cursor()
            self.offset = 0
            if operation != "Region":
                self.write("reason", "")
            if operation == "Region" and session.view:
                self.display_preview()
            elif operation in ("Review", "Region"):
                session.browse()
        elif operation == "Browse":
            self.show_cursor()
            self.display_preview()
        elif not session.failed:
            self.write("default", str(session.default or ""))
            if session.default:
                self.write("folder-hint", "Default folder    " + str(session.default))
        self.refresh()
        if self.leaving and not session.pending:
            target, self.leaving = self.leaving, None
            if not session.failed:
                self.commands.appendleft(target)
            elif operation == "Save":
                session.view = None
                self.display_preview()
                self.navigate("Progress")
        # Restore editing focus only if the user hasn't moved away.
        if self.transcribing:
            self.transcription_result()
            self.focus("exact")
        elif native.focus_window() == self.handles[session.page]:
            self.focus("boxes" if self.editing and not session.pending else session.navigate(session.page))

    def step(self):
        command = self.next_command()
        session = self.session
        if command == "Tick":
            if self.canvas and self.canvas.anchor and native.captured() != self.handles["preview"]:
                self.cancel_drag()
            self.collect()
            if self.transcribing:
                self.check_transcription()
            return True
        if self.transcribing:
            self.transcription_command(command)
            return True
        if not isinstance(command, tuple):
            self.cancel_drag()
        if session.project and session.pending is None and session.page != "Browser":
            session.cursor = self.read("frame"), self.read("sample")
        if session.page == "Browser":
            if command in (*session.pages, "Close") and command != "Browser":
                if session.pending or session.dirty:
                    self.leaving = command
                    if not session.pending:
                        session.save()
                    self.refresh()
                    return True
                session.view = None
                self.display_preview()
                self.write("reason", "")
            elif command != "Browser":
                if not session.pending:
                    self.browser_command(command)
                return True
        if command in session.pages:
            self.navigate(command)
            return True
        if command == "Close":
            if session.can_leave_project():
                return False
            if session.pending:
                self.write("status", "Please wait for local work to finish before closing.")
                return True
        elif command in ("Open", "Create", "Duplicate"):
            session.select(command, self.read("folder"), self.read("name"))
        elif command == "Save":
            session.save()
        elif command == "Reset":
            session.reset()
            self.show_cursor()
        elif command == "Apply":
            session.apply_storage(self.read("default"))
        elif command in ("Next", "Previous"):
            self.offset += JOB_ROWS if command == "Next" else -JOB_ROWS
        if session.pending:
            self.focus(session.page)
        self.refresh()
        return True

    def close(self):
        if self.hwnd:
            native.destroy(self.hwnd)
            if self.heading:
                native.delete_object(self.heading)
            self.hwnd = None
            self.session.close()


def launch(smoke):
    native.user.SetProcessDPIAware()
    window = Window(sys.prefix, visible=not smoke)
    try:
        while window.step():
            if smoke and window.session.pending is None:
                if window.session.failed:
                    print(window.session.status, file=sys.stderr)
                    return 1
                print("Dataset Studio desktop ready (offline).")
                return 0
    finally:
        window.close()
    return 0
