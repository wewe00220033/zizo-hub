# -*- coding: utf-8 -*-
"""اختبارات Zizo Hub على سيرفر HTTP حقيقي وملفات مؤقتة. التشغيل من جذر المشروع: python -m unittest discover tests"""
import http.client
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))
import hub  # noqa: E402

INBOX = ("# الوارد\n\n> شرح\n\n- [ ] أحجز موعد — 2026-01-10 08:00 `V-00000001`\n"
         "- [x] أكلم المورّد — الخميس — 2026-01-09 09:00 `V-00000002`\n- [ ] سطر بلا رقم\n- [ ] مهمة تالتة `V-00000003`\n")


NOW = r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$"           # التواريخ الجديدة بالساعة من غير ثواني


def _days_ago(n):
    return (date.today() - timedelta(days=n)).isoformat()


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.put("tasks.json", {"schema_version": 1, "custom": {"n": 13}, "tasks": [
            {"id": "T-01", "ref_id": "REF-2026-01-10-01", "title": "قديمة", "status": "done", "priority": "high", "phase": "p", "evidence": "x", "extra": {"k": 1}},
            {"id": "T-17", "ref_id": "R", "title": "أول مهمة (V-00000001)", "status": "open", "priority": "medium", "phase": "p", "evidence": ""}]})
        self.put("resume_state.json", {"state": "S", "counts": {"total": 0}, "last_updated": "2026-01-01", "next_step": "مهم"})
        self.put("paths.json", {"projects": [{"id": "x", "name": "x", "path": self.root}, {"id": "y", "name": "y", "path": self.root + "/nope"}]})
        self.put("references.json", {"references": []})
        self.server = hub.Server(0, hub.Store(self.root))
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def fresh(self, stamp):
        """تاريخ بالساعة، ومن دقيقة بالكتير."""
        self.assertRegex(stamp, NOW)
        self.assertLess(abs((datetime.now() - datetime.fromisoformat(stamp)).total_seconds()), 150)

    def file(self, name):
        return os.path.join(self.root, name)

    def put(self, name, value):
        with open(self.file(name), "w", encoding="utf-8", newline="\n") as f:
            f.write(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2) + "\n")

    def raw(self, name):
        with open(self.file(name), "rb") as f:
            return f.read()

    def get_json(self, name):
        return json.loads(self.raw(name))

    def req(self, method, path, body=None, **headers):
        base = {"Host": f"127.0.0.1:{self.port}"}
        if method == "POST":
            base.update({"Origin": f"http://127.0.0.1:{self.port}", "Content-Type": "application/json"})
        base.update({k.replace("_", "-"): v for k, v in headers.items()})
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
            c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for k, v in base.items():
                if v is not None:
                    c.putheader(k, v)
            if data is not None and "Content-Length" not in base:
                c.putheader("Content-Length", str(len(data)))
            c.endheaders(data)
            r = c.getresponse()
            raw = r.read()
            return r.status, (json.loads(raw) if "json" in r.headers["Content-Type"] else raw.decode()), r.headers
        finally:
            c.close()

    def ok(self, path, body):
        code, state, _ = self.req("POST", "/api/" + path, body)
        self.assertEqual(code, 200, state)
        return state

    def fail(self, path, body, code):
        got, out, _ = self.req("POST", "/api/" + path, body)
        self.assertEqual(got, code, out)
        return out["error"]

    def state(self):
        return self.req("GET", "/api/state")[1]


