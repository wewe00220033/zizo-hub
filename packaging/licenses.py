# -*- coding: utf-8 -*-
"""يجمع تراخيص المكتبات التي تدخل في البرنامج المبني، لأن توزيعه يتطلب إرفاقها. الاستخدام: python licenses.py الملف"""
import sys
import sysconfig
from importlib.metadata import distribution
from pathlib import Path

PACKED = ("pywebview", "pythonnet", "clr_loader", "cffi", "pycparser", "bottle", "proxy_tools", "typing_extensions", "pyinstaller")
out = ["Third-party software included in the Zizo Hub Windows build.",
       f"{'=' * 78}\nMicrosoft WebView2 SDK (ships inside pywebview)\n\n" + Path(__file__).with_name("WebView2-LICENSE.txt").read_text(encoding="utf-8").strip()]
for name in PACKED:
    d = distribution(name)
    files = [f for f in d.files or [] if f.name.upper().startswith(("LICENSE", "COPYING", "NOTICE")) and f.suffix.lower() in ("", ".txt", ".md", ".rst")]
    texts = [d.locate_file(f).read_text(encoding="utf-8", errors="replace").strip() for f in files]
    kind = d.metadata.get("License-Expression") or d.metadata.get("License") or "see project page"
    out.append(f"{'=' * 78}\n{d.metadata['Name']} {d.version} - {kind.splitlines()[0][:100]}\n{d.metadata.get('Home-page') or ''}\n\n" + "\n\n".join(texts))
python = Path(sysconfig.get_path("stdlib")).parent / "LICENSE.txt"
out.append(f"{'=' * 78}\nPython {sys.version.split()[0]} - PSF-2.0\n\n" + python.read_text(encoding="utf-8", errors="replace").strip())
Path(sys.argv[1]).write_text("\n\n".join(out) + "\n", encoding="utf-8")
