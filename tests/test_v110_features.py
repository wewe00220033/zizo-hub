# -*- coding: utf-8 -*-
"""اختبارات ميزات v1.10.0: due_time, project seq, project meta, remind, DPAPI, telegram commands, local_agent."""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import hub  # noqa: E402
import local_agent  # noqa: E402
import telegram_bridge  # noqa: E402


class V110Features(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        with open(os.path.join(self.root, "tasks.json"), "w", encoding="utf-8") as f:
            json.dump({"schema_version": 1, "tasks": []}, f)
        with open(os.path.join(self.root, "paths.json"), "w", encoding="utf-8") as f:
            json.dump({"schema_version": 1, "projects": [{"id": "P-001", "name": "Alpha", "path": self.root}]}, f)
        self.store = hub.Store(self.root)

    def test_project_seqs_are_independent_and_do_not_mutate_ids(self):
        a1 = hub.task_add(self.store, {"title": "A1", "project": "P-001"})
        b1 = hub.task_add(self.store, {"title": "B1", "project": "Beta"})
        a2 = hub.task_add(self.store, {"title": "A2", "project": "P-001"})
        st = hub.build_state(self.store)
        by_id = {t["id"]: t for t in st["tasks"]}
        self.assertEqual(by_id[a1["id"]]["seq"], 1)
        self.assertEqual(by_id[b1["id"]]["seq"], 1)
        self.assertEqual(by_id[a2["id"]]["seq"], 2)
        with open(os.path.join(self.root, "tasks.json"), encoding="utf-8") as f:
            raw = json.load(f)
        for t in raw["tasks"]:
            self.assertNotIn("seq", t)
            self.assertRegex(t["id"], r"^T-\d+$")

    def test_due_time_and_remind_validation_and_history(self):
        t = hub.task_add(self.store, {"title": "مهمة بميعاد", "due": "2026-12-30", "due_time": "14:30",
                                      "remind": {"every_hours": 4, "max_repeats": 3, "quiet_hours": "23:00-08:00"}})
        self.assertEqual(t["due_time"], "14:30")
        self.assertEqual(t["remind"]["every_hours"], 4)
        with self.assertRaises(hub.HubError):
            hub.task_add(self.store, {"title": "خطأ وقت", "due_time": "25:99"})
        with self.assertRaises(hub.HubError):
            hub.task_add(self.store, {"title": "خطأ تذكير", "remind": {"every_hours": 0}})
        with self.assertRaises(hub.HubError):
            hub.task_add(self.store, {"title": "خطأ هدوء", "remind": {"every_hours": 2, "quiet_hours": "bad"}})
        hist = hub.task_history(self.store, {"id": t["id"]})
        joined = " ".join(" ".join(x["changes"]) for x in hist["items"])
        self.assertIn("وقت الميعاد", joined)

    def test_project_meta_links_and_prompts(self):
        hub.project_meta_update(self.store, {"project": "P-001", "kind": "links", "op": "add",
                                             "label": "Docs", "url": "https://example.com"})
        hub.project_meta_update(self.store, {"project": "P-001", "kind": "prompts", "op": "add",
                                             "label": "Claude CLI", "text": "echo hi"})
        st = hub.build_state(self.store)
        proj = next(p for p in st["projects"] if p["id"] == "P-001")
        self.assertEqual(len(proj["links"]), 1)
        self.assertEqual(proj["links"][0]["label"], "Docs")
        self.assertEqual(len(proj["prompts"]), 1)
        self.assertEqual(proj["prompts"][0]["title"], "Claude CLI")
        pid_link = proj["links"][0]["id"]
        hub.project_meta_update(self.store, {"project": "P-001", "kind": "links", "op": "remove", "id": pid_link})
        st2 = hub.build_state(self.store)
        proj2 = next(p for p in st2["projects"] if p["id"] == "P-001")
        self.assertEqual(len(proj2["links"]), 0)

    def test_quiet_hours_and_reminder_due_logic(self):
        self.assertTrue(telegram_bridge.in_quiet_hours(datetime(2026, 12, 24, 23, 30), "23:00-08:00"))
        self.assertTrue(telegram_bridge.in_quiet_hours(datetime(2026, 12, 24, 7, 59), "23:00-08:00"))
        self.assertFalse(telegram_bridge.in_quiet_hours(datetime(2026, 12, 24, 12, 0), "23:00-08:00"))
        self.assertTrue(telegram_bridge.in_quiet_hours(datetime(2026, 12, 24, 15, 0), "14:00-16:00"))

        base = {"id": "T-01", "status": "open", "remind": {"every_hours": 3, "max_repeats": 2, "sent_count": 0, "quiet_hours": "23:00-08:00"}}
        self.assertTrue(telegram_bridge.reminder_due(base, datetime(2026, 12, 24, 12, 0)))
        self.assertFalse(telegram_bridge.reminder_due(base, datetime(2026, 12, 24, 2, 0)))
        done_t = {**base, "status": "done"}
        self.assertFalse(telegram_bridge.reminder_due(done_t, datetime(2026, 12, 24, 12, 0)))
        capped = {**base, "remind": {**base["remind"], "sent_count": 2}}
        self.assertFalse(telegram_bridge.reminder_due(capped, datetime(2026, 12, 24, 12, 0)))
        snoozed = {**base, "remind": {**base["remind"], "snooze_until": "2026-12-24 15:00"}}
        self.assertFalse(telegram_bridge.reminder_due(snoozed, datetime(2026, 12, 24, 12, 0)))
        self.assertTrue(telegram_bridge.reminder_due(snoozed, datetime(2026, 12, 24, 15, 1)))
        recent = {**base, "remind": {**base["remind"], "last_sent_at": "2026-12-24 11:00"}}
        self.assertFalse(telegram_bridge.reminder_due(recent, datetime(2026, 12, 24, 12, 30)))
        self.assertTrue(telegram_bridge.reminder_due(recent, datetime(2026, 12, 24, 14, 0)))

    def test_dpapi_roundtrip(self):
        if os.name != "nt":
            self.skipTest("Windows DPAPI only")
        secret = "123456:TEST_FAKE_DPAPI_VALUE"
        enc = telegram_bridge.dpapi_protect(secret)
        self.assertNotIn(b"TEST_FAKE_DPAPI_VALUE", enc)
        self.assertEqual(telegram_bridge.dpapi_unprotect(enc), secret)

    def test_telegram_commands_require_confirm_for_writes(self):
        bridge = telegram_bridge.TelegramBridge(self.store)
        self.assertIn("/tasks", bridge.handle_command("/help"))
        reply = bridge.handle_command("/add مهمة من تليجرام")
        self.assertIn("/confirm ", reply)
        code = reply.split("/confirm ")[1].strip().split()[0]
        # قبل التأكيد لا توجد مهام
        self.assertEqual(len(hub.build_state(self.store)["tasks"]), 0)
        done_msg = bridge.handle_command(f"/confirm {code}")
        self.assertIn("T-01", done_msg)
        self.assertEqual(len(hub.build_state(self.store)["tasks"]), 1)
        # منع إعادة استخدام نفس الكود
        self.assertIn("خلص", bridge.handle_command(f"/confirm {code}"))

    def test_local_agent_disabled_by_default_and_extracts_action(self):
        res = local_agent.ask("إيه المهام؟", hub.build_state(self.store), {})
        self.assertFalse(res["ok"])
        clean, action = local_agent._extract_action('هضيفها لك\n```json\n{"action":"add_task","title":"اختبار"}\n```')
        self.assertEqual(clean, "هضيفها لك")
        self.assertEqual(action["action"], "add_task")
        self.assertIsNone(local_agent._extract_action('```json\n{"action":"rm_rf"}\n```')[1])

    def test_local_agent_only_calls_models_the_user_chose_on_this_computer(self):
        state = hub.build_state(self.store)
        with mock.patch.object(local_agent, "_call_route", return_value="تمام") as call:
            for bad in (None, [], [{"url": "https://example.com/v1", "model": "m"}, {"url": "http://localhost:80@example.com/v1", "model": "m"}, {"url": "http://localhost.example.com/", "model": "m"}, {"url": "http://[x", "model": "m"}]):
                res = local_agent.ask("سؤال", state, {"assistant_enabled": True, "assistant_routes": bad})
                self.assertFalse(res["ok"])
                self.assertIn("assistant_routes", res["reply"])
            call.assert_not_called()
            res = local_agent.ask("سؤال", state, {"assistant_enabled": True, "assistant_routes": [{"name": "x", "url": "http://127.0.0.1:8080/v1/chat/completions", "model": "m"}]})
            self.assertEqual((res["ok"], res["route"], call.call_count), (True, "x", 1))

    def test_settings_telegram_whitelists_fields_only(self):
        hub.settings_telegram_update(self.store, {"telegram_enabled": True, "assistant_enabled": False, "telegram_chat_id": "123456"})
        with open(os.path.join(self.root, "settings.json"), encoding="utf-8") as f:
            doc = json.load(f)
        self.assertTrue(doc["telegram_enabled"])
        self.assertEqual(doc["telegram_chat_id"], "123456")
        with self.assertRaises(hub.HubError):
            hub.settings_telegram_update(self.store, {"telegram_chat_id": "not-a-number"})

    def test_telegram_status_never_exposes_token(self):
        bridge = telegram_bridge.TelegramBridge(self.store)
        st = bridge.status()
        self.assertIn("chat_id", st)
        self.assertNotIn("token", st)
        self.assertNotIn("telegram_token", json.dumps(st).lower())

    def test_save_verify_and_clear_token_dpapi(self):
        if os.name != "nt":
            self.skipTest("Windows DPAPI only")
        tok_file = os.path.join(self.root, "tok.bin")
        with open(os.path.join(self.root, "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"telegram_token_file": tok_file, "telegram_chat_id": "555555", "telegram_enabled": False}, f)
        bridge = telegram_bridge.TelegramBridge(self.store)
        # bad format rejected
        with self.assertRaises(hub.HubError):
            bridge.save_token("not-a-valid-token", verify=False)
        # save valid token via mocked getMe
        good_tok = "123456789:ABCdefGHIjklMNOpqrsTUVwxyz12345"
        with mock.patch.object(telegram_bridge, "_tg_call", return_value={"is_bot": True, "username": "demo_bot"}):
            res = bridge.save_token(good_tok, verify=True)
        self.assertTrue(res["ok"])
        self.assertEqual(res["bot_username"], "demo_bot")
        self.assertNotIn(good_tok, json.dumps(res))
        with open(tok_file, "rb") as f:
            raw = f.read()
        self.assertNotIn(good_tok.encode(), raw)
        self.assertEqual(telegram_bridge.dpapi_unprotect(raw), good_tok)
        # failed getMe leaves old file intact
        bad_tok = "987654321:ZZZyyyXXXwwwVVVuuuTTTsssRRR12345"
        with mock.patch.object(telegram_bridge, "_tg_call", side_effect=RuntimeError("Telegram HTTP 401")):
            with self.assertRaises(hub.HubError):
                bridge.save_token(bad_tok, verify=True)
        with open(tok_file, "rb") as f:
            self.assertEqual(telegram_bridge.dpapi_unprotect(f.read()), good_tok)
        # clear removes file
        bridge.clear_token()
        self.assertFalse(os.path.exists(tok_file))
        self.assertEqual(bridge.status()["chat_id"], "555555")

    def _bridge_with(self, token):
        with open(os.path.join(self.root, "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"schema_version": 1, "telegram_enabled": True, "telegram_chat_id": "555",
                       "telegram_token_file": os.path.join(self.root, "tok.bin")}, f)
        with open(os.path.join(self.root, "tok.bin"), "wb") as f:
            f.write(b"x")
        p = mock.patch.object(telegram_bridge, "load_token", side_effect=lambda s: token[0])
        p.start()
        self.addCleanup(p.stop)
        bridge = telegram_bridge.TelegramBridge(self.store)
        self.addCleanup(bridge.stop)
        return bridge

    def test_restart_retires_the_old_poll_loop(self):
        polling = set()

        def fake(token, method, payload=None, timeout=15):
            if method == "getUpdates":
                polling.add(threading.current_thread())
                time.sleep(2)                       # أطول من مهلة الانتظار في restart (1.5 ثانية)
                return []
            return {"username": "demo_bot"}

        bridge = self._bridge_with(["111:a"])
        with mock.patch.object(telegram_bridge, "_tg_call", side_effect=fake):
            bridge.start()
            old = bridge._poll_thread
            for _ in range(50):
                if old in polling:
                    break
                time.sleep(0.05)
            self.assertIn(old, polling)
            bridge.restart_if_enabled()
            self.assertIsNot(bridge._poll_thread, old)
            old.join(timeout=4)
            self.assertFalse(old.is_alive())
            self.assertTrue(bridge._poll_thread.is_alive())
            bridge.stop()
            bridge._poll_thread.join(timeout=4)

    def test_new_bot_does_not_inherit_the_old_bots_message_number(self):
        with open(os.path.join(self.root, telegram_bridge.STATE_FILE), "w", encoding="utf-8") as f:
            json.dump({"last_update_id": 900000}, f)     # شكل الملف القديم من بوت تاني
        asked, sent, done = [], [], threading.Event()

        def fake(token, method, payload=None, timeout=15):
            if method == "getUpdates":
                asked.append(payload["offset"])
                if len(asked) == 1:
                    return [{"update_id": 42, "message": {"chat": {"id": 555}, "text": "/help"}}]
                done.set()
                time.sleep(0.05)
                return []
            if method == "sendMessage":
                sent.append(payload["text"])
                return {"message_id": 1}
            return {"username": "demo_bot"}

        bridge = self._bridge_with(["222:secretpart"])
        with mock.patch.object(telegram_bridge, "_tg_call", side_effect=fake):
            bridge.start()
            self.assertTrue(done.wait(5))
            bridge.stop()
            bridge._poll_thread.join(timeout=3)
        self.assertEqual(asked[:2], [0, 43])
        self.assertEqual(len(sent), 1)
        with open(os.path.join(self.root, telegram_bridge.STATE_FILE), encoding="utf-8") as f:
            raw = f.read()
        self.assertNotIn("secretpart", raw)
        self.assertEqual(bridge._load_offset("222"), 42)
        self.assertEqual(bridge._load_offset("333"), 0)

    def test_telegram_refusals_are_explained_without_the_token(self):
        for code in (400, 401, 403, 409):
            err = urllib.error.HTTPError("https://x/bot1:SECRET/m", code, "no", {}, None)
            with mock.patch.object(telegram_bridge.urllib.request, "urlopen", side_effect=err):
                with self.assertRaises(hub.HubError) as cm:
                    telegram_bridge._tg_call("1:SECRET", "sendMessage", {})
            self.assertIn(str(code), str(cm.exception))
            self.assertNotIn("SECRET", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