class Tasks(Base):
    def test_add_and_update_keep_everything_else(self):
        s = self.ok("task/add", {"title": "  جديدة ", "priority": "high"})
        new = s["tasks"][-1]
        self.assertEqual((new["id"], new["title"], new["status"]), ("T-18", "جديدة", "open"))
        self.fresh(new["created_at"])
        s = self.ok("task/update", {"id": "T-18", "rev": new["rev"], "status": "done", "evidence": "تم"})
        self.fresh(s["tasks"][-1]["done_at"])
        self.fresh(s["tasks"][-1]["updated_at"])
        doc = self.get_json("tasks.json")
        self.assertEqual(doc["custom"], {"n": 13})
        self.assertEqual(doc["tasks"][0]["extra"], {"k": 1})
        self.assertNotIn("rev", doc["tasks"][-1])
        resume = self.get_json("resume_state.json")
        self.assertEqual(resume["counts"], {"total": 3, "done": 2, "open": 1, "deferred": 0, "missed": 0})
        self.assertEqual(resume["next_step"], "مهم")

    def test_bad_values_are_rejected_and_file_untouched(self):
        before, rev = self.raw("tasks.json"), self.state()["tasks"][0]["rev"]
        for path, body, code in [("task/add", {"title": " "}, 400), ("task/add", {"title": "x" * 501}, 400), ("task/add", {"title": 5}, 400),
                                 ("task/add", {"title": "x", "priority": ["high"]}, 400), ("task/update", {"id": "T-01", "rev": rev, "status": "deleted"}, 400),
                                 ("task/update", {"id": "T-99", "rev": rev}, 404), ("task/update", {"id": "T-01"}, 412)]:
            self.fail(path, body, code)
        self.assertEqual(self.raw("tasks.json"), before)

    def test_edit_made_by_another_program_is_never_overwritten(self):
        rev = self.state()["tasks"][0]["rev"]
        doc = self.get_json("tasks.json")
        doc["tasks"][0]["title"] = "عدّلها محرر تاني"
        doc["tasks"].append({"id": "T-30", "title": "من محرر", "status": "open"})
        self.put("tasks.json", doc)
        self.assertIn("من برّه", self.fail("task/update", {"id": "T-01", "rev": rev, "title": "كلامي"}, 412))
        s = self.ok("task/add", {"title": "جديدة"})
        self.assertEqual([t["title"] for t in s["tasks"]], ["عدّلها محرر تاني", "أول مهمة (V-00000001)", "من محرر", "جديدة"])
        self.assertEqual(s["tasks"][-1]["id"], "T-31")

    def test_edit_landing_in_the_middle_of_a_save_is_kept(self):
        real, hits = hub.Store._backup, []

        def backup(store, name):
            real(store, name)
            if name == "tasks.json" and not hits:
                hits.append(1)
                doc = self.get_json(name)
                doc["tasks"].append({"id": "T-40", "title": "وصلت أثناء الحفظ", "status": "open"})
                self.put(name, doc)
        with mock.patch.object(hub.Store, "_backup", backup):
            s = self.ok("task/add", {"title": "جديدة"})
        self.assertEqual([t["id"] for t in s["tasks"]], ["T-01", "T-17", "T-40", "T-41"])

    def test_parallel_saves_lose_nothing(self):
        ts = [threading.Thread(target=self.ok, args=("task/add", {"title": f"م{i}"})) for i in range(12)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        tasks = self.get_json("tasks.json")["tasks"]
        self.assertEqual(len(tasks), 14)
        self.assertEqual(len({t["id"] for t in tasks}), 14)


class Tested(Base):
    """المبدأ: «خالص» وحدها لا تعني أنه اتجرّب."""

    def update(self, **body):
        rev = next(t["rev"] for t in self.state()["tasks"] if t["id"] == "T-17")
        return next(t for t in self.ok("task/update", {"id": "T-17", "rev": rev, **body})["tasks"] if t["id"] == "T-17")

    def test_closing_is_untested_until_someone_says_so(self):
        self.assertEqual(self.update(status="done")["state"], "untested")
        self.assertEqual(self.update(tested=True)["state"], "tested")
        self.assertEqual(self.update(status="done")["state"], "tested")      # نفس الحالة تاني: لا تمسح العلامة
        self.assertEqual(self.update(tested=False)["state"], "untested")
        self.assertEqual(self.update(status="done", tested=True)["state"], "tested")
        self.assertEqual(self.update(status="open")["state"], "open")
        self.assertNotIn("tested", self.get_json("tasks.json")["tasks"][1])
        self.assertEqual(self.update(status="done")["state"], "untested")

    def test_only_a_finished_task_can_be_tested(self):
        before, rev = self.raw("tasks.json"), self.state()["tasks"][1]["rev"]
        for body, code in (({"tested": True}, 400), ({"status": "deferred", "tested": True}, 400), ({"status": "done", "tested": "yes"}, 400), ({"status": "done", "tested": 1}, 400)):
            self.fail("task/update", {"id": "T-17", "rev": rev, **body}, code)
        self.assertEqual(self.raw("tasks.json"), before)

    def test_old_finished_tasks_are_left_undecided(self):
        s = self.state()
        self.assertEqual((s["tasks"][0]["state"], s["report"]["counts"]["unmarked"], s["report"]["counts"]["done"]), ("done", 1, 1))
        s = self.ok("task/update", {"id": "T-01", "rev": s["tasks"][0]["rev"], "title": "اسم جديد"})
        self.assertEqual(s["tasks"][0]["state"], "done")
        self.assertNotIn("tested", self.get_json("tasks.json")["tasks"][0])

    def test_report_separates_them(self):
        self.update(status="done")
        r = self.state()["report"]
        self.assertEqual((r["counts"]["tested"], r["counts"]["untested"], r["tasks"]["untested"]), (0, 1, ["T-17"]))
        for part in ("متجرّب 0، ما اتجرّبش 1، مش متحدد 1", "## خالص وما اتجرّبش (1)", "T-17 · أول مهمة (V-00000001) — خالص وما اتجرّبش"):
            self.assertIn(part, r["text"])


class Lists(Base):
    def item(self, state, key="sections"):
        return state[key][-1]

    def test_life_cycle(self):
        x = self.item(self.ok("list/add", {"list": "sections", "name": " بوتات "}))
        self.assertEqual((x["id"], x["name"]), ("S-01", "بوتات"))
        self.assertEqual(self.item(self.ok("list/add", {"list": "types", "name": "بحث"}), "types")["id"], "K-01")
        s = self.ok("task/add", {"title": "في قسم", "section": "S-01", "type": "K-01"})
        self.assertEqual((s["tasks"][-1]["section"], s["tasks"][-1]["type"]), ("S-01", "K-01"))
        x = self.item(self.ok("list/rename", {"list": "sections", "id": "S-01", "rev": x["rev"], "name": "بوتات تليجرام"}))
        x = self.item(self.ok("list/archive", {"list": "sections", "id": "S-01", "rev": x["rev"]}))
        self.fail("task/add", {"title": "x", "section": "S-01"}, 400)
        task = self.state()["tasks"][-1]                                     # المهمة القديمة تحتفظ بقسمها المؤرشف
        task = self.ok("task/update", {"id": task["id"], "rev": task["rev"], "section": "S-01", "title": "لسه في قسمها"})["tasks"][-1]
        self.assertEqual((task["section"], task["title"]), ("S-01", "لسه في قسمها"))
        self.ok("list/restore", {"list": "sections", "id": "S-01", "rev": x["rev"]})
        task = self.ok("task/update", {"id": task["id"], "rev": task["rev"], "section": ""})["tasks"][-1]
        self.assertNotIn("section", self.get_json("tasks.json")["tasks"][-1])
        saved = self.get_json("tasks.json")
        self.assertEqual((saved["custom"], "rev" in saved["sections"][0]), ({"n": 13}, False))

    def test_bad_values_change_nothing(self):
        x = self.item(self.ok("list/add", {"list": "sections", "name": "Bots"}))
        before = self.raw("tasks.json")
        for path, body, code in [("list/add", {"list": "sections", "name": "bots"}, 409), ("list/add", {"list": "sections", "name": " "}, 400), ("list/add", {"list": "tasks", "name": "x"}, 400),
                                 ("list/add", {"list": ["sections"], "name": "x"}, 400), ("list/rename", {"list": "sections", "id": "S-01", "rev": "old", "name": "x"}, 412),
                                 ("list/archive", {"list": "types", "id": "S-01", "rev": x["rev"]}, 404), ("task/add", {"title": "x", "section": "S-99"}, 400), ("task/add", {"title": "x", "type": "S-01"}, 400)]:
            self.fail(path, body, code)
        self.assertEqual(self.raw("tasks.json"), before)

    def test_broken_list_is_reported_and_tasks_still_show(self):
        self.put("tasks.json", {"sections": "x", "tasks": [{"id": "T-01", "title": "a", "status": "open"}]})
        s = self.state()
        self.assertEqual((len(s["tasks"]), s["sections"], len(s["errors"])), (1, [], 1))


class TaskItems(Base):
    def add(self, **body):
        return self.ok("task/add", {"title": "تجميع", **body})["tasks"][-1]

    def test_progress_follows_the_entries_and_stops_at_100(self):
        t = self.add(target_count=4)
        self.assertEqual(t["progress"], {"done": 0, "target": 4, "percent": 0})
        t = self.ok("task/update", {"id": t["id"], "add_entries": ["أ", "ب", " أ ", ""]})["tasks"][-1]
        self.assertEqual((t["progress"]["done"], t["progress"]["percent"]), (3, 75))      # المكرر لا يُحسب، والفاضي = واحد كمان
        self.assertIn("متضاف", self.fail("task/update", {"id": t["id"], "add_entries": ["ب"]}, 409))
        t = self.ok("task/update", {"id": t["id"], "add_entries": ["", "", ""]})["tasks"][-1]
        self.assertEqual((t["progress"]["done"], t["progress"]["percent"], t["status"]), (6, 100, "open"))
        self.assertIn("(6 من 4، 100%)", self.state()["report"]["text"])
        t = self.ok("task/update", {"id": t["id"], "rev": t["rev"], "target_count": None})["tasks"][-1]
        self.assertEqual((t["progress"], len(t["entries"])), (None, 6))
        self.assertNotIn("progress", self.get_json("tasks.json")["tasks"][-1])

    def test_removed_item_leaves_the_count_and_can_come_back(self):
        t = self.add(target_count=2, add_entries=["أ", "ب"])
        t = self.ok("task/update", {"id": t["id"], "remove_item": {"list": "entries", "id": "E-1"}})["tasks"][-1]
        self.assertEqual((t["progress"]["percent"], t["entries"][0]["text"], bool(t["entries"][0]["removed_at"])), (50, "أ", True))
        t = self.ok("task/update", {"id": t["id"], "restore_item": {"list": "entries", "id": "E-1"}})["tasks"][-1]
        self.assertEqual(t["progress"]["percent"], 100)
        self.fail("task/update", {"id": t["id"], "remove_item": {"list": "entries", "id": "E-9"}}, 404)
        self.fail("task/update", {"id": t["id"], "remove_item": {"list": "title", "id": "E-1"}}, 400)
        self.fail("task/update", {"id": t["id"], "remove_item": "E-1"}, 400)

    def test_links_and_notes(self):
        t = self.add(add_links=[{"url": "https://example.com/a?b=1", "label": "الموقع"}, {"url": "C:\\Projects\\app"}], add_notes=["المشكلة 403 مش 402"])
        self.assertEqual([(x["id"], x["url"], x["label"]) for x in t["links"]], [("L-1", "https://example.com/a?b=1", "الموقع"), ("L-2", "C:\\Projects\\app", "")])
        self.assertEqual(t["notes"][0]["text"], "المشكلة 403 مش 402")
        before = self.raw("tasks.json")
        for url in ("javascript:alert(1)", "file:///C:/x", "ftp://x", "example.com", "https://", "https://a b", "", "\\\\server\\x", "C:\\a\nb", None, 5):
            self.fail("task/update", {"id": t["id"], "add_links": [{"url": url}]}, 400)
        for url in ("https://user:abc@github.com/x.git", "https://abc@github.com/x.git"):
            self.assertIn("توكن", self.fail("task/update", {"id": t["id"], "add_links": [{"url": url}]}, 400))
        for body in ({"add_links": ["https://example.com"]}, {"add_links": {}}, {"add_notes": [""]}, {"add_notes": []}, {"add_entries": ["x"] * 201}, {"add_entries": "x"}, {"add_entries": [5]}):
            self.fail("task/update", {"id": t["id"], **body}, 400)
        self.assertEqual(self.raw("tasks.json"), before)

    def test_bad_targets(self):
        for target in (0, -1, 2001, 1.5, "20", True, [5]):
            self.fail("task/add", {"title": "x", "target_count": target}, 400)

    def test_adding_an_item_never_waits_for_the_latest_copy_but_fields_do(self):
        t = self.add()
        self.ok("task/update", {"id": t["id"], "rev": t["rev"], "title": "وكيل غيّرها"})
        got = self.ok("task/update", {"id": t["id"], "rev": t["rev"], "add_notes": ["ملاحظتي"]})["tasks"][-1]
        self.assertEqual((got["title"], got["notes"][0]["text"]), ("وكيل غيّرها", "ملاحظتي"))
        self.fail("task/update", {"id": t["id"], "rev": t["rev"], "add_notes": ["x"], "title": "كلامي"}, 412)

    def test_items_written_by_hand_in_another_shape_are_not_lost(self):
        doc = self.get_json("tasks.json")
        doc["tasks"][1]["notes"] = ["كتبها حد باليد"]
        self.put("tasks.json", doc)
        self.assertEqual(self.state()["tasks"][1]["notes"], [])
        self.fail("task/update", {"id": "T-17", "add_notes": ["جديدة"]}, 500)
        self.assertEqual(self.get_json("tasks.json")["tasks"][1]["notes"], ["كتبها حد باليد"])

    def test_steps_give_the_progress_and_can_be_reopened(self):
        t = self.add(add_steps=["أول", "تاني", "تالت"])
        self.assertEqual(([x["id"] for x in t["steps"]], t["progress"]), (["B-1", "B-2", "B-3"], {"done": 0, "target": 3, "percent": 0}))
        t = self.ok("task/update", {"id": t["id"], "done_steps": ["B-1", "B-3"]})["tasks"][-1]
        self.assertEqual((t["progress"], t["status"]), ({"done": 2, "target": 3, "percent": 66}, "open"))
        self.fresh(t["steps"][0]["done_at"])
        self.assertIn("(2 من 3، 66%)", self.state()["report"]["text"])
        t = self.ok("task/update", {"id": t["id"], "reopen_steps": ["B-1"], "done_steps": ["B-2"], "remove_item": {"list": "steps", "id": "B-3"}})["tasks"][-1]
        self.assertEqual((t["progress"], len(t["steps"])), ({"done": 1, "target": 2, "percent": 50}, 3))
        before = self.raw("tasks.json")
        for body, code in (({"done_steps": ["B-9"]}, 404), ({"done_steps": ["B-1", "B-3"]}, 404), ({"done_steps": []}, 400), ({"done_steps": "B-1"}, 400), ({"reopen_steps": [["B-1"]]}, 404),
                           ({"add_steps": [""]}, 400), ({"add_steps": ["أول"]}, 409)):
            self.fail("task/update", {"id": t["id"], **body}, code)
        self.assertEqual(self.raw("tasks.json"), before)
        t = self.ok("task/update", {"id": t["id"], "target_count": 4, "rev": t["rev"]})["tasks"][-1]        # مهمة تجميع: النسبة من البنود
        self.assertEqual(t["progress"], {"done": 0, "target": 4, "percent": 0})

    def test_old_dates_without_an_hour_stay_as_they_are(self):
        doc = self.get_json("tasks.json")
        doc["tasks"] += [{"id": "T-20", "title": "قديمة", "status": "open", "created_at": _days_ago(9)},
                         {"id": "T-21", "title": "بالساعة", "status": "open", "created_at": _days_ago(9) + " 23:59"},
                         {"id": "T-22", "title": "خلصت", "status": "done", "created_at": _days_ago(9), "done_at": _days_ago(1)}]
        self.put("tasks.json", doc)
        before, s = self.raw("tasks.json"), self.state()
        self.assertEqual([(t["created"], t["age"]) for t in s["tasks"][-3:-1]], [(_days_ago(9), 9), (_days_ago(9) + " 23:59", 9)])
        self.assertEqual((s["report"]["tasks"]["stale"][-2:], "T-22" in s["report"]["tasks"]["recent_done"]), (["T-20", "T-21"], True))
        self.assertEqual(self.raw("tasks.json"), before)
        t = self.ok("task/update", {"id": "T-20", "rev": s["tasks"][-3]["rev"], "priority": "high"})["tasks"][-3]
        self.assertEqual(t["created_at"], _days_ago(9))
        self.fresh(t["updated_at"])

    def test_a_started_task_is_still_open_for_older_programs(self):
        t = self.add(status="in_progress")
        self.assertEqual((t["status"], t["state"]), ("open", "doing"))
        self.fresh(t["started_at"])
        s = self.state()
        self.assertEqual((s["report"]["counts"]["doing"], s["report"]["tasks"]["doing"], t["id"] in s["report"]["tasks"]["open"]), (1, [t["id"]], True))
        self.assertEqual(self.get_json("resume_state.json")["counts"]["open"], 2)

        def move(**body):
            now = next(x for x in self.state()["tasks"] if x["id"] == t["id"])
            return self.ok("task/update", {"id": t["id"], "rev": now["rev"], **body})["tasks"][-1]
        doc = self.get_json("tasks.json")
        doc["tasks"][-1]["started_at"] = "2026-01-05 09:30"
        self.put("tasks.json", doc)
        self.assertEqual(move(status="deferred")["state"], "deferred")
        self.assertEqual((move(status="in_progress")["started_at"], self.state()["tasks"][-1]["state"]), ("2026-01-05 09:30", "doing"))      # رجعت بعد تأجيل: نفس البداية
        done = move(status="done")
        self.assertEqual((done["state"], done["started_at"]), ("untested", "2026-01-05 09:30"))
        self.fresh(move(status="in_progress")["started_at"])        # اتقفلت ورجعت: بداية جديدة
        back = move(status="open")
        self.assertEqual((back["state"], "started_at" in back), ("open", False))
        self.fail("task/add", {"title": "x", "status": "done"}, 400)

    def test_starting_a_step_starts_the_task(self):
        t = self.add(add_steps=["أول", "تاني"])
        t = self.ok("task/update", {"id": t["id"], "start_steps": ["B-1"]})["tasks"][-1]
        self.assertEqual((t["state"], t["steps"][0]["started_at"], "started_at" in t["steps"][1]), ("doing", t["started_at"], False))
        t = self.ok("task/update", {"id": t["id"], "done_steps": ["B-1"], "start_steps": ["B-2"]})["tasks"][-1]
        self.fresh(t["steps"][0]["done_at"])
        self.assertEqual([(bool(x.get("started_at")), bool(x.get("done_at"))) for x in t["steps"]], [(True, True), (True, False)])
        t = self.ok("task/update", {"id": t["id"], "reopen_steps": ["B-1", "B-2"]})["tasks"][-1]
        self.assertEqual([set(x) & {"started_at", "done_at"} for x in t["steps"]], [set(), set()])
        t = self.ok("task/update", {"id": t["id"], "rev": t["rev"], "status": "done"})["tasks"][-1]
        self.assertIn(t["id"], self.fail("task/update", {"id": t["id"], "start_steps": ["B-1"]}, 409))

    def test_missing_hours_come_back_from_the_history_only(self):
        t = self.add()
        self.ok("task/update", {"id": t["id"], "rev": t["rev"], "status": "done"})
        doc = self.get_json("tasks.json")
        doc["tasks"][-1].update(created_at=t["created_at"][:10], done_at=t["created_at"][:10])       # زي ما كان وسيط قديم بيحفظ
        doc["tasks"][1]["created_at"] = "2026-01-02"                                              # مالهاش سجل
        doc["tasks"].append({**doc["tasks"][-1], "id": "T-90", "created_at": "2026-01-03", "done_at": None, "status": "open"})
        self.put("tasks.json", doc)
        with open(self.file("changes.ndjson"), "a", encoding="utf-8") as f:
            f.write('سطر تالف\n[1]\n{"file": "tasks.json", "action": "task_add", "id": "T-90", "at": "2026-01-04 10:00"}\n')      # يوم مختلف: مايتاخدش بيه
        s = self.req("GET", "/api/sync?since=")[1]["state"]["tasks"]
        self.assertEqual((s[1]["created_at"], s[-1]["created_at"]), ("2026-01-02", "2026-01-03"))
        self.fresh(s[-2]["created_at"])
        self.fresh(s[-2]["done_at"])
        before = self.raw("tasks.json"), self.raw("changes.ndjson")
        hub.fill_hours(self.server.store)
        self.assertEqual((self.raw("tasks.json"), self.raw("changes.ndjson")), before)

    def test_a_task_added_in_the_app_says_so(self):
        self.assertEqual(self.ok("task/add", {"title": "بإيدي"})["tasks"][-1]["app"], "يدوي")
        self.assertIsNone(self.state()["tasks"][1]["app"])        # قديمة ومحدش عارف مين كتبها

    def test_untouched_tasks_keep_their_exact_shape(self):
        before = self.get_json("tasks.json")["tasks"]
        self.add(target_count=3, add_entries=["x"])
        self.assertEqual(self.get_json("tasks.json")["tasks"][:2], before)


class Projects(Base):
    """المهمة تعرف مشروعها وتطبيقها ومحادثتها، والمشروع يفضل في مكانه."""

    def setUp(self):
        super().setUp()
        self.code = self.file("My_App")
        os.makedirs(os.path.join(self.code, "src"))
        self.put("paths.json", {"projects": [{"id": "app", "name": "My_App (Telegram)", "path": self.code.replace("\\", "/")}, {"id": "docs", "name": "كتاب الأسئلة", "path": self.root + "/docs"},
                                             {"id": "part", "name": "كود التطبيق", "path": self.root + "/open", "part_of": "app"}, {"id": "old", "name": "قديم", "path": self.root + "/old", "archived_at": "2026-01-01"}]})

    def task(self, id):
        return next(t for t in self.state()["tasks"] if t["id"] == id)

    def set(self, id="T-17", **body):
        self.ok("task/update", {"id": id, "rev": self.task(id)["rev"], **body})
        return next(t for t in self.get_json("tasks.json")["tasks"] if t["id"] == id)

    def test_a_name_an_id_or_a_folder_all_mean_the_same_project(self):
        for value in ("app", "My_App (Telegram)", "my app", "MY_APP", self.code, self.code.upper(), os.path.join(self.code, "src", "deep"), "part", "كود التطبيق", self.root + "/open/x"):
            self.assertEqual(self.set(project=value)["project"], "app", value)
            self.set(project=None)
        self.assertEqual(self.set(project="كتاب الاسئله")["project"], "docs")
        self.assertEqual(self.set(project=self.code + "2")["project"], "My_App2")       # مجلد جاره بنفس البداية مش هو

    def test_an_unknown_name_is_kept_as_written_and_spelled_one_way(self):
        self.assertEqual(self.set(project="  دليل الأدوات ")["project"], "دليل الأدوات")
        self.assertEqual(self.set("T-01", project="دليل الادوات")["project"], "دليل الأدوات")
        found = {p["id"]: p for p in self.state()["projects"]}
        self.assertEqual((found["دليل الأدوات"]["places"], found["app"]["places"], "part" in found, "old" in found), ([], ["app", "part"], False, False))
        self.assertNotIn("project", self.set(project=""))

    def test_projects_never_copy_or_touch_the_folders(self):
        before = sorted(os.listdir(self.code))
        self.set(project="app")
        self.assertEqual((sorted(os.listdir(self.code)), self.get_json("paths.json")["projects"][0]["path"]), (before, self.code.replace("\\", "/")))

    def test_app_and_chat(self):
        t = self.set(app="claude-code", session_id=" ses_1 ", session_title="محادثة\nطويلة")
        self.assertEqual((t["app"], t["session_id"], t["session_title"]), ("Claude Code", "ses_1", "محادثة طويلة"))
        for sent, saved in (("opencode", "OpenCode"), ("antigravity-client", "Antigravity"), ("Alpha Code", "AlphaCode"), ("Cursor", "Cursor")):
            self.assertEqual(self.set(app=sent)["app"], saved)
        t = self.set(app="", session_id=None, session_title="")
        self.assertFalse({"app", "session_id", "session_title"} & set(t))

    def test_bad_values_change_nothing(self):
        before = self.raw("tasks.json")
        for body in ({"project": "x" * 121}, {"project": 5}, {"app": ["x"]}, {"session_id": "x" * 201}, {"pinned": "yes"}, {"archived": 1}, {"pinned": None}):
            self.fail("task/update", {"id": "T-17", "rev": self.task("T-17")["rev"], **body}, 400)
        self.assertEqual(self.raw("tasks.json"), before)

    def test_pin_is_a_mark_that_comes_and_goes(self):
        self.assertIs(self.set(pinned=True)["pinned"], True)
        self.assertNotIn("pinned", self.set(pinned=False))

    def test_archive_hides_from_every_count_and_deletes_nothing(self):
        t = self.set(archived=True)
        self.fresh(t["archived_at"])
        state, saved = self.state(), self.get_json("resume_state.json")["counts"]
        self.assertEqual((state["report"]["counts"]["open"], state["report"]["counts"]["total"], state["report"]["counts"]["archived"], saved["open"], saved["total"]), (0, 1, 1, 0, 1))
        self.assertNotIn("T-17", state["report"]["text"])
        self.assertEqual(len(state["tasks"]), 2)
        self.assertNotIn("archived_at", self.set(archived=False))
        self.assertEqual(self.get_json("resume_state.json")["counts"]["open"], 1)

    def test_old_tasks_get_their_app_from_who_recorded_them_without_a_write(self):
        doc = self.get_json("tasks.json")
        doc["tasks"] += [{"id": "T-18", "title": "a", "status": "open", "created_by": "claude-code"}, {"id": "T-19", "title": "b", "status": "open", "inbox_id": "V-00000009"}]
        self.put("tasks.json", doc)
        self.put("settings.json", {"inbox_app": "telegram"})
        before = self.raw("tasks.json")
        self.assertEqual([(t["app"], t["app_saved"]) for t in self.state()["tasks"][-2:]], [("Claude Code", False), ("Telegram", False)])
        self.assertEqual(self.raw("tasks.json"), before)

    def test_inbox_tasks_say_where_they_came_from(self):
        self.put("inbox.md", INBOX)
        self.put("settings.json", {"inbox_app": "Telegram"})
        self.ok("inbox/merge", {"ids": ["V-00000003"]})
        self.assertEqual(self.get_json("tasks.json")["tasks"][-1]["app"], "Telegram")

    def test_export_text_and_file(self):
        t = self.set(project="app", session_id="ses_9", add_steps=["أول فرع"], add_notes=["ملاحظة"], evidence="دليل")
        with mock.patch.object(hub, "_explorer") as shown:
            status, out, _ = self.req("POST", "/api/export", {"id": "T-17"})
            self.assertEqual((status, set(out), os.path.exists(self.file("exports"))), (200, {"text"}, False))
            for part in (t["title"], "My_App (Telegram)", "Session ID: ses_9", "- [ ] B-1 أول فرع", "ملاحظة", "دليل"):
                self.assertIn(part, out["text"])
            shown.assert_not_called()
            status, out, _ = self.req("POST", "/api/export", {"id": "T-17", "file": True})
            shown.assert_called_once()
        with open(self.file("exports/T-17.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), out["text"])
        self.assertEqual(os.listdir(self.file("exports")), ["T-17.md"])

    def test_export_never_leaves_its_folder(self):
        self.put("tasks.json", {"tasks": [{"id": "..\\..\\x", "title": "a", "status": "open"}]})
        with mock.patch.object(hub, "_explorer") as shown:
            self.assertEqual(self.req("POST", "/api/export", {"id": "..\\..\\x", "file": True})[0], 409)
            self.assertEqual(self.req("POST", "/api/export", {"id": "T-99"})[0], 404)
            shown.assert_not_called()
        self.assertFalse(os.path.exists(self.file("exports")))

    def history(self, id="T-17"):
        status, out, _ = self.req("POST", "/api/history", {"id": id})
        self.assertEqual(status, 200)
        return out

    def test_history_says_what_changed_when_and_who(self):
        agent = hub.Store(self.root)
        agent.by = "claude-code"
        t = hub.task_add(agent, {"title": "مهمة", "status": "in_progress", "add_steps": ["أول", "تاني"]})
        hub.task_update(agent, {"id": t["id"], "done_steps": ["B-1"], "add_notes": ["وصلنا هنا"]})
        now = next(x for x in self.get_json("tasks.json")["tasks"] if x["id"] == t["id"])
        hub.task_update(hub.Store(self.root), {"id": t["id"], "rev": hub._rev(now), "priority": "high", "status": "done", "evidence": "دليل"})
        self.put_line("سطر تالف")
        out = self.history(t["id"])
        self.assertEqual([(x["by"], x["new"]) for x in out["items"]], [(None, False), ("claude-code", False), ("claude-code", True)])
        last, middle, first = (x["changes"] for x in out["items"])
        self.assertEqual(last, ["الحالة: شغال دلوقتي ← خالص وما اتجرّبش", "الأولوية: متوسطة ← عالية", "الدليل: دليل"])
        self.assertEqual(middle, ["فرع خلص: أول", "ملاحظة جديدة: وصلنا هنا"])
        self.assertEqual(first, ["فرع جديد: أول", "فرع جديد: تاني"])
        self.assertEqual(out["more"], 0)
        for x in out["items"]:
            self.fresh(x["at"])

    def put_line(self, text):
        with open(self.file("changes.ndjson"), "a", encoding="utf-8", newline="\n") as f:
            f.write(text + "\n")

    def test_history_shows_names_and_only_new_evidence(self):
        self.set(project="app", evidence="قديم")
        self.set(evidence="قديم\nجديد", archived=True)
        self.set(archived=False)
        rows = [x["changes"] for x in self.history()["items"]]
        self.assertEqual(rows, [["رجعت من الأرشيف"], ["راحت الأرشيف", "الدليل: جديد"], ["المشروع: My_App (Telegram)", "الدليل: قديم"]])

    def test_history_is_read_only_and_only_for_known_tasks(self):
        self.assertEqual(self.history(), {"items": [], "more": 0})              # لسه مفيش سجل
        self.set(title="اسم")
        before = {n: self.raw(n) for n in ("tasks.json", "changes.ndjson")}
        self.assertEqual(self.history()["items"][0]["changes"], ["الاسم: أول مهمة (V-00000001) ← اسم"])
        self.assertEqual(self.history("T-01")["items"], [])                      # تعديلات مهمة تانية مابتظهرش
        self.assertEqual({n: self.raw(n) for n in before}, before)
        self.assertEqual(self.req("POST", "/api/history", {"id": "T-99"})[0], 404)

    def test_history_of_removed_and_reopened_items(self):
        self.set(add_steps=["خطوة"], add_notes=["كلام"])
        self.set(remove_item={"list": "notes", "id": "N-1"}, done_steps=["B-1"])
        self.set(restore_item={"list": "notes", "id": "N-1"}, reopen_steps=["B-1"])
        rows = [x["changes"] for x in self.history()["items"]]
        self.assertEqual(rows[:2], [["فرع رجع مفتوح: خطوة", "ملاحظة رجعت: كلام"], ["فرع خلص: خطوة", "ملاحظة اتشالت: كلام"]])

    def test_history_is_capped(self):
        for n in range(4):
            self.set(title=f"اسم {n}")
        with mock.patch.object(hub, "HISTORY_LIMIT", 3):
            out = self.history()
        self.assertEqual((len(out["items"]), out["more"], out["items"][0]["changes"]), (3, 1, ["الاسم: اسم 2 ← اسم 3"]))


class Sync(Base):
    def sync(self, since=""):
        return self.req("GET", "/api/sync?since=" + since)[1]

    def test_answers_only_when_something_changed(self):
        first = self.sync()
        version = first["state"]["version"]
        self.assertEqual((first["changed"], version), (True, self.state()["version"]))
        with mock.patch.object(hub, "build_state", side_effect=AssertionError("قرأ الملفات بلا داعٍ")):
            self.assertEqual(self.sync(version), {"changed": False})
        hub.task_add(hub.Store(self.root), {"title": "من وكيل"})             # برنامج تاني كتب في الملف
        got = self.sync(version)
        self.assertEqual((got["changed"], got["state"]["tasks"][-1]["title"]), (True, "من وكيل"))
        self.assertEqual(self.sync(got["state"]["version"]), {"changed": False})
        self.assertTrue(self.sync("نسخة قديمة".encode().hex())["changed"])

    def test_sees_every_file_that_shows_on_the_page(self):
        self.put("settings.json", {"inbox": "وارد.md"})
        version = self.sync()["state"]["version"]
        for change in (lambda: self.put("وارد.md", INBOX), lambda: self.put("references.json", {"references": [{"id": "R1", "title": "x"}]}),
                       lambda: self.put("memory_notes.json", {"notes": []}), lambda: self.put("paths.json", {"projects": []}), lambda: self.put("settings.json", {})):
            change()
            got = self.sync(version)
            if got["changed"]:
                version = got["state"]["version"]
            self.assertEqual(version, self.state()["version"])

    def test_checks_everything_again_after_a_while_even_if_files_are_the_same(self):
        self.put("paths.json", {"projects": [{"id": "x", "path": self.file("مشروع")}]})
        version = self.sync()["state"]["version"]
        os.mkdir(self.file("مشروع"))
        self.assertFalse(self.sync(version)["changed"])
        self.server.synced = (*self.server.synced[:2], 0)
        self.assertTrue(self.sync(version)["state"]["paths"]["projects"][0]["exists"])

    def test_is_refused_from_other_sites_and_writes_nothing(self):
        files = sorted(os.listdir(self.root))
        self.assertEqual(self.req("GET", "/api/sync?since=", Host="evil.com")[0], 403)
        self.sync()
        self.assertEqual(sorted(os.listdir(self.root)), files)


class Saving(Base):
    def test_failed_save_leaves_original_and_no_temp_files(self):
        before = self.raw("tasks.json")
        with mock.patch.object(hub.os, "fsync", side_effect=OSError("disk")), mock.patch("traceback.print_exc"):
            self.fail("task/add", {"title": "x"}, 500)
        with mock.patch.object(hub.os, "replace", side_effect=PermissionError), mock.patch.object(hub.Store, "_backup"), mock.patch.object(hub.time, "sleep"):
            self.fail("task/add", {"title": "x"}, 503)
        self.assertEqual(self.raw("tasks.json"), before)
        self.assertFalse([f for f in os.listdir(self.root) if f.endswith(".tmp") or f == "changes.ndjson"])

    def test_backups_and_append_only_history(self):
        first = self.raw("tasks.json")
        self.ok("task/add", {"title": "أ"})
        second = self.raw("tasks.json")
        self.ok("task/add", {"title": "ب"})
        self.assertEqual(self.raw(f"backups/{date.today().isoformat()}/tasks.json"), first)
        self.assertEqual(self.raw("backups/tasks.json.bak"), second)
        log = [json.loads(x) for x in self.raw("changes.ndjson").decode().splitlines()]
        self.assertEqual([x["after"]["title"] for x in log if x["action"] == "task_add"], ["أ", "ب"])

    def test_broken_file_is_reported_and_never_overwritten(self):
        self.put("tasks.json", '{"tasks": [\n oops')
        s = self.state()
        self.assertIn("tasks.json", s["errors"][0])
        self.fail("task/add", {"title": "x"}, 500)
        self.assertEqual(self.raw("tasks.json"), '{"tasks": [\n oops'.encode())

    def test_reading_creates_nothing(self):
        files = sorted(os.listdir(self.root))
        self.state()
        self.req("GET", "/")
        self.assertEqual(sorted(os.listdir(self.root)), files)

    def test_read_only_files_cannot_be_written(self):
        with self.assertRaises(hub.HubError):
            self.server.store.change("references.json", "x", lambda d: d.update(a=1) or [("a", None, 1)])
        with self.assertRaises(hub.HubError):
            self.server.store._write("../evil.json", {}, None)
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.root), "evil.json")))


