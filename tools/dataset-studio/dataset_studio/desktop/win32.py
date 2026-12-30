"""Small Unicode modeless dialog binding for Windows x64."""

from collections import deque
import ctypes as c
from ctypes.wintypes import BOOL, HWND, LPARAM, MSG, UINT, WPARAM
import struct

user = c.WinDLL("user32", use_last_error=True)
gdi = c.WinDLL("gdi32")
Procedure = c.WINFUNCTYPE(c.c_ssize_t, HWND, UINT, WPARAM, LPARAM)
Message = c.POINTER(MSG)


def bind(name, result, *args):
    function = getattr(user, name)
    function.restype = result
    function.argtypes = args
    return function


create = bind("CreateDialogIndirectParamW", HWND, HWND, c.c_void_p, HWND, Procedure, LPARAM)
destroy = bind("DestroyWindow", BOOL, HWND)
timer = bind("SetTimer", c.c_size_t, HWND, c.c_size_t, UINT, c.c_void_p)
item = bind("GetDlgItem", HWND, HWND, c.c_int)
show = bind("ShowWindow", BOOL, HWND, c.c_int)
enable = bind("EnableWindow", BOOL, HWND, BOOL)
focus_window = bind("GetFocus", HWND)
send = bind("SendMessageW", LPARAM, HWND, UINT, WPARAM, LPARAM)
set_text = bind("SetWindowTextW", BOOL, HWND, c.c_wchar_p)
get_text = bind("GetWindowTextW", c.c_int, HWND, c.c_wchar_p, c.c_int)
get_message = bind("GetMessageW", BOOL, Message, HWND, UINT, UINT)
dialog_message = bind("IsDialogMessageW", BOOL, HWND, Message)
translate = bind("TranslateMessage", BOOL, Message)
dispatch = bind("DispatchMessageW", LPARAM, Message)

WM_CLOSE, WM_NEXTDLGCTL, WM_COMMAND, WM_TIMER = 0x10, 0x28, 0x111, 0x113
BM_SETCHECK, BM_CLICK = 0xF1, 0xF5
BUTTON, EDIT, STATIC = 0x80, 0x81, 0x82
TABSTOP, BORDER, READONLY = 0x10000, 0x800000, 0x800

delete_object = gdi.DeleteObject
delete_object.argtypes = [c.c_void_p]


def heading_font(handle):
    """Scale the heading from system dialog units. The window owns the new HFONT."""
    create_font = gdi.CreateFontW
    create_font.argtypes = [c.c_int] * 13 + [c.c_wchar_p]
    create_font.restype = c.c_void_p
    height = user.GetDialogBaseUnits() >> 16
    font = create_font(-height * 5 // 4, 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 0, 0, "Segoe UI")
    if font:
        send(handle, 0x30, font, 1)  # WM_SETFONT
    return font


def wide(text):
    return (text + "\0").encode("utf-16le")


class Layout:
    """Build a DLGTEMPLATE in font-relative dialog units, with no resource DLL."""

    def __init__(self):
        self.controls = []
        self.pages = {}
        self.buttons = {}

    def add(self, key, kind, text, x, y, width, height, style=0, page=None):
        control_id = 100 + len(self.controls)
        self.pages[key] = page
        if kind == BUTTON:
            self.buttons[control_id] = key
        # WS_CHILD | WS_VISIBLE. Page controls start hidden.
        style |= 0x40000000 if page else 0x50000000
        self.controls.append(struct.pack("<IIhhhhHHH", style, 0, x, y, width, height,
                                         control_id, 0xffff, kind) + wide(text) + b"\0\0")

    def template(self):
        # Caption, system menu, minimize box, DS_CENTER and DS_SETFONT.
        data = struct.pack("<IIHhhhhHH", 0x00CA0840, 0, len(self.controls),
                           0, 0, 434, 295, 0, 0)
        data += wide("Dataset Studio") + struct.pack("<H", 9) + wide("Segoe UI")
        for control in self.controls:
            data += bytes(-len(data) % 4) + control
        return data


class Dialog:
    def __init__(self, layout):
        self.commands = deque()

        # Keep Python work outside the native callback, including worker errors.
        @Procedure
        def procedure(hwnd, message, wparam, lparam):
            if message == WM_CLOSE or (message == WM_COMMAND and wparam == 2):
                self.commands.append("Close")
                return 1
            if message == WM_COMMAND and wparam in layout.buttons:  # BN_CLICKED
                self.commands.append(layout.buttons[wparam])
                return 1
            return 0

        self.procedure = procedure  # Pin the callback for the lifetime of the window.
        self.hwnd = create(None, layout.template(), None, procedure, 0)
        if not self.hwnd:
            raise c.WinError(c.get_last_error())
        self.handles = {key: item(self.hwnd, i) for i, key in enumerate(layout.pages, 100)}
        if not all(self.handles.values()) or not timer(self.hwnd, 1, 50, None):
            error = c.WinError(c.get_last_error())
            destroy(self.hwnd)
            raise error
        self.pages = layout.pages

    def read(self, key):
        text = c.create_unicode_buffer(32768)
        get_text(self.handles[key], text, len(text))
        return text.value

    def write(self, key, text):
        set_text(self.handles[key], text)

    def focus(self, key):
        send(self.hwnd, WM_NEXTDLGCTL, self.handles[key], 1)

    def next_command(self):
        message = MSG()
        while not self.commands:
            result = get_message(c.byref(message), None, 0, 0)
            if result == -1:
                raise c.WinError(c.get_last_error())
            if result == 0:
                return "Close"
            if message.hWnd == self.hwnd and message.message == WM_TIMER:
                return "Tick"
            if not dialog_message(self.hwnd, c.byref(message)):
                translate(c.byref(message))
                dispatch(c.byref(message))
        return self.commands.popleft()
