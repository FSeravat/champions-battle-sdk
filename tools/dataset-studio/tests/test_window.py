"""Use real Win32 controls and the dialog message pump without showing a window."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import patch

from dataset_studio.adapters.frames import FrameCache
from dataset_studio.adapters.local import LocalStore
from dataset_studio.services.provenance import record
from dataset_studio.services.workspace import Workspace

if sys.platform == "win32":
    from ctypes import byref
    from ctypes.wintypes import MSG

    from dataset_studio.desktop.window import Window, native


@unittest.skipUnless(sys.platform == "win32", "Windows dialog controls")
class WindowSmoke(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.first = self.root / "first"
        self.second = self.root / "copy"
        self.first.mkdir()
        self.second.mkdir()
        self.launch()

    def launch(self):
        self.window = Window(self.root, visible=False)
        self.addCleanup(self.window.close)
        self.wait()

    def click(self, key):
        window = self.window
        native.send(window.handles[key], native.BM_CLICK, 0, 0)
        self.assertEqual(list(window.commands), [key])
        self.assertTrue(window.step())

    def wait(self, error=False):
        deadline = time.monotonic() + 5
        while self.window.session.pending is not None:
            self.assertLess(time.monotonic(), deadline)
            self.assertTrue(self.window.step())
        self.assertEqual(self.window.session.failed, error, self.window.read("status"))

    def test_keyboard_navigation(self):
        window = self.window
        for key, page in zip("srjp", ("Storage", "Progress", "Jobs", "Projects")):
            # WM_SYSCHAR with the Alt context bit, as delivered to the focused control.
            message = MSG(hWnd=native.focus_window(), message=0x106,
                          wParam=ord(key), lParam=1 << 29)
            self.assertTrue(native.dialog_message(window.hwnd, byref(message)))
            self.assertTrue(window.step())
            self.assertEqual(window.session.page, page)

    def key(self, code):
        self.assertTrue(native.user.PostMessageW(native.focus_window(), 0x100, code, 1))
        deadline = time.monotonic() + 5
        while self.window.session.pending is None:
            self.assertLess(time.monotonic(), deadline)
            self.assertTrue(self.window.step())
        self.wait()

    def test_browser_keyboard_focus_review_and_resume(self):
        store = LocalStore(self.first)
        legacy = json.loads(Path(__file__).with_name("storage-v1.json").read_bytes())
        snapshot = legacy["snapshot"]
        snapshot["sources"][0]["authorization"].update(status="granted", scope=["retain"], expires="never")
        first = snapshot["frames"][0]
        snapshot["frames"].extend(dict(first, frame_id=f"frame-{i}", index=i, time_ms=i * 40)
                                  for i in range(1, 10))
        store.path.write_text(json.dumps(legacy), encoding="utf-8")
        workspace = Workspace(store)
        workspace.migrate()
        cache = FrameCache(self.first)
        with cache.session(1000):
            for frame in snapshot["frames"][:3]:
                with cache.publish(frame, [bytes(range(24))], lambda: None):
                    pass
        window = self.window
        window.write("folder", str(self.first))
        self.click("Open")
        self.wait()
        self.click("Browser")
        self.wait()
        self.assertEqual(native.focus_window(), window.handles["row0"])
        self.assertIn("Exact rows", window.read("details"))
        self.assertIn("clips/a.raw", window.read("video"))
        self.click("actual")
        self.assertEqual(window.viewport.scale, 1)
        self.click("larger")
        self.assertEqual(window.viewport.scale, 2)
        self.key(ord("D"))
        self.assertEqual(native.focus_window(), window.handles["row1"])
        self.assertEqual(window.viewport.scale, 2)
        window.focus("reason")
        self.assertIsNone(window.shortcut(MSG(hWnd=native.focus_window(), wParam=ord("D"))))
        self.click("exclude")
        self.wait(error=True)
        self.assertIn("reason code", window.read("status"))
        self.assertNotIn("frame_decisions", workspace.open())
        window.write("reason", "confirmed-repeat")
        self.click("exclude")
        self.wait()
        self.assertIn("Excluded", window.read("details"))
        self.assertIn("confirmed-repeat", window.read("details"))
        for mode in ("Pending", "Completed", "Included", "Excluded", "All"):
            self.click("filter")
            self.wait()
            self.assertIn(mode, window.read("filter"))
            if mode == "Completed":
                self.assertIn("No matching frames", window.read("details"))
                self.assertIsNone(window.bitmap)
            if mode == "Excluded":
                self.assertEqual(window.read("frame"), "frame-1")
                self.assertIn("1 of 1", window.read("range"))
        self.key(0x22)
        self.assertIn("missing", window.read("details"))
        self.assertIsNone(window.bitmap)
        self.key(0x27)
        self.assertEqual(window.read("frame"), "frame-9")
        native.send(window.hwnd, native.WM_CLOSE, 0, 0)
        self.assertTrue(window.step())
        self.wait()
        self.assertFalse(window.step())
        window.close()
        self.launch()
        self.window.write("folder", str(self.first))
        self.click("Open")
        self.wait()
        self.click("Browser")
        self.wait()
        self.assertIn("frame-9", self.window.read("details"))
        self.key(0x21)
        self.assertIn("Excluded", self.window.read("row1"))

    def test_canvas_pointer_gestures_crop_and_delete(self):
        store = LocalStore(self.first)
        store.path.write_bytes(Path(__file__).with_name("storage-v1.json").read_bytes())
        workspace = Workspace(store)
        snapshot = workspace.migrate()["snapshot"]
        record(workspace, snapshot["project_id"], snapshot["revision"], "source-a",
               status="granted", reviewer="test", evidence="synthetic", expires="never",
               scope=["capture", "retain", "annotate"])
        cache = FrameCache(self.first)
        with cache.session(1000):
            with cache.publish(snapshot["frames"][0], [bytes(range(24))], lambda: None):
                pass
        window = self.window
        window.write("folder", str(self.first))
        self.click("Open")
        self.wait()
        self.click("Browser")
        self.wait()
        window.write("reason", "keep-context")
        self.click("boxes")

        def mouse(event, x, y):
            x, y = window.viewport.display(x, y)
            self.assertTrue(native.user.PostMessageW(window.handles["preview"], event, 0, x | y << 16))
            deadline = time.monotonic() + 5
            while True:
                self.assertLess(time.monotonic(), deadline)
                command = window.next_command()
                if command != "Tick":
                    break
            self.assertEqual(command, (event, x, y))
            window.commands.append(command)
            self.assertTrue(window.step())

        self.click("newBox")
        mouse(native.WM_DOWN, 0, 0)
        mouse(native.WM_MOVE_MOUSE, 2, 1)
        native.release()
        window.commands.append("Tick")
        self.assertTrue(window.step())
        self.assertIsNone(window.canvas.anchor)
        self.assertIsNone(window.canvas.draft)
        self.assertEqual(len(workspace.open()["snapshot"]["annotations"]), 1)
        self.click("newBox")
        mouse(native.WM_DOWN, 1, 0)
        mouse(native.WM_MOVE_MOUSE, 3, 2)
        self.assertEqual(window.canvas.draft, (1, 0, 3, 2))
        mouse(native.WM_UP, 3, 2)
        self.wait()
        self.assertEqual(window.canvas.box, (1, 0, 3, 2))
        self.assertEqual(window.crop.pixels, bytes([5, 4, 3, 8, 7, 6, 0, 0, 17, 16, 15, 20, 19, 18, 0, 0]))
        self.click("larger")
        mouse(native.WM_DOWN, 2, 1)
        mouse(native.WM_UP, 3, 1)
        self.wait()
        self.assertEqual(window.canvas.box, (2, 0, 4, 2))
        self.click("fit")
        mouse(native.WM_DOWN, 2, 0)
        mouse(native.WM_UP, 3, 1)
        self.wait()
        self.assertEqual(window.canvas.box, (3, 1, 4, 2))
        self.click("nextBox")
        self.assertEqual(window.canvas.selected, "label-a")
        self.click("nextBox")
        self.key(0x2E)
        self.assertIsNone(window.crop)
        self.assertEqual(window.canvas.boxes, {"label-a": (0, 0, 4, 2)})
        self.assertEqual(workspace.open()["snapshot"]["annotations"][1]["review"], "excluded")
        self.assertEqual(window.read("reason"), "keep-context")
        self.click("filter")
        self.wait()
        self.assertEqual(window.session.view.page.mode, "Pending")
        self.click("nextBox")
        self.click("deleteBox")
        self.wait()
        self.assertEqual(window.session.view.page.mode, "All")
        self.assertIn("Completed", window.read("details"))
        self.assertFalse(window.canvas.boxes)

    def test_create_save_duplicate_and_reopen_after_restart(self):
        window = self.window
        self.assertIn("Offline", window.read("status"))
        self.assertEqual(native.focus_window(), window.handles["folder"])
        self.click("Storage")
        self.assertEqual(native.focus_window(), window.handles["default"])
        window.write("default", str(self.root))
        self.click("Apply")
        self.wait()
        self.click("Projects")
        window.write("folder", "first")
        window.write("name", "Local review")
        self.click("Create")
        self.wait()
        self.assertEqual(window.read("title"), "Local review")
        self.click("Progress")
        self.click("Save")
        self.wait()
        self.assertIn("Revision 2", window.read("summary"))
        self.click("Projects")
        window.write("folder", "copy")
        self.click("Duplicate")
        self.wait()
        self.assertIn("Revision 1", window.read("summary"))
        self.assertEqual(window.read("location"), str(self.second))
        native.send(window.hwnd, native.WM_CLOSE, 0, 0)
        self.assertFalse(window.step())
        window.close()
        self.launch()
        self.assertEqual(self.window.read("default"), str(self.root))
        self.window.write("folder", "first")
        self.click("Open")
        self.wait()
        self.assertIn("Revision 2", self.window.read("summary"))

    def test_progress_guard_and_job_status(self):
        store = LocalStore(self.first)
        store.path.write_bytes(Path(__file__).with_name("storage-v1.json").read_bytes())
        workspace = Workspace(store)
        data = workspace.migrate()
        data["jobs"]["extract"] = dict(source_id="source-a", status="running", checkpoint={})
        workspace.save(data)
        window = self.window
        window.write("folder", str(self.first))
        self.click("Open")
        self.wait()
        self.click("Progress")
        window.write("frame", "frame-a")
        window.write("sample", "label-a")
        self.click("Jobs")
        self.assertIn("interrupted", window.read("jobs"))
        native.send(window.hwnd, native.WM_CLOSE, 0, 0)
        self.assertTrue(window.step())
        self.assertIn("reset", window.read("status"))
        self.click("Progress")
        self.click("Save")
        self.wait()
        self.assertEqual(workspace.open()["progress"]["sample_id"], "label-a")

    def test_navigation_during_worker_failure_and_recovery(self):
        release = Event()

        def fail():
            release.wait(5)
            raise RuntimeError("private detail")

        window = self.window
        window.write("folder", str(self.first))
        with patch.object(Workspace, "open", side_effect=fail):
            self.click("Open")
            self.assertIn("in progress", window.read("status"))
            self.click("Storage")
            self.assertEqual(window.session.page, "Storage")
            release.set()
            self.wait(error=True)
        self.assertEqual(window.session.page, "Storage")
        self.assertIn("retry", window.read("status"))
        self.assertNotIn("private", window.read("status"))
        self.click("Projects")
        window.write("name", "Retry")
        self.click("Create")
        self.wait()
        self.assertEqual(window.read("title"), "Retry")
