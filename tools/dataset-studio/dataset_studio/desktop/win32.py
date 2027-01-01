"""Small Unicode modeless dialog binding for Windows x64."""

from collections import deque
import ctypes as c
from ctypes.wintypes import BOOL, HDC, HWND, LPARAM, MSG, RECT, UINT, WPARAM
import struct

from dataset_studio.desktop.canvas import HANDLE, corners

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
text_length = bind("GetWindowTextLengthW", c.c_int, HWND)
get_message = bind("GetMessageW", BOOL, Message, HWND, UINT, UINT)
dialog_message = bind("IsDialogMessageW", BOOL, HWND, Message)
translate = bind("TranslateMessage", BOOL, Message)
dispatch = bind("DispatchMessageW", LPARAM, Message)
key_state = bind("GetKeyState", c.c_short, c.c_int)
client_rect = bind("GetClientRect", BOOL, HWND, c.POINTER(RECT))
invalidate = bind("InvalidateRect", BOOL, HWND, c.POINTER(RECT), BOOL)
fill_rect = bind("FillRect", c.c_int, HDC, c.POINTER(RECT), c.c_void_p)
frame_rect = bind("FrameRect", c.c_int, HDC, c.POINTER(RECT), c.c_void_p)
capture = bind("SetCapture", HWND, HWND)
captured = bind("GetCapture", HWND)
release = bind("ReleaseCapture", BOOL)
WM_MOVE_MOUSE, WM_DOWN, WM_UP = 0x200, 0x201, 0x202

WM_CLOSE, WM_NEXTDLGCTL, WM_COMMAND, WM_TIMER = 0x10, 0x28, 0x111, 0x113
BM_SETCHECK, BM_CLICK = 0xF1, 0xF5
BUTTON, EDIT, STATIC = 0x80, 0x81, 0x82
COMBOBOX = 0x85
CB_ADDSTRING, CB_GETCURSEL, CB_RESETCONTENT, CB_SETCURSEL = 0x143, 0x147, 0x14B, 0x14E
TABSTOP, BORDER, READONLY = 0x10000, 0x800000, 0x800

delete_object = gdi.DeleteObject
delete_object.argtypes = [c.c_void_p]


class DrawItem(c.Structure):
    _fields_ = [(name, UINT) for name in ("kind", "control", "index", "action", "state")] + [
        ("window", HWND), ("dc", HDC), ("bounds", RECT), ("data", c.c_size_t)]


stretch = gdi.StretchDIBits
stretch.argtypes = [HDC] + [c.c_int] * 8 + [c.c_void_p, c.c_void_p, UINT, c.c_ulong]
gdi.SetStretchBltMode.argtypes = [HDC, c.c_int]
gdi.SetBrushOrgEx.argtypes = [HDC, c.c_int, c.c_int, c.c_void_p]
gdi.CreateSolidBrush.argtypes = [c.c_ulong]
gdi.CreateSolidBrush.restype = c.c_void_p


def paint(draw, bitmap, viewport, canvas=None):
    fill_rect(draw.dc, c.byref(draw.bounds), 4 + 1)  # COLOR_MENU
    if bitmap and viewport:
        pixels = (c.c_ubyte * len(bitmap.pixels)).from_buffer(bitmap.pixels)
        # Average when shrinking, keep hard pixel edges for inspection above 1:1.
        gdi.SetStretchBltMode(draw.dc, 4 if viewport.scale < 1 else 3)
        gdi.SetBrushOrgEx(draw.dc, 0, 0, None)
        stretch(draw.dc, viewport.x, viewport.y, *viewport.size,
                0, 0, bitmap.width, bitmap.height, pixels, bitmap.header, 0, 0x00CC0020)
        if canvas:
            paint_boxes(draw.dc, canvas)


