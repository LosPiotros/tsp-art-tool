"""win_drop.py - accept files dropped from Explorer onto a tkinter window (Windows only),
with ctypes and no extra packages. enable(root, callback) hooks the window's message
handler; callback(paths) is called with the dropped file paths. Elsewhere it does nothing.

The callback runs inside the Windows message handler, so it must not do real work there:
the window hands the paths to its own queue and handles them on the next poll."""
import sys

_KEEP = []          # the hook functions must stay alive as long as the window


def enable(root, callback):
    """True when dropping files on the window now works."""
    if sys.platform != 'win32':
        return False
    try:
        import ctypes
        from ctypes import wintypes
        user32, shell32 = ctypes.windll.user32, ctypes.windll.shell32
        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                     wintypes.LPARAM)
        GWLP_WNDPROC, WM_DROPFILES = -4, 0x0233
        user32.GetParent.restype = wintypes.HWND
        user32.GetParent.argtypes = [wintypes.HWND]
        user32.SetWindowLongPtrW.restype = ctypes.c_void_p
        user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
        user32.CallWindowProcW.restype = LRESULT
        user32.CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT,
                                           wintypes.WPARAM, wintypes.LPARAM]
        shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
        shell32.DragQueryFileW.restype = wintypes.UINT
        shell32.DragQueryFileW.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT]
        shell32.DragFinish.argtypes = [wintypes.HANDLE]

        root.update_idletasks()
        hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()   # the outer window frame
        old = None

        def proc(h, msg, wp, lp):
            if msg == WM_DROPFILES:
                paths = []
                try:
                    for i in range(shell32.DragQueryFileW(wp, 0xFFFFFFFF, None, 0)):
                        n = shell32.DragQueryFileW(wp, i, None, 0) + 1
                        buf = ctypes.create_unicode_buffer(n)
                        shell32.DragQueryFileW(wp, i, buf, n)
                        paths.append(buf.value)
                finally:
                    shell32.DragFinish(wp)
                try:
                    callback(paths)
                except Exception:
                    pass
                return 0
            return user32.CallWindowProcW(old, h, msg, wp, lp)

        hook = WNDPROC(proc)
        old = user32.SetWindowLongPtrW(hwnd, GWLP_WNDPROC, ctypes.cast(hook, ctypes.c_void_p))
        if not old:
            return False
        _KEEP.append(hook)
        shell32.DragAcceptFiles(hwnd, True)
        return True
    except Exception:
        return False
