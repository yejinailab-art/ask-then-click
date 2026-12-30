"""The real Windows screen, through Windows' own APIs and nothing else.

Reading: UI Automation gives the names, kinds and places of the controls in the front window.
Acting: SendInput moves the pointer and types. Only the front window is read, and only when
it belongs to a program the person named.
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes as w

from ..view import Mark, View
from . import Slipped, StopSwitch
from .png import paint_out, png_from_bgra

if sys.platform != "win32":
    raise ImportError("this desk needs Windows")

from .uia import Reader  # noqa: E402

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD), ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _Union(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", _Union)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG), ("biPlanes", w.WORD), ("biBitCount", w.WORD),
                ("biCompression", w.DWORD), ("biSizeImage", w.DWORD), ("biXPelsPerMeter", w.LONG), ("biYPelsPerMeter", w.LONG),
                ("biClrUsed", w.DWORD), ("biClrImportant", w.DWORD)]


def _sign(lib, name, res, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = res, args
    return fn


ENUM = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
GetForegroundWindow = _sign(user32, "GetForegroundWindow", w.HWND)
SetForegroundWindow = _sign(user32, "SetForegroundWindow", w.BOOL, w.HWND)
GetWindowThreadProcessId = _sign(user32, "GetWindowThreadProcessId", w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))
GetWindowTextW = _sign(user32, "GetWindowTextW", ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
GetClassNameW = _sign(user32, "GetClassNameW", ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
GetWindowRect = _sign(user32, "GetWindowRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
IsWindowVisible = _sign(user32, "IsWindowVisible", w.BOOL, w.HWND)
IsIconic = _sign(user32, "IsIconic", w.BOOL, w.HWND)
ShowWindow = _sign(user32, "ShowWindow", w.BOOL, w.HWND, ctypes.c_int)
EnumWindows = _sign(user32, "EnumWindows", w.BOOL, ENUM, w.LPARAM)
EnumChildWindows = _sign(user32, "EnumChildWindows", w.BOOL, w.HWND, ENUM, w.LPARAM)
WindowFromPoint = _sign(user32, "WindowFromPoint", w.HWND, w.POINT)
GetCursorPos = _sign(user32, "GetCursorPos", w.BOOL, ctypes.POINTER(w.POINT))
GetAsyncKeyState = _sign(user32, "GetAsyncKeyState", w.SHORT, ctypes.c_int)
GetSystemMetrics = _sign(user32, "GetSystemMetrics", ctypes.c_int, ctypes.c_int)
SendInput = _sign(user32, "SendInput", w.UINT, w.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
GetDC = _sign(user32, "GetDC", w.HDC, w.HWND)
ReleaseDC = _sign(user32, "ReleaseDC", ctypes.c_int, w.HWND, w.HDC)
PrintWindow = _sign(user32, "PrintWindow", w.BOOL, w.HWND, w.HDC, w.UINT)
OpenProcess = _sign(kernel32, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
CloseHandle = _sign(kernel32, "CloseHandle", w.BOOL, w.HANDLE)
QueryFullProcessImageNameW = _sign(kernel32, "QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))
CreateCompatibleDC = _sign(gdi32, "CreateCompatibleDC", w.HDC, w.HDC)
DeleteDC = _sign(gdi32, "DeleteDC", w.BOOL, w.HDC)
SelectObject = _sign(gdi32, "SelectObject", w.HGDIOBJ, w.HDC, w.HGDIOBJ)
DeleteObject = _sign(gdi32, "DeleteObject", w.BOOL, w.HGDIOBJ)
CreateDIBSection = _sign(gdi32, "CreateDIBSection", w.HBITMAP, w.HDC, ctypes.POINTER(BITMAPINFOHEADER), w.UINT,
                         ctypes.POINTER(ctypes.c_void_p), w.HANDLE, w.DWORD)
SetStretchBltMode = _sign(gdi32, "SetStretchBltMode", ctypes.c_int, w.HDC, ctypes.c_int)
StretchBlt = _sign(gdi32, "StretchBlt", w.BOOL, w.HDC, *[ctypes.c_int] * 4, w.HDC, *[ctypes.c_int] * 4, w.DWORD)
GdiFlush = _sign(gdi32, "GdiFlush", w.BOOL)

KEYUP, UNICODE, EXTENDED = 0x0002, 0x0004, 0x0001
MOVE, LDOWN, LUP, RDOWN, RUP, WHEEL, VDESK, ABSOLUTE = 0x0001, 0x0002, 0x0004, 0x0008, 0x0010, 0x0800, 0x4000, 0x8000
VK = {"ctrl": 0x11, "alt": 0x12, "shift": 0x10, "enter": 0x0D, "tab": 0x09, "escape": 0x1B, "space": 0x20, "backspace": 0x08,
      "delete": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "up": 0x26, "down": 0x28,
      "left": 0x25, "right": 0x27, "pause": 0x13, **{f"f{n}": 0x6F + n for n in range(1, 13)},
      **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}
FAR_KEYS = {"delete", "insert", "home", "end", "pageup", "pagedown", "up", "down", "left", "right"}
LONGEST_SIDE = 1400


def sharp_pixels() -> None:
    """Ask for real pixels, or clicks land beside their target on a scaled display."""
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except AttributeError:
        pass
    user32.SetProcessDPIAware()


def process_of(hwnd) -> tuple[int, str]:
    pid = w.DWORD()
    GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = OpenProcess(0x1000, False, pid.value)
    if not handle:
        return pid.value, ""
    try:
        size, buf = w.DWORD(1024), ctypes.create_unicode_buffer(1024)
        ok = QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
        return pid.value, buf.value.replace("/", "\\").rsplit("\\", 1)[-1].lower() if ok else ""
    finally:
        CloseHandle(handle)


def app_of(hwnd) -> tuple[int, str]:
    """Store apps live inside a shared frame window, so look one level in for the program itself.

    Our own windows have no name here, so no --app setting can make them a place to work in."""
    pid, name = process_of(hwnd)
    if pid == os.getpid():
        return pid, ""
    if name != "applicationframehost.exe":
        return pid, name
    inner: list[tuple[int, str]] = []

    @ENUM
    def each(child, _):
        got = process_of(child)
        if got[0] != pid and got[1]:
            inner.append(got)
            return False
        return True

    EnumChildWindows(hwnd, each, 0)
    return inner[0] if inner else (pid, name)


def title_of(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(512)
    GetWindowTextW(hwnd, buf, 512)
    return buf.value


def windows_of(apps: set[str]) -> list:
    found = []

    @ENUM
    def each(hwnd, _):
        if IsWindowVisible(hwnd) and title_of(hwnd) and app_of(hwnd)[1] in apps:
            found.append(hwnd)
        return True

    EnumWindows(each, 0)
    return found


def _send(*inputs: INPUT) -> None:
    batch = (INPUT * len(inputs))(*inputs)
    if SendInput(len(inputs), batch, ctypes.sizeof(INPUT)) != len(inputs):
        raise Slipped("Windows가 입력을 막았어요. 관리자 권한으로 켠 창에는 쓸 수 없어요")


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> INPUT:
    return INPUT(1, _Union(ki=KEYBDINPUT(vk, scan, flags, 0, 0)))


def _mouse(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> INPUT:
    return INPUT(0, _Union(mi=MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)))


class WindowsDesk:
    real = True

    def __init__(self, apps: list[str], picture: bool = True, wait_for_person: float = 30):
        sharp_pixels()
        self.apps = {a.lower() if a.lower().endswith(".exe") else a.lower() + ".exe" for a in apps}
        self.picture, self.wait_for_person = picture, wait_for_person
        self._readers = threading.local()
        self._down: list[int] = []

    def _reader(self) -> Reader:
        if not hasattr(self._readers, "one"):
            self._readers.one = Reader()
        return self._readers.one

    # looking -----------------------------------------------------------------
    def look(self) -> View:
        hwnd = GetForegroundWindow()
        _, app = app_of(hwnd) if hwnd else (0, "")
        if app not in self.apps:
            return View(0, app, "", (0, 0, 0, 0), allowed=False)
        r = w.RECT()
        GetWindowRect(hwnd, ctypes.byref(r))
        box = (r.left, r.top, r.right - r.left, r.bottom - r.top)
        marks, partial = self._reader().marks(hwnd, box)
        picture = self._shoot(hwnd, box, marks) if self.picture else None
        if GetForegroundWindow() != hwnd:  # the window changed while we were reading it
            return View(0, "", "", (0, 0, 0, 0), allowed=False)
        return View(0, app, title_of(hwnd), box, tuple(marks), picture=picture, partial=partial)

    def _shoot(self, hwnd, box, marks: list[Mark]) -> bytes | None:
        _, _, width, height = box
        if width < 1 or height < 1:
            return None
        scale = min(1.0, LONGEST_SIDE / max(width, height))
        small = (max(1, int(width * scale)), max(1, int(height * scale)))
        screen = GetDC(None)
        made = []
        try:
            def canvas(cw, ch):
                dc = CreateCompatibleDC(screen)
                head = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), cw, -ch, 1, 32, 0, 0, 0, 0, 0, 0)
                bits = ctypes.c_void_p()
                bmp = CreateDIBSection(dc, ctypes.byref(head), 0, ctypes.byref(bits), None, 0)
                old = SelectObject(dc, bmp)
                made.append((dc, bmp, old))
                return dc, bits

            big, _ = canvas(width, height)
            if not PrintWindow(hwnd, big, 2):  # this window alone, even if another one covers part of it
                return None
            out, bits = canvas(*small)
            SetStretchBltMode(out, 4)
            StretchBlt(out, 0, 0, *small, big, 0, 0, width, height, 0x00CC0020)
            GdiFlush()
            raw = bytearray(ctypes.string_at(bits, small[0] * small[1] * 4))
        finally:
            for dc, bmp, old in made:
                SelectObject(dc, old)
                DeleteObject(bmp)
                DeleteDC(dc)
            ReleaseDC(None, screen)
        if not any(raw):  # some programs refuse to be pictured; the list of marks still works
            return None
        paint_out(raw, small, scale, box, marks)
        return png_from_bgra(raw, small)

    # coming back after the person had their turn ------------------------------
    def come_back(self, stop: StopSwitch) -> bool:
        """Bring the allowed window to the front. If Windows won't let us, wait for the person to click it."""
        end = time.monotonic() + self.wait_for_person
        tried = False
        while time.monotonic() < end:
            stop.check()
            hwnd = GetForegroundWindow()
            if hwnd and app_of(hwnd)[1] in self.apps:
                stop.rest(0.2)
                return True
            if not tried:
                tried = True
                for target in windows_of(self.apps)[:1]:
                    if IsIconic(target):
                        ShowWindow(target, 9)
                    SetForegroundWindow(target)
            stop.rest(0.1)
        return False

    # acting ------------------------------------------------------------------
    def pointer(self) -> tuple[int, int]:
        p = w.POINT()
        GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def move(self, x: int, y: int) -> None:
        left, top, wide, high = (GetSystemMetrics(n) for n in (76, 77, 78, 79))
        dx = ((x - left) * 65536 + 32768) // max(wide, 1)
        dy = ((y - top) * 65536 + 32768) // max(high, 1)
        _send(_mouse(MOVE | ABSOLUTE | VDESK, dx, dy))

    def _still_ours(self) -> None:
        if app_of(GetForegroundWindow())[1] not in self.apps:
            raise Slipped("다른 프로그램이 앞으로 나와서 하지 않았어요")

    def click(self, x: int, y: int, times: int = 1, menu: bool = False) -> None:
        self._still_ours()
        if app_of(WindowFromPoint(w.POINT(x, y)))[1] not in self.apps:
            raise Slipped("누를 자리를 다른 창이 덮고 있어서 누르지 않았어요")
        down, up = (RDOWN, RUP) if menu else (LDOWN, LUP)
        for _ in range(times):
            _send(_mouse(down), _mouse(up))

    def write_char(self, char: str) -> None:
        self._still_ours()
        if char == "\n":
            _send(_key(VK["enter"]), _key(VK["enter"], flags=KEYUP))
            return
        data = char.encode("utf-16-le")
        units = [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]
        _send(*[_key(scan=u, flags=UNICODE) for u in units], *[_key(scan=u, flags=UNICODE | KEYUP) for u in units])

    def chord(self, keys: str) -> None:
        self._still_ours()
        parts = keys.split("+")
        if any(p not in VK for p in parts):
            raise Slipped(f"모르는 키예요: {keys}")
        try:
            for p in parts:
                _send(_key(VK[p], flags=EXTENDED if p in FAR_KEYS else 0))
                self._down.append(VK[p])
        finally:
            for p in reversed(parts):
                if VK[p] in self._down:
                    self._down.remove(VK[p])
                    _send(_key(VK[p], flags=KEYUP | (EXTENDED if p in FAR_KEYS else 0)))

    def roll(self, notches: int) -> None:
        self._still_ours()
        _send(_mouse(WHEEL, data=notches * 120))

    def let_go(self) -> None:
        while self._down:
            _send(_key(self._down.pop(), flags=KEYUP))


def watch_stop_key(stop: StopSwitch, key: str) -> threading.Thread:
    """Watches the key for the whole run, whichever program is in front."""
    code = VK[key]
    GetAsyncKeyState(code)  # forget a press from before the run

    def loop():
        while not stop.is_on:
            if GetAsyncKeyState(code) & 0x8001:
                stop.press()
            time.sleep(0.01)

    t = threading.Thread(target=loop, daemon=True)
    t.start()
    return t
