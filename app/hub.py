# -*- coding: utf-8 -*-
"""
Zizo Hub — لوحة محلية على جهازك: مهام، ذاكرة وقرارات، وصفات، مسارات، وتقرير مراجعة.

- Python stdlib فقط، على 127.0.0.1 فقط. لا AI ولا إنترنت ولا مفاتيح.
- البيانات ملفات JSON في مجلد منفصل عن البرنامج (data_dir)، وقد يعدّلها محررون مباشرة. لذلك كل حفظ:
  يقرأ الملف من جديد ➔ يعدّل بنداً واحداً ➔ يتأكد أن الملف لم يتغير أثناء ذلك ➔ نسخة احتياطية ➔ temp + replace.
- لا يوجد أي مسار حذف. كل تغيير يُسجَّل قبل/بعد في changes.ndjson (إلحاق فقط).
- وسيط الوكلاء hub_mcp.py يستخدم نفس الدوال من عملية منفصلة، والقفل بينهما على الملف .hub.lock.
- desktop.py يعرض نفس الصفحة في نافذة مستقلة. تشغيل هذا الملف وحده يعرضها في المتصفح.
"""
import argparse
import ctypes
import hashlib
import json
import msvcrt
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from contextlib import contextmanager
from ctypes import wintypes
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import PureWindowsPath

VERSION = "1.12.2"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
PROGRAM_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else APP_DIR
APP_ID = "zizo-hub"
PORTS = range(8377, 8387)
MAX_BODY = 256 * 1024
IDLE_EXIT_S = 15 * 60          # الصفحة تسأل باستمرار؛ لو اتقفلت، السيرفر يقفل نفسه
STALE_DAYS = 3
RECENT_DAYS = 7
SYNC_FULL_S = 30               # حتى لو الملفات ثابتة: مسار اتنقل، أو يوم جديد بدأ

LOCK_FILE, LOG_FILE = ".hub.lock", "hub.log"
INBOX_FILE = "inbox.md"         # يتغيّر من settings.json في مجلد البيانات: {"inbox": "اسم.md"}
WRITABLE = ("tasks.json", "memory_notes.json", "recipes.json", "paths.json", "resume_state.json", "ideas.json", "prompts.json", "relations.json", "settings.json")
EMPTY = {                       # ملفات اختيارية. tasks.json ليس منها: غيابه خطأ، لا قائمة فاضية
    "memory_notes.json": {"schema_version": 1, "notes": []},
    "recipes.json": {"schema_version": 1, "recipes": []},
    "paths.json": {"schema_version": 1, "projects": [], "tools_and_skills": [], "providers": []},
    "references.json": {"schema_version": 1, "references": []},
    "ideas.json": {"schema_version": 1, "ideas": []},
    "prompts.json": {"schema_version": 1, "prompts": []},
    "relations.json": {"schema_version": 1, "relations": []},
    "settings.json": {},
}

TASK_STATUS = {"open": "مفتوح", "done": "خالص", "deferred": "مؤجل", "missed": "منسي"}
DOING = "in_progress"            # كلمة الوكلاء. في الملف: status=open ومعاها started_at، فالبرامج الأقدم تفضل فاهماها
TASK_STATE = {"open": "مفتوح", "doing": "شغال دلوقتي", "tested": "خالص ومتجرّب", "untested": "خالص وما اتجرّبش", "done": "خالص (مش متحدد)", "deferred": "مؤجل", "missed": "منسي"}
PRIORITY = {"high": "عالية", "medium": "متوسطة", "low": "منخفضة"}
CATEGORIES = {"about": "عنك", "preferences": "تفضيلات", "people": "أشخاص",
              "routines": "روتين", "decisions": "قرارات", "lessons": "دروس وأخطاء"}
SOURCES = {"owner_direct": "كلامي المباشر", "voice_confirmed": "فويس وأكّدته",
           "agent": "اقتراح وكيل", "agent_proposed": "اقتراح وكيل من الوسيط", "external": "موقع أو إيميل أو ملف"}
TRUSTED = ("owner_direct", "voice_confirmed")

LISTS = {"sections": "S", "types": "K"}                 # قوائم يعملها المستخدم، محفوظة في tasks.json
TASK_LISTS = {"section": "sections", "type": "types"}
TASK_ITEMS = {"steps": "B", "entries": "E", "links": "L", "notes": "N"}      # steps: فروع المهمة
MAX_ITEMS = 2000                # بنود المهمة الواحدة، وأكبر هدف لمهمة تجميع
APPS = ("OpenCode", "Antigravity", "Claude Code", "AlphaCode", "Telegram", "يدوي")      # اقتراحات. أي اسم تاني مقبول
CHAT = {"session_id": ("رقم المحادثة", 200), "session_title": ("اسم المحادثة", 300)}    # آخر محادثة اشتغلت على المهمة

PATH_GROUPS = ("projects", "tools_and_skills")
TREE_LIMIT = 200
TREE_SKIP = {".git", "__pycache__", "node_modules", ".venv"}

# سطر الوارد: - [ ] نص المهمة — 2026-01-31 09:00 `V-1a2b3c4d`   (التاريخ اختياري، والرقم يمنع التكرار)
_INBOX_ID = re.compile(r"\b[A-Z]{1,8}-[0-9a-f]{8}\b")
_INBOX_LINE = re.compile(r"^\s*- \[([ xX])\]\s+(.*?)(?:\s+—\s+(\d{4}-\d{2}-\d{2} \d{2}:\d{2}))?\s+`([A-Z]{1,8}-[0-9a-f]{8})`\s*$")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?")      # قبل 1.4 كان اليوم فقط، ويظل يُقرأ كما هو
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIME_HM = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
_QUIET_RANGE = re.compile(r"([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)")
_LOCAL_PATH = re.compile(r"[A-Za-z]:[\\/]")          # لا مسارات نسبية ولا شبكة
_WEB_LINK = re.compile(r"https?://[^\s/?#]\S*", re.I)
_LINK_SECRET = re.compile(r"https?://[^\s/?#]*@", re.I)  # https://user:token@site
# للنص اللي بيتنسخ برّه البرنامج: شكل المفاتيح المعروف، وأي قيمة بعد token= أو password: وأخواتها
_SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"
    r"|(?<![A-Za-z0-9])(?:sk-|gh[pousr]_|github_pat_|glpat-|xox[a-z]-|AIza|hf_|AKIA)[\w-]{12,}"
    r"|\beyJ[\w-]{8,}\.[\w-]{8,}(?:\.[\w-]*)?"
    r"|(?<!\d)\d{8,12}:[\w-]{30,}", re.S)
_SECRET_VALUE = re.compile(
    r"((?:api[_-]?key|token|password|passwd|secret|توكن|باسورد|كلمة السر|كلمة المرور)[\"'`]?\s*[:=]\s*[\"'`]?|\b(?:bearer|basic)\s+(?=[!-~]{16}))(?=[!-~])[^\s\"'`،؛&]+", re.I)
_LINK_USER = re.compile(r"(https?://)[^\s/?#@]*@", re.I)
_reserved = getattr(os.path, "isreserved", None) or (lambda p: p != p.rstrip(" .") or PureWindowsPath(p).is_reserved())


class HubError(Exception):
    """خطأ مفهوم للمستخدم. code هو كود HTTP."""

    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


class _Changed(Exception):
    pass


def _today():
    return date.today().isoformat()


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _rev(item):
    return hashlib.sha256(json.dumps(item, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def _text(value, label, limit, required=True):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise HubError(f"{label}: قيمة غير صحيحة")
    value = "".join(c for c in value.replace("\r\n", "\n") if c in "\n\t" or c.isprintable() or c in "\u200c\u200d").strip()
    if required and not value:
        raise HubError(f"{label} فاضي")
    if len(value) > limit:
        raise HubError(f"{label} أطول من {limit} حرف")
    return value


def norm(text):
    """للمقارنة والبحث: من غير تشكيل، والهمزات والتاء المربوطة سواء."""
    text = re.sub(r"[\u064b-\u0652\u0640]", "", str(text).lower())
    return text.translate(str.maketrans("أإآىة", "ااايه"))


def _number(value, label, top):
    if value in (None, ""):
        return None
    if type(value) is not int or not 1 <= value <= top:
        raise HubError(f"{label}: اكتب رقم صحيح من 1 لـ {top}")
    return value


def _due(value):
    """يوم بس، من غير ساعة. الفاضي يشيل الميعاد."""
    if value in (None, ""):
        return None
    try:
        if not _DAY.fullmatch(value):
            raise ValueError
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise HubError("الميعاد: اكتبه كده 2026-01-31") from None


def _due_time(value):
    """ساعة اختيارية للميعاد (24 ساعة مثل 14:30). الفاضي يشيلها."""
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not _TIME_HM.fullmatch(value.strip()):
        raise HubError("وقت الميعاد: اكتبه كده 14:30")
    return value.strip()


def _remind_obj(value):
    """إعدادات التذكير الدوري لمهمة. None يوقف ويشيل التذكير."""
    if value in (None, "", False):
        return None
    if not isinstance(value, dict):
        raise HubError("التذكير: قيمة غير صحيحة")
    every = value.get("every_hours")
    if type(every) is not int or not 1 <= every <= 168:
        raise HubError("كل كام ساعة: اكتب رقم من 1 لـ 168")
    max_rep = value.get("max_repeats", 5)
    if max_rep in (None, "", 0):
        max_rep = 0
    elif type(max_rep) is not int or not 1 <= max_rep <= 100:
        raise HubError("عدد التكرارات: اكتب رقم من 1 لـ 100 أو 0 لغير محدود")
    sent = value.get("sent_count", 0)
    if type(sent) is not int or not 0 <= sent <= 1000:
        sent = 0
    quiet = value.get("quiet_hours")
    if quiet in (None, ""):
        quiet = None
    elif not isinstance(quiet, str) or not _QUIET_RANGE.fullmatch(quiet.strip()):
        raise HubError("ساعات الهدوء: اكتبها كده 23:00-08:00")
    else:
        quiet = quiet.strip()
    out = {"every_hours": every, "max_repeats": max_rep, "sent_count": sent, "enabled": value.get("enabled", True) is not False}
    if quiet:
        out["quiet_hours"] = quiet
    for k in ("last_sent_at", "snooze_until"):
        v = value.get(k)
        if isinstance(v, str) and _DATE.fullmatch(v.strip()):
            out[k] = v.strip()
    return out


def _choice(value, allowed, label):
    if not isinstance(value, str) or value not in allowed:
        raise HubError(f"{label}: اختيار غير معروف")
    return value


def _days_since(day):
    try:
        return (date.today() - date.fromisoformat(str(day)[:10])).days
    except ValueError:
        return None


# ======================================================================
# الملفات
# ======================================================================
class Store:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.lock = threading.RLock()
        self.by = None                   # اسم الوكيل لو التعديل جاي من الوسيط
        self.here = {}                   # تطبيق الوكيل ومحادثته ومجلده، من الوسيط

    def _path(self, name):
        return os.path.join(self.root, name)

    def _read(self, name):
        """يعيد (المحتوى، بصمة الملف). الملف التالف أو الناقص = خطأ واضح، ولا يُكتب فوقه أبداً."""
        try:
            with open(self._path(name), "rb") as f:
                raw = f.read()
        except FileNotFoundError:
            if name in EMPTY:
                return json.loads(json.dumps(EMPTY[name])), None
            raise HubError(f"الملف {name} مش موجود", 500) from None
        except OSError as e:
            raise HubError(f"مش قادر أفتح {name}: {type(e).__name__}", 500) from None
        try:
            doc = json.loads(raw.decode("utf-8-sig"))
        except (ValueError, UnicodeDecodeError) as e:
            where = f" (سطر {e.lineno})" if isinstance(e, json.JSONDecodeError) else ""
            raise HubError(f"الملف {name} فيه خطأ في الكتابة{where}. مش هعدّل فيه لحد ما يتصلح", 500) from None
        if not isinstance(doc, dict):
            raise HubError(f"الملف {name} شكله غير متوقع", 500)
        return doc, hashlib.sha256(raw).digest()

    def stamp(self):
        """وقت تعديل وحجم كل ملف تظهر بياناته في الصفحة. رخيصة، فتُسأل كل كام ثانية."""
        names = ["tasks.json", *EMPTY]
        try:
            names.append(inbox_name(self))
        except HubError:
            pass
        out = [_today()]
        for name in names:
            try:
                st = os.stat(self._path(name))
                out.append((name, st.st_mtime_ns, st.st_size))
            except OSError:
                out.append(name)
        return out

    def _backup(self, name):
        """آخر نسخة قبل الحفظ (.bak)، ونسخة أول اليوم التي لا تُستبدل."""
        src = self._path(name)
        folder = self._path("backups")
        os.makedirs(os.path.join(folder, _today()), exist_ok=True)
        daily = os.path.join(folder, _today(), name)
        for dst in ([] if os.path.exists(daily) else [daily]) + [os.path.join(folder, name + ".bak")]:
            tmp = f"{dst}.{secrets.token_hex(4)}.tmp"
            shutil.copy2(src, tmp)
            os.replace(tmp, dst)

    def _write(self, name, doc, stamp):
        if name not in WRITABLE:
            raise HubError("ملف للقراءة فقط", 403)
        path = self._path(name)
        tmp = f"{path}.{secrets.token_hex(4)}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
                f.flush()
                os.fsync(f.fileno())
            if stamp is not None:
                self._backup(name)
            for attempt in range(6):
                if (self._read(name)[1] if os.path.exists(path) else None) != stamp:
                    raise _Changed
                try:
                    os.replace(tmp, path)
                    return
                except PermissionError:          # محرر أو برنامج حماية ماسك الملف لحظياً
                    if attempt == 5:
                        raise HubError(f"الملف {name} مفتوح في برنامج تاني. جرّب تاني بعد لحظة", 503) from None
                    time.sleep(0.08)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    @contextmanager
    def _exclusive(self):
        """كاتب واحد في كل لحظة، ولو من برنامجين. Windows يفك القفل وحده لو البرنامج وقع."""
        with self.lock, open(self._path(LOCK_FILE), "ab") as f:
            for _ in range(200):
                try:
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.05)
            else:
                raise HubError("ملفات الهوب مشغولة دلوقتي. جرّب تاني بعد لحظة", 503)
            try:
                yield
            finally:
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)

    def change(self, name, action, fn):
        """يقرأ ويعدّل ويحفظ. fn(doc) تعيد [(id, قبل, بعد), ...]. لو عدّل محرر الملف أثناء ذلك نعيد من أحدث نسخة."""
        with self._exclusive():
            for _ in range(5):
                doc, stamp = self._read(name)
                diff = fn(doc)
                if not diff:
                    return []
                try:
                    self._write(name, doc, stamp)
                except _Changed:
                    continue
                with open(self._path("changes.ndjson"), "a", encoding="utf-8", newline="\n") as f:
                    for item_id, before, after in diff:
                        f.write(json.dumps({"at": _now(), "file": name, "action": action, "id": item_id,
                                            **({"by": self.by} if self.by else {}),
                                            "before": before, "after": after}, ensure_ascii=False) + "\n")
                return diff
        raise HubError("الملف بيتعدّل من برنامج تاني دلوقتي. جرّب تاني بعد لحظة", 409)