def paint_boxes(dc, canvas):
    # COLORREF is 0x00bbggrr. A dark outline keeps both colors visible on light frames.
    black, cyan, gold = [gdi.CreateSolidBrush(color) for color in (0, 0xFFEE40, 0x20CEFF)]
    try:
        for box, selected in canvas.overlays():
            left, top, right, bottom = box
            frame_rect(dc, RECT(left - 1, top - 1, right + 1, bottom + 1), black)
            frame_rect(dc, RECT(*box), gold if selected else cyan)
            if selected:
                for x, y in corners(box):
                    handle = RECT(x - HANDLE, y - HANDLE, x + HANDLE + 1, y + HANDLE + 1)
                    fill_rect(dc, handle, gold)
                    frame_rect(dc, handle, black)
    finally:
        for brush in (black, cyan, gold):
            delete_object(brush)


def dimensions(handle):
    rect = RECT()
    client_rect(handle, c.byref(rect))
    return rect.right, rect.bottom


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
                           0, 0, 534, 332, 0, 0)
        data += wide("Dataset Studio") + struct.pack("<H", 9) + wide("Segoe UI")
        for control in self.controls:
            data += bytes(-len(data) % 4) + control
        return data


class Dialog:
    def __init__(self, layout):
        self.commands = deque()
        self.form_changed = False
        self.bitmap = self.viewport = None
        self.canvas = self.crop = self.crop_view = None

        # Keep Python work outside the native callback, including worker errors.
        @Procedure
        def procedure(hwnd, message, wparam, lparam):
            if message == 0x2B and wparam:  # WM_DRAWITEM, owner-drawn preview
                draw = DrawItem.from_address(lparam)
                if draw.window == self.handles["crop"]:
                    paint(draw, self.crop, self.crop_view)
                else:
                    paint(draw, self.bitmap, self.viewport, self.canvas)
                return 1
            if message == WM_CLOSE or (message == WM_COMMAND and wparam == 2):
                self.commands.append("Close")
                return 1
            if message == WM_COMMAND and wparam in layout.buttons:  # BN_CLICKED
                self.commands.append(layout.buttons[wparam])
                return 1
            if message == WM_COMMAND and wparam >> 16 in (0x300, 1):  # EN_CHANGE / CBN_SELCHANGE
                self.form_changed = True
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
        text = c.create_unicode_buffer(text_length(self.handles[key]) + 1)
        get_text(self.handles[key], text, len(text))
        return text.value

    def set_choices(self, key, entries, selected):
        handle = self.handles[key]
        send(handle, CB_RESETCONTENT, 0, 0)
        for index, label in enumerate(entries):
            buffer = c.create_unicode_buffer(label)
            if send(handle, CB_ADDSTRING, 0, c.addressof(buffer)) != index:
                return False
        return send(handle, CB_SETCURSEL, selected, 0) == selected

    def write(self, key, text):
        set_text(self.handles[key], text)
        if key in ("exact", "notes"):  # WM_SETTEXT on multiline controls omits EN_CHANGE.
            self.form_changed = True

    def focus(self, key):
        send(self.hwnd, WM_NEXTDLGCTL, self.handles[key], 1)

    def shortcut(self, message):
        return None

    def next_command(self):
        message = MSG()
        while not self.commands:
            result = get_message(c.byref(message), None, 0, 0)
            if result == -1:
                raise c.WinError(c.get_last_error())
            if result == 0:
                return "Close"
            if self.canvas and message.hWnd == self.handles["preview"] and (
                    message.message == WM_DOWN or
                    (self.canvas.anchor and message.message in (WM_MOVE_MOUSE, WM_UP))):
                # Mouse capture can deliver negative client coordinates outside the control.
                return (message.message, c.c_short(message.lParam).value,
                        c.c_short(message.lParam >> 16).value)
            if message.hWnd == self.hwnd and message.message == WM_TIMER:
                return "Tick"
            if message.message == 0x100:  # WM_KEYDOWN
                command = self.shortcut(message)
                if command:
                    return command
            if not dialog_message(self.hwnd, c.byref(message)):
                translate(c.byref(message))
                dispatch(c.byref(message))
        return self.commands.popleft()
