"""Exercise desktop handoff and private storage with synthetic workspaces."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest

from dataset_studio.adapters.local import LocalStore
from dataset_studio.adapters.preferences import Preferences
from dataset_studio.desktop.session import Session
from dataset_studio.services.workspace import Workspace


class DesktopTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.preferences = Preferences(self.root)
        self.first = self.root / "first"
        self.second = self.root / "second"
        self.first.mkdir()
        self.second.mkdir()
        self.session = Session(self.preferences)
        self.addCleanup(self.session.close)

    def finish(self, error=None):
        deadline = time.monotonic() + 5
        while not self.session.poll():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.005)
        self.assertEqual(self.session.failed, error is not None, self.session.status)
        if error:
            self.assertIn(error, self.session.status)
        self.assertFalse(self.session.poll())

    def test_settings_restart_and_invalid_folder(self):
        self.session.load_storage()
        self.finish()
        self.assertIsNone(self.session.default)
        self.session.apply_storage(self.first)
        self.finish()
        self.session.apply_storage(self.second)
        self.finish()
        self.session.apply_storage(self.root / "absent")
        self.finish("local directory")
        self.assertEqual(self.session.default, self.second)
        self.assertEqual(Preferences(self.root).load(), self.second)
        self.second.rmdir()
        self.session.load_storage()
        self.finish("Update Storage")

    def test_progress_and_jobs_across_projects(self):
        fixture = Path(__file__).with_name("storage-v1.json")
        store = LocalStore(self.first)
        store.path.write_bytes(fixture.read_bytes())
        workspace = Workspace(store)
        data = workspace.migrate()
        data["jobs"]["extract"] = dict(source_id="source-a", status="running", checkpoint={})
        workspace.save(data)
        session = self.session
        session.apply_storage(self.root)
        self.finish()
        session.select("Open", "first")
        self.finish()
        original = session.project
        self.assertEqual(original.job_page(0, 10), ["extract    |    interrupted    |    source-a"])
        self.assertIn("Revision 8", original.summary)
        self.assertEqual(original.cursor, ("", ""))
        session.cursor = ("frame-a", "bad")
        session.save()
        self.finish("sample ID")
        self.assertIs(session.project, original)
        self.assertTrue(session.dirty)
        self.assertEqual(session.cursor, ("frame-a", "bad"))
        session.cursor = ("frame-a", "label-a")
        session.save()
        self.finish()
        self.assertFalse(session.dirty)
        session.select("Duplicate", "second")
        self.finish()
        self.assertNotEqual(original.data["snapshot"]["project_id"],
                            session.project.data["snapshot"]["project_id"])
        self.assertEqual(session.project.cursor, ("frame-a", "label-a"))
        session.cursor = ("", "")
        session.save()
        self.finish()
        session.select("Open", str(self.first))
        self.finish()
        self.assertEqual(session.project.data["progress"]["sample_id"], "label-a")
        self.assertIsNone(Workspace(LocalStore(self.second)).open()["progress"]["sample_id"])
        session.start("Save", original.save, "", "")
        self.finish("conflict")

    def test_navigation_preserves_edits_and_guards_switch_and_close(self):
        session = self.session
        self.assertEqual(session.navigate("Projects"), "folder")
        session.select("Create", str(self.first), "Review")
        self.finish()
        self.assertEqual(session.navigate("Progress"), "frame")
        session.cursor = ("in-progress", "")
        self.assertEqual(session.navigate("Storage"), "default")
        session.apply_storage(self.root)
        self.finish()
        session.navigate("Projects")
        session.select("Duplicate", "second")
        self.assertIsNone(session.pending)
        self.assertIn("reset", session.status)
        self.assertFalse(session.can_leave_project())
        self.assertEqual(session.cursor, ("in-progress", ""))
        session.reset()
        self.assertTrue(session.can_leave_project())
        self.assertEqual(session.cursor, ("", ""))

    def test_worker_failure_preserves_active_project_and_allows_retry(self):
        release = Event()

        def fail():
            release.wait(5)
            raise RuntimeError("private details")

        session = self.session
        session.select("Create", str(self.first), "Review")
        self.finish()
        active = session.project
        session.start("Open", fail)
        session.select("Create", str(self.second), "Unwanted")
        self.assertEqual(session.navigate("Jobs"), "Jobs")
        self.assertFalse(session.can_leave_project())
        self.assertFalse(session.poll())
        self.assertEqual(session.status, "Open")
        release.set()
        self.finish("retry")
        self.assertEqual(session.page, "Jobs")
        self.assertNotIn("private", session.status)
        self.assertIs(session.project, active)
        session.select("Create", str(self.second), "Retry")
        self.finish()
        self.assertEqual(session.project.data["name"], "Retry")
