# -*- coding: utf-8 -*-
"""
جسر Telegram الاختياري والتذكيرات الدورية لـ Zizo Hub.

- مقفول افتراضياً في settings.json ("telegram_enabled": false).
- التوكن يُقرأ فقط من ملف مشفّر بـ Windows DPAPI (CurrentUser) عبر ctypes (صفر مكتبات إضافية).
- لا يُطبع التوكن ولا يُكتب في أي سجل أو JSON أو رد API.
- قائمة سماح صارمة: يتجاهل أي رسالة ليست من telegram_chat_id المحدد.
- يعمل في خيط خلفي خفيف مع فحص تذكيرات كل دقيقة (catch-up واحد فقط بعد إعادة التشغيل).
- أوامر الكتابة (/add, /done, أو اقتراحات المساعد الذكي) لا تُنفَّذ إلا بعد تأكيد صريح (/confirm <code/>).
"""
import ctypes
import json
import os
import re
import secrets
import tempfile
import threading
import time
import urllib.error
import urllib.request
from ctypes import wintypes
from datetime import datetime, timedelta

import hub
import local_agent

TELEGRAM_API = "https://api.telegram.org/bot"
STATE_FILE = "telegram_state.json"
PENDING_TTL_S = 10 * 60
CHECK_INTERVAL_S = 60
_QUIET_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$")
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_TOKEN_RE = re.compile(r"^[0-9]{5,20}:[A-Za-z0-9_-]{25,100}$")


# ======================================================================
# Windows DPAPI (CurrentUser) — قراءة آمنة للتوكن بدون أي مكتبات خارجية
# ======================================================================
class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def dpapi_unprotect(raw_bytes):
    """يفك تشفير بايتات مشفّرة بـ DPAPI (CurrentUser) على نفس حساب Windows فقط."""
    if not raw_bytes:
        raise ValueError("ملف التوكن فاضي")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(raw_bytes, len(raw_bytes))
    blob_in = _DATA_BLOB(len(raw_bytes), buf)
    blob_out = _DATA_BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise OSError("DPAPI فشل في فك تشفير ملف التوكن")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData).decode("utf-8").strip()
    finally:
        kernel32.LocalFree(blob_out.pbData)


def dpapi_protect(text):
    """يشفّر نصاً بـ DPAPI (CurrentUser) لحفظه في ملف خارج Git."""
    raw = str(text or "").strip().encode("utf-8")
    if not raw:
        raise ValueError("النص فاضي")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(raw, len(raw))
    blob_in = _DATA_BLOB(len(raw), buf)
    blob_out = _DATA_BLOB()
    if not crypt32.CryptProtectData(ctypes.byref(blob_in), "ZizoHubTelegram", None, None, None, 0, ctypes.byref(blob_out)):
        raise OSError("DPAPI فشل في التشفير")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def default_token_file():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "ZizoHub", "telegram_token.bin")


def load_token(settings):
    """يقرأ التوكن من ملف DPAPI فقط. لا يعيده في أي رد HTTP."""
    path = settings.get("telegram_token_file") or default_token_file()
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as f:
        return dpapi_unprotect(f.read())


# ======================================================================
# منطق التذكيرات (قابل للاختبار بدون شبكة)
# ======================================================================
def in_quiet_hours(now_dt, quiet_hours):
    """يدعم الفترات الليلية العابرة لمنتصف الليل مثل 23:00-08:00."""
    if not quiet_hours or not isinstance(quiet_hours, str):
        return False
    m = _QUIET_RE.fullmatch(quiet_hours.strip())
    if not m:
        return False
    h1, m1, h2, m2 = map(int, m.groups())
    cur = now_dt.hour * 60 + now_dt.minute
    start, end = h1 * 60 + m1, h2 * 60 + m2
    if start == end:
        return False
    if start < end:
        return start <= cur < end
    return cur >= start or cur < end


def _parse_dt(text):
    if not text or not isinstance(text, str):
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:16].replace("T", " "), fmt)
        except ValueError:
            continue
    return None