def data_dir(chosen=None):
    """--data-dir، ثم ZIZO_HUB_DATA، ثم config.json بجانب البرنامج، ثم ~/ZizoHub.
    الافتراضي خارج AppData عمداً: برامج Microsoft Store ترى نسخة خاصة بها من AppData، فتنقسم البيانات بين التطبيق والوسيط."""
    chosen = chosen or os.environ.get("ZIZO_HUB_DATA")
    if chosen:
        return os.path.abspath(os.path.expanduser(chosen))
    path = os.path.join(PROGRAM_DIR, "config.json")
    try:
        with open(path, encoding="utf-8-sig") as f:
            chosen = json.load(f)["data_dir"]
        return os.path.abspath(os.path.join(PROGRAM_DIR, os.path.expanduser(chosen)))
    except FileNotFoundError:
        return os.path.join(os.path.expanduser("~"), "ZizoHub")
    except (OSError, ValueError, KeyError, TypeError):
        raise HubError(f'الملف {path} فيه خطأ. شكله الصحيح: {{"data_dir": "C:/مجلد/البيانات"}}', 500) from None


def _starter(root):
    def task(n, title):
        return {"id": f"T-{n:02d}", "title": title, "status": "open", "priority": "medium", "evidence": "", "created_at": _now()}
    return {
        "paths.json": {**EMPTY["paths.json"], "projects": [{"id": "P-001", "name": "مجلد بيانات Zizo Hub", "path": root.replace("\\", "/"), "tags": []}]},
        "tasks.json": {"schema_version": 1, "tasks": [task(1, "علّم على الدايرة اللي جنب المهمة دي عشان تقفلها"),
                                                       task(2, "ضيف مجلد مشروعك من تبويب «المسارات والأدوات»")]},
    }


def open_store(root):
    """مجلد جديد أو فاضي: تُنشأ ملفات البداية. مجلد فيه حاجات تانية وبلا tasks.json: يُرفض، ولا نكتب فيه."""
    store = Store(root)
    try:
        os.makedirs(store.root, exist_ok=True)
        files = _starter(store.root)     # tasks.json آخرها، فوجوده يعني أن البداية اكتملت
        if os.path.exists(store._path("tasks.json")):
            return store
        if any(f not in (*files, LOCK_FILE, LOG_FILE) and not f.endswith(".tmp") for f in os.listdir(store.root)):      # tmp: نسخة تانية بتبدأ في نفس اللحظة
            raise HubError(f"المجلد {store.root} مفيهوش tasks.json وفيه ملفات تانية. لو دي بياناتك، هتلاقي آخر نسخة في backups. ولو مكان جديد، اختار مجلد فاضي", 500)
        with store._exclusive():
            for name, doc in files.items():
                if not os.path.exists(store._path(name)):
                    store._write(name, doc, None)
    except OSError as e:
        raise HubError(f"مش قادر أستخدم المجلد {store.root}: {type(e).__name__}", 500) from None
    return store


def _copy(item):
    return json.loads(json.dumps(item, ensure_ascii=False))


def _items(doc, key, name):
    items = doc.get(key)
    if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
        raise HubError(f"الملف {name} ناقصه «{key}»", 500)
    return items


def _pick(items, body, check=True):
    """البند المطلوب، بشرط أن المستخدم كان يرى أحدث نسخة منه."""
    for it in items:
        if it.get("id") == body.get("id"):
            if check and _rev(it) != body.get("rev"):
                raise HubError("البند ده اتعدّل من برّه التطبيق. حدّثت لك الصفحة، راجعه وجرّب تاني", 412)
            return it
    raise HubError("البند مش موجود", 404)


def _next_id(items, prefix, width):
    nums = [int(m.group(1)) for it in items if (m := re.fullmatch(prefix + r"-(\d+)", str(it.get("id"))))]
    return f"{prefix}-{max(nums, default=0) + 1:0{width}d}"


# ======================================================================
# المهام
# ======================================================================
def _created(task):
    day = _DATE.search(str(task.get("reopened_at") or task.get("created_at") or task.get("ref_id") or ""))
    return day.group(0) if day else None


def _sync_counts(store):
    """resume_state.json يقرأه الوكلاء للاستئناف، فنُبقي عدّاده مطابقاً لـ tasks.json."""
    def fn(doc):
        tasks = [t for t in _items(store._read("tasks.json")[0], "tasks", "tasks.json") if not t.get("archived_at")]
        counts = {"total": len(tasks), **{s: sum(t.get("status") == s for t in tasks) for s in ("done", "open", "deferred", "missed")}}
        if doc.get("counts") == counts:
            return []
        before = _copy(doc.get("counts"))
        doc["counts"], doc["last_updated"] = counts, _today()
        return [("counts", before, counts)]
    try:
        store.change("resume_state.json", "sync_counts", fn)
    except HubError:
        pass                    # المهمة نفسها اتحفظت؛ العدّاد يتظبط مع الحفظ التالي


def _set_status(task, status):
    doing, status, was = status == DOING, "open" if status == DOING else status, task.get("status")
    if was != status:
        task["status"] = status
        task["done_at"] = _now() if status == "done" else None
        if status == "open":
            task["reopened_at"] = _now()
        if status == "done":
            task["tested"] = False       # القفل وحده لا يعني أنها اتجرّبت
        else:
            task.pop("tested", None)
    if status == "open" and (not doing or was == "done"):
        task.pop("started_at", None)     # رجعت «لسه مابدأتش»، أو بداية جديدة بعد قفل
    if doing:
        task.setdefault("started_at", _now())
    if doing or status == "done":
        task.pop("waiting_for", None)    # اشتغلنا عليها أو خلصت، فمابقتش مستنية حاجة


def task_state(task):
    """المهام المقفولة قبل 1.3 بلا علامة tested، فتظهر «مش متحدد» ولا نخمّن."""
    if task.get("status") == "open" and task.get("started_at"):
        return "doing"
    if task.get("status") != "done":
        return task.get("status")
    return "tested" if task.get("tested") is True else "untested" if task.get("tested") is False else "done"


def due_days(task):
    """فاضل كام يوم على الميعاد: صفر النهارده، وسالب يعني فات. None لو مالهاش ميعاد، أو خلصت، أو مكتوب غلط باليد."""
    if task.get("status") == "done" or task.get("archived_at") or not task.get("due"):
        return None
    past = _days_since(task["due"])
    return None if past is None else -past


def next_tasks(tasks, blocked=None):
    """المهام اللي ينفع تتبدأ دلوقتي بالترتيب: الأعلى أولوية، وبعدها الأقدم. الشغالة، واللي مستنية حاجة أو واقفة على مهمة تانية (blocked)، بيرجعوا لوحدهم."""
    blocked = blocked or {}
    rank, live = list(PRIORITY), [t for t in tasks if t.get("status") == "open" and not t.get("archived_at")]

    def order(t):
        since = _DATE.search(str(t.get("created_at") or t.get("ref_id") or ""))
        number = re.search(r"\d+", str(t.get("id")))
        return rank.index(t["priority"]) if t.get("priority") in rank else len(rank), since.group(0) if since else "", int(number.group(0)) if number else 0
    live.sort(key=order)
    doing = [t for t in live if task_state(t) == "doing"]
    waiting = [t for t in live if t not in doing and (t.get("waiting_for") or blocked.get(t.get("id")))]
    return [t for t in live if t not in doing and t not in waiting], doing, waiting


def task_items(task, key, live=True):
    items = task.get(key)
    return [x for x in items if isinstance(x, dict) and not (live and x.get("removed_at"))] if isinstance(items, list) else []


