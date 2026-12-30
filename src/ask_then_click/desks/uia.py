"""Reads the controls of one window through Windows UI Automation, with plain ctypes.

The numbers below are method positions and property ids from Microsoft's public
UIAutomationClient.h. Only the handful this program needs are here.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes as w

from ..view import Mark

ole32 = ctypes.OleDLL("ole32")
oleaut32 = ctypes.WinDLL("oleaut32")
user32 = ctypes.WinDLL("user32")

HR = ctypes.c_long
PTR = ctypes.c_void_p
RECT_, NAME, KIND, FOCUS, ENABLED, AUTO_ID, PASSWORD, HANDLE, OFFSCREEN = 30001, 30005, 30003, 30008, 30010, 30011, 30019, 30020, 30022
VALUE, READ_ONLY, TOGGLE, SELECTED = 30045, 30046, 30086, 30079
PROPS = (RECT_, NAME, KIND, FOCUS, ENABLED, AUTO_ID, PASSWORD, HANDLE, OFFSCREEN, VALUE, READ_ONLY, TOGGLE, SELECTED)
ROLES = {50000: "button", 50002: "checkbox", 50003: "combo", 50004: "edit", 50005: "link", 50006: "image", 50007: "listitem",
         50011: "menuitem", 50013: "radio", 50015: "slider", 50016: "spinner", 50019: "tab", 50020: "text", 50024: "treeitem",
         50025: "custom", 50029: "cell", 50030: "document", 50031: "button", 50035: "button"}
OLD_CLASSES = {"button": "button", "edit": "edit", "static": "text"}
DESCENDANTS = 4
MOST = 1500


class GUID(ctypes.Structure):
    _fields_ = [("a", w.DWORD), ("b", w.WORD), ("c", w.WORD), ("d", ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, text: str) -> "GUID":
        out = cls()
        ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(out))
        return out


class _Value(ctypes.Union):
    _fields_ = [("i4", ctypes.c_long), ("boolean", ctypes.c_short), ("text", PTR), ("array", PTR), ("pad", ctypes.c_ulonglong * 2)]


class VARIANT(ctypes.Structure):
    _fields_ = [("vt", w.WORD), ("r1", w.WORD), ("r2", w.WORD), ("r3", w.WORD), ("v", _Value)]


oleaut32.VariantClear.argtypes = [ctypes.POINTER(VARIANT)]
oleaut32.SafeArrayAccessData.argtypes = [PTR, ctypes.POINTER(PTR)]
oleaut32.SafeArrayUnaccessData.argtypes = [PTR]
user32.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
user32.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [w.HWND]
user32.SendMessageTimeoutW.argtypes = [w.HWND, w.UINT, w.WPARAM, PTR, w.UINT, w.UINT, PTR]
_EACH = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
user32.EnumChildWindows.argtypes = [w.HWND, _EACH, w.LPARAM]


class Com:
    """One COM object. `call` invokes a method by its place in the table and raises on failure."""

    def __init__(self, ptr: int):
        self.ptr = ptr

    def call(self, slot: int, *args, types=()):
        table = ctypes.cast(self.ptr, ctypes.POINTER(ctypes.POINTER(PTR))).contents
        return ctypes.WINFUNCTYPE(HR, PTR, *types)(table[slot])(self.ptr, *args)

    def get(self, slot: int, *args, types=()) -> "Com | None":
        out = PTR()
        hr = self.call(slot, *args, ctypes.byref(out), types=(*types, ctypes.POINTER(PTR)))
        return Com(out.value) if hr == 0 and out.value else None

    def __del__(self):
        try:
            table = ctypes.cast(self.ptr, ctypes.POINTER(ctypes.POINTER(PTR))).contents
            ctypes.WINFUNCTYPE(ctypes.c_ulong, PTR)(table[2])(self.ptr)
        except Exception:  # the interpreter may be shutting down
            pass


def _class_of(handle: int) -> str:
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(handle, buf, 64)
    return buf.value.lower()


def _text_in(handle: int) -> str:
    buf = ctypes.create_unicode_buffer(4000)
    user32.SendMessageTimeoutW(handle, 0x000D, 4000, ctypes.cast(buf, PTR), 2, 300, None)
    return buf.value.replace("\r\n", "\n")


class _GuiInfo(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("flags", w.DWORD), ("active", w.HWND), ("focus", w.HWND), ("capture", w.HWND),
                ("menu", w.HWND), ("moving", w.HWND), ("caret", w.HWND), ("caret_box", w.RECT)]


def _focused_window() -> int:
    info = _GuiInfo(size=ctypes.sizeof(_GuiInfo))
    return (info.focus or 0) if user32.GetGUIThreadInfo(0, ctypes.byref(info)) else 0


class UnreadableWindow(OSError):
    pass


class Reader:
    """Make one per thread; it starts COM on the thread that makes it."""

    def __init__(self):
        try:
            ole32.CoInitializeEx(None, 0)
        except OSError:
            pass  # already started another way on this thread, which works too
        out = PTR()
        ole32.CoCreateInstance(ctypes.byref(GUID.of("{ff48dba4-60ef-4201-aa87-54103eef594e}")), None, 1,
                               ctypes.byref(GUID.of("{30cbe57d-d9d0-452a-ab13-7ac5ac4825ee}")), ctypes.byref(out))
        self.uia = Com(out.value)
        self.request = self.uia.get(20)
        for p in PROPS:
            self.request.call(3, p, types=(ctypes.c_int,))
        self.everything = self.uia.get(18) or self.uia.get(21)

    def _prop(self, element: Com, prop: int, now: bool = False):
        """One property: from the batch we already fetched, or asked for now."""
        var = VARIANT()
        try:
            if now:
                bad = element.call(11, prop, 0, ctypes.byref(var), types=(ctypes.c_int, w.BOOL, ctypes.POINTER(VARIANT)))
            else:
                bad = element.call(12, prop, ctypes.byref(var), types=(ctypes.c_int, ctypes.POINTER(VARIANT)))
        except OSError:
            return None  # the control went away while we were reading
        if bad:
            return None
        try:
            if var.vt == 8:
                return ctypes.wstring_at(var.v.text) if var.v.text else ""
            if var.vt == 3:
                return var.v.i4
            if var.vt == 11:
                return var.v.boolean != 0
            if var.vt == 0x2005:
                data = PTR()
                if oleaut32.SafeArrayAccessData(var.v.array, ctypes.byref(data)) != 0:
                    return None
                box = tuple((ctypes.c_double * 4).from_address(data.value))
                oleaut32.SafeArrayUnaccessData(var.v.array)
                return box
            return None
        finally:
            oleaut32.VariantClear(ctypes.byref(var))

    def marks(self, hwnd, window: tuple[int, int, int, int]) -> tuple[list[Mark], bool]:
        self.cursor_in = _focused_window()
        root = self.uia.get(6, hwnd, types=(w.HWND,))
        if root is None:
            raise UnreadableWindow("the window can't be read")
        found = root.get(8, DESCENDANTS, self.everything.ptr, self.request.ptr, types=(ctypes.c_int, PTR, PTR))
        if found is None:
            return self._child_windows(hwnd, window)
        count = ctypes.c_int()
        found.call(3, ctypes.byref(count), types=(ctypes.POINTER(ctypes.c_int),))
        out: list[Mark] = []
        for i in range(min(count.value, MOST)):
            element = found.get(4, i, types=(ctypes.c_int,))
            mark = self._mark(element, window, f"m{len(out) + 1}") if element else None
            if mark:
                out.append(mark)
        return out, count.value > MOST

    def _child_windows(self, hwnd, window) -> tuple[list[Mark], bool]:
        """Older programs give every control its own small window. Used when the tree comes back empty."""
        handles: list[int] = []

        @_EACH
        def each(child, _):
            if user32.IsWindowVisible(child):
                handles.append(child)
            return len(handles) < MOST

        user32.EnumChildWindows(hwnd, each, 0)
        out: list[Mark] = []
        for child in handles:
            element = self.uia.get(6, child, types=(w.HWND,))
            mark = self._mark(element, window, f"m{len(out) + 1}", child) if element else None
            if mark:
                out.append(mark)
        return out, not out

    def _mark(self, element: Com, window, mark_id: str, child: int = 0) -> Mark | None:
        def prop(number):
            return self._prop(element, number, now=bool(child))

        handle = prop(HANDLE) or child
        kind = _class_of(handle) if handle else ""
        role = ROLES.get(prop(KIND) or 0) or OLD_CLASSES.get(kind)
        box = prop(RECT_)
        if role is None or not isinstance(box, tuple) or prop(OFFSCREEN) is True:
            return None
        x, y, wide, high = (int(n) for n in box)
        wx, wy, ww, wh = window
        if wide < 2 or high < 2 or not (wx <= x + wide // 2 < wx + ww and wy <= y + high // 2 < wy + wh):
            return None
        style = user32.GetWindowLongW(handle, -16) if kind == "edit" else 0
        secret = prop(PASSWORD) is True or bool(style & 0x20)
        name = (prop(NAME) or "")[:2000]
        value = "" if secret else str(prop(VALUE) or "")[:4000]
        if style and not secret and not value:
            value = _text_in(handle)
        if role in ("edit", "document") and prop(READ_ONLY) is True:
            role, name = "text", name if value in name else f"{name} {value}".strip()
        if role == "text" and not name:
            return None
        many = role == "document" or bool(style & 0x4)
        on = None
        if role in ("checkbox", "button"):
            on = {0: False, 1: True}.get(prop(TOGGLE))
        elif role in ("listitem", "treeitem", "cell", "radio", "tab"):
            on = prop(SELECTED)
        return Mark(
            id=mark_id, role=role, name=name, box=(x, y, wide, high), value=value if role != "link" else "",
            hint=prop(AUTO_ID) or "", secret=secret, enabled=prop(ENABLED) is not False,
            focused=prop(FOCUS) is True or bool(handle and handle == self.cursor_in), many_lines=many,
            on=on,
            url=value if role == "link" else "")