def reminder_due(task, now_dt=None):
    """يعيد True إذا حان وقت إرسال تذكير للمهمة الآن (catch-up واحد فقط)."""
    now_dt = now_dt or datetime.now()
    if task.get("archived_at") or task.get("status") == "done":
        return False
    rem = task.get("remind")
    if not isinstance(rem, dict) or rem.get("enabled") is False:
        return False
    every = rem.get("every_hours")
    if type(every) is not int or every < 1:
        return False
    max_rep = rem.get("max_repeats")
    sent = rem.get("sent_count") if type(rem.get("sent_count")) is int else 0
    if type(max_rep) is int and max_rep > 0 and sent >= max_rep:
        return False
    if in_quiet_hours(now_dt, rem.get("quiet_hours")):
        return False
    snooze = _parse_dt(rem.get("snooze_until"))
    if snooze and now_dt < snooze:
        return False
    last = _parse_dt(rem.get("last_sent_at"))
    if last is None:
        return True
    return now_dt >= last + timedelta(hours=every)


def format_reminder_text(task, project_name=None):
    rem = task.get("remind") or {}
    sent = (rem.get("sent_count") if type(rem.get("sent_count")) is int else 0) + 1
    max_rep = rem.get("max_repeats")
    counter = f" ({sent}/{max_rep})" if type(max_rep) is int and max_rep > 0 else f" (#{sent})"
    proj = f"\n📁 المشروع: {project_name}" if project_name else ""
    due = f"\n🗓️ الميعاد: {task['due']}{' ' + task['due_time'] if task.get('due_time') else ''}" if task.get("due") else ""
    return (
        f"⏰ تذكير Zizo Hub{counter}\n"
        f"• {task.get('id')}: {task.get('title', '')}{proj}{due}\n\n"
        f"لتأجيل ساعتين: /snooze {task.get('id')} 2h\n"
        f"لو خلصت: /done {task.get('id')}"
    )


# ======================================================================
# اتصال Telegram HTTP (بدون تسريب التوكن في أي خطأ)
# ======================================================================
HTTP_WHY = {
    400: "Telegram رفض الطلب. راجع Chat ID، وافتح محادثة البوت ودوس Start",
    401: "Telegram رفض التوكن. هات توكن جديد من @BotFather واحفظه هنا",
    403: "البوت مش مسموحله يبعتلك. افتح محادثته في Telegram ودوس Start",
    409: "فيه برنامج تاني بيستقبل رسايل نفس البوت، فالأوامر مش هتوصل هنا. اقفله، أو استخدم بوت لوحده",
}


def _tg_call(token, method, payload=None, timeout=15):
    url = f"{TELEGRAM_API}{token}/{method}"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            out = json.loads(resp.read(512 * 1024).decode("utf-8", "replace"))
            if not out.get("ok"):
                raise RuntimeError(str(out.get("description") or "Telegram API error"))
            return out.get("result")
    except urllib.error.HTTPError as e:
        if e.code in HTTP_WHY:
            raise hub.HubError(f"{HTTP_WHY[e.code]} (HTTP {e.code})", 502) from None
        raise RuntimeError(f"Telegram HTTP {e.code}") from None
    except (OSError, ValueError, TimeoutError) as e:
        # لا نمرر str(url) أبداً حتى لا يتسرب التوكن
        raise RuntimeError(f"Telegram network error: {type(e).__name__}") from None