class Inbox(Base):
    def test_merge_without_duplicates_and_without_touching_the_inbox_file(self):
        self.put(hub.INBOX_FILE, INBOX)
        before = self.raw(hub.INBOX_FILE)
        self.assertEqual([v["id"] for v in self.state()["inbox"]], ["V-00000002", "V-00000003"])      # الأولى ضمّها محرر
        s = self.ok("inbox/merge", {"ids": ["V-00000002", "V-00000003", "V-00000001"]})
        self.assertEqual([(t["title"], t["status"], t.get("inbox_id"), t["created"]) for t in s["tasks"][2:]],
                         [("أكلم المورّد — الخميس", "done", "V-00000002", "2026-01-09 09:00"), ("مهمة تالتة", "open", "V-00000003", s["tasks"][-1]["created_at"])])
        self.fresh(s["tasks"][-1]["created_at"])
        self.assertEqual(s["inbox"], [])
        self.fail("inbox/merge", {"ids": ["V-00000003"]}, 409)
        self.assertEqual(self.raw(hub.INBOX_FILE), before)

    def test_missing_file_is_fine(self):
        self.assertEqual(self.state()["inbox"], [])

    def test_name_comes_from_settings_and_stays_inside_the_data_folder(self):
        self.put("settings.json", {"inbox": "وارد البوت.md"})
        self.put("وارد البوت.md", INBOX)
        self.assertEqual(len(self.state()["inbox"]), 2)
        for bad in ("../x.md", "C:\\x.md", "a/b.md", "", "..", 5, None):
            self.put("settings.json", {"inbox": bad})
            s = self.state()
            self.assertEqual((s["inbox"], len(s["errors"])), ([], 1), bad)


