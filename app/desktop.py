# -*- coding: utf-8 -*-
"""
Zizo Hub كبرنامج Windows مستقل: نفس سيرفر hub.py ونفس الصفحة، داخل نافذة WebView2.

- السيرفر يعيش مع النافذة: يبدأ قبلها ويقفل بعدها، ولا يعمل شيء في الخلفية.
- الضغط على الأيقونة مرة تانية يرفع النافذة المفتوحة، ولا يشغّل نسخة جديدة.
- pywebview للنافذة فقط. الجهاز الذي ليس عليه WebView2 يفتح الصفحة في المتصفح.
"""
import ctypes
import os
import sys
import threading
import time
import traceback
import webbrowser
import winreg
from ctypes import wintypes

import hub

TITLE = "Zizo Hub"
APP_MODEL_ID = "ZizoHub.Desktop"         # نفس القيمة في packaging/install.ps1، وإلا انفصلت النافذة عن أيقونتها في شريط المهام
BIG_MIN, MINI, MINI_MIN = (420, 560), (380, 560), (300, 340)      # العرض والطول
WEBVIEW2 = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"

_user32 = ctypes.WinDLL("user32")
_ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_ENUM, wintypes.LPARAM]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
for _name in ("IsWindowVisible", "IsIconic", "SetForegroundWindow"):
    getattr(_user32, _name).argtypes = [wintypes.HWND]
_user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]


def has_webview2():
    """طريقة Microsoft الموثّقة: رقم إصدار غير صفري في سجل EdgeUpdate."""
    for hive, path in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node" + "\\" + WEBVIEW2),
                       (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + WEBVIEW2), (winreg.HKEY_CURRENT_USER, "Software\\" + WEBVIEW2)):
        try:
            with winreg.OpenKey(hive, path) as key:
                if winreg.QueryValueEx(key, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            pass
    return False


def window_of(pid):
    found = []

    def look(hwnd, _):
        owner, text = wintypes.DWORD(), ctypes.create_unicode_buffer(64)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and _user32.IsWindowVisible(hwnd) and _user32.GetWindowTextW(hwnd, text, 64) and text.value == TITLE:
            found.append(hwnd)
        return True
    _user32.EnumWindows(_ENUM(look), 0)
    return found[0] if found else None


def raise_window(pid, wait_s=15):
    """نافذة النسخة الأولى قد تكون لسه بتتبني لو الضغطتين ورا بعض."""
    until = time.monotonic() + wait_s
    while not (hwnd := window_of(pid)):
        if time.monotonic() > until:
            return False
        time.sleep(0.1)
    if _user32.IsIconic(hwnd):
        _user32.ShowWindow(hwnd, 9)      # SW_RESTORE
    _user32.SetForegroundWindow(hwnd)
    return True


def paint_bar(dark):
    """شريط العنوان بلون الصفحة نفسها بدل لون Windows. الألوان متاحة من Windows 11، والأقدم يرفضها ويسيب شكله العادي."""
    hwnd, dark = window_of(os.getpid()), bool(dark)
    back, ink = (0x14100E, 0xEFF3F4) if dark else (0xF5F3F3, 0x231D1B)      # 0xBBGGRR، ونفس --bg و--text في index.html
    for attribute, value in ((20, dark), (34, back), (35, back), (36, ink)):  # الوضع الغامق، الحد، الخلفية، الكلام
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), attribute, ctypes.byref(ctypes.c_int(value)), 4)


