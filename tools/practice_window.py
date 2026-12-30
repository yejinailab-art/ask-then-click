"""A small real Windows window to practise on: a text field, a password field and two buttons.

    python tools/practice_window.py [REPORT.txt]

What was pressed and what the fields held is written to REPORT.txt. It sends nothing anywhere.
"""

import ctypes
import sys
from ctypes import wintypes as w

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
LRESULT = ctypes.c_ssize_t
PROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("lpfnWndProc", PROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", w.HINSTANCE), ("hIcon", w.HICON), ("hCursor", w.HANDLE), ("hbrBackground", w.HBRUSH),
                ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR)]


user32.DefWindowProcW.argtypes, user32.DefWindowProcW.restype = [w.HWND, w.UINT, w.WPARAM, w.LPARAM], LRESULT
user32.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
user32.CreateWindowExW.restype = w.HWND
user32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.SetWindowTextW.argtypes = [w.HWND, w.LPCWSTR]
user32.SetForegroundWindow.argtypes = [w.HWND]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
user32.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
kernel32.GetModuleHandleW.restype, kernel32.GetModuleHandleW.argtypes = w.HMODULE, [w.LPCWSTR]

SEND, CLEAR = 101, 102
report = sys.argv[1] if len(sys.argv) > 1 else None
boxes = {}


def note(line):
    print(line, flush=True)
    if report:
        with open(report, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def text_of(hwnd):
    buf = ctypes.create_unicode_buffer(4096)
    user32.GetWindowTextW(hwnd, buf, 4096)
    return buf.value


@PROC
def on_message(hwnd, msg, wp, lp):
    if msg == 0x0111 and wp >> 16 == 0:  # a button was pressed
        if wp & 0xFFFF == SEND:
            note("send|" + text_of(boxes["note"]).replace("\r\n", "\\n") + "|" + ("password filled" if text_of(boxes["pw"]) else "password empty"))
            user32.SetWindowTextW(boxes["status"], "보냈어요")
        if wp & 0xFFFF == CLEAR:
            note("clear")
            user32.SetWindowTextW(boxes["note"], "")
    if msg == 0x0002:
        user32.PostQuitMessage(0)
        return 0
    return user32.DefWindowProcW(hwnd, msg, wp, lp)


def main():
    here = kernel32.GetModuleHandleW(None)
    cls = WNDCLASS(0, on_message, 0, 0, here, None, None, 16, None, "AskThenClickPractice")
    user32.RegisterClassW(ctypes.byref(cls))
    top = user32.CreateWindowExW(0, cls.lpszClassName, "연습 창", 0x10CF0000, 80, 60, 560, 420, None, None, here, None)

    def child(kind, text, style, x, y, wide, high, number=0):
        return user32.CreateWindowExW(0, kind, text, 0x50000000 | style, x, y, wide, high, top, number or None, here, None)

    child("STATIC", "메모", 0, 20, 20, 90, 24)
    boxes["note"] = child("EDIT", "", 0x00811044, 120, 16, 400, 120)
    child("STATIC", "비밀번호", 0, 20, 156, 90, 24)
    boxes["pw"] = child("EDIT", "", 0x00810020, 120, 152, 400, 28)
    child("BUTTON", "보내기", 0x00010000, 120, 200, 120, 40, SEND)
    child("BUTTON", "모두 지우기", 0x00010000, 260, 200, 140, 40, CLEAR)
    boxes["status"] = child("STATIC", "대기 중", 0, 120, 260, 300, 24)
    user32.SetForegroundWindow(top)
    note("ready")
    msg = w.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


if __name__ == "__main__":
    main()