class PathList(Base):
    def test_add_archive_restore(self):
        folder = os.path.join(self.root, "مشروعي")
        os.mkdir(folder)
        s = self.ok("path/add", {"path": f'"{folder}"', "tags": "بايثون, ويب"})
        new = s["paths"]["projects"][-1]
        self.assertEqual((new["id"], new["name"], new["tags"], new["exists"], new["dir"]), ("P-001", "مشروعي", ["بايثون", "ويب"], True, True))
        self.assertIn("موجود قبل كده", self.fail("path/add", {"path": folder.upper() + "\\"}, 409))
        self.assertEqual(self.req("POST", "/api/tree", {"id": "P-001"})[0], 200)
        old = self.ok("path/archive", {"id": "P-001", "rev": new["rev"]})["paths"]["projects"][-1]
        self.fresh(old["archived_at"])
        self.assertEqual(self.req("POST", "/api/tree", {"id": "P-001"})[0], 403)      # المؤرشف لا يُفتح
        self.ok("path/restore", {"id": "P-001", "rev": old["rev"]})
        self.assertEqual(self.req("POST", "/api/tree", {"id": "P-001"})[0], 200)
        self.assertTrue(os.path.isdir(folder))
        saved = self.get_json("paths.json")["projects"]
        self.assertEqual((len(saved), "rev" in saved[-1], "exists" in saved[-1]), (3, False, False))

    def test_bad_paths_are_refused(self):
        before = self.raw("paths.json")
        for path in ("", "relative", "//server/share", "\\\\server\\share", "C:nope", self.root + "\\مش موجود", 5):
            self.fail("path/add", {"path": path}, 400)
        self.assertEqual(self.raw("paths.json"), before)