def show(url):
    """يعود عند إغلاق النافذة."""
    import webview                       # متأخر عمداً: الضغطة التانية لا تحتاجه، فترد فوراً

    def allow_right_click():             # قصّ ولصق بالماوس في خانات الكتابة. المكتبة تقفل القايمة خارج وضع التطوير
        from System import Action

        def on():
            window.native.webview.CoreWebView2.Settings.AreDefaultContextMenusEnabled = True
        window.native.Invoke(Action(on))
    was = {}

    def mini_window(on):
        """نفس النافذة: يا صغيرة وفوق البرامج، يا كبيرة زي ما كانت. كل وضع بيفتكر مكانه ومقاسه طول ما البرنامج مفتوح."""
        from System import Action
        from System.Drawing import Rectangle, Size
        from System.Windows.Forms import FormWindowState, Screen
        form = window.native

        def go():
            scale = form._scale
            if on == form.TopMost:
                return
            if on:
                was["state"] = form.WindowState
                was["big"] = form.Bounds if form.WindowState == FormWindowState.Normal else form.RestoreBounds
                area = Screen.FromControl(form).WorkingArea
                form.WindowState = FormWindowState.Normal
                form.MinimumSize = Size(int(MINI_MIN[0] * scale), int(MINI_MIN[1] * scale))
                width, height = int(MINI[0] * scale), int(MINI[1] * scale)
                form.Bounds = was.get("mini") or Rectangle(area.Right - width - 16, area.Bottom - height - 16, width, height)
            else:
                if form.WindowState == FormWindowState.Normal:
                    was["mini"] = form.Bounds
                form.WindowState = FormWindowState.Normal
                form.Bounds = was["big"]
                form.MinimumSize = Size(int(BIG_MIN[0] * scale), int(BIG_MIN[1] * scale))
                form.WindowState = was["state"]
            form.MaximizeBox = not on
            form.TopMost = bool(on)
        form.Invoke(Action(go))

    def x_on_small():
        """X على النافذة الصغيرة يرجّع الكبيرة، والبرنامج وتذكيراته يفضلوا شغالين. قفل ويندوز وبرنامج التركيب ليهم سبب تاني، فبيقفلوا عادي."""
        from System.Windows.Forms import CloseReason
        form = window.native

        def on_closing(_, args):
            if form.TopMost and args.CloseReason == CloseReason.UserClosing:
                args.Cancel = True
                mini_window(False)
                threading.Thread(target=window.evaluate_js, args=("setMini(false)",), daemon=True).start()      # الصفحة ترد على خيط النافذة، فمانستناهاش هنا
        if not was.get("x"):                 # loaded بييجي مع كل تحميل للصفحة
            was["x"] = True
            form.FormClosing += on_closing
    webview.settings["ALLOW_FILE_URLS"] = False
    # يفتح مالي الشاشة. width وheight هما المقاس اللي يرجعله لو المستخدم صغّره
    window = webview.create_window(TITLE, url, width=1180, height=820, maximized=True, min_size=BIG_MIN, background_color="#0e1014", text_select=True, zoomable=True)
    window.events.loaded += allow_right_click
    window.events.loaded += x_on_small
    window.expose(paint_bar, mini_window)        # الصفحة تنادي الأولى عند الفتح وعند التبديل بين الفاتح والغامق، والتانية من زرار «النافذة الصغيرة»
    webview.start(gui="edgechromium", private_mode=False, icon=os.path.join(hub.APP_DIR, "hub.ico"),
                  storage_path=os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "ZizoHub", "WebView2"))


def in_browser(url, server, reason):
    hub.message_box(reason + "، فهيفتح في المتصفح المرة دي.", 0x40)
    webbrowser.open(url)
    if server:
        hub.serve_until_idle(server)
    return 0


def main(argv=None):
    args = hub.arguments("Zizo Hub").parse_args(argv)
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_MODEL_ID)
    try:
        store = hub.open_store(hub.data_dir(args.data_dir))
        hub.log_to_file(store.root)
        server, port, other = hub.start(store, window=True)
        if other and other.get("window"):
            if raise_window(other["pid"]):
                return 0
            raise hub.HubError("فيه نسخة مفتوحة ومش بترد. اقفلها وجرّب تاني")
    except hub.HubError as e:
        hub.message_box(f"Zizo Hub ماقدرش يفتح:\n{e}")
        return 1
    url = f"http://127.0.0.1:{port}/"
    if not has_webview2():
        return in_browser(url, server, "جهازك ناقصه Microsoft WebView2 (بينزل مجاناً من موقع Microsoft)")
    if server:
        server.telegram.start()
        threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"[{hub._now()}] النافذة على {url}", flush=True)
    try:
        show(url)
    except Exception:
        traceback.print_exc()
        if server:                       # السيرفر شغال في خيط آخر، والمتصفح يحتاجه هنا
            server.shutdown()
        return in_browser(url, server, "نافذة البرنامج ماقدرتش تفتح (التفاصيل في hub.log)")
    if server:
        server.telegram.stop()
        server.shutdown()
        with store.lock:                 # حفظ بدأ قبل الإغلاق بلحظة يكمل للآخر
            server.server_close()
    print(f"[{hub._now()}] اتقفل", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
