# -*- coding: utf-8 -*-
"""1.12: العلاقات، والاقتراحات المحلية، والدمج."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_hub import Base  # noqa: E402
from test_hub_mcp import McpBase  # noqa: E402
import hub  # noqa: E402
import suggest  # noqa: E402


def seed(self):
    """مهمتين مفتوحتين وواحدة خالصة، وفكرة وقرار ووصفة وبرومبت."""
    self.put("tasks.json", {"tasks": [
        {"id": "T-01", "title": "أجهّز بيانات العميل", "status": "open", "priority": "medium", "created_at": "2026-01-10 10:00"},
        {"id": "T-02", "title": "أنشر الموقع", "status": "open", "priority": "high", "created_at": "2026-01-11 10:00"},
        {"id": "T-03", "title": "قديمة", "status": "done", "priority": "low", "created_at": "2026-01-01 10:00"}]})
    self.put("ideas.json", {"ideas": [{"id": "I-001", "title": "موقع بسيط", "created_at": "2026-01-01 10:00"}]})
    self.put("memory_notes.json", {"notes": [{"id": "M-001", "text": "استضافة على جهازنا\nسطر تاني", "category": "decisions", "source": "agent", "status": "pending"}]})
    self.put("recipes.json", {"recipes": [{"id": "R-001", "title": "نشر بأمان", "steps": ["x"]}]})
    self.put("prompts.json", {"prompts": [{"id": "PR-001", "title": "راجع النشر", "text": "x", "provider": "عام"}]})


class Relations(Base):
    def setUp(self):
        super().setUp()
        seed(self)

    def link(self, a, kind, b):
        return self.ok("relation/add", {"from": a, "to": b, "kind": kind})

    def side(self, i):
        items, relations, _ = hub.relation_view(self.server.store)
        return sorted((label, x["id"]) for label, x, _ in hub.relations_of(i, relations, items))

    def test_every_kind_of_item_shows_the_link_from_both_sides(self):
        before = {n: self.raw(n) for n in ("tasks.json", "ideas.json", "memory_notes.json", "recipes.json", "prompts.json")}
        self.link("T-02", "blocked_by", "T-01")
        self.link("T-02", "came_from", "I-001")
        self.link("T-02", "solved_by", "R-001")
        self.link("T-02", "related", "PR-001")
        state = self.link("T-02", "blocked_by", "M-001")
        self.assertEqual(self.side("T-02"), sorted([("واقفة على", "T-01"), ("جت من", "I-001"), ("اتحلت بـ", "R-001"), ("مرتبطة بـ", "PR-001"), ("واقفة على", "M-001")]))
        self.assertEqual([self.side(i) for i in ("T-01", "I-001", "R-001", "PR-001")], [[("موقّفة", "T-02")], [("طلع منها", "T-02")], [("حلّت", "T-02")], [("مرتبطة بـ", "T-02")]])
        self.assertEqual(state["blocked"], {"T-02": ["T-01", "M-001"]})
        self.assertEqual(before, {n: self.raw(n) for n in before})       # البنود نفسها مابتتلمسش

    def test_a_link_must_make_sense(self):
        self.link("T-02", "blocked_by", "T-01")
        for a, kind, b, code in (("T-02", "blocked_by", "T-01", 409), ("T-01", "blocked_by", "T-02", 409), ("T-01", "related", "T-01", 400), ("T-01", "related", "T-99", 404),
                                 ("T-01", "nope", "T-02", 400), ("I-001", "blocked_by", "T-01", 400), ("T-01", "blocked_by", "R-001", 400), (["T-01"], "related", "T-02", 404), (None, "related", "T-02", 404)):
            self.fail("relation/add", {"from": a, "to": b, "kind": kind}, code)
        self.link("T-01", "related", "T-02")
        self.fail("relation/add", {"from": "T-02", "to": "T-01", "kind": "related"}, 409)

    def test_a_long_circle_is_refused(self):
        self.ok("task/add", {"title": "رابعة"})
        self.link("T-01", "blocked_by", "T-02")
        self.link("T-02", "blocked_by", "T-04")
        self.assertIn("هيستنوا بعض", self.fail("relation/add", {"from": "T-04", "to": "T-01", "kind": "blocked_by"}, 409))

    def test_finishing_the_other_task_frees_this_one(self):
        self.link("T-02", "blocked_by", "T-01")
        t = self.state()["tasks"][0]
        self.assertEqual(self.ok("task/update", {"id": "T-01", "rev": t["rev"], "status": "done"})["blocked"], {})
        self.assertEqual(self.side("T-02"), [("واقفة على", "T-01")])      # العلاقة نفسها فضلت

    def test_an_approved_decision_frees_the_task(self):
        n = self.link("T-02", "blocked_by", "M-001")["notes"][0]
        self.assertEqual(self.ok("note/approve", {"id": n["id"], "rev": n["rev"], "confirm_untrusted": True})["blocked"], {})

    def test_archiving_one_side_never_breaks_the_other(self):
        self.link("T-02", "blocked_by", "T-01")
        self.link("T-02", "solved_by", "R-001")
        s = self.state()
        self.ok("task/update", {"id": "T-01", "rev": s["tasks"][0]["rev"], "archived": True})
        s = self.ok("recipe/archive", {"id": "R-001", "rev": s["recipes"][0]["rev"]})
        self.assertEqual((s["errors"], len(s["relations"]), s["blocked"]), ([], 2, {}))
        self.assertIn("في الأرشيف", self.fail("relation/add", {"from": "T-02", "to": "T-01", "kind": "related"}, 409))
        t = next(t for t in s["tasks"] if t["id"] == "T-01")
        self.assertEqual(self.ok("task/update", {"id": "T-01", "rev": t["rev"], "archived": False})["blocked"], {"T-02": ["T-01"]})

    def test_unlink_hides_and_keeps_and_can_be_added_again(self):
        r = self.link("T-02", "related", "T-01")["relations"][0]
        self.assertEqual(self.ok("relation/unlink", {"id": r["id"]})["relations"], [])
        self.fail("relation/unlink", {"id": r["id"]}, 404)
        self.assertRegex(self.get_json("relations.json")["relations"][0]["removed_at"], r"^\d{4}-")
        self.assertEqual(self.link("T-02", "related", "T-01")["relations"][0]["id"], "L-2")

    def test_an_idea_that_became_a_task_is_linked_by_itself(self):
        x = self.state()["ideas"][0]
        s = self.ok("idea/to_task", {"id": x["id"], "rev": x["rev"]})
        self.assertEqual(s["relations"], [{"kind": "came_from", "from": "T-04", "to": "I-001", "auto": True}])
        self.assertFalse(os.path.exists(self.file("relations.json")))

    def test_old_data_stays_as_it_is(self):
        s = self.state()
        self.assertEqual((s["relations"], s["blocked"], s["errors"]), ([], {}, []))
        self.assertFalse(os.path.exists(self.file("relations.json")))

    def test_hand_made_mistakes_do_not_break_the_page(self):
        self.put("relations.json", {"relations": [{"id": "L-1", "from": "T-01", "to": "T-77", "kind": "related"}, {"id": "L-2", "from": ["x"], "to": None, "kind": "related"},
                                                  {"id": "L-3", "from": "T-01", "to": "T-02", "kind": "??"}, {"id": "L-4", "from": "T-01", "to": "T-02", "kind": "related"}, {}]})
        s = self.state()
        self.assertEqual(([r["id"] for r in s["relations"]], s["errors"]), (["L-4"], []))
        self.put("relations.json", "{oops")
        s = self.state()
        self.assertEqual((s["relations"], len(s["errors"]), len(s["tasks"])), ([], 1, 3))
        self.fail("relation/add", {"from": "T-01", "to": "T-02", "kind": "related"}, 500)
        self.assertEqual(self.raw("relations.json"), b"{oops")

    def test_the_card_the_export_and_the_history_show_it(self):
        self.link("T-02", "blocked_by", "T-01")
        self.put("recipes.json", {"recipes": [{"id": "R-001", "title": "نشر password=hunter2secret", "steps": ["x"]}]})
        r = self.link("T-02", "solved_by", "R-001")["relations"][-1]
        card = self.ok("context", {"id": "T-02"})["text"]
        self.assertIn("## العلاقات\n- واقفة على: T-01 · أجهّز بيانات العميل (مفتوح)\n- اتحلت بـ: R-001 · نشر password=[متخبّي]", card)
        self.assertNotIn("hunter2", card)
        self.assertIn("- موقّفة: T-02 · أنشر الموقع", self.ok("context", {"id": "T-01"})["text"])
        self.assertIn("- واقفة على: T-01", self.ok("export", {"id": "T-02"})["text"])
        self.ok("relation/unlink", {"id": r["id"]})
        self.assertEqual([x["changes"] for x in self.ok("history", {"id": "T-02"})["items"]], [["العلاقة اتشالت: اتحلت بـ R-001"], ["علاقة جديدة: اتحلت بـ R-001"], ["علاقة جديدة: واقفة على T-01"]])
        self.assertEqual([x["changes"] for x in self.ok("history", {"id": "T-01"})["items"]], [["علاقة جديدة: موقّفة T-02"]])

    def test_a_card_without_links_has_no_empty_part(self):
        self.assertNotIn("العلاقات", self.ok("context", {"id": "T-02"})["text"])


class RelationTools(McpBase):
    def setUp(self):
        super().setUp()
        seed(self)

    def test_next_task_skips_a_blocked_one_and_says_why(self):
        c = self.client()
        self.assertEqual(self.good(c, "next_task")["task"]["id"], "T-02")
        linked = self.good(c, "link_items", id="T-02", relation="blocked_by", to="T-01")
        self.assertEqual(linked["linked"], "T-02 واقفة على: T-01 · أجهّز بيانات العميل (مفتوح)")
        got = self.good(c, "next_task")
        self.assertEqual((got["task"]["id"], got["ready"]), ("T-01", 1))
        self.assertEqual(got["waiting"], [{"id": "T-02", "blocked_by": [{"id": "T-01", "title": "أجهّز بيانات العميل", "status": "مفتوح"}], "why": "واقفة على T-01 لسه ما خلصتش"}])
        self.good(c, "update_task", id="T-01", status="done")
        got = self.good(c, "next_task")
        self.assertEqual((got["task"]["id"], "waiting" in got), ("T-02", False))

    def test_a_blocker_in_another_project_still_counts(self):
        c = self.client()
        self.good(c, "update_task", id="T-02", project="موقع")
        self.good(c, "link_items", id="T-02", relation="blocked_by", to="T-01")
        got = self.good(c, "next_task", project="موقع")
        self.assertEqual((got["task"], got["waiting"][0]["blocked_by"][0]["id"]), (None, "T-01"))

    def test_task_details_carry_the_links_and_the_list_stays_short(self):
        c = self.client()
        self.good(c, "link_items", id="T-02", relation="blocked_by", to="T-01")
        self.assertEqual(self.good(c, "list_tasks", id="T-01")["tasks"][0]["relations"], [{"relation": "blocked_by", "direction": "from", "means": "موقّفة", "id": "T-02", "title": "أنشر الموقع", "status": "مفتوح"}])
        row = self.good(c, "list_tasks", query="أنشر")["tasks"][0]
        self.assertEqual((row["blocked_by"], "relations" in row), (["T-01"], False))

    def test_an_agent_can_undo_its_own_link_but_not_the_owners(self):
        c = self.client()
        self.good(c, "link_items", id="T-01", relation="related", to="M-001")
        self.assertEqual(self.get_json("relations.json")["relations"][0]["by"], "TestAgent")
        self.good(c, "link_items", id="M-001", relation="related", to="T-01", remove=True)
        self.ok("relation/add", {"from": "T-01", "to": "T-02", "kind": "related"})
        failed, text = c.tool("link_items", id="T-01", relation="related", to="T-02", remove=True)
        self.assertTrue(failed)
        self.assertIn("المالك", text)
        self.assertTrue(c.tool("link_items", id="T-01", relation="came_from", to="T-02", remove=True)[0])

    def test_a_broken_links_file_stops_next_task_but_not_reading(self):
        self.put("relations.json", "{oops")
        c = self.client()
        failed, text = c.tool("next_task")
        self.assertTrue(failed)
        self.assertIn("relations.json", text)
        self.assertEqual(len(self.good(c, "list_tasks")["tasks"]), 3)


class Suggestions(Base):
    def tasks(self, *rows):
        self.put("tasks.json", {"tasks": [{"id": f"T-{n:02d}", "status": "open", "priority": "medium", **(r if isinstance(r, dict) else {"title": r})} for n, r in enumerate(rows, 1)]})

    def found(self, key="items"):
        return [(p["a"], p["b"], p["why"]) for p in self.ok("suggest", {})[key]]

    def test_finds_duplicates_similar_and_mentions(self):
        self.tasks("تجديد شهادة الأمان بتاعة موقع المتجر", "تجديد شهادة الأمان لموقع المتجر", {"title": "حجز تذاكر السفر", "notes": [{"id": "N-1", "text": "بعد ما T-01 تخلص، وزي M-001"}]}, "شراء ورق طباعة")
        self.put("ideas.json", {"ideas": [{"id": "I-001", "title": "تنبيه قبل ما شهادة الأمان بتاعة المتجر تنتهي"}]})
        self.put("memory_notes.json", {"notes": [{"id": "M-001", "text": "x", "category": "decisions", "source": "agent", "status": "pending"}]})
        got = self.found()
        self.assertEqual(got[0], ("T-01", "T-02", "duplicate"))
        self.assertIn(("T-03", "T-01", "mention"), got)
        self.assertIn(("T-03", "M-001", "mention"), got)
        self.assertIn(("T-01", "I-001", "similar"), got)
        self.assertFalse([g for g in got if "T-04" in g])
        words = self.ok("suggest", {})["items"][0]["words"]
        self.assertTrue({"شهادة", "الأمان"} <= set(words), words)       # زي ما اتكتبت، مش «شهاده» و«الامان»

    def test_versions_are_not_duplicates(self):
        self.tasks("نشر إصدار المتجر الجديد 1.8", "نشر إصدار المتجر الجديد 1.9")
        self.assertEqual(self.found(), [("T-01", "T-02", "similar")])

    def test_finished_and_archived_pairs_stay_quiet(self):
        done = {"title": "تجديد شهادة الأمان للموقع", "status": "done"}
        self.tasks(done, done, {**done, "status": "open", "archived_at": "2026-01-01 10:00"})
        self.assertEqual(self.found(), [])

    def test_dismissed_never_comes_back_and_later_waits(self):
        self.tasks("تجديد شهادة الأمان للموقع", "تجديد شهادة الأمان للموقع")
        before = self.state()["version"]
        self.ok("suggest/decide", {"a": "T-02", "b": "T-01", "state": "later"})
        self.assertNotEqual(self.state()["version"], before)          # الصفحة لازم تحس بالقرار، وإلا الاقتراح يفضل ظاهر
        self.assertEqual((self.found(), self.found("later")), ([], [("T-01", "T-02", "duplicate")]))
        self.ok("suggest/decide", {"a": "T-01", "b": "T-02", "state": "dismissed"})
        t = self.state()["tasks"][0]
        self.ok("task/update", {"id": "T-01", "rev": t["rev"], "title": "تجديد شهادة الأمان للموقع حالاً"})
        self.assertEqual((self.found(), self.found("later")), ([], []))
        self.assertEqual(len(self.get_json("relations.json")["decisions"]), 1)
        self.fail("suggest/decide", {"a": "T-01", "b": "T-02", "state": "?"}, 400)

    def test_a_linked_or_unlinked_pair_is_settled(self):
        self.tasks("تجديد شهادة الأمان للموقع", "تجديد شهادة الأمان للموقع")
        r = self.ok("relation/add", {"from": "T-01", "to": "T-02", "kind": "related"})["relations"][0]
        self.assertEqual(self.found(), [])
        self.ok("relation/unlink", {"id": r["id"]})
        self.assertEqual(self.found(), [])

    def test_a_thousand_tasks_stay_fast(self):
        words = [f"كلمه{chr(1575 + n % 26)}{chr(1575 + n // 26 % 26)}" for n in range(400)]
        docs = [{"id": f"T-{n}", "title": " ".join(words[(n * k) % 400] for k in (1, 3, 7, 11, 13, 17)), "body": "", "live": True} for n in range(1000)]
        start = time.perf_counter()
        suggest.pairs(docs)
        self.assertLess(time.perf_counter() - start, 3)


class Merge(Base):
    def setUp(self):
        super().setUp()
        self.put("tasks.json", {"tasks": [
            {"id": "T-01", "title": "الأصل", "status": "open", "priority": "medium", "steps": [{"id": "B-1", "text": "مشترك"}], "links": [{"id": "L-1", "url": "https://a.example"}]},
            {"id": "T-02", "title": "المكررة", "status": "open", "priority": "high", "project": "موقع", "due": "2026-02-01", "started_at": "2026-01-05 10:00", "evidence": "د" * 4500,
             "steps": [{"id": "B-1", "text": "مشترك"}, {"id": "B-2", "text": "زيادة", "done_at": "2026-01-06 10:00"}], "links": [{"id": "L-1", "url": "https://b.example", "label": "ب"}],
             "notes": [{"id": "N-1", "text": "ملاحظة", "at": "2026-01-02 09:00", "by": "OpenCode"}], "custom": {"k": 1}},
            {"id": "T-03", "title": "تالتة", "status": "open", "priority": "low"}]})

    def merge(self, keep="T-01", drop="T-02", code=200, **over):
        rows = {x["id"]: x for k in ("tasks", "ideas") for x in self.state()[k]}
        body = {"keep": keep, "drop": drop, "keep_rev": rows[keep]["rev"], "drop_rev": rows[drop]["rev"], **over}
        return self.ok("merge", body) if code == 200 else self.fail("merge", body, code)

    def test_nothing_is_lost(self):
        old = self.get_json("tasks.json")["tasks"][1]
        self.merge()
        keep, drop, _ = self.get_json("tasks.json")["tasks"]
        self.assertEqual({k: v for k, v in drop.items() if k not in ("archived_at", "merged_into", "updated_at")}, old)       # المدموجة كاملة في الأرشيف
        self.assertEqual(drop["merged_into"], "T-01")
        self.assertEqual([(x["id"], x["text"], x.get("done_at")) for x in keep["steps"]], [("B-1", "مشترك", None), ("B-2", "زيادة", "2026-01-06 10:00")])
        self.assertEqual([x["url"] for x in keep["links"]], ["https://a.example", "https://b.example"])
        self.assertEqual((keep["title"], keep["priority"], keep["project"], keep["due"]), ("الأصل", "medium", "موقع", "2026-02-01"))
        self.assertEqual((keep["notes"][0]["text"], keep["notes"][0]["by"], keep["notes"][0]["at"]), ("ملاحظة", "OpenCode", "2026-01-02 09:00"))
        self.assertIn("المكررة", keep["notes"][1]["text"])
        self.assertIn("الأولوية: عالية", keep["notes"][1]["text"])
        self.assertEqual("".join(n["text"].split("\n", 1)[1] for n in keep["notes"][2:]), "د" * 4500)

    def test_links_follow_the_kept_one_and_come_back_with_a_restore(self):
        self.ok("relation/add", {"from": "T-03", "to": "T-02", "kind": "blocked_by"})
        self.ok("relation/add", {"from": "T-01", "to": "T-02", "kind": "related"})
        s = self.merge()
        self.assertEqual(s["blocked"], {"T-03": ["T-01"]})
        self.assertEqual([(r["kind"], r["from"], r["to"]) for r in s["relations"]], [("blocked_by", "T-03", "T-01"), ("merged_into", "T-02", "T-01")])
        s = self.ok("task/update", {"id": "T-02", "rev": s["tasks"][1]["rev"], "archived": False})
        self.assertEqual((s["blocked"], len(s["relations"])), ({"T-03": ["T-02"]}, 2))
        self.assertNotIn("merged_into", self.get_json("tasks.json")["tasks"][1])

    def test_refusals_change_nothing(self):
        self.put("ideas.json", {"ideas": [{"id": "I-001", "title": "فكرة"}]})
        before = self.raw("tasks.json")
        self.merge(drop="T-01", code=400)
        self.merge(drop="I-001", code=400)
        self.merge(keep_rev="قديم", code=412)
        self.merge(drop_rev="قديم", code=412)
        self.fail("merge", {"keep": "M-001", "drop": "M-002"}, 400)
        self.fail("merge", {}, 400)
        self.assertEqual(self.raw("tasks.json"), before)
        t = self.state()["tasks"][0]
        self.ok("task/update", {"id": "T-01", "rev": t["rev"], "status": "done"})
        self.assertIn("المفتوحة", self.merge(code=409))
        self.assertIsNone(self.get_json("tasks.json")["tasks"][1].get("archived_at"))

    def test_two_ideas(self):
        self.put("ideas.json", {"ideas": [{"id": "I-001", "title": "أ", "note": "كلام أ"}, {"id": "I-002", "title": "ب", "note": "كلام ب", "section": "S-01"}, {"id": "I-003", "title": "ج", "note": "x" * 3999}]})
        self.merge("I-001", "I-002")
        keep, drop, _ = self.get_json("ideas.json")["ideas"]
        self.assertEqual((keep["note"], keep["section"], drop["merged_into"], drop["note"]), ("كلام أ\n\nاتدمجت هنا I-002: ب\n\nكلام ب", "S-01", "I-001", "كلام ب"))
        self.merge("I-001", "I-003", code=400)
        self.ok("idea/restore", {"id": "I-002", "rev": self.state()["ideas"][1]["rev"]})
        self.assertNotIn("merged_into", self.get_json("ideas.json")["ideas"][1])

    def test_the_history_says_it(self):
        self.merge()
        self.assertIn("اتدمجت في: T-01", json.dumps(self.ok("history", {"id": "T-02"}), ensure_ascii=False))