class Memory(Base):
    def note(self, **kw):
        return self.ok("note/add", {"category": "decisions", "text": "قرار", "source": "owner_direct", **kw})["notes"][-1]

    def test_only_the_approve_button_approves(self):
        n = self.note()
        self.assertEqual((n["state"], self.state()["memory_markdown"]), ("pending", ""))
        n = self.ok("note/approve", {"id": n["id"], "rev": n["rev"]})["notes"][0]
        self.assertEqual(n["state"], "approved")
        self.fresh(n["approved_at"])
        self.assertIn("- قرار (M-001)", self.state()["memory_markdown"])

    def test_untrusted_source_needs_explicit_confirmation(self):
        for source in ("agent", "external"):
            self.fail("note/add", {"category": "about", "text": "x", "source": source, "approve": True}, 409)
            n = self.note(source=source)
            self.fail("note/approve", {"id": n["id"], "rev": n["rev"]}, 409)
            done = self.ok("note/approve", {"id": n["id"], "rev": n["rev"], "confirm_untrusted": True})["notes"][-1]
            self.assertEqual(done["state"], "approved")

    def test_approval_written_into_the_file_by_someone_else_does_not_count(self):
        n = self.note(approve=True)
        self.assertEqual(n["state"], "approved")
        doc = self.get_json("memory_notes.json")
        doc["notes"][0]["text"] = "اتغيّر من برّه"
        doc["notes"].append({"id": "M-009", "category": "about", "text": "وكيل كتبها", "source": "owner_direct", "status": "approved"})
        self.put("memory_notes.json", doc)
        s = self.state()
        self.assertEqual([(x["state"], x["tampered"]) for x in s["notes"]], [("pending", True)] * 2)
        self.assertEqual(s["memory_markdown"], "")

    def test_editing(self):
        n = self.note(approve=True)
        body = {"id": n["id"], "category": "decisions", "text": "معدّل", "source": "owner_direct"}
        n = self.ok("note/update", {**body, "rev": n["rev"], "approve": True})["notes"][0]
        self.assertEqual((n["text"], n["state"]), ("معدّل", "approved"))
        n = self.ok("note/update", {**body, "rev": n["rev"]})["notes"][0]
        self.assertEqual(n["state"], "pending")

    def test_archive_replace_restore_never_delete(self):
        n = self.note(approve=True)
        s = self.ok("note/archive", {"id": n["id"], "rev": n["rev"], "category": "decisions", "text": "الجديد", "source": "owner_direct", "approve": True})
        old, new = s["notes"]
        self.assertEqual((old["state"], old["text"], old["replaced_by"]), ("archived", "قرار", "M-002"))
        self.fresh(old["archived_at"])
        self.assertEqual((new["state"], new["replaces"]), ("approved", "M-001"))
        self.fail("note/approve", {"id": "M-001", "rev": old["rev"]}, 409)
        back = self.ok("note/restore", {"id": "M-001", "rev": old["rev"]})["notes"][0]
        self.assertEqual(back["state"], "pending")
        self.assertFalse([a for a in hub.ACTIONS if "delete" in a or "remove" in a])

    def test_failed_replace_changes_nothing(self):
        n = self.note(approve=True)
        before = self.raw("memory_notes.json")
        self.fail("note/archive", {"id": n["id"], "rev": n["rev"], "category": "decisions", "text": "", "source": "owner_direct"}, 400)
        self.assertEqual(self.raw("memory_notes.json"), before)