def task_progress(task):
    """يُحسب وقت العرض ولا يُحفظ، فلا يختلف أبداً عن عدد البنود."""
    target, steps = task.get("target_count"), task_items(task, "steps")
    if type(target) is int and target > 0:
        done = len(task_items(task, "entries"))
    elif steps:
        target, done = len(steps), sum(bool(x.get("done_at")) for x in steps)
    else:
        return None
    return {"done": done, "target": target, "percent": min(100, done * 100 // target)}


def user_list(doc, key):
    return _items(doc, key, "tasks.json") if key in doc else []


def app_name(value):
    """«claude-code» و«Claude» و«antigravity-client» أسماء لنفس البرامج. الاسم الغريب يفضل زي ما هو."""
    value = str(value or "").strip()
    flat = re.sub(r"[^a-z]", "", value.lower())
    return next((name for name in APPS[:5] if name.split()[0].lower() in flat), value or None)


def task_app(task, inbox_app=None):
    """المهام القديمة مالهاش تطبيق محفوظ، فنعرفه من اللي سجّلها. من غيره مانخمّنش."""
    return task.get("app") or app_name(task.get("created_by")) or (inbox_app if task.get("inbox_id") else None)


def _projects(paths_doc):
    rows = [p for p in paths_doc.get("projects") or [] if isinstance(p, dict) and isinstance(p.get("id"), str)]
    return sorted(rows, key=lambda p: bool(p.get("archived_at")))


def _plain(name):
    """«My_App (Telegram)» و«my app» نفس المشروع."""
    return " ".join(re.sub(r"[_\-]+", " ", re.sub(r"\(.*?\)", " ", norm(name))).split())


def find_project(paths_doc, tasks, value):
    """اسم أو رقم أو مجلد ➔ اللي يتحفظ في المهمة: رقم المشروع من paths.json، أو الاسم نفسه لو مش متسجل هناك."""
    value, found, rows = _text(value, "المشروع", 1000, required=False), None, _projects(paths_doc)
    if _LOCAL_PATH.match(value):
        value = os.path.abspath(value)
        here, inside = os.path.normcase(value), []
        for p in rows:
            root = os.path.normcase(os.path.abspath(p["path"])) if isinstance(p.get("path"), str) else ""
            if root and (here == root or here.startswith(root.rstrip("\\") + "\\")):
                inside.append((len(root), p))
        found = max(inside, key=lambda x: x[0])[1] if inside else None
        value = (os.path.basename(value) or value)[:120]
    elif value:
        tries = (lambda p: p["id"] == value, lambda p: norm(p.get("name")) == norm(value), lambda p: _plain(p.get("name")) == _plain(value))
        found = next((p for same in tries for p in rows if same(p)), None)
    if found:
        return found.get("part_of") or found["id"]
    value = _text(value, "المشروع", 120, required=False)
    return next((t["project"] for t in tasks if isinstance(t.get("project"), str) and _plain(t["project"]) == _plain(value)), value) or None


def project_seqs(tasks):
    """ترقيم عرض مستقل لكل مشروع (1، 2، 3...) بدون لمس أرقام T-xxx الأصلية."""
    buckets = {}
    for t in tasks:
        p = t.get("project")
        if isinstance(p, str) and p:
            buckets.setdefault(p, []).append(t)
    seqs = {}
    for pid, rows in buckets.items():
        def sort_key(t):
            m = re.search(r"\d+", str(t.get("id") or ""))
            return (str(_created(t) or ""), int(m.group(0)) if m else 0, str(t.get("id") or ""))
        for idx, t in enumerate(sorted(rows, key=sort_key), start=1):
            seqs[t.get("id")] = idx
    return seqs


def project_list(paths_doc, tasks):
    """مشاريع paths.json، ومعاها أي اسم مكتوب في مهمة ومش متسجل هناك. places: مجلدات المشروع. الملفات نفسها مابتتنقلش ولا بتتنسخ."""
    used = {t.get("project") for t in tasks if isinstance(t.get("project"), str) and t.get("project")}
    meta_map = paths_doc.get("project_meta") if isinstance(paths_doc.get("project_meta"), dict) else {}
    rows, out = {}, {}
    for p in _projects(paths_doc):
        if not p.get("archived_at") or p["id"] in used:
            rows.setdefault(p["id"], p)
    for key in sorted(rows, key=lambda k: rows[k].get("part_of") in rows):       # الأصل قبل اللي جزء منه
        p = rows[key]
        top = p["part_of"] if p.get("part_of") in out else key
        entry = out.setdefault(top, {"id": key, "name": str(p.get("name") or key), "places": [], "links": [], "prompts": []})
        entry["places"].append(key)
        for field in ("links", "prompts"):
            extra = p.get(field) if isinstance(p.get(field), list) else []
            if extra and not entry[field]:
                entry[field] = list(extra)
    for name in sorted(used - set(rows)):
        out[name] = {"id": name, "name": name, "places": [], "links": [], "prompts": []}
    for pid, entry in out.items():
        m = meta_map.get(pid) if isinstance(meta_map.get(pid), dict) else {}
        for field in ("links", "prompts"):
            if isinstance(m.get(field), list):
                entry[field] = list(m[field])
    return list(out.values())


def project_meta_update(store, body):
    """إضافة أو شيل رابط أو برومبت سريع لمشروع داخل paths.json (يدعم المشاريع المسجلة وغير المسجلة)."""
    pid = _text(body.get("project"), "المشروع", 200)
    kind = _choice(body.get("kind"), ("links", "prompts"), "النوع")
    op = _choice(body.get("op"), ("add", "remove"), "العملية")

    def fn(doc):
        meta = doc.setdefault("project_meta", {})
        entry = meta.setdefault(pid, {"links": [], "prompts": []})
        items = entry.setdefault(kind, [])
        before = _copy(entry)
        if op == "add":
            if kind == "links":
                item = _item_fields("links", {"url": body.get("url"), "label": body.get("label")})
            else:
                item = {"title": _text(body.get("label"), "اسم البرومبت", 120), "text": _text(body.get("text"), "نص البرومبت", 8000)}
            item["id"] = _next_id(items, "PL" if kind == "links" else "PP", 1)
            item["at"] = _now()
            items.append(item)
        else:
            target = _text(body.get("id"), "الرقم", 40)
            new_items = [x for x in items if x.get("id") != target]
            if len(new_items) == len(items):
                raise HubError("البند مش موجود", 404)
            entry[kind] = new_items
        return [(pid, before, _copy(entry))]
    store.change("paths.json", "project_meta_" + op, fn)


def settings_telegram_update(store, body):
    """تعديل الإعدادات غير السرية فقط لـ Telegram والمساعد المحلي (لا يقبل التوكن أبداً)."""
    def fn(doc):
        before = _copy(doc)
        for key in ("telegram_enabled", "assistant_enabled"):
            if key in body:
                doc[key] = _flag(body[key], key)
        if "telegram_chat_id" in body:
            cid = _text(body["telegram_chat_id"], "Chat ID", 60, required=False)
            if cid and not re.fullmatch(r"-?\d{3,20}", cid):
                raise HubError("Chat ID لازم يكون أرقام فقط")
            doc["telegram_chat_id"] = cid
        return [("settings", before, _copy(doc))] if doc != before else []
    store.change("settings.json", "settings_telegram", fn)


def _item_fields(key, value):
    if key == "entries":                 # البند الفاضي = «واحد كمان» في العدّ
        return {"text": _text(value, "البند", 1000, required=False)}
    if key == "notes":
        return {"text": _text(value, "الملاحظة", 4000)}
    if key == "steps":
        return {"text": _text(value, "الفرع", 500)}
    if not isinstance(value, dict):
        raise HubError("الرابط: قيمة غير صحيحة")
    url = _text(value.get("url"), "الرابط", 2000)
    if _LINK_SECRET.match(url):
        raise HubError("الرابط ده جواه اسم مستخدم أو توكن قبل علامة @. شيلهم الأول")
    if not _WEB_LINK.fullmatch(url) and (not _LOCAL_PATH.match(url) or "\n" in url):
        raise HubError("الرابط لازم يبدأ بـ https:// أو يكون مسار كامل زي C:\\Projects\\app")
    return {"url": url, "label": _text(value.get("label"), "اسم الرابط", 200, required=False)}


def _add_items(task, key, values, by):
    if not isinstance(values, list) or not 1 <= len(values) <= 200:
        raise HubError("ابعت من بند واحد لـ 200 بند في المرة")
    items = task_items(task, key, live=False)
    if len(items) != len(task.get(key) or []):       # كتبها حد باليد بشكل تاني: لا نحفظ فوقها
        raise HubError(f"خانة {key} في {task.get('id')} مكتوبة في الملف بشكل غير متوقع. صلّحها الأول", 500)
    seen = {_same(x) for x in task_items(task, key)}
    added = 0
    for value in values:
        item = _item_fields(key, value)
        if _same(item) and _same(item) in seen:
            continue                     # المكرر لا يزوّد العدّ
        seen.add(_same(item))
        items.append({"id": _next_id(items, TASK_ITEMS[key], 1), **item, "at": _now(), **({"by": by} if by else {})})
        added += 1
    if not added:
        raise HubError("ده متضاف قبل كده", 409)
    if len(items) > MAX_ITEMS:
        raise HubError(f"المهمة الواحدة بتاخد {MAX_ITEMS} بند بالكتير")
    task[key] = items


def _same(item):
    return str(item.get("url") or item.get("text") or "").strip().casefold()


def _mark_item(task, ref, removed):
    """الشيل يخفي البند ويخرجه من العدّ، ويمكن ترجيعه."""
    key = _choice(ref.get("list") if isinstance(ref, dict) else None, TASK_ITEMS, "البند")
    item = next((x for x in task_items(task, key, live=False) if x.get("id") == ref.get("id")), None)
    if item is None:
        raise HubError("البند مش موجود", 404)
    if removed:
        item["removed_at"] = _now()
    else:
        item.pop("removed_at", None)


def _mark_steps(task, ids, mark):
    if not isinstance(ids, list) or not ids:
        raise HubError("حدّد أرقام الفروع")
    steps = {x.get("id"): x for x in task_items(task, "steps")}
    for i in ids:
        if not isinstance(i, str) or i not in steps:
            raise HubError(f"الفرع {i} مش موجود في {task.get('id')}. الموجود: {'، '.join(map(str, steps)) or 'لا شيء'}", 404)
        if mark != "done":
            steps[i].pop("done_at", None)
        if mark == "open":
            steps[i].pop("started_at", None)
        else:
            steps[i].setdefault("done_at" if mark == "done" else "started_at", _now())
    if mark == "start":                  # فرع بدأ = المهمة نفسها بدأت
        if task.get("status") == "done":
            raise HubError(f"{task.get('id')} مقفولة. رجّعها مفتوحة الأول", 409)
        _set_status(task, DOING)


def _flag(value, label):
    if type(value) is not bool:
        raise HubError(f"{label}: قيمة غير صحيحة")
    return value


def _task_fields(store, doc, task, body):
    """الحقول الاختيارية، مشتركة بين الإضافة والتعديل. الفاضي منها لا يُكتب في الملف."""
    new = {}
    if "project" in body:
        new["project"] = find_project(store._read("paths.json")[0], _items(doc, "tasks", "tasks.json"), body["project"]) if body["project"] else None
    if "app" in body:
        new["app"] = app_name(_text(body["app"], "التطبيق", 60, required=False))
    for field, (label, limit) in CHAT.items():
        if field in body:
            new[field] = " ".join(_text(body[field], label, limit, required=False).split()) or None
    if "pinned" in body:
        new["pinned"] = _flag(body["pinned"], "التثبيت") or None
    if "archived" in body:               # الأرشفة بتخفيها من القوايم والعدّ، ومكانها في الملف زي ما هو
        new["archived_at"] = (task.get("archived_at") or _now()) if _flag(body["archived"], "الأرشفة") else None
        if not body["archived"]:
            new["merged_into"] = None    # رجعت لوحدها، وعلاقاتها بترجعلها
    for field, key in TASK_LISTS.items():
        if field in body:
            value = body[field] or None
            found = next((x for x in user_list(doc, key) if value and x.get("id") == value), None)
            if value and (not found or (found.get("archived_at") and task.get(field) != value)):
                raise HubError("القسم أو النوع ده مش موجود في القايمة")
            new[field] = value
    if "due" in body:
        new["due"] = _due(body["due"])
    if "due_time" in body:
        new["due_time"] = _due_time(body["due_time"])
    if "remind" in body:
        new["remind"] = _remind_obj(body["remind"])
    if "waiting_for" in body:
        new["waiting_for"] = " ".join(_text(body["waiting_for"], "مستنية إيه", 300, required=False).split()) or None
    if "target_count" in body:
        new["target_count"] = _number(body["target_count"], "الهدف", MAX_ITEMS)
    for field, value in new.items():
        if value is None:
            task.pop(field, None)
        else:
            task[field] = value
    for key in TASK_ITEMS:
        if "add_" + key in body:
            _add_items(task, key, body["add_" + key], store.by)
    for field, mark in STEP_MARKS.items():
        if field in body:
            _mark_steps(task, body[field], mark)
    if "remove_item" in body:
        _mark_item(task, body["remove_item"], True)
    if "restore_item" in body:
        _mark_item(task, body["restore_item"], False)


STEP_MARKS = {"done_steps": "done", "reopen_steps": "open", "start_steps": "start"}
ITEM_KEYS = {*("add_" + k for k in TASK_ITEMS), *STEP_MARKS, "remove_item", "restore_item"}


def task_add(store, body, idea=None):
    title = _text(body.get("title"), "المهمة", 500)
    priority = _choice(body.get("priority", "medium"), PRIORITY, "الأولوية")
    doing = _choice(body.get("status", "open"), ("open", DOING), "الحالة") == DOING

    def fn(doc):
        tasks = _items(doc, "tasks", "tasks.json")
        if idea and (same := next((t for t in tasks if t.get("idea_id") == idea), None)):
            made.append(same["id"])          # ضغطتين ورا بعض، أو البرنامج وقف بين الملفين: نفس المهمة، مش واحدة تانية
            return []
        task = {"id": _next_id(tasks, "T", 2), "title": title, "status": "open", "priority": priority, "evidence": "", "created_at": _now(),
                **({"started_at": _now()} if doing else {}), **({"created_by": store.by} if store.by else {"app": APPS[-1]})}
        if idea:
            task["idea_id"] = idea
        _task_fields(store, doc, task, body)
        tasks.append(task)
        doc["updated_at"] = _now()
        return [(task["id"], None, _copy(task))]
    made = []
    diff = store.change("tasks.json", "task_add", fn)
    _sync_counts(store)
    return diff[0][2] if diff else {"id": made[-1]}


def task_update(store, body):
    only_items = set(body) & ITEM_KEYS and set(body) <= ITEM_KEYS | {"id", "rev"}

    def fn(doc):
        # إضافة بند أو ملاحظة لا تكتب فوق كلام حد، فلا ترفضها لأن وكيلاً عدّل المهمة قبلها بلحظة
        task = _pick(_items(doc, "tasks", "tasks.json"), body, check=not only_items)
        before = _copy(task)
        if "title" in body:
            task["title"] = _text(body["title"], "المهمة", 500)
        if "priority" in body:
            task["priority"] = _choice(body["priority"], PRIORITY, "الأولوية")
        if "evidence" in body:
            task["evidence"] = _text(body["evidence"], "الدليل", 4000, required=False)
        if "status" in body:
            _set_status(task, _choice(body["status"], (*TASK_STATUS, DOING), "الحالة"))
        if "tested" in body:
            if type(body["tested"]) is not bool:
                raise HubError("اتجرّبت ولا لأ: قيمة غير صحيحة")
            if task.get("status") != "done":
                raise HubError("علّم المهمة «خالص» الأول، وبعدها حدّد اتجرّبت ولا لأ")
            task["tested"] = body["tested"]
        _task_fields(store, doc, task, body)
        if task == before:
            return []
        doc["updated_at"] = task["updated_at"] = _now()
        return [(task["id"], before, _copy(task))]
    diff = store.change("tasks.json", "task_update", fn)
    _sync_counts(store)
    return diff[0][2] if diff else None


def fill_hours(store):
    """تواريخ محفوظة باليوم فقط (قبل 1.4، أو من محرر لسه مشغّل وسيط قديم): الساعة الحقيقية من changes.ndjson. اللي مالهاش سجل تفضل زي ما هي."""
    day_only = [(t.get("id"), k) for t in _items(store._read("tasks.json")[0], "tasks", "tasks.json") for k in ("created_at", "done_at") if len(str(t.get(k) or "")) == 10]
    if not day_only:
        return
    seen = {}
    try:
        with open(store._path("changes.ndjson"), encoding="utf-8") as f:
            for line in f:
                try:
                    x = json.loads(line)
                    before, after = x.get("before") or {}, x.get("after") or {}
                    if x["file"] == "tasks.json" and x["action"] == "task_add":
                        seen.setdefault((x["id"], "created_at"), x["at"])
                    if x["file"] == "tasks.json" and after.get("status") == "done" != before.get("status"):
                        seen[x["id"], "done_at"] = x["at"]      # آخر قفل
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
    except OSError:
        return

    def fn(doc):
        diff = []
        for t in _items(doc, "tasks", "tasks.json"):
            new = {k: at for k in ("created_at", "done_at") if len(str(t.get(k) or "")) == 10 and str(at := seen.get((t.get("id"), k)) or "").startswith(t[k] + " ")}
            if new:
                before = _copy(t)
                t.update(new)
                diff.append((t["id"], before, _copy(t)))
        return diff
    if any(key in seen for key in day_only):
        store.change("tasks.json", "fill_hours", fn)


def _list_name(items, body, me=None):
    name = _text(body.get("name"), "الاسم", 60)
    same = next((x for x in items if x is not me and str(x.get("name")).strip().casefold() == name.casefold()), None)
    if same:
        raise HubError(f"«{same['name']}» موجود قبل كده" + (" في الأرشيف" if same.get("archived_at") else ""), 409)
    return name


def list_add(store, body):
    key = _choice(body.get("list"), LISTS, "القايمة")

    def fn(doc):
        doc.setdefault(key, [])
        items = user_list(doc, key)
        item = {"id": _next_id(items, LISTS[key], 2), "name": _list_name(items, body), "created_at": _now()}
        items.append(item)
        return [(item["id"], None, _copy(item))]
    return store.change("tasks.json", key + "_add", fn)[0][2]


def _list_change(action, apply):
    def run(store, body):
        key = _choice(body.get("list"), LISTS, "القايمة")

        def fn(doc):
            items = user_list(doc, key)
            item = _pick(items, body)
            before = _copy(item)
            apply(items, item, body)
            return [(item["id"], before, _copy(item))] if item != before else []
        store.change("tasks.json", f"{key}_{action}", fn)
    return run


def inbox_name(store):
    name = store._read("settings.json")[0].get("inbox", INBOX_FILE)
    if not isinstance(name, str) or not name.strip(" .") or re.search(r'[\\/:*?"<>|]', name):
        raise HubError("settings.json: قيمة inbox لازم تكون اسم ملف بس", 500)
    return name


def inbox_app(store):
    """اسم التطبيق اللي بيكتب في الوارد، من settings.json: {"inbox_app": "Telegram"}. اختياري."""
    try:
        value = store._read("settings.json")[0].get("inbox_app")
    except HubError:
        return None
    return app_name(value) if isinstance(value, str) else None


def inbox_tasks(store, tasks_doc):
    """مهام كتبها برنامج خارجي في ملف الوارد ولم تُضم بعد. الملف نفسه للقراءة فقط هنا."""
    name = inbox_name(store)
    try:
        with open(store._path(name), encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as e:
        raise HubError(f"مش قادر أقرا {name}: {type(e).__name__}", 500) from None
    known = set(_INBOX_ID.findall(json.dumps(tasks_doc, ensure_ascii=False)))      # يشمل ما ضمّه محرر بيده
    found = []
    for line in lines:
        m = _INBOX_LINE.match(line)
        if m and m.group(4) not in known:
            known.add(m.group(4))
            found.append({"id": m.group(4), "text": m.group(2), "date": m.group(3), "checked": m.group(1) != " "})
    return found


def inbox_merge(store, body):
    wanted = body.get("ids")
    if not isinstance(wanted, list) or not wanted or not all(isinstance(x, str) for x in wanted):
        raise HubError("مفيش مهام للضم")

    app = inbox_app(store)

    def fn(doc):
        tasks = _items(doc, "tasks", "tasks.json")
        diff = []
        for v in inbox_tasks(store, doc):
            if v["id"] in wanted:
                task = {"id": _next_id(tasks, "T", 2), "title": v["text"][:500], "status": "done" if v["checked"] else "open", "priority": "medium",
                        "evidence": v["text"] if len(v["text"]) > 500 else "", "inbox_id": v["id"], "created_at": v["date"] or _now(), **({"app": app} if app else {})}
                if v["checked"]:
                    task.update(done_at=_now(), tested=False)
                tasks.append(task)
                diff.append((task["id"], None, _copy(task)))
        if not diff:
            raise HubError("المهمة دي متضافة قبل كده", 409)
        doc["updated_at"] = _now()
        return diff
    store.change("tasks.json", "inbox_merge", fn)
    _sync_counts(store)


# ======================================================================
# الذاكرة والقرارات: معلّق ➔ معتمد ➔ مؤرشف، ولا حذف
# ======================================================================
def _note_hash(n):
    return hashlib.sha256(json.dumps([n.get("category"), n.get("text"), n.get("source")], ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def note_status(n):
    """الاعتماد يُحسب فقط لو تم بزر «اعتمد» على هذا النص بالضبط. من كتب approved في الملف بيده يظل معلّقاً."""
    if n.get("status") == "archived":
        return "archived"
    return "approved" if n.get("status") == "approved" and n.get("approved_hash") == _note_hash(n) else "pending"


def _approve(n, body):
    if n.get("source") not in TRUSTED and body.get("confirm_untrusted") is not True:
        raise HubError("الملاحظة دي مش من كلامك المباشر. راجعها وأكّد الاعتماد", 409)
    n.update(status="approved", approved_at=_now(), approved_hash=_note_hash(n))


def _note_fields(body):
    return {"category": _choice(body.get("category"), CATEGORIES, "الفئة"), "text": _text(body.get("text"), "الملاحظة", 4000),
            "source": _choice(body.get("source"), SOURCES, "المصدر")}


def _new_note(notes, body):
    note = {"id": _next_id(notes, "M", 3), **_note_fields(body), "status": "pending", "created_at": _now(),
            "approved_at": None, "archived_at": None, "replaced_by": None}
    if body.get("approve") is True:
        _approve(note, body)
    notes.append(note)
    return note


def _live_note(notes, body):
    note = _pick(notes, body)
    if note.get("status") == "archived":
        raise HubError("الملاحظة مؤرشفة. رجّعها الأول", 409)
    return note


def note_add(store, body):
    store.change("memory_notes.json", "note_add", lambda doc: [
        ((n := _new_note(_items(doc, "notes", "memory_notes.json"), body))["id"], None, _copy(n))])


def note_propose(store, body, by):
    """المدخل الوحيد للوكلاء من الوسيط: معلّقة دائماً. المصدر ثابت هنا ولا يُؤخذ من الطلب."""
    def fn(doc):
        note = _new_note(_items(doc, "notes", "memory_notes.json"),
                         {"category": body.get("category"), "text": body.get("text"), "source": "agent_proposed"})
        note.update(proposed_by=by, reason=_text(body.get("note"), "السبب", 1000, required=False))
        return [(note["id"], None, _copy(note))]
    return store.change("memory_notes.json", "note_propose", fn)[0][2]


def note_update(store, body):
    def fn(doc):
        note = _live_note(_items(doc, "notes", "memory_notes.json"), body)
        before = _copy(note)
        note.update(_note_fields(body), updated_at=_now())
        if body.get("approve") is True:
            _approve(note, body)
        else:
            note.update(status="pending", approved_at=None)
        return [(note["id"], before, _copy(note))]
    store.change("memory_notes.json", "note_update", fn)


def note_approve(store, body):
    def fn(doc):
        note = _live_note(_items(doc, "notes", "memory_notes.json"), body)
        before = _copy(note)
        _approve(note, body)
        return [(note["id"], before, _copy(note))]
    store.change("memory_notes.json", "note_approve", fn)


def note_archive(store, body):
    """أرشفة، أو استبدال: لو جاء نص بديل تُنشأ ملاحظة جديدة ويشير القديم إليها في نفس الحفظ."""
    def fn(doc):
        notes = _items(doc, "notes", "memory_notes.json")
        old = _live_note(notes, body)
        before = _copy(old)
        diff = []
        if "text" in body:
            new = _new_note(notes, body)
            new["replaces"] = old["id"]
            old["replaced_by"] = new["id"]
            diff.append((new["id"], None, _copy(new)))
        old.update(status="archived", archived_at=_now())
        return diff + [(old["id"], before, _copy(old))]
    store.change("memory_notes.json", "note_replace" if "text" in body else "note_archive", fn)


def note_restore(store, body):
    def fn(doc):
        note = _pick(_items(doc, "notes", "memory_notes.json"), body)
        if note.get("status") != "archived":
            return []
        before = _copy(note)
        note.update(status="pending", approved_at=None, archived_at=None, replaced_by=None)
        return [(note["id"], before, _copy(note))]
    store.change("memory_notes.json", "note_restore", fn)


def memory_markdown(notes):
    """المعتمد فقط، جاهز للصق عند أي وكيل."""
    out = ["# الذاكرة المعتمدة (Zizo Hub)", f"> بتاريخ {_today()} · كل سطر اعتمده صاحب الجهاز بنفسه.", ""]
    ok = [n for n in notes if note_status(n) == "approved"]
    for key, label in CATEGORIES.items():
        rows = [n for n in ok if n.get("category") == key]
        if rows:
            out += [f"## {label}"] + ["- " + str(n["text"]).replace("\n", "\n  ") + f" ({n['id']})" for n in rows] + [""]
    return "\n".join(out).strip() + "\n" if ok else ""


# ======================================================================
# الأفكار: حاجات لسه مابقتش مهام. الوكيل يقترح بس، والتحويل لمهمة من التطبيق
# ======================================================================
def idea_state(x):
    return "task" if x.get("task_id") else "archived" if x.get("archived_at") else "open"


def _idea_fields(store, body):
    section = body.get("section") or None
    if section and not any(s.get("id") == section for s in user_list(store._read("tasks.json")[0], "sections")):
        raise HubError("القسم ده مش موجود في القايمة")
    return {"title": _text(body.get("title"), "الفكرة", 500), "note": _text(body.get("note"), "التفاصيل", 4000, required=False), "section": section}


def _live_idea(items, body):
    x = _pick(items, body)
    if idea_state(x) != "open":
        raise HubError(f"الفكرة دي بقت مهمة {x['task_id']}" if x.get("task_id") else "الفكرة في الأرشيف. رجّعها الأول", 409)
    return x


def idea_add(store, body):
    fields = _idea_fields(store, body)

    def fn(doc):
        items = _items(doc, "ideas", "ideas.json")
        same = next((x for x in items if idea_state(x) == "open" and norm(x.get("title")).split() == norm(fields["title"]).split()), None)
        if same:
            raise HubError(f"الفكرة دي موجودة قبل كده برقم {same.get('id')}", 409)
        items.append({"id": _next_id(items, "I", 3), **{k: v for k, v in fields.items() if v}, "created_at": _now(), **({"created_by": store.by} if store.by else {})})
        return [(items[-1]["id"], None, _copy(items[-1]))]
    return store.change("ideas.json", "idea_add", fn)[0][2]


def idea_update(store, body):
    fields = _idea_fields(store, body)

    def fn(doc):
        x = _live_idea(_items(doc, "ideas", "ideas.json"), body)
        before = _copy(x)
        for key, value in fields.items():
            if value:
                x[key] = value
            else:
                x.pop(key, None)
        return [(x["id"], before, _copy(x))] if x != before else []
    store.change("ideas.json", "idea_update", fn)


def _idea_archive(archived):
    def run(store, body):
        def fn(doc):
            items = _items(doc, "ideas", "ideas.json")
            x = _live_idea(items, body) if archived else _pick(items, body)
            if bool(x.get("archived_at")) == archived:
                return []
            before = _copy(x)
            if archived:
                x["archived_at"] = _now()
            else:
                x.pop("archived_at")
                x.pop("merged_into", None)
            return [(x["id"], before, _copy(x))]
        store.change("ideas.json", "idea_archive" if archived else "idea_restore", fn)
    return run


def idea_to_task(store, body):
    """المهمة تتعمل الأول، وبعدها الفكرة تشاور عليها. لو وقفنا في النص، الضغطة الجاية تكمّل على نفس المهمة."""
    x = _live_idea(_items(store._read("ideas.json")[0], "ideas", "ideas.json"), body)
    sections = {s.get("id") for s in user_list(store._read("tasks.json")[0], "sections") if not s.get("archived_at")}
    task = task_add(store, {"title": x["title"], **({"add_notes": [x["note"]]} if x.get("note") else {}),
                            **({"section": x["section"]} if x.get("section") in sections else {})}, idea=x["id"])

    def fn(doc):
        it = _pick(_items(doc, "ideas", "ideas.json"), {"id": x["id"]}, check=False)
        before = _copy(it)
        it.update(task_id=task["id"], converted_at=_now())
        return [(it["id"], before, _copy(it))]
    store.change("ideas.json", "idea_to_task", fn)


# ======================================================================
# الوصفات
# ======================================================================
def _recipe_fields(body):
    steps = body.get("steps")
    if not isinstance(steps, list) or len(steps) > 60:
        raise HubError("الخطوات: قيمة غير صحيحة")
    steps = [s for s in (_text(x, "الخطوة", 2000, required=False) for x in steps) if s]
    if not steps:
        raise HubError("اكتب خطوة واحدة على الأقل")
    return {"title": _text(body.get("title"), "اسم الوصفة", 200),
            "category": _text(body.get("category"), "التصنيف", 60, required=False) or "عام",
            "when_to_use": _text(body.get("when_to_use"), "متى تُستخدم", 1000, required=False), "steps": steps}


def recipe_add(store, body):
    def fn(doc):
        items = _items(doc, "recipes", "recipes.json")
        r = {"id": _next_id(items, "R", 3), **_recipe_fields(body), "last_verified": _now() if body.get("verified") is True else None,
             "created_at": _now(), "archived_at": None}
        items.append(r)
        return [(r["id"], None, _copy(r))]
    return store.change("recipes.json", "recipe_add", fn)[0][2]


def _recipe_change(action, apply, key="recipes"):
    def run(store, body):
        def fn(doc):
            r = _pick(_items(doc, key, key + ".json"), body)
            before = _copy(r)
            apply(r, body)
            return [(r["id"], before, _copy(r))] if r != before else []
        store.change(key + ".json", action, fn)
    return run


# ======================================================================
# البرومبتات: نص واحد يتنسخ زي ما هو، متصنّف بالمزود والبورت
# ======================================================================
def _prompt_fields(body):
    tags = body.get("tags") or []
    if not isinstance(tags, list) or len(tags) > 20:
        raise HubError("الوسوم: قيمة غير صحيحة")
    tags = [t for t in (_text(x, "الوسم", 40, required=False) for x in tags) if t]
    return {"title": _text(body.get("title"), "اسم البرومبت", 200), "text": _text(body.get("text"), "نص البرومبت", 20000),
            "provider": _text(body.get("provider"), "المزود", 60, required=False) or "عام",
            "port": _number(body.get("port"), "البورت", 65535),
            "tags": list(dict.fromkeys(tags)), "note": _text(body.get("note"), "الملاحظة", 1000, required=False)}


def prompt_add(store, body):
    def fn(doc):
        items = _items(doc, "prompts", "prompts.json")
        p = {"id": _next_id(items, "PR", 3), **_prompt_fields(body), "created_at": _now(), "archived_at": None}
        items.append(p)
        return [(p["id"], None, _copy(p))]
    return store.change("prompts.json", "prompt_add", fn)[0][2]


# ======================================================================
# المسارات: إضافة وأرشفة من التطبيق فقط. الوسيط يقرأها ولا يضيف إليها
# ======================================================================
def _all_paths(doc):
    return [it for group in PATH_GROUPS for it in doc.get(group) or [] if isinstance(it, dict)]


def path_add(store, body):
    path = _text(body.get("path"), "المسار", 1000).strip('"')         # «Copy as path» في Windows يضيف علامتي تنصيص
    if not _LOCAL_PATH.match(path):
        raise HubError("اكتب المسار كامل، زي C:\\Projects\\app")
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise HubError("المسار ده مش موجود على الجهاز")
    tags = [t for t in (_text(x, "الوسم", 40, required=False) for x in _text(body.get("tags"), "الوسوم", 300, required=False).split(",")) if t]

    def fn(doc):
        known = _all_paths(doc)
        same = next((it for it in known if isinstance(it.get("path"), str) and os.path.normcase(os.path.abspath(it["path"])) == os.path.normcase(path)), None)
        if same:
            raise HubError(f"المسار ده موجود قبل كده باسم «{same.get('name')}»" + (" في الأرشيف" if same.get("archived_at") else ""), 409)
        item = {"id": _next_id(known, "P", 3), "name": _text(body.get("name"), "الاسم", 200, required=False) or os.path.basename(path) or path,
                "path": path.replace("\\", "/"), "tags": tags, "created_at": _now()}
        doc.setdefault("projects", [])
        _items(doc, "projects", "paths.json").append(item)
        return [(item["id"], None, _copy(item))]
    store.change("paths.json", "path_add", fn)


def _path_archive(archived):
    def run(store, body):
        def fn(doc):
            it = _pick(_all_paths(doc), body)
            before = _copy(it)
            it["archived_at"] = _now() if archived else None
            return [(it["id"], before, _copy(it))]
        store.change("paths.json", "path_archive" if archived else "path_restore", fn)
    return run


# ======================================================================
# العلاقات: ربط بين أي بندين. محفوظة مرة واحدة في relations.json، فبتظهر من الناحيتين لوحدها، والبنود نفسها مابتتغيرش
# ======================================================================
KINDS = {"T": ("tasks.json", "tasks", "مهمة"), "I": ("ideas.json", "ideas", "فكرة"), "M": ("memory_notes.json", "notes", "قرار"),
         "R": ("recipes.json", "recipes", "وصفة"), "PR": ("prompts.json", "prompts", "برومبت")}
RELATIONS = {"blocked_by": ("واقفة على", "موقّفة"), "came_from": ("جت من", "طلع منها"), "solved_by": ("اتحلت بـ", "حلّت"), "related": ("مرتبطة بـ", "مرتبطة بـ")}
MERGED = {"merged_into": ("اتدمجت في", "اتدمجت فيها")}       # بتتحسب من البند نفسه، ومابتتسجلش بالإيد
_IDEA_LABEL = {"open": "فكرة", "task": "بقت مهمة"}
_NOTE_LABEL = {"pending": "معلّقة", "approved": "معتمدة"}


def relation_items(docs):
    """كل البنود اللي ينفع تتربط: الرقم ➔ نوعه واسمه وحالته. settled: مابقاش يوقّف حد (المهمة خلصت، أو القرار اتعتمد، أو البند في الأرشيف)."""
    out = {}
    for prefix, (_, key, kind) in KINDS.items():
        for x in docs.get(key) or []:
            i = x.get("id")
            if not isinstance(i, str) or not re.fullmatch(prefix + r"-\d+", i) or i in out:
                continue
            state = task_state(x) if key == "tasks" else idea_state(x) if key == "ideas" else note_status(x) if key == "notes" else "open"
            archived = bool(x.get("archived_at")) or state == "archived"
            label = "في الأرشيف" if archived else (TASK_STATE if key == "tasks" else _IDEA_LABEL if key == "ideas" else _NOTE_LABEL if key == "notes" else {}).get(state)
            into = x.get("merged_into")
            out[i] = {"id": i, "kind": kind, "title": _short(x.get("title") or x.get("text") or "", 160), "state": state, "label": label, "archived": archived,
                      "settled": archived or (state not in ("open", "doing", "deferred", "missed") if key == "tasks" else state == "approved" if key == "notes" else True),
                      "into": into if archived and isinstance(into, str) else None, "born": x.get("idea_id") if key == "tasks" else None, "became": x.get("task_id") if key == "ideas" else None}
    return out


def _survivor(items, i):
    """البند المدموج علاقاته بتروح للي اندمج فيه، من غير ما نكتب فوقها. فلو رجع من الأرشيف بترجعله."""
    seen = set()
    while i not in seen and (into := (items.get(i) or {}).get("into")) in items:
        seen.add(i)
        i = into
    return i


def live_relations(doc, items):
    """العلاقات الظاهرة: المتسجلة، ومعاها اللي البيانات بتقوله أصلاً (مهمة طلعت من فكرة، أو بند اندمج في بند). اللي طرفها مش موجود مابتظهرش."""
    rows = [r for r in _items(doc, "relations", "relations.json") if not r.get("removed_at") and r.get("kind") in RELATIONS and isinstance(r.get("from"), str) and isinstance(r.get("to"), str)]
    rows += [{"kind": "came_from", "from": x["id"], "to": x["born"]} for x in items.values() if x["born"]]
    rows += [{"kind": "came_from", "from": x["became"], "to": x["id"]} for x in items.values() if x["became"]]
    out, seen = [], set()
    for r in rows:
        a, b = _survivor(items, r.get("from")), _survivor(items, r.get("to"))
        pair = (r["kind"], *(sorted((str(a), str(b))) if r["kind"] == "related" else (a, b)))
        if a in items and b in items and a != b and pair not in seen:
            seen.add(pair)
            out.append({**{k: r[k] for k in ("id", "kind", "at", "by") if r.get(k)}, "from": a, "to": b, **({} if r.get("id") else {"auto": True})})
    return out + [{"kind": "merged_into", "from": x["id"], "to": x["into"], "auto": True} for x in items.values() if x["into"] in items]


def blockers(relations, items):
    """المهمة ➔ اللي لسه موقّفها. بتتحسب كل مرة، فأول ما المهمة التانية تخلص دي بتبقى جاهزة لوحدها."""
    out = {}
    for r in relations:
        if r["kind"] == "blocked_by" and not items[r["to"]]["settled"]:
            out.setdefault(r["from"], []).append(r["to"])
    return out


def relation_view(store):
    """(البنود، العلاقات، مين واقف على مين). أي ملف تالف = خطأ واضح، وإلا next_task يبدأ مهمة واقفة وهو مش عارف."""
    items = relation_items({key: _items(store._read(name)[0], key, name) for name, key, _ in KINDS.values()})
    relations = live_relations(store._read("relations.json")[0], items)
    return items, relations, blockers(relations, items)


def relations_of(i, relations, items):
    """علاقات بند واحد من ناحيته هو: [(الكلام، البند التاني، العلاقة)]"""
    words = {**RELATIONS, **MERGED}
    return [(words[r["kind"]][r["to"] == i], items[r["from"] if r["to"] == i else r["to"]], r) for r in relations if i in (r["from"], r["to"])]


def _relation_line(label, x):
    return f"{label}: {x['id']} · {x['title']}" + (f" ({x['label']})" if x["label"] else "")


def _two_items(items, a, b):
    for i in (a, b):
        if not isinstance(i, str) or i not in items:
            raise HubError(f"{i if isinstance(i, str) else 'البند'} مش موجود", 404)
        if items[i]["archived"]:
            raise HubError(f"{i} في الأرشيف. رجّعه الأول", 409)
    if a == b:
        raise HubError("ماينفعش تربط البند بنفسه")


def relation_add(store, body):
    kind, a, b = _choice(body.get("kind"), RELATIONS, "نوع العلاقة"), body.get("from"), body.get("to")

    def fn(doc):
        items, relations, _ = relation_view(store)
        _two_items(items, a, b)
        if kind == "blocked_by":
            if items[a]["kind"] != "مهمة" or items[b]["kind"] not in ("مهمة", "قرار"):
                raise HubError("«واقفة على» بتبقى من مهمة لمهمة تانية، أو لقرار مستني اعتمادك")
            ahead, seen = [b], set()             # أ واقفة على ب، وب واقفة على أ: الاتنين مش هيبدأوا أبداً
            while ahead:
                i = ahead.pop()
                if i == a:
                    raise HubError(f"{b} نفسها واقفة على {a}، فالاتنين هيستنوا بعض", 409)
                if i not in seen:
                    seen.add(i)
                    ahead += [r["to"] for r in relations if r["kind"] == "blocked_by" and r["from"] == i]
        if any(r["kind"] == kind and {r["from"], r["to"]} == {a, b} for r in relations):
            raise HubError("العلاقة دي متسجلة قبل كده", 409)
        rows = _items(doc, "relations", "relations.json")
        row = {"id": _next_id(rows, "L", 1), "from": a, "to": b, "kind": kind, "at": _now(), **({"by": store.by} if store.by else {})}
        rows.append(row)
        return [(row["id"], None, _copy(row))]
    return store.change("relations.json", "relation_add", fn)[0][2]


def relation_unlink(store, body):
    """بتختفي من القدام وتفضل في الملف. الوكيل يشيل اللي وكيل عمله بس، وربط المالك يشيله المالك."""
    def fn(doc):
        row = next((r for r in _items(doc, "relations", "relations.json") if r.get("id") == body.get("id") and not r.get("removed_at")), None)
        if row is None:
            raise HubError("العلاقة مش موجودة", 404)
        if store.by and not row.get("by"):
            raise HubError("العلاقة دي المالك عملها، فهو اللي يشيلها من التطبيق", 403)
        before = _copy(row)
        row["removed_at"] = _now()
        return [(row["id"], before, _copy(row))]
    store.change("relations.json", "relation_unlink", fn)


# ======================================================================
# الاقتراحات: suggest.py يقارن الكلمات، وهنا القرار. المرفوض مايرجعش أبداً
# ======================================================================
SUGGEST_LIMIT = 15             # من كل نوع. اللي بعدهم بيظهروا لما دول يتبتّ فيهم
DECISIONS = ("dismissed", "later", "open")


def _pair(a, b):
    return "|".join(sorted((str(a), str(b))))


def suggestions(store, body=None):
    """المهام والأفكار المتشابهة، واللي اتذكرت جوه كلام بعض. بتتحسب لما تتطلب بس. اللي متربط، أو اتربط واتفك، أو اترفض: مابيظهرش."""
    import suggest
    items, relations, _ = relation_view(store)
    doc = store._read("relations.json")[0]
    said = {d.get("id"): d.get("state") for d in _items(doc, "decisions", "relations.json")} if "decisions" in doc else {}
    skip = {k for k, state in said.items() if state == "dismissed"} | {_pair(r["from"], r["to"]) for r in relations}
    skip |= {_pair(r.get("from"), r.get("to")) for r in _items(doc, "relations", "relations.json")}
    docs, written = [], {}
    for key in ("tasks", "ideas"):
        for x in _items(store._read(key + ".json")[0], key, key + ".json"):
            it = items.get(x.get("id"))
            if it and not it["archived"] and it["state"] != "task":
                body_text = [x.get("title"), x.get("note"), x.get("evidence"), x.get("waiting_for"), *(y.get("text") for k in ("steps", "notes") for y in task_items(x, k))]
                written[it["id"]] = {norm(w): w for w in re.findall(r"(?:[^\W_]|[\u064b-\u0652\u0640])+", str(x.get("title") or ""))}
                docs.append({"id": it["id"], "title": norm(x.get("title") or ""), "body": "\n".join(str(t) for t in body_text if t), "live": it["state"] in ("open", "doing", "deferred", "missed")})
    found = [p for p in suggest.pairs(docs, [i for i, x in items.items() if not x["archived"]]) if _pair(p["a"], p["b"]) not in skip]
    for p in found:                              # المقارنة بالكلام بعد التوحيد، والعرض زي ما اتكتب: «مراجعة» مش «مراجعه»
        p["words"] = [written[p["a"]].get(w, w) for w in p["words"]]
    later = [p for p in found if said.get(_pair(p["a"], p["b"])) == "later"]
    now = [p for p in found if p not in later]
    shown = [p for why in ("duplicate", "similar", "mention") for p in [x for x in now if x["why"] == why][:SUGGEST_LIMIT]]
    return {"items": shown, "later": later, "more": len(now) - len(shown)}


def suggest_decide(store, body):
    a, b, state = body.get("a"), body.get("b"), _choice(body.get("state"), DECISIONS, "القرار")

    def fn(doc):
        _two_items(relation_view(store)[0], a, b)
        doc.setdefault("decisions", [])
        rows = _items(doc, "decisions", "relations.json")
        row = next((d for d in rows if d.get("id") == _pair(a, b)), None)
        before = _copy(row)
        if row is None:
            rows.append(row := {"id": _pair(a, b)})
        if row.get("state") == state:
            return []
        row.update(state=state, at=_now())
        return [(row["id"], before, _copy(row))]
    store.change("relations.json", "suggest_" + state, fn)


# ======================================================================
# الدمج: كل اللي في التانية بيتنقل للأولى، والتانية بتروح الأرشيف كاملة زي ما هي
# ======================================================================
def _merge_task(doc, keep, drop, by):
    if keep.get("status") == "done" != drop.get("status"):
        raise HubError(f"{keep['id']} خالصة و{drop['id']} لسه مفتوحة. خلّي المفتوحة هي اللي تفضل", 409)
    for key in TASK_ITEMS:
        if len(task_items(keep, key, live=False)) != len(keep.get(key) or []) or len(task_items(drop, key, live=False)) != len(drop.get(key) or []):
            raise HubError(f"خانة {key} مكتوبة في الملف بشكل غير متوقع. صلّحها الأول", 500)
        rows, seen = task_items(keep, key, live=False), {_same(x) for x in task_items(keep, key)}
        for x in task_items(drop, key):
            if not _same(x) or _same(x) not in seen:         # الفاضي «واحد كمان» في العدّ، فبيتعدّ
                rows.append({**_copy(x), "id": _next_id(rows, TASK_ITEMS[key], 1)})
        if len(rows) > MAX_ITEMS:
            raise HubError(f"المهمة الواحدة بتاخد {MAX_ITEMS} بند بالكتير")
        if rows:
            keep[key] = rows
    names = {x.get("id"): x.get("name") for key in LISTS for x in user_list(doc, key)}
    told = [f"اتدمجت هنا {drop['id']}: {drop.get('title')}", f"حالتها كانت: {TASK_STATE.get(task_state(drop), drop.get('status'))}"]
    for key, label in {"priority": "الأولوية", "project": "المشروع", "section": "القسم", "type": "النوع", "due": "الميعاد", "due_time": "وقت الميعاد", "waiting_for": "مستنية",
                       "target_count": "الهدف", "app": "التطبيق", "session_title": "المحادثة", "session_id": "Session ID", "remind": "التذكير", "idea_id": "من الفكرة"}.items():
        value = drop.get(key)
        if value and not keep.get(key) and key not in ("session_title", "session_id", "remind", "due_time"):
            keep[key] = _copy(value)
        elif value and value != keep.get(key):
            told.append(f"{label}: {PRIORITY.get(value) or names.get(value) or value}" if isinstance(value, str) else f"{label}: {json.dumps(value, ensure_ascii=False)}")
    proof = str(drop.get("evidence") or "")
    notes = ["\n".join(told), *(f"دليل {drop['id']}:\n{proof[n:n + 3900]}" for n in range(0, len(proof), 3900))]
    rows = task_items(keep, "notes", live=False)
    for text in notes:
        rows.append({"id": _next_id(rows, "N", 1), "text": text, "at": _now(), **({"by": by} if by else {})})
    keep["notes"] = rows


def _merge_idea(doc, keep, drop, by):
    text = "\n\n".join(x for x in (keep.get("note"), f"اتدمجت هنا {drop['id']}: {drop.get('title')}", drop.get("note")) if x)
    keep["note"] = _text(text, "تفاصيل الفكرتين مع بعض", 4000)
    if drop.get("section"):
        keep.setdefault("section", drop["section"])


def merge(store, body):
    """مهمتين أو فكرتين. الاتنين بيتحفظوا في كتابة واحدة، فمفيش حالة نص دمج."""
    keep_id, drop_id = body.get("keep"), body.get("drop")
    prefix = str(keep_id).split("-")[0]
    if prefix not in ("T", "I") or prefix != str(drop_id).split("-")[0]:
        raise HubError("الدمج بين مهمتين أو فكرتين بس. غير كده اربطهم")
    name, key, _ = KINDS[prefix]

    def fn(doc):
        rows = _items(doc, key, name)
        keep, drop = _pick(rows, {"id": keep_id, "rev": body.get("keep_rev")}), _pick(rows, {"id": drop_id, "rev": body.get("drop_rev")})
        if keep is drop:
            raise HubError("ماينفعش تدمج البند في نفسه")
        for x in (keep, drop):
            if x.get("archived_at") or x.get("task_id"):
                raise HubError(f"{x['id']} " + ("في الأرشيف" if x.get("archived_at") else f"بقت المهمة {x['task_id']}"), 409)
        before = _copy(keep), _copy(drop)
        (_merge_task if prefix == "T" else _merge_idea)(doc, keep, drop, store.by)
        drop.update(archived_at=_now(), merged_into=keep_id)
        if prefix == "T":
            doc["updated_at"] = keep["updated_at"] = drop["updated_at"] = _now()
        return [(keep_id, before[0], _copy(keep)), (drop_id, before[1], _copy(drop))]
    store.change(name, "merge", fn)
    if prefix == "T":
        _sync_counts(store)


ACTIONS = {
    "relation/add": relation_add, "relation/unlink": relation_unlink, "suggest/decide": suggest_decide, "merge": merge,
    "task/add": task_add, "task/update": task_update, "inbox/merge": inbox_merge,
    "list/add": list_add,
    "list/rename": _list_change("rename", lambda items, x, b: x.update(name=_list_name(items, b, x))),
    "list/archive": _list_change("archive", lambda items, x, b: x.update(archived_at=_now())),
    "list/restore": _list_change("restore", lambda items, x, b: x.pop("archived_at", None)),
    "note/add": note_add, "note/update": note_update, "note/approve": note_approve,
    "note/archive": note_archive, "note/restore": note_restore,
    "recipe/add": recipe_add,
    "recipe/update": _recipe_change("recipe_update", lambda r, b: r.update(_recipe_fields(b), updated_at=_now())),
    "recipe/verify": _recipe_change("recipe_verify", lambda r, b: r.update(last_verified=_now())),
    "recipe/archive": _recipe_change("recipe_archive", lambda r, b: r.update(archived_at=_now())),
    "recipe/restore": _recipe_change("recipe_restore", lambda r, b: r.update(archived_at=None)),
    "prompt/add": prompt_add,
    "prompt/update": _recipe_change("prompt_update", lambda p, b: p.update(_prompt_fields(b), updated_at=_now()), "prompts"),
    "prompt/archive": _recipe_change("prompt_archive", lambda p, b: p.update(archived_at=_now()), "prompts"),
    "prompt/restore": _recipe_change("prompt_restore", lambda p, b: p.update(archived_at=None), "prompts"),
    "idea/add": idea_add, "idea/update": idea_update, "idea/to_task": idea_to_task,
    "idea/archive": _idea_archive(True), "idea/restore": _idea_archive(False),
    "path/add": path_add, "path/archive": _path_archive(True), "path/restore": _path_archive(False),
    "project/meta": project_meta_update,
    "settings/telegram": settings_telegram_update,
}


# ======================================================================
# فتح المسارات وعرضها: قراءة فقط، وداخل جذور paths.json فقط
# ======================================================================
def _resolve(store, body):
    """الطلب يحمل id من paths.json ومساراً فرعياً اختيارياً، ولا يُقبل مسار حر. realpath يكشف الروابط التي تخرج من الجذر."""
    doc, _ = store._read("paths.json")
    known = {it["id"]: it["path"] for it in reversed(_all_paths(doc))
             if isinstance(it.get("id"), str) and isinstance(it.get("path"), str) and not it.get("archived_at")}
    key, sub = body.get("id"), body.get("sub") or ""
    if not isinstance(key, str) or key not in known:
        raise HubError("المسار ده مش في قايمة المسارات", 403)
    parts = sub.split("/") if isinstance(sub, str) and sub else []
    if not isinstance(sub, str) or any(not p.strip(" .") or _reserved(p) or re.search(r'[\\:*?"<>|\x00-\x1f]', p) for p in parts):
        raise HubError("مسار غير مسموح", 403)
    if not _LOCAL_PATH.match(known[key]):
        raise HubError("مسار غير مسموح", 403)
    root = os.path.realpath(known[key])
    path = os.path.realpath(os.path.join(root, *parts))
    try:
        inside = os.path.normcase(os.path.commonpath([root, path])) == os.path.normcase(root)
    except ValueError:                   # قرصان مختلفان
        inside = False
    if not inside or not _LOCAL_PATH.match(path):
        raise HubError("مسار غير مسموح", 403)
    if not os.path.exists(path):
        raise HubError("المسار ده مش موجود على الجهاز. يمكن اتنقل أو اتغيّر اسمه", 404)
    return path


_user32 = ctypes.WinDLL("user32")
_user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
_user32.FindWindowExW.restype = wintypes.HWND
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]


def _folder_windows():
    found, w = set(), None
    while (w := _user32.FindWindowExW(None, w, "CabinetWClass", None)) and w not in found:
        found.add(w)
    return found


def _lift_new_window(before):
    """السيرفر في الخلفية، فيفتح Windows نافذة المجلد ورا التطبيق. نرفعها فوقه أول ما تظهر."""
    for _ in range(60):
        time.sleep(0.1)
        for w in _folder_windows() - before:
            if _user32.IsWindowVisible(w):
                for place in (-1, -2):   # فوق الكل ثم عادية، بلا تغيير مكان أو حجم أو تركيز
                    _user32.SetWindowPos(w, place, 0, 0, 0, 0, 0x13)
                return


def _explorer(args):
    # المسار بين علامتي تنصيص، واسم ملف Windows لا يحتوي عليها أبداً. بلا shell
    threading.Thread(target=_lift_new_window, args=(_folder_windows(),), daemon=True).start()
    subprocess.Popen(f'"{os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "explorer.exe")}" {args}', close_fds=True)


def path_open(store, body):
    """المجلد يُفتح، والملف يُشار إليه في مجلده بلا تشغيل."""
    path = _resolve(store, body)
    _explorer(f'"{path}"' if os.path.isdir(path) else f'/select,"{path}"')
    return {"ok": True}


def path_tree(store, body):
    """مستوى واحد فقط في كل طلب."""
    path = _resolve(store, body)
    if not os.path.isdir(path):
        raise HubError("ده ملف، مش مجلد")
    try:
        with os.scandir(path) as it:
            rows = sorted((not e.is_dir(), e.name.casefold(), e.name) for e in it
                          if e.name.lower() not in TREE_SKIP and not e.is_symlink() and not e.is_junction())
    except OSError:
        raise HubError("Windows مش سامح بقراية المجلد ده", 403) from None
    return {"items": [{"name": name, "dir": not is_file} for is_file, _, name in rows[:TREE_LIMIT]], "more": max(0, len(rows) - TREE_LIMIT)}


def _linked(store, i):
    """علاقات بند للبطاقة والتصدير. ملف تاني تالف مايمنعش نسخ المهمة، والخطأ نفسه ظاهر فوق في الصفحة."""
    try:
        items, relations, _ = relation_view(store)
    except HubError:
        return []
    return relations_of(i, relations, items) if i in items else []


def task_markdown(store, task, doc):
    """المهمة كلها كنص واحد، ينفع يتلزق عند أي وكيل."""
    names = {p["id"]: p["name"] for p in project_list(store._read("paths.json")[0], [task])}
    lists = {field: next((x.get("name") for x in user_list(doc, key) if x.get("id") == task.get(field)), None) for field, key in TASK_LISTS.items()}
    rows = [("الحالة", TASK_STATE.get(task_state(task))), ("الأولوية", PRIORITY.get(task.get("priority"))), ("المشروع", names.get(task.get("project"))),
            ("القسم", lists["section"]), ("النوع", lists["type"]), ("التطبيق", task_app(task, inbox_app(store))), ("المحادثة", task.get("session_title")), ("Session ID", task.get("session_id")),
            ("الميعاد", task.get("due")), ("مستنية", task.get("waiting_for")), ("من الفكرة", task.get("idea_id")), ("اتسجلت", _created(task)), ("البداية", task.get("started_at")), ("النهاية", task.get("done_at"))]
    out = [f"# {task.get('id')} · {task.get('title')}", "", *(f"- {k}: {v}" for k, v in rows if v)]
    line = {"steps": lambda x: f"- [{'x' if x.get('done_at') else ' '}] {x.get('id')} {x.get('text')}", "entries": lambda x: f"- {x.get('text') or '(واحد)'}",
            "links": lambda x: f"- {x.get('label') or 'رابط'}: {x.get('url')}", "notes": lambda x: f"- {x.get('at') or ''}{' · ' + x['by'] if x.get('by') else ''}: {x.get('text')}"}
    for key, label in {"steps": "الفروع", "entries": "البنود", "links": "الروابط", "notes": "الملاحظات"}.items():
        if items := task_items(task, key):
            out += ["", f"## {label}", *map(line[key], items)]
    if linked := _linked(store, task.get("id")):
        out += ["", "## العلاقات", *("- " + _relation_line(*x[:2]) for x in linked)]
    return "\n".join(out + (["", "## الدليل", str(task["evidence"])] if task.get("evidence") else [])) + "\n"


def task_export(store, body):
    """نص المهمة. ومع file=true يتكتب كمان في exports جوه مجلد البيانات، ويتشاور عليه في Windows."""
    doc = store._read("tasks.json")[0]
    task = _pick(_items(doc, "tasks", "tasks.json"), body, check=False)
    text = task_markdown(store, task, doc)
    if body.get("file") is not True:
        return {"text": text}
    if not re.fullmatch(r"[\w-]{1,40}", str(task["id"])):          # الرقم ممكن يكون مكتوب باليد
        raise HubError("رقم المهمة ماينفعش اسم ملف", 409)
    folder = store._path("exports")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{task['id']}.md")
    tmp = f"{path}.{secrets.token_hex(4)}.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)
    _explorer(f'/select,"{path}"')
    return {"text": text, "file": path.replace("\\", "/")}


HISTORY_LIMIT = 300             # أحدث التعديلات. الأقدم يفضل في changes.ndjson
_ITEM_WORDS = {"steps": ("فرع جديد", "فرع اتشال", "فرع رجع"), "entries": ("بند جديد", "بند اتشال", "بند رجع"),
               "links": ("رابط جديد", "رابط اتشال", "رابط رجع"), "notes": ("ملاحظة جديدة", "ملاحظة اتشالت", "ملاحظة رجعت")}


def _short(value, limit=140):
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def _task_diff(before, after, names):
    """إيه اللي اتغيّر بين نسختين من المهمة، بكلام مفهوم. الحقول الداخلية (زي updated_at) مابتظهرش."""
    out = []

    def field(label, old, new):
        if old != new:
            out.append(f"{label}: {_short(old)} ← {_short(new)}" if old and new else f"{label}: {_short(new)}" if new else f"{label}: اتشال ({_short(old)})")
    if before:
        field("الاسم", before.get("title"), after.get("title"))
        field("الحالة", *(TASK_STATE.get(task_state(t), task_state(t)) for t in (before, after)))
    field("الأولوية", *(PRIORITY.get(t.get("priority"), t.get("priority")) for t in (before or after, after)))
    for key, label in {"project": "المشروع", "section": "القسم", "type": "النوع"}.items():
        field(label, *(names.get(t.get(key), t.get(key)) for t in (before, after)))
    for key, label in {"app": "التطبيق", "session_title": "المحادثة", "target_count": "الهدف", "due": "الميعاد", "due_time": "وقت الميعاد", "waiting_for": "مستنية", "idea_id": "من الفكرة", "merged_into": "اتدمجت في"}.items():
        field(label, before.get(key), after.get(key))
    if before.get("remind") != after.get("remind"):
        rem = after.get("remind")
        out.append(f"التذكير: كل {rem['every_hours']} ساعة" if isinstance(rem, dict) and rem.get("enabled") is not False else "التذكير: متوقف/اتشال")
    for key, on, off in (("pinned", "اتثبتت فوق", "التثبيت اتشال"), ("archived_at", "راحت الأرشيف", "رجعت من الأرشيف")):
        if bool(before.get(key)) != bool(after.get(key)):
            out.append(on if after.get(key) else off)
    for key, (new, gone, back) in _ITEM_WORDS.items():
        old = {x.get("id"): x for x in task_items(before, key, live=False)}
        for x in task_items(after, key, live=False):
            was, text = old.get(x.get("id")), _short(x.get("label") or x.get("text") or x.get("url") or "(واحد)")
            if was is None:
                out.append(f"{new}: {text}")
                was = {}
            for mark, on, off in (("removed_at", gone, back), ("done_at", "فرع خلص", "فرع رجع مفتوح"), ("started_at", "فرع بدأ", None)):
                if bool(was.get(mark)) != bool(x.get(mark)) and (on if x.get(mark) else off):
                    out.append(f"{on if x.get(mark) else off}: {text}")
    old, new = str(before.get("evidence") or ""), str(after.get("evidence") or "")
    if old != new:                       # الوكيل بيضيف تحت القديم، فنعرض الجديد بس
        out.append(f"الدليل: {_short(new[len(old):] if new.startswith(old) else new, 300)}" if new else "الدليل: اتشال")
    return out


def task_history(store, body):
    """تاريخ مهمة واحدة من changes.ndjson، الأحدث الأول. قراءة فقط، والسطر التالف يتساب."""
    doc = store._read("tasks.json")[0]
    task = _pick(_items(doc, "tasks", "tasks.json"), body, check=False)
    names = {p["id"]: str(p.get("name") or p["id"]) for p in _projects(store._read("paths.json")[0])}
    names |= {x.get("id"): x.get("name") for key in LISTS for x in user_list(doc, key)}
    rows, key = [], json.dumps(task["id"], ensure_ascii=False)
    try:
        with open(store._path("changes.ndjson"), encoding="utf-8", errors="replace") as f:
            for line in f:
                if key not in line:          # أرخص من قراءة كل سطر كـ JSON
                    continue
                try:
                    x = json.loads(line)
                    before, after = x.get("before") or {}, x.get("after") or {}
                    if x["file"] == "relations.json" and str(x["action"]).startswith("relation_") and task["id"] in (after.get("from"), after.get("to")):
                        other = after["from"] if after["to"] == task["id"] else after["to"]
                        gone = "العلاقة اتشالت: " if after.get("removed_at") else "علاقة جديدة: "
                        rows.append({"at": str(x.get("at") or ""), "by": x.get("by"), "new": False, "changes": [f"{gone}{RELATIONS[after['kind']][after['to'] == task['id']]} {other}"]})
                        continue
                    if x["file"] != "tasks.json" or x["id"] != task["id"] or not after:
                        continue
                    changes = _task_diff(before, after, names)
                    if changes or not before:
                        rows.append({"at": str(x.get("at") or ""), "by": x.get("by"), "new": not before, "changes": changes})
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
    except FileNotFoundError:
        pass
    except OSError as e:
        raise HubError(f"مش قادر أفتح changes.ndjson: {type(e).__name__}", 500) from None
    return {"items": rows[::-1][:HISTORY_LIMIT], "more": max(0, len(rows) - HISTORY_LIMIT)}


def redact(text):
    """يخبّي أي حاجة شكلها مفتاح أو توكن أو باسورد، ويسيب الـ Session ID وأرقام الـ commits زي ما هي."""
    return _LINK_USER.sub(r"\1", _SECRET_VALUE.sub(r"\1[متخبّي]", _SECRET.sub("[متخبّي]", text)))


def _clip(value, limit):
    value = redact(str(value or "").strip())          # قبل القص، وإلا نص مفتاح مقصوص مايتعرفش
    return value if len(value) <= limit else value[:limit].rstrip() + "…"


CONTEXT_ITEMS = 40              # الباقي بيتقري بـ list_tasks، فالبطاقة تفضل قصيرة


def task_context(store, body):
    """بطاقة قصيرة تتلزق في أي محرر، فالوكيل يعرف المهمة ومكانها من أول رسالة. التفاصيل كلها بـ list_tasks."""
    task = _pick(_items(store._read("tasks.json")[0], "tasks", "tasks.json"), body, check=False)
    paths = store._read("paths.json")[0]
    project = next((p for p in project_list(paths, [task]) if p["id"] == task.get("project")), None)
    folders = [str(p["path"]) for p in _projects(paths) if project and p["id"] in project["places"] and p.get("path") and not p.get("archived_at")]
    steps, links, notes = (task_items(task, k) for k in ("steps", "links", "notes"))
    linked = _linked(store, task["id"])
    rows = [("الحالة", TASK_STATE.get(task_state(task))), ("في الأرشيف من", task.get("archived_at")), ("الأولوية", PRIORITY.get(task.get("priority"))),
            ("المشروع", project and project["name"]), ("مجلد المشروع", " ، ".join(folders)), ("التطبيق", task_app(task, inbox_app(store))),
            ("المحادثة", task.get("session_title")), ("Session ID", task.get("session_id")), ("الميعاد", task.get("due")), ("مستنية", task.get("waiting_for"))]
    out = [f"# {task.get('id')} · {task.get('title')}", "",
           f"مهمة من Zizo Hub. اقرا تفاصيلها كلها الأول بأداة zizo-hub: list_tasks id={task.get('id')}، ولو هتشتغل عليها خلّيها in_progress.", "",
           *(f"- {k}: {v}" for k, v in rows if v)]

    def part(label, items, line):
        if items:
            out.extend(["", f"## {label}", *map(line, items[:CONTEXT_ITEMS])])
            if len(items) > CONTEXT_ITEMS:
                out.append(f"- و{len(items) - CONTEXT_ITEMS} كمان في list_tasks")

    def step(x):
        doing = not x.get("done_at") and x.get("started_at") and task_state(task) == "doing"
        return f"- {x.get('id')} {_clip(x.get('text'), 300)}{' (شغال دلوقتي)' if doing else ''}"
    part("فروع خلصت", [x for x in steps if x.get("done_at")], step)
    part("فروع فاضلة", [x for x in steps if not x.get("done_at")], step)
    part("العلاقات", linked, lambda x: "- " + _clip(_relation_line(*x[:2]), 260))
    part("الروابط والمسارات", links, lambda x: f"- {x['label'] + ': ' if x.get('label') else ''}{x.get('url')}")
    part("آخر ملاحظة", notes[-1:], lambda x: f"{x.get('at') or ''}{' · ' + x['by'] if x.get('by') else ''}\n{_clip(x.get('text'), 700)}".strip())
    proof = str(task.get("evidence") or "").strip()
    last = [m.start() for m in re.finditer(r"^\d{4}-\d\d-\d\d", proof, re.M)]        # الوسيط بيبدأ كل دليل جديد بتاريخه
    part("آخر دليل", [proof[last[-1]:] if last else proof] if proof else [], lambda x: _clip(x, 700))
    return {"text": redact("\n".join(out)) + "\n"}


QUERIES = {"open": path_open, "tree": path_tree, "export": task_export, "history": task_history, "context": task_context, "suggest": suggestions}


# ======================================================================
# القراءة والتقرير (كود حتمي)
# ======================================================================
def build_report(tasks, notes, inbox):
    archived = sum(bool(t.get("archived_at")) for t in tasks)
    tasks = [t for t in tasks if not t.get("archived_at")]
    by = {s: [t for t in tasks if t.get("status") == s] for s in TASK_STATUS}
    by["open"].sort(key=lambda t: list(PRIORITY).index(t["priority"]) if t.get("priority") in PRIORITY else 9)
    stale = [t for t in by["open"] if (_days_since(_created(t)) or 0) > STALE_DAYS]
    recent = [t for t in by["done"] if t.get("done_at") and _days_since(t["done_at"]) is not None and _days_since(t["done_at"]) < RECENT_DAYS]
    pending = [n for n in notes if note_status(n) == "pending"]
    due = sorted((t for t in tasks if (d := due_days(t)) is not None and d <= 0), key=lambda t: t["due"])
    kind = {k: [t for t in tasks if task_state(t) == k] for k in ("doing", "tested", "untested", "done")}
    counts = {"total": len(tasks), **{s: len(v) for s, v in by.items()}, "doing": len(kind["doing"]),
              "tested": len(kind["tested"]), "untested": len(kind["untested"]), "unmarked": len(kind["done"]), "stale": len(stale), "recent_done": len(recent),
              "pending_notes": len(pending), "inbox": len(inbox), "archived": archived, "due": len(due)}

    def rows(title, items, line):
        return [f"## {title} ({len(items)})"] + ([line(x) for x in items] or ["- مفيش"]) + [""]

    def one(t):
        p = task_progress(t)
        return f"- {t.get('id')} · {t.get('title')}" + (f" ({p['done']} من {p['target']}، {p['percent']}%)" if p else "")
    text = [f"# تقرير المراجعة — {_now()}",
            f"مفتوح {counts['open']} (شغال دلوقتي {counts['doing']}) · خالص {counts['done']} (متجرّب {counts['tested']}، ما اتجرّبش {counts['untested']}، مش متحدد {counts['unmarked']}) · مؤجل {counts['deferred']} · منسي {counts['missed']} · الإجمالي {counts['total']}", ""]
    text += rows("ميعادها النهارده أو فات", due, lambda t: f"{one(t)} — {t['due']}") if due else []
    text += rows(f"مفتوح من أكتر من {STALE_DAYS} أيام", stale, lambda t: f"{one(t)} (من {_days_since(_created(t))} يوم)")
    text += rows("خالص وما اتجرّبش", kind["untested"], one)
    text += rows("شغال دلوقتي", kind["doing"], one)
    text += rows("مفتوح", [t for t in by["open"] if t not in kind["doing"]], one)
    text += rows("منسي", by["missed"], one)
    text += rows("مؤجل", by["deferred"], one)
    text += rows(f"خلص آخر {RECENT_DAYS} أيام", recent, lambda t: f"{one(t)} — {TASK_STATE[task_state(t)]}")
    text += rows("ذاكرة مستنية اعتمادك", pending, lambda n: f"- {n.get('id')} · {str(n.get('text')).splitlines()[0][:160] if n.get('text') else ''}")
    text += rows("مهام وصلت ولسه ماتضمتش", inbox, lambda v: f"- {v['id']} · {v['text']}")
    ids = {"due": due, "stale": stale, "doing": kind["doing"], "open": by["open"], "missed": by["missed"], "deferred": by["deferred"], "recent_done": recent, "untested": kind["untested"]}
    return {"counts": counts, "tasks": {k: [t.get("id") for t in v] for k, v in ids.items()},
            "pending_notes": [n.get("id") for n in pending], "text": "\n".join(text).strip() + "\n"}


def build_state(store):
    errors = []

    def load(name, key=None):
        try:
            doc, _ = store._read(name)
            return doc, (_items(doc, key, name) if key else [])
        except HubError as e:
            errors.append(str(e))
            return {}, []
    with store.lock:
        tasks_doc, tasks = load("tasks.json", "tasks")
        _, notes = load("memory_notes.json", "notes")
        _, recipes = load("recipes.json", "recipes")
        _, ideas = load("ideas.json", "ideas")
        _, prompts = load("prompts.json", "prompts")
        links_doc, _ = load("relations.json", "relations")
        paths, _ = load("paths.json")
        refs, _ = load("references.json")
        try:
            inbox = inbox_tasks(store, tasks_doc)
        except HubError as e:
            errors.append(str(e))
            inbox = []
        lists = {}
        for key in LISTS:
            try:
                lists[key] = [{**x, "rev": _rev(x)} for x in user_list(tasks_doc, key)]
            except HubError as e:
                errors.append(str(e))
                lists[key] = []
    for it in _all_paths(paths):
        it["rev"] = _rev(it)
        if isinstance(it.get("path"), str):
            it["exists"], it["dir"] = os.path.exists(it["path"]), os.path.isdir(it["path"])
    items = relation_items({"tasks": tasks, "ideas": ideas, "notes": notes, "recipes": recipes, "prompts": prompts})
    relations = live_relations(links_doc if links_doc else EMPTY["relations.json"], items)
    from_inbox = inbox_app(store)
    seqs = project_seqs(tasks)
    state = {
        "app": VERSION, "today": _today(), "root": store.root.replace("\\", "/"), "errors": errors, "inbox": inbox,
        "labels": {"status": TASK_STATUS, "state": TASK_STATE, "priority": PRIORITY, "category": CATEGORIES, "source": SOURCES},
        "trusted": TRUSTED, "stale_days": STALE_DAYS, "recent_days": RECENT_DAYS, **lists, "projects": project_list(paths, tasks), "apps": APPS,
        "tasks": [{**t, **{k: task_items(t, k, live=False) for k in TASK_ITEMS}, "rev": _rev(t), "state": task_state(t), "progress": task_progress(t), "due_in": due_days(t),
                   "seq": seqs.get(t.get("id")), "created": _created(t), "age": _days_since(_created(t)), "app": task_app(t, from_inbox), "app_saved": bool(t.get("app")),
                   "project": t["project"] if isinstance(t.get("project"), str) else None} for t in tasks],
        "notes": [{**n, "rev": _rev(n), "state": note_status(n),
                   "tampered": n.get("status") == "approved" and note_status(n) != "approved"} for n in notes],
        "recipes": [{**r, "rev": _rev(r)} for r in recipes],
        "prompts": [{**p, "rev": _rev(p)} for p in prompts],
        "ideas": [{**x, "rev": _rev(x), "state": idea_state(x)} for x in ideas],
        "relations": relations, "blocked": blockers(relations, items), "relation_words": {**RELATIONS, **MERGED},
        "decided": _rev((links_doc or {}).get("decisions") or []),          # عشان الصفحة تعرف إن فيه اقتراح اترفض أو اتأجل
        "paths": paths, "references": refs.get("references") or [], "verdict_labels": refs.get("verdict_labels") or {},
        "report": build_report(tasks, notes, inbox), "memory_markdown": memory_markdown(notes),
    }
    state["version"] = _rev({k: v for k, v in state.items() if k != "report"})
    return state


# ======================================================================
# السيرفر المحلي
# ======================================================================
class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False          # على Windows القيمة True تسمح لبرنامج تاني يركب نفس البورت

    def __init__(self, port, store, window=False):
        self.store, self.window = store, window
        self.last_seen = time.monotonic()
        self.synced = (None, None, 0)
        import telegram_bridge
        self.telegram = telegram_bridge.TelegramBridge(store)
        super().__init__(("127.0.0.1", port), Handler)

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def hosts(self):
        return {f"127.0.0.1:{self.server_port}", f"localhost:{self.server_port}"}

    def sync(self, since):
        """الصفحة تسأل كل كام ثانية: فيه جديد بعد النسخة اللي عندي؟ لو الملفات ثابتة لا نقرأها أصلاً."""
        stamp = self.store.stamp()       # قبل القراءة: تعديل يصل أثناءها يظهر في السؤال التالي
        known, version, until = self.synced
        if known == stamp and version == since and time.monotonic() < until:
            return {"changed": False}
        try:
            if known != stamp:
                fill_hours(self.store)
        except HubError:
            pass                         # ملف تالف أو مشغول: الخطأ يظهر مع قراءة الصفحة نفسها
        state = build_state(self.store)
        self.synced = (stamp, state["version"], time.monotonic() + SYNC_FULL_S)
        return {"changed": False} if state["version"] == since else {"changed": True, "state": state}

    def handle_error(self, request, client_address):
        if not isinstance(sys.exception(), ConnectionError):      # متصفح قفل الاتصال: ليس خطأ
            super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 30
    server_version, sys_version = "ZizoHub", ""

    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype, csp="default-src 'none'"):
        self.send_response(code)
        for k, v in {"Content-Type": ctype + "; charset=utf-8", "Content-Length": str(len(body)), "Cache-Control": "no-store",
                     "Content-Security-Policy": csp + "; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
                     "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                     "Cross-Origin-Resource-Policy": "same-origin"}.items():
            self.send_header(k, v)
        if code >= 400:                  # قد يبقى جسم طلب لم يُقرأ
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json")

    def _guard(self, fn):
        """Host يمنع DNS rebinding. كل خطأ يرجع رسالة مفهومة، والتفاصيل في hub.log فقط."""
        try:
            if self.headers.get("Host") not in self.server.hosts():
                raise HubError("مرفوض", 403)
            self.server.last_seen = time.monotonic()
            fn()
        except HubError as e:
            self._json(e.code, {"error": str(e)})
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception:
            traceback.print_exc()
            self._json(500, {"error": "حصل خطأ غير متوقع، ومفيش حاجة اتمسحت. التفاصيل في hub.log جنب بياناتك"})

    def do_GET(self):
        self._guard(self._get)

    def _get(self):
        if self.path == "/":
            nonce = secrets.token_urlsafe(16)
            with open(os.path.join(APP_DIR, "index.html"), encoding="utf-8") as f:
                page = f.read().replace("__NONCE__", nonce)
            self._send(200, page.encode("utf-8"), "text/html",
                       f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; img-src data:; connect-src 'self'")
        elif self.path == "/api/state":
            self._json(200, build_state(self.server.store))
        elif self.path.partition("?")[0] == "/api/sync":
            self._json(200, self.server.sync(self.path.partition("?since=")[2]))
        elif self.path == "/api/ping":
            self._json(200, {"app": APP_ID, "version": VERSION, "root": self.server.store.root, "pid": os.getpid(), "window": self.server.window})
        elif self.path == "/api/telegram/status":
            self._json(200, self.server.telegram.status())
        else:                            # لا يُقدَّم أي ملف بالاسم، فلا مجال لـ path traversal
            raise HubError("غير موجود", 404)

    def do_POST(self):
        # الجسم يُقرأ قبل أي رفض، وإلا قطع Windows الاتصال وضاع الرد قبل وصوله
        length = self.headers.get("Content-Length") or ""
        self.length = int(length) if length.isdecimal() else None
        self.raw = self.rfile.read(self.length) if self.length is not None and self.length <= MAX_BODY else b""
        self._guard(self._post)

    def _post(self):
        if self.headers.get("Origin") not in {"http://" + h for h in self.server.hosts()}:
            raise HubError("مرفوض", 403)
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            raise HubError("نوع الطلب غير مدعوم", 415)
        name = self.path.removeprefix("/api/") if self.path.startswith("/api/") else None
        if name == "telegram/test":
            if self.length is None:
                raise HubError("طلب ناقص", 411)
            self._json(200, self.server.telegram.send_test())
            return
        if name == "telegram/token":
            if self.length is None:
                raise HubError("طلب ناقص", 411)
            if self.length > 2048:
                raise HubError("الطلب أكبر من المسموح", 413)
            try:
                body = json.loads(self.raw.decode("utf-8")) if self.raw else {}
            except (ValueError, UnicodeDecodeError):
                raise HubError("طلب غير مفهوم") from None
            if not isinstance(body, dict):
                raise HubError("طلب غير مفهوم")
            if body.get("clear") is True:
                res = self.server.telegram.clear_token()
            else:
                res = self.server.telegram.save_token(body.get("token"), verify=body.get("verify", True) is not False)
            self._json(200, {**res, "status": self.server.telegram.status()})
            return
        if name == "assistant/ask":
            if self.length is None:
                raise HubError("طلب ناقص", 411)
            if self.length > MAX_BODY:
                raise HubError("النص أكبر من المسموح", 413)
            try:
                body = json.loads(self.raw.decode("utf-8")) if self.raw else {}
            except (ValueError, UnicodeDecodeError):
                raise HubError("طلب غير مفهوم") from None
            import local_agent
            self._json(200, local_agent.ask(body.get("message") if isinstance(body, dict) else "", build_state(self.server.store), self.server.telegram.settings()))
            return
        action, query = ACTIONS.get(name), QUERIES.get(name)
        if not action and not query:
            raise HubError("غير موجود", 404)
        if self.length is None:
            raise HubError("طلب ناقص", 411)
        if self.length > MAX_BODY:
            raise HubError("النص أكبر من المسموح", 413)
        try:
            body = json.loads(self.raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise HubError("طلب غير مفهوم") from None
        if not isinstance(body, dict):
            raise HubError("طلب غير مفهوم")
        if query:
            self._json(200, query(self.server.store, body))
            return
        action(self.server.store, body)
        if name == "settings/telegram":
            self.server.telegram.restart_if_enabled()
        self._json(200, build_state(self.server.store))


# ======================================================================
# التشغيل
# ======================================================================
def _running_here(port, root):
    """بيانات النسخة الشغالة على البورت لو كانت نفس التطبيق ونفس مجلد البيانات، وإلا None."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/api/ping", timeout=3) as r:
            info = json.loads(r.read(4096).decode("utf-8"))
        return info if info.get("app") == APP_ID and os.path.normcase(info.get("root", "")) == os.path.normcase(root) else None
    except (OSError, ValueError, AttributeError):
        return None


def start(store, ports=PORTS, window=False):
    """يعيد (server, port, other). server=None يعني أن نسخة شغالة بالفعل على port، وother بياناتها."""
    for port in ports:
        try:
            server = Server(port, store, window)
            return server, server.server_port, None
        except OSError:
            if other := _running_here(port, store.root):
                return None, port, other
    raise HubError("كل البورتات المتاحة مشغولة")


def log_to_file(root):
    """البرنامج بلا نافذة سوداء ليس له stdout، فتذهب الرسائل إلى hub.log في مجلد البيانات."""
    if sys.stdout is None:
        path = os.path.join(root, LOG_FILE)
        big = os.path.exists(path) and os.path.getsize(path) > 256 * 1024
        sys.stdout = sys.stderr = open(path, "w" if big else "a", encoding="utf-8", buffering=1)


def message_box(text, flags=0x10):
    ctypes.windll.user32.MessageBoxW(0, text, "Zizo Hub", flags)


def arguments(description):
    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("--data-dir", "--root", help="مجلد البيانات. الافتراضي: ZIZO_HUB_DATA، ثم config.json، ثم ~/ZizoHub")
    ap.add_argument("--version", action="version", version=VERSION)
    return ap


def serve_until_idle(server):
    """وضع المتصفح: لا نعرف متى أُغلقت الصفحة إلا بتوقفها عن السؤال."""
    def watch():
        while time.monotonic() - server.last_seen < IDLE_EXIT_S:
            time.sleep(20)
        server.shutdown()
    threading.Thread(target=watch, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()


def main(argv=None):
    ap = arguments("Zizo Hub في المتصفح")
    ap.add_argument("--port", type=int)
    ap.add_argument("--no-window", action="store_true", help="سيرفر فقط، بلا فتح المتصفح")
    args = ap.parse_args(argv)
    try:
        store = open_store(data_dir(args.data_dir))
        log_to_file(store.root)
        server, port, _ = start(store, [args.port] if args.port else PORTS)
    except HubError as e:
        if sys.stdout is None:
            message_box(f"Zizo Hub ماقدرش يفتح:\n{e}")
        else:
            print(e)
        return 1
    url = f"http://127.0.0.1:{port}/"
    if not args.no_window:
        webbrowser.open(url)
    if server:
        server.telegram.start()
        print(f"[{_now()}] شغال على {url}", flush=True)
        serve_until_idle(server)
        server.telegram.stop()
        print(f"[{_now()}] اتقفل", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
