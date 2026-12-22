# -*- coding: utf-8 -*-
# برنامجان في مجلد واحد: ZizoHub.exe (النافذة) و zizo-hub-mcp.exe (الوسيط، لمن ليس عنده Python).
import re

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

APP = os.path.join(os.path.dirname(SPECPATH), "app")
with open(os.path.join(APP, "hub.py"), encoding="utf-8") as f:
    VERSION = re.search(r'^VERSION = "([\d.]+)"', f.read(), re.M).group(1)
NUMBERS = (*map(int, VERSION.split(".")), 0)


def details(name, text):
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=NUMBERS, prodvers=NUMBERS),
        kids=[StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", text), StringStruct("ProductName", "Zizo Hub"), StringStruct("CompanyName", "Zizo Hub contributors"),
            StringStruct("LegalCopyright", "MIT License"), StringStruct("OriginalFilename", name + ".exe"),
            StringStruct("FileVersion", VERSION), StringStruct("ProductVersion", VERSION)])]), VarFileInfo([VarStruct("Translation", [1033, 1200])])])


def program(script, name, text, console, datas=(), excludes=()):
    a = Analysis([os.path.join(APP, script)], pathex=[APP], datas=list(datas), excludes=["tkinter", "setuptools", "pip", *excludes])
    a.datas = [x for x in a.datas if not x[0].endswith("pywebview-android.jar")]
    exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name=name, console=console, icon=os.path.join(APP, "hub.ico"),
              version=details(name, text), upx=False)
    return [exe, a.binaries, a.datas]


COLLECT(
    *program("desktop.py", "ZizoHub", "Zizo Hub", False, [(os.path.join(APP, "index.html"), "."), (os.path.join(APP, "hub.ico"), ".")]),
    *program("hub_mcp.py", "zizo-hub-mcp", "Zizo Hub MCP connector", True, excludes=["webview", "clr"]),
    name="ZizoHub", upx=False)