class Ideas(Base):
    def idea(self, n=0):
        return self.state()["ideas"][n]

    def act(self, name, **body):
        x = self.idea()
        self.ok("idea/" + name, {"id": x["id"], "rev": x["rev"], **body})
        return self.idea()

    def test_an_idea_becomes_one_task_with_one_click(self):
        self.put("tasks.json", {"tasks": [], "sections": [{"id": "S-01", "name": "مواقع"}]})
        self.ok("idea/add", {"title": "  موقع   وصفات ", "note": "بالعربي", "section": "S-01"})
        x = self.idea()
        self.assertEqual((x["id"], x["state"], x["note"], x["section"], "created_by" in x), ("I-001", "open", "بالعربي", "S-01", False))
        x = self.act("to_task")
        t = self.get_json("tasks.json")["tasks"]
        self.assertEqual((len(t), t[0]["idea_id"], t[0]["section"], t[0]["notes"][0]["text"], t[0]["status"]), (1, "I-001", "S-01", "بالعربي", "open"))
        self.assertEqual((x["state"], x["task_id"]), ("task", t[0]["id"]))
        self.fresh(x["converted_at"])
        for name in ("to_task", "archive", "update"):            # بقت مهمة خلاص
            self.assertEqual(self.req("POST", "/api/idea/" + name, {"id": x["id"], "rev": x["rev"], "title": "x"})[0], 409, name)
        self.assertEqual(len(self.get_json("tasks.json")["tasks"]), 1)

    def test_a_stop_between_the_two_files_does_not_make_two_tasks(self):
        self.ok("idea/add", {"title": "فكرة"})
        x, real = self.idea(), hub.Store.change

        def stop(store, name, action, fn):
            if action == "idea_to_task":
                raise hub.HubError("وقف", 503)
            return real(store, name, action, fn)
        with mock.patch.object(hub.Store, "change", stop):
            self.assertEqual(self.req("POST", "/api/idea/to_task", {"id": x["id"], "rev": x["rev"]})[0], 503)
        self.assertEqual(self.idea()["state"], "open")
        self.assertEqual(self.act("to_task")["task_id"], "T-18")
        self.assertEqual([t["id"] for t in self.get_json("tasks.json")["tasks"]], ["T-01", "T-17", "T-18"])

    def test_edit_archive_restore_and_no_duplicates(self):
        self.ok("idea/add", {"title": "فكرة أولى", "note": "x"})
        self.assertEqual(self.req("POST", "/api/idea/add", {"title": "فكره  اولي"})[0], 409)
        self.assertEqual(self.req("POST", "/api/idea/add", {"title": " "})[0], 400)
        self.assertEqual(self.req("POST", "/api/idea/add", {"title": "تانية", "section": "S-99"})[0], 400)
        x = self.act("update", title="فكرة تانية", note="")
        self.assertEqual((x["title"], "note" in x), ("فكرة تانية", False))
        self.assertEqual(self.req("POST", "/api/idea/archive", {"id": x["id"], "rev": "قديمة"})[0], 412)
        self.assertEqual(self.act("archive")["state"], "archived")
        self.assertEqual(self.req("POST", "/api/idea/to_task", {"id": x["id"], "rev": self.idea()["rev"]})[0], 409)
        self.assertEqual(self.act("restore")["state"], "open")
        self.assertEqual([json.loads(line)["action"] for line in self.raw("changes.ndjson").decode().splitlines()], ["idea_add", "idea_update", "idea_archive", "idea_restore"])

    def test_no_file_is_made_until_the_first_idea(self):
        self.assertEqual(self.state()["ideas"], [])
        self.assertFalse(os.path.exists(self.file("ideas.json")))