# ======================================================================
# الخدمة الخلفية (تعمل فقط عند التفعيل في settings.json)
# ======================================================================
class TelegramBridge:
    def __init__(self, store):
        self.store = store
        self.stop_event = threading.Event()
        self.lock = threading.RLock()
        self.pending = {}           # nonce -> {action, expires_at, summary}
        self.last_error = None
        self.last_ok_at = None
        self.bot_username = None
        self._poll_thread = None
        self._remind_thread = None

    def settings(self):
        try:
            return self.store._read("settings.json")[0]
        except hub.HubError:
            return {}

    def status(self):
        s = self.settings()
        token_path = s.get("telegram_token_file") or default_token_file()
        return {
            "enabled": bool(s.get("telegram_enabled")),
            "assistant_enabled": bool(s.get("assistant_enabled")),
            "has_token_file": os.path.isfile(token_path),
            "has_chat_id": bool(s.get("telegram_chat_id")),
            "chat_id": str(s.get("telegram_chat_id") or ""),
            "bot_username": self.bot_username,
            "last_ok_at": self.last_ok_at,
            "last_error": self.last_error,
            "polling": bool(self._poll_thread and self._poll_thread.is_alive()),
        }

    def save_token(self, token, verify=True):
        """يشفّر التوكن بـ DPAPI ويحفظه ذرّياً. لو verify=True يتحقق عبر getMe قبل استبدال الملف القديم."""
        if not isinstance(token, str):
            raise hub.HubError("صيغة التوكن مش صحيحة")
        token = token.strip()
        if not _TOKEN_RE.fullmatch(token):
            raise hub.HubError("صيغة التوكن مش صحيحة (المفروض أرقام:حروف من @BotFather)")
        bot_username = None
        if verify:
            try:
                bot = _tg_call(token, "getMe", timeout=10)
            except hub.HubError as e:
                raise hub.HubError(f"{e}. المحفوظ قبل كده زي ما هو.") from None
            except Exception as e:
                raise hub.HubError(f"فشل التحقق من التوكن على Telegram ({type(e).__name__}). التوكن القديم زي ما هو.") from None
            if not isinstance(bot, dict) or bot.get("is_bot") is not True:
                raise hub.HubError("التوكن ده مش بتاع بوت Telegram. التوكن القديم زي ما هو.")
            bot_username = bot.get("username")
        tmp = None
        try:
            encrypted = dpapi_protect(token)
            path = os.path.abspath(self.settings().get("telegram_token_file") or default_token_file())
            parent = os.path.dirname(path)
            os.makedirs(parent, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="wb", dir=parent, prefix=".telegram-", delete=False) as f:
                tmp = f.name
                f.write(encrypted)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
            tmp = None
        except hub.HubError:
            raise
        except Exception:
            raise hub.HubError("مقدرناش نشفّر التوكن أو نحفظه. التوكن القديم زي ما هو.") from None
        finally:
            if tmp is not None:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        if bot_username:
            self.bot_username = bot_username
            self.last_ok_at = hub._now()
        self.last_error = None
        self.restart_if_enabled()
        return {"ok": True, "bot_username": self.bot_username}

    def clear_token(self):
        """يوقف الـ polling ويمسح ملف التوكن المشفّر."""
        self.stop()
        path = os.path.abspath(self.settings().get("telegram_token_file") or default_token_file())
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        except OSError:
            raise hub.HubError("مقدرناش نمسح ملف التوكن") from None
        self.bot_username = None
        self.last_error = None
        return {"ok": True}

    def restart_if_enabled(self):
        """يعيد تشغيل خيوط Telegram/التذكيرات بعد تغيير الإعدادات أو التوكن بدون قفل التطبيق."""
        self.stop()
        for thr in (self._poll_thread, self._remind_thread):
            if thr and thr.is_alive() and thr is not threading.current_thread():
                thr.join(timeout=1.5)
        if self.settings().get("telegram_enabled"):
            self.start()

    def _state_path(self):
        return self.store._path(STATE_FILE)

    def _load_offset(self, bot):
        """كل بوت ليه ترقيم لوحده. رقم بوت تاني كان بيخلي رسايل البوت الجديد تتجاهل."""
        try:
            with open(self._state_path(), encoding="utf-8") as f:
                doc = json.load(f)
            return int(doc.get("last_update_id", 0)) if doc.get("bot") == bot else 0
        except (OSError, ValueError, TypeError, AttributeError):
            return 0

    def _save_offset(self, update_id, bot):
        tmp = f"{self._state_path()}.{secrets.token_hex(4)}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"bot": bot, "last_update_id": int(update_id), "updated_at": hub._now()}, f)
        os.replace(tmp, self._state_path())

    def send_message(self, text):
        s = self.settings()
        chat_id = str(s.get("telegram_chat_id") or "").strip()
        if not chat_id:
            raise hub.HubError("رقم محادثة Telegram مش مضبوط في settings.json")
        token = load_token(s)
        if not token:
            raise hub.HubError("ملف توكن Telegram المشفّر (DPAPI) مش موجود")
        res = _tg_call(token, "sendMessage", {"chat_id": chat_id, "text": str(text)[:4000]})
        self.last_ok_at = hub._now()
        self.last_error = None
        return {"ok": True, "message_id": (res or {}).get("message_id")}

    def send_test(self):
        state = hub.build_state(self.store)
        c = state["report"]["counts"]
        msg = (
            f"✅ اختبار ربط Zizo Hub ناجح!\n"
            f"• المفتوح: {c['open']} (شغال: {c['doing']})\n"
            f"• ميعادها النهارده/فات: {c['due']}\n"
            f"• الوقت: {hub._now()}\n\n"
            f"جرّب تبعت /help لعرض الأوامر."
        )
        return self.send_message(msg)

    def start(self):
        s = self.settings()
        if not s.get("telegram_enabled"):
            return False
        if not s.get("telegram_chat_id") or not os.path.isfile(s.get("telegram_token_file") or default_token_file()):
            self.last_error = "الإعدادات ناقصة (telegram_chat_id أو ملف التوكن)"
            return False
        self.stop_event.set()
        self.stop_event = stop = threading.Event()       # إشارة لكل تشغيلة. لو اتشاركت، القديمة ترجع تشتغل مع الجديدة، ويحصل 409 وتذكيرات مكررة
        self._remind_thread = threading.Thread(target=self._remind_loop, args=(stop,), name="zizo-remind", daemon=True)
        self._poll_thread = threading.Thread(target=self._poll_loop, args=(stop,), name="zizo-tg-poll", daemon=True)
        self._remind_thread.start()
        self._poll_thread.start()
        return True

    def stop(self):
        self.stop_event.set()

    def check_reminders_once(self, now_dt=None):
        """يفحص كل المهام ويرسل التذكيرات المستحقة مرة واحدة فقط لكل مهمة (catch-up آمن)."""
        now_dt = now_dt or datetime.now()
        s = self.settings()
        if not s.get("telegram_enabled") or not s.get("telegram_chat_id"):
            return 0
        try:
            state = hub.build_state(self.store)
        except Exception:
            return 0
        proj_names = {p["id"]: p["name"] for p in state.get("projects") or []}
        sent_total = 0
        prev_by = self.store.by
        for t in state.get("tasks") or []:
            if not reminder_due(t, now_dt):
                continue
            try:
                self.send_message(format_reminder_text(t, proj_names.get(t.get("project"))))
                rem = dict(t["remind"])
                rem["sent_count"] = (rem.get("sent_count") if type(rem.get("sent_count")) is int else 0) + 1
                rem["last_sent_at"] = now_dt.strftime("%Y-%m-%d %H:%M")
                rem.pop("snooze_until", None)
                self.store.by = "telegram_reminder"
                hub.task_update(self.store, {"id": t["id"], "rev": t["rev"], "remind": rem})
                sent_total += 1
            except Exception as e:
                self.last_error = str(e)[:180]
            finally:
                self.store.by = prev_by
        return sent_total

    def _remind_loop(self, stop):
        # فحص أولي خفيف بعد 10 ثواني من التشغيل (single catch-up)
        if stop.wait(10):
            return
        while not stop.is_set():
            self.check_reminders_once()
            if stop.wait(CHECK_INTERVAL_S):
                break

    def _poll_loop(self, stop):
        try:
            tok = load_token(self.settings())
            if tok:
                me = _tg_call(tok, "getMe", timeout=10)
                self.bot_username = (me or {}).get("username")
                self.last_ok_at = hub._now()
        except Exception as e:
            self.last_error = str(e)[:180]
        bot, offset = None, 0
        while not stop.is_set():
            s = self.settings()
            if not s.get("telegram_enabled"):
                if stop.wait(5):
                    break
                continue
            allowed_chat = str(s.get("telegram_chat_id") or "").strip()
            try:
                tok = load_token(s)
                if not tok or not allowed_chat:
                    stop.wait(15)
                    continue
                if bot != tok.split(":")[0]:                # رقم البوت بس، والجزء السري مابيتكتبش
                    bot = tok.split(":")[0]
                    offset = self._load_offset(bot)
                updates = _tg_call(tok, "getUpdates",
                                   {"offset": offset + 1 if offset else 0, "timeout": 15, "allowed_updates": ["message"]},
                                   timeout=25) or []
                if stop.is_set():
                    break                   # اتقفلت وهي مستنية. الرسايل دي هتوصل للتشغيلة الجديدة
                for upd in updates:
                    uid = int(upd.get("update_id") or 0)
                    if uid <= offset:
                        continue
                    offset = uid
                    self._save_offset(offset, bot)
                    msg = upd.get("message") or {}
                    chat_id = str((msg.get("chat") or {}).get("id") or "")
                    text = str(msg.get("text") or "").strip()
                    if not chat_id or chat_id != allowed_chat or not text:
                        continue        # قائمة سماح صارمة: أي حساب تاني يتجاهل تماماً
                    reply = self.handle_command(text)
                    if reply:
                        self.send_message(reply)
                self.last_error = None
            except Exception as e:
                if stop.is_set():
                    break
                self.last_error = str(e)[:180]
                if stop.wait(5):
                    break

    def _stage_action(self, action, summary):
        code = secrets.token_hex(2).upper()
        with self.lock:
            now = time.monotonic()
            self.pending = {k: v for k, v in self.pending.items() if v["expires_at"] > now}
            self.pending[code] = {"action": action, "summary": summary, "expires_at": now + PENDING_TTL_S}
        return code

    def _execute_action(self, action):
        prev_by = self.store.by
        self.store.by = "telegram_agent"
        try:
            kind = action.get("action")
            if kind == "add_task":
                body = {"title": action["title"], "priority": action.get("priority") or "medium"}
                if action.get("project"):
                    body["project"] = action["project"]
                added = hub.task_add(self.store, body)
                return f"✅ اتضافت المهمة {added['id']}: {added['title']}"
            if kind == "done_task":
                tid = str(action.get("id") or "").upper()
                doc = self.store._read("tasks.json")[0]
                task = next((t for t in doc.get("tasks") or [] if t.get("id") == tid), None)
                if not task:
                    return f"⚠️ مفيش مهمة رقمها {tid}"
                hub.task_update(self.store, {"id": tid, "rev": hub._rev(task), "status": "done"})
                return f"✅ اتقفلت {tid} (خالص وما اتجرّبش — تقدر تأكد تجربتها من التطبيق)."
            if kind == "snooze_remind":
                tid = str(action.get("id") or "").upper()
                hours = max(1, min(72, int(action.get("hours") or 2)))
                doc = self.store._read("tasks.json")[0]
                task = next((t for t in doc.get("tasks") or [] if t.get("id") == tid), None)
                if not task:
                    return f"⚠️ مفيش مهمة رقمها {tid}"
                rem = dict(task.get("remind") or {"every_hours": hours, "enabled": True})
                rem["snooze_until"] = (datetime.now() + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")
                hub.task_update(self.store, {"id": tid, "rev": hub._rev(task), "remind": rem})
                return f"⏸️ اتأجل تذكير {tid} لـ {rem['snooze_until']}"
            return "⚠️ إجراء مش معروف."
        except hub.HubError as e:
            return f"⚠️ {e}"
        finally:
            self.store.by = prev_by

    def handle_command(self, text):
        """يعالج أوامر Telegram أو يحوّل الرسالة الحرة للمساعد المحلي."""
        text = str(text or "").strip()
        low = text.lower()
        if low in ("/start", "/help", "مساعدة", "اوامر"):
            return (
                "أهلاً! أوامر Zizo Hub:\n"
                "• /tasks — المهام المفتوحة والشغالة\n"
                "• /projects — المشاريع وعدد المهام\n"
                "• /next — المهمة الجاية\n"
                "• /add <اسم المهمة> — يجهّز إضافة مهمة (بتأكيد)\n"
                "• /done T-12 — يجهّز قفل مهمة (بتأكيد)\n"
                "• /snooze T-12 2h — يأجّل تذكير مهمة\n"
                "• /confirm <CODE> — تأكيد أي إجراء مقترح\n"
                "أو ابعت أي سؤال عادي بالبلدي والمساعد المحلي هيرد عليك."
            )
        state = hub.build_state(self.store)
        proj_names = {p["id"]: p["name"] for p in state.get("projects") or []}
        if low.startswith("/confirm"):
            parts = text.split()
            if len(parts) < 2:
                return "اكتب الكود زي كده: /confirm A1B2"
            code = parts[1].upper()
            with self.lock:
                item = self.pending.pop(code, None)
            if not item or item["expires_at"] < time.monotonic():
                return "⚠️ الكود مش موجود أو وقته خلص (10 دقايق)."
            return self._execute_action(item["action"])
        if low == "/tasks":
            rows = [t for t in state["tasks"] if not t.get("archived_at") and t.get("status") == "open"]
            rows.sort(key=lambda t: (t.get("state") != "doing", t.get("due_in") if t.get("due_in") is not None else 999))
            if not rows:
                return "مفيش مهام مفتوحة دلوقتي."
            lines = [f"• {t['id']} {'🔵' if t.get('state')=='doing' else '⚪'} {t['title'][:90]}"
                     + (f" ({proj_names.get(t.get('project'), t.get('project'))})" if t.get("project") else "")
                     for t in rows[:15]]
            extra = f"\n… وفيه {len(rows) - 15} كمان في التطبيق." if len(rows) > 15 else ""
            return "المهام المفتوحة:\n" + "\n".join(lines) + extra
        if low == "/projects":
            lines = [f"• {p['name']}: {len([t for t in state['tasks'] if not t.get('archived_at') and t.get('project')==p['id'] and t.get('status')=='open'])} مفتوحة"
                     for p in state["projects"][:25]]
            return "المشاريع:\n" + ("\n".join(lines) or "مفيش مشاريع لسه.")
        if low == "/next":
            ready, doing, _ = hub.next_tasks(state["tasks"], state["blocked"])
            if not ready and not doing:
                return "مفيش مهمة مفتوحة تتبدأ دلوقتي."
            t = ready[0] if ready else doing[0]
            return f"المهمة الجاية:\n• {t['id']}: {t['title']}"
        if low.startswith("/add "):
            title = text[5:].strip()
            if not title:
                return "اكتب اسم المهمة بعد /add"
            code = self._stage_action({"action": "add_task", "title": title}, title)
            return f"هضيف مهمة جديدة:\n«{title}»\n\nللتأكيد ابعت:\n/confirm {code}"
        if low.startswith("/done "):
            tid = text[6:].strip().upper()
            code = self._stage_action({"action": "done_task", "id": tid}, tid)
            return f"هقفل المهمة {tid} (خالص وما اتجرّبش).\n\nللتأكيد ابعت:\n/confirm {code}"
        if low.startswith("/snooze "):
            m = re.fullmatch(r"/snooze\s+(T-\d+)\s+(\d{1,2})h?", text, re.I)
            if not m:
                return "الصيغة: /snooze T-12 2h"
            return self._execute_action({"action": "snooze_remind", "id": m.group(1).upper(), "hours": int(m.group(2))})
        # رسالة حرة → المساعد المحلي (نص فقط، قراءة افتراضياً)
        res = local_agent.ask(text, state, self.settings())
        out = res.get("reply") or "حصل خطأ."
        if res.get("proposed_action"):
            act = res["proposed_action"]
            code = self._stage_action(act, str(act))
            out += f"\n\nلتنفيذ الاقتراح ده ابعت:\n/confirm {code}"
        if res.get("route"):
            out += f"\n\n({res['route']})"
        return out
