# -*- coding: utf-8 -*-
"""اختبارات 1.11: بطاقة سياق المهمة، وإخفاء الأسرار منها، وقسم البرومبتات."""
import os
import unittest

import test_hub
from test_hub import Base, hub


class Context(Base):
    def card(self, **task):
        self.put("paths.json", {"projects": [{"id": "P-001", "name": "Alpha", "path": "C:/Projects/alpha"}]})
        self.put("tasks.json", {"tasks": [{"id": "T-01", "title": "مهمة", "status": "open", "created_at": "2026-01-01", **task}]})
        before = self.raw("tasks.json")
        code, out, _ = self.req("POST", "/api/context", {"id": "T-01"})
        self.assertEqual(code, 200, out)
        self.assertEqual(self.raw("tasks.json"), before)             # قراية بس
        self.assertFalse(os.path.exists(self.file("changes.ndjson")))
        return out["text"]

    def test_card_has_everything_an_agent_needs(self):
        text = self.card(project="P-001", app="OpenCode", session_id="ses_1a2b3c4d5e6f", session_title="محادثة", priority="high", started_at="2026-01-02 10:00",
                         steps=[{"id": "B-1", "text": "أول", "done_at": "2026-01-02"}, {"id": "B-2", "text": "تاني", "started_at": "2026-01-02 11:00"}, {"id": "B-3", "text": "اتشال", "removed_at": "2026-01-02"}],
                         links=[{"id": "L-1", "url": "https://example.com/a", "label": "الصفحة"}, {"id": "L-2", "url": "C:/Projects/alpha/a.md"}],
                         notes=[{"id": "N-1", "text": "قديمة"}, {"id": "N-2", "text": "جديدة", "at": "2026-01-02 12:00", "by": "Claude"}],
                         evidence="2026-01-01 10:00 — دليل قديم\n2026-01-02 12:00 — دليل جديد\nسطر تاني")
        for part in ("# T-01 · مهمة", "list_tasks id=T-01", "- الحالة: شغال دلوقتي", "- الأولوية: عالية", "- المشروع: Alpha", "- مجلد المشروع: C:/Projects/alpha", "- التطبيق: OpenCode",
                     "- المحادثة: محادثة", "- Session ID: ses_1a2b3c4d5e6f", "## فروع خلصت\n- B-1 أول", "## فروع فاضلة\n- B-2 تاني (شغال دلوقتي)", "- الصفحة: https://example.com/a",
                     "- C:/Projects/alpha/a.md", "## آخر ملاحظة\n2026-01-02 12:00 · Claude\nجديدة", "## آخر دليل\n2026-01-02 12:00 — دليل جديد\nسطر تاني"):
            self.assertIn(part, text)
        for part in ("قديم", "اتشال"):
            self.assertNotIn(part, text)

    def test_bare_task_has_no_empty_parts(self):
        text = self.card()
        self.assertNotIn("##", text)
        self.assertNotIn("None", text)

    def test_missing_task_and_long_lists(self):
        self.assertEqual(self.req("POST", "/api/context", {"id": "T-999"})[0], 404)
        text = self.card(steps=[{"id": f"B-{n}", "text": "س" * 400} for n in range(1, 60)], evidence="ص" * 4000)
        self.assertIn("- و19 كمان في list_tasks", text)
        self.assertNotIn("B-41 ", text)
        self.assertLess(len(text), 14000)

    def test_secrets_never_reach_the_card(self):
        # متجمّعة وقت التشغيل، فملف الاختبار نفسه مايبانش فيه مفتاح
        secrets = ["sk-" + "a1B2" * 6, "ghp_" + "Zx9" * 12, "AIza" + "Sy4" * 11, "123456789:" + "AAb3" * 9, "eyJ" + "hbGciOi" + ".eyJzdWIi" + "OjEyMzQ1.c2ln"]
        text = self.card(title="مفتاح " + secrets[0], waiting_for=secrets[1], notes=[{"id": "N-1", "text": f"جرّب {secrets[2]} و{secrets[3]}\npassword: hunter22\nالتوكن = q1w2e3r4"}],
                         evidence="س" * 690 + " " + secrets[0] + " " + secrets[4], steps=[{"id": "B-1", "text": "Authorization: Bearer " + "abcd1234" * 3}],
                         links=[{"id": "L-1", "url": "https://user:pw9@example.com/x?token=zzz999&page=2"}])
        for bad in [*secrets, "sk-a1", "hunter22", "q1w2e3r4", "abcd1234", "pw9", "zzz999"]:
            self.assertNotIn(bad, text)
        self.assertIn("https://example.com/x?token=[متخبّي]&page=2", text)

    def test_useful_text_is_not_masked(self):
        for text in ("Session ID: 00000000-1111-4222-8333-444444444444", "commit cc506f2 و1a6041f9c0de1a6041f9c0de1a6041f9c0de1234", "max_tokens كبير، والتوكن اتغيّر", "Basic setup is done", "http://127.0.0.1:8080/x", "2026-01-02 10:00 — تم"):
            self.assertEqual(hub.redact(text), text)