class Due(Base):
    def task(self, id):
        return next(t for t in self.state()["tasks"] if t["id"] == id)

    def set(self, **body):
        self.ok("task/update", {"id": "T-17", "rev": self.task("T-17")["rev"], **body})
        return self.task("T-17")

    def test_due_is_optional_a_day_only_and_can_be_removed(self):
        before = self.raw("tasks.json")
        self.assertEqual((self.task("T-17")["due_in"], self.state()["report"]["counts"]["due"]), (None, 0))
        self.assertEqual(self.raw("tasks.json"), before)                     # المهام القديمة ماتتلمسش
        for days, left in ((0, 0), (3, -3), (-1, 1)):
            t = self.set(due=_days_ago(days))
            self.assertEqual((t["due"], t["due_in"]), (_days_ago(days), left))
        for bad in ("بكرة", "2026-02-30", "2026-1-5", "20260105", "2026-01-31 10:00", 5, ["2026-01-31"]):
            self.assertEqual(self.req("POST", "/api/task/update", {"id": "T-17", "rev": t["rev"], "due": bad})[0], 400, bad)
        self.assertNotIn("due", self.set(due=""))

    def test_today_is_late_and_today_but_never_finished(self):
        self.put("tasks.json", {"tasks": [
            {"id": "T-01", "title": "النهارده", "status": "open", "due": _days_ago(0)}, {"id": "T-02", "title": "فاتت ومؤجلة", "status": "deferred", "due": _days_ago(2)},
            {"id": "T-03", "title": "بكرة", "status": "open", "due": _days_ago(-1)}, {"id": "T-04", "title": "خلصت", "status": "done", "due": _days_ago(2)},
            {"id": "T-05", "title": "أرشيف", "status": "open", "due": _days_ago(2), "archived_at": _days_ago(1)}, {"id": "T-06", "title": "غلط باليد", "status": "open", "due": "قريب"}]})
        r = self.state()["report"]
        self.assertEqual((r["tasks"]["due"], r["counts"]["due"]), (["T-02", "T-01"], 2))
        self.assertIn("ميعادها النهارده أو فات (2)", r["text"])

    def test_waiting_ends_when_the_work_starts_or_ends(self):
        for status in ("in_progress", "done"):
            self.assertEqual(self.set(status="open", waiting_for=" رد   العميل ")["waiting_for"], "رد العميل")
            self.assertNotIn("waiting_for", self.set(status=status))
        self.set(status="open", waiting_for="رد")
        self.assertNotIn("waiting_for", self.set(waiting_for=""))

    def test_new_fields_show_in_history_and_export(self):
        self.set(due="2026-01-31", waiting_for="رد")
        self.assertEqual(self.req("POST", "/api/history", {"id": "T-17"})[1]["items"][0]["changes"], ["الميعاد: 2026-01-31", "مستنية: رد"])
        text = self.req("POST", "/api/export", {"id": "T-17"})[1]["text"]
        self.assertTrue("- الميعاد: 2026-01-31" in text and "- مستنية: رد" in text)


