# -*- coding: utf-8 -*-
"""اختبارات أول تشغيل، ومكان البيانات، ونافذة desktop.py (بلا فتح نافذة حقيقية)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_hub import Base  # noqa: E402  (يضيف مجلد app للمسار)
from test_hub_mcp import Client  # noqa: E402
import desktop  # noqa: E402
import hub  # noqa: E402


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def at(self, *parts):
        return os.path.join(self.tmp, *parts)

    def write(self, name, text):
        with open(self.at(name), "w", encoding="utf-8") as f:
            f.write(text)


class FirstRun(Temp):
    def test_new_folder_gets_a_clean_working_start(self):
        root = self.at("جديد", "data")
        state = hub.build_state(hub.open_store(root))
        self.assertEqual(sorted(os.listdir(root)), [".hub.lock", "paths.json", "tasks.json"])
        self.assertEqual((state["errors"], [t["id"] for t in state["tasks"]], state["notes"], state["recipes"]), ([], ["T-01", "T-02"], [], []))
        self.assertEqual([(p["path"], p["exists"]) for p in state["paths"]["projects"]], [(root.replace("\\", "/"), True)])

    def test_opening_again_changes_nothing(self):
        store = hub.open_store(self.at("d"))
        hub.task_add(store, {"title": "مهمتي"})

        def snapshot():
            out = {}
            for name in ("tasks.json", "paths.json", "changes.ndjson"):
                with open(self.at("d", name), "rb") as f:
                    out[name] = f.read()
            return out
        before = snapshot()
        hub.open_store(self.at("d"))
        self.assertEqual(snapshot(), before)

    def test_folder_with_other_files_is_refused_untouched(self):
        self.write("صورة.txt", "x")
        with self.assertRaises(hub.HubError):
            hub.open_store(self.tmp)
        self.assertEqual(os.listdir(self.tmp), ["صورة.txt"])

    def test_lost_tasks_file_is_reported_and_never_replaced_by_an_empty_one(self):
        store = hub.open_store(self.at("d"))
        hub.task_add(store, {"title": "مهمة"})
        os.remove(self.at("d", "tasks.json"))
        with self.assertRaisesRegex(hub.HubError, "backups"):
            hub.open_store(self.at("d"))
        self.assertFalse(os.path.exists(self.at("d", "tasks.json")))

    def test_interrupted_first_run_is_completed(self):
        hub.open_store(self.at("d"))
        os.remove(self.at("d", "tasks.json"))
        self.assertEqual(len(hub.build_state(hub.open_store(self.at("d")))["tasks"]), 2)

    def test_app_and_agent_starting_together_agree(self):
        root, out = self.at("d"), []
        ts = [threading.Thread(target=lambda: out.append(hub.open_store(root))) for _ in range(6)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual((len(out), len(hub.build_state(out[0])["tasks"])), (6, 2))

    def test_connector_can_be_the_first_to_run(self):
        c = Client(self.at("d"))
        self.assertIn("T-02", c.tool("list_tasks")[1])
        self.assertEqual(c.close()[0], 0)


class Examples(Temp):
    def test_example_data_is_valid(self):
        root = shutil.copytree(os.path.join(os.path.dirname(hub.APP_DIR), "examples", "data"), self.at("demo"))
        state = hub.build_state(hub.open_store(root))
        self.assertEqual(state["errors"], [])
        self.assertEqual([n["state"] for n in state["notes"]], ["approved", "approved", "pending"])
        self.assertEqual((len(state["tasks"]), len(state["recipes"]), len(state["prompts"]), len(state["ideas"]), len(state["inbox"])), (10, 1, 3, 3, 1))
        self.assertEqual((len(state["relations"]), state["blocked"]), (8, {"T-10": ["T-01"]}))


class DataDir(Temp):
    def setUp(self):
        super().setUp()
        env = {k: v for k, v in os.environ.items() if k != "ZIZO_HUB_DATA"}
        mock.patch.dict(os.environ, {**env, "USERPROFILE": self.tmp}, clear=True).start()
        mock.patch.object(hub, "PROGRAM_DIR", self.tmp).start()
        self.addCleanup(mock.patch.stopall)

    def test_order(self):
        self.assertEqual(hub.data_dir(), self.at("ZizoHub"))
        self.write("config.json", json.dumps({"data_dir": "../بيانات"}))
        self.assertEqual(hub.data_dir(), os.path.join(os.path.dirname(self.tmp), "بيانات"))
        self.write("config.json", json.dumps({"data_dir": "~/x"}))
        self.assertEqual(hub.data_dir(), self.at("x"))
        os.environ["ZIZO_HUB_DATA"] = self.at("env")
        self.assertEqual(hub.data_dir(), self.at("env"))
        self.assertEqual(hub.data_dir(self.at("arg")), self.at("arg"))

    def test_broken_config_is_an_error_not_a_silent_new_folder(self):
        for text in ("{oops", "[]", "{}", '{"data_dir": 5}', '{"data_dir": null}'):
            self.write("config.json", text)
            with self.assertRaisesRegex(hub.HubError, "config.json"):
                hub.data_dir()


class Window(Base):
    def run_app(self, **ping):
        with mock.patch.object(desktop.hub, "PORTS", [self.port]), mock.patch.object(desktop, "show") as show, \
                mock.patch.object(desktop, "raise_window", return_value=True) as up, mock.patch.object(desktop, "has_webview2", return_value=ping.get("webview2", True)), \
                mock.patch.object(desktop.webbrowser, "open") as browser, mock.patch.object(hub, "message_box") as box, mock.patch("builtins.print"), \
                mock.patch.object(hub.start, "__defaults__", ([self.port], False)):
            self.server.window = ping.get("window", False)
            code = desktop.main(["--data-dir", self.root])
        return code, show, up, browser, box

    def test_second_click_raises_the_first_window(self):
        code, show, up, browser, _ = self.run_app(window=True)
        self.assertEqual(code, 0)
        up.assert_called_once_with(os.getpid())
        show.assert_not_called()

    def test_server_without_a_window_gets_one(self):
        code, show, up, browser, _ = self.run_app()
        show.assert_called_once_with(f"http://127.0.0.1:{self.port}/")
        up.assert_not_called()
        browser.assert_not_called()

    def test_without_webview2_it_explains_and_uses_the_browser(self):
        code, show, _, browser, box = self.run_app(webview2=False)
        show.assert_not_called()
        browser.assert_called_once()
        self.assertIn("WebView2", box.call_args[0][0])

    def test_a_window_that_fails_to_open_falls_back_to_the_browser(self):
        with mock.patch.object(hub.start, "__defaults__", ([0], False)), mock.patch.object(desktop, "show", side_effect=RuntimeError("x")), \
                mock.patch.object(desktop, "has_webview2", return_value=True), mock.patch.object(desktop.webbrowser, "open") as browser, \
                mock.patch.object(hub, "message_box") as box, mock.patch("traceback.print_exc"), mock.patch("builtins.print"), mock.patch.object(hub, "IDLE_EXIT_S", 0):
            self.assertEqual(desktop.main(["--data-dir", self.root]), 0)
        browser.assert_called_once()
        self.assertIn("hub.log", box.call_args[0][0])

    def test_server_lives_exactly_as_long_as_the_window(self):
        seen = []

        def show(url):
            seen.append(int(url.split(":")[2].strip("/")))
            seen.append(hub._running_here(seen[0], self.root))
        with mock.patch.object(hub.start, "__defaults__", ([0], False)), mock.patch.object(desktop, "show", show), \
                mock.patch.object(desktop, "has_webview2", return_value=True), mock.patch("builtins.print"):
            self.assertEqual(desktop.main(["--data-dir", self.root]), 0)
        self.assertEqual((seen[1]["window"], seen[1]["pid"]), (True, os.getpid()))
        self.assertIsNone(hub._running_here(seen[0], self.root))

    def test_window_opens_maximized(self):
        fake = mock.MagicMock(settings={})
        with mock.patch.dict(sys.modules, {"webview": fake}):
            desktop.show("http://127.0.0.1:1/")
        self.assertIs(fake.create_window.call_args.kwargs["maximized"], True)
        fake.start.assert_called_once()

    def test_small_window_stays_on_top_then_comes_back_as_it_was(self):
        """نفس النافذة: صغيرة وفوق البرامج، وترجع بمكانها وحالتها. والنافذة هنا وهمية."""
        class State:
            Normal, Maximized = "Normal", "Maximized"
        area = mock.Mock(Right=1920, Bottom=1040)
        forms = mock.MagicMock(FormWindowState=State)
        forms.Screen.FromControl.return_value.WorkingArea = area
        drawing = mock.MagicMock(Rectangle=lambda *a: a, Size=lambda *a: a)
        form = mock.Mock(_scale=1.0, TopMost=False, WindowState="Maximized", RestoreBounds=(10, 20, 1180, 820), Bounds=(0, 0, 1920, 1040), Invoke=lambda go: go())
        fake = mock.MagicMock(settings={})
        fake.create_window.return_value.native = form
        with mock.patch.dict(sys.modules, {"webview": fake, "System": mock.MagicMock(Action=lambda f: f), "System.Drawing": drawing, "System.Windows": mock.MagicMock(), "System.Windows.Forms": forms}):
            desktop.show("http://127.0.0.1:1/")
            small = next(f for f in fake.create_window.return_value.expose.call_args.args if f.__name__ == "mini_window")
            small(True)
            self.assertEqual((form.TopMost, form.MaximizeBox, form.WindowState), (True, False, "Normal"))
            self.assertEqual(form.Bounds, (1920 - 380 - 16, 1040 - 560 - 16, 380, 560))
            form.Bounds = (50, 60, 400, 500)                 # المالك حرّكها
            small(False)
            self.assertEqual((form.TopMost, form.MaximizeBox, form.WindowState, form.Bounds), (False, True, "Maximized", (10, 20, 1180, 820)))
            small(False)                                     # نداء مكرر مابيعملش حاجة
            small(True)
            self.assertEqual(form.Bounds, (50, 60, 400, 500))

    def test_x_on_the_small_window_goes_back_to_the_big_one(self):
        class Hook(list):
            def __iadd__(self, f):
                self.append(f)
                return self
        forms = mock.MagicMock()
        form = mock.Mock(_scale=1.0, TopMost=False, WindowState="Maximized", Invoke=lambda go: go(), FormClosing=Hook())
        fake = mock.MagicMock(settings={})
        window = fake.create_window.return_value
        window.native, window.events.loaded = form, Hook()
        asked = threading.Event()
        window.evaluate_js.side_effect = lambda js: asked.set()
        user, other = forms.CloseReason.UserClosing, "WindowsShutDown"
        with mock.patch.dict(sys.modules, {"webview": fake, "System": mock.MagicMock(Action=lambda f: f), "System.Drawing": mock.MagicMock(), "System.Windows": mock.MagicMock(), "System.Windows.Forms": forms}):
            desktop.show("http://127.0.0.1:1/")
            hook = next(f for f in window.events.loaded if f.__name__ == "x_on_small")
            hook()
            hook()                                           # تحميل تاني للصفحة
            self.assertEqual(len(form.FormClosing), 1)
            small = next(f for f in window.expose.call_args.args if f.__name__ == "mini_window")

            def press(reason):
                args = mock.Mock(Cancel=False, CloseReason=reason)
                form.FormClosing[0](form, args)
                return args.Cancel
            self.assertFalse(press(user))                    # الكبيرة بتقفل زي ما هي
            small(True)
            self.assertFalse(press(other))                   # قفل ويندوز مايتعطلش
            self.assertTrue(press(user))
            self.assertTrue(asked.wait(3))
            self.assertFalse(form.TopMost)
            window.evaluate_js.assert_called_once_with("setMini(false)")
            self.assertFalse(press(user))

    def test_no_window_library_is_loaded_before_it_is_needed(self):
        code = "import sys; sys.path.insert(0, sys.argv[1]); import desktop; print('webview' in sys.modules)"
        out = subprocess.run([sys.executable, "-B", "-c", code, hub.APP_DIR], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.stdout.strip(), "False", out.stderr)


if __name__ == "__main__":
    unittest.main()