class Prompts(Base):
    ONE = {"title": "سريع", "text": "سطر `أ`\n  سطر ب", "provider": "Local", "port": 8080, "tags": ["كود", " ", "كود", "سريع"], "note": "لي"}

    def test_life_cycle(self):
        self.assertEqual(self.state()["prompts"], [])
        self.assertFalse(os.path.exists(self.file("prompts.json")))      # الملف بيتعمل مع أول برومبت بس
        p = self.ok("prompt/add", self.ONE)["prompts"][0]
        self.assertEqual({k: p[k] for k in ("id", "title", "text", "provider", "port", "tags", "note", "archived_at")},
                         {"id": "PR-001", "title": "سريع", "text": "سطر `أ`\n  سطر ب", "provider": "Local", "port": 8080, "tags": ["كود", "سريع"], "note": "لي", "archived_at": None})
        p2 = self.ok("prompt/update", {**self.ONE, "id": p["id"], "rev": p["rev"], "port": None, "provider": ""})["prompts"][0]
        self.assertEqual((p2["port"], p2["provider"], p2["created_at"]), (None, "عام", p["created_at"]))
        self.fail("prompt/update", {**self.ONE, "id": p["id"], "rev": p["rev"]}, 412)           # نسخة قديمة من الصفحة
        p = self.ok("prompt/archive", {"id": p2["id"], "rev": p2["rev"]})["prompts"][0]
        self.fresh(p["archived_at"])
        self.assertIsNone(self.ok("prompt/restore", {"id": p["id"], "rev": p["rev"]})["prompts"][0]["archived_at"])

    def test_bad_values(self):
        for bad in ({"text": " "}, {"title": ""}, {"port": 0}, {"port": 70000}, {"port": "8080"}, {"port": True}, {"tags": "كود"}, {"tags": [1]}, {"text": "x" * 20001}):
            self.fail("prompt/add", {**self.ONE, **bad}, 400)
        self.assertFalse(os.path.exists(self.file("prompts.json")))

    def test_recipes_and_other_files_stay_as_they_are(self):
        self.ok("recipe/add", {"title": "نشر", "category": "Prompts", "steps": ["أ"]})
        before = {n: self.raw(n) for n in ("recipes.json", "tasks.json")}
        s = self.ok("prompt/add", self.ONE)
        self.assertEqual({n: self.raw(n) for n in before}, before)
        self.assertEqual((len(s["recipes"]), len(s["prompts"]), s["errors"]), (1, 1, []))

    def test_broken_file_is_reported_and_not_overwritten(self):
        self.put("prompts.json", "{ broken")
        self.assertTrue(any("prompts.json" in e for e in self.state()["errors"]))
        self.fail("prompt/add", self.ONE, 500)
        self.assertEqual(self.raw("prompts.json"), b"{ broken")


del test_hub, Base      # من غيرهم unittest يعيد اختبارات الملف التاني هنا

if __name__ == "__main__":
    unittest.main()