class Recipes(Base):
    def test_life_cycle(self):
        r = self.ok("recipe/add", {"title": "نشر", "category": "", "steps": ["أ", " ", "ب"]})["recipes"][0]
        self.assertEqual((r["id"], r["category"], r["steps"], r["last_verified"]), ("R-001", "عام", ["أ", "ب"], None))
        r = self.ok("recipe/verify", {"id": r["id"], "rev": r["rev"]})["recipes"][0]
        self.fresh(r["last_verified"])
        r = self.ok("recipe/archive", {"id": r["id"], "rev": r["rev"]})["recipes"][0]
        r = self.ok("recipe/restore", {"id": r["id"], "rev": r["rev"]})["recipes"][0]
        self.assertIsNone(r["archived_at"])
        self.fail("recipe/add", {"title": "x", "steps": [" "]}, 400)


class Report(Base):
    def test_counts_and_stale_boundary(self):
        self.put("tasks.json", {"tasks": [
            {"id": "T-01", "title": "عند الحد", "status": "open", "created_at": _days_ago(3)}, {"id": "T-02", "title": "عدّت", "status": "open", "created_at": _days_ago(4)},
            {"id": "T-03", "title": "من المرجع", "status": "open", "ref_id": f"REF-{_days_ago(9)}-01"}, {"id": "T-04", "title": "رجعت", "status": "open", "created_at": _days_ago(30), "reopened_at": _days_ago(1)},
            {"id": "T-05", "title": "بلا تاريخ", "status": "open"}, {"id": "T-06", "title": "خلصت", "status": "done", "done_at": _days_ago(6)},
            {"id": "T-07", "title": "خلصت زمان", "status": "done", "done_at": _days_ago(7)}, {"id": "T-08", "title": "ضاعت", "status": "missed"}]})
        self.ok("note/add", {"category": "lessons", "text": "درس", "source": "agent"})
        r = self.state()["report"]
        self.assertEqual(r["tasks"]["stale"], ["T-02", "T-03"])
        self.assertEqual(r["tasks"]["recent_done"], ["T-06"])
        self.assertEqual((r["counts"]["open"], r["counts"]["done"], r["counts"]["missed"], r["counts"]["pending_notes"]), (5, 2, 1, 1))
        for part in ("مفتوح من أكتر من 3 أيام (2)", "منسي (1)", "- M-001 · درس", "(من 9 يوم)"):
            self.assertIn(part, r["text"])

    def test_paths_say_if_they_exist(self):
        self.assertEqual([p["exists"] for p in self.state()["paths"]["projects"]], [True, False])


class Security(Base):
    def test_listens_on_loopback_only(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_foreign_host_and_origin_are_refused(self):
        before = self.raw("tasks.json")
        for host in ("evil.com", f"evil.com:{self.port}", "127.0.0.1", None):
            for method, path in (("GET", "/api/state"), ("GET", "/"), ("POST", "/api/task/add")):
                self.assertEqual(self.req(method, path, {"title": "x"} if method == "POST" else None, Host=host)[0], 403, (host, path))
        for origin in ("http://evil.com", "null", f"https://127.0.0.1:{self.port}", "http://127.0.0.1:1", None):
            self.assertEqual(self.req("POST", "/api/task/add", {"title": "x"}, Origin=origin)[0], 403, origin)
        self.assertEqual(self.raw("tasks.json"), before)

    def test_refusal_always_reaches_the_browser(self):
        for i in range(150):             # رفض قبل قراءة الجسم كان يقطع الاتصال أحياناً
            self.assertEqual(self.req("POST", "/api/task/add", {"title": "x" * i * 50}, Origin="null")[0], 403)

    def test_simple_form_posts_and_bad_bodies_are_refused(self):
        self.assertEqual(self.req("POST", "/api/task/add", {"title": "x"}, Content_Type="text/plain")[0], 415)
        self.assertEqual(self.req("POST", "/api/task/add", b"[1]")[0], 400)
        self.assertEqual(self.req("POST", "/api/task/add", b"\xff")[0], 400)
        self.assertEqual(self.req("POST", "/api/task/add", b"", **{"Content-Length": str(hub.MAX_BODY + 1)})[0], 413)
        self.assertEqual(self.req("POST", "/api/nope", {})[0], 404)

    def test_no_file_can_be_requested(self):
        for path in ("/../tasks.json", "/tasks.json", "/%2e%2e/tasks.json", "/app/hub.py", "/api/../tasks.json", "//tasks.json", "/index.html", "/api/state/../../x"):
            self.assertEqual(self.req("GET", path)[0], 404, path)

    def test_page_is_locked_down_and_has_no_outside_resources(self):
        code, page, headers = self.req("GET", "/")
        csp = headers["Content-Security-Policy"]
        self.assertEqual(code, 200)
        self.assertNotIn("__NONCE__", page)
        self.assertNotIn("unsafe", csp)
        self.assertIn("default-src 'none'", csp)
        self.assertNotEqual(csp, self.req("GET", "/")[2]["Content-Security-Policy"])
        for bad in ('src="http', "@import", "url(http", ".innerHTML", "insertAdjacentHTML", "eval("):
            self.assertNotIn(bad, page)


class Start(Base):
    def test_dropped_connection_is_not_logged_but_real_errors_are(self):
        for error, logged in ((ConnectionResetError(), False), (ValueError("x"), True)):
            with mock.patch.object(hub.ThreadingHTTPServer, "handle_error") as log:
                try:
                    raise error
                except Exception:
                    self.server.handle_error(None, None)
            self.assertEqual(log.called, logged)

    def test_second_launch_finds_the_first(self):
        self.assertEqual(hub.start(self.server.store, [self.port])[:2], (None, self.port))

    def test_port_used_by_another_program_is_skipped(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            s.listen()
            with mock.patch.object(hub, "_running_here", return_value=None):
                server, port, _ = hub.start(self.server.store, [s.getsockname()[1], 0])
            server.server_close()
            self.assertNotIn(port, (0, s.getsockname()[1]))

    def test_another_folder_is_not_mistaken_for_this_one(self):
        self.assertIsNone(hub._running_here(self.port, self.root + "x"))


if __name__ == "__main__":
    unittest.main()
