"""Exercise desktop handoff and private storage with synthetic workspaces."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest

from dataset_studio.adapters.local import LocalStore
from dataset_studio.adapters.preferences import Preferences
from dataset_studio.desktop.session import Session, select_project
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
        self.session = Session()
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
        self.session.start("Load", self.preferences.load)
        self.finish()
        self.assertIsNone(self.session.default)
        self.session.start("Apply", self.preferences.save, self.first)
        self.finish()
        self.session.start("Apply", self.preferences.save, self.second)
        self.finish()
        self.session.start("Apply", self.preferences.save, self.root / "absent")
        self.finish("local directory")
        self.assertEqual(self.session.default, self.second)
        self.assertEqual(Preferences(self.root).load(), self.second)
        self.second.rmdir()
        self.session.start("Load", self.preferences.load)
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
        session.start("Open", select_project, "first", self.root)
        self.finish()
        original = session.project
        self.assertEqual(original.job_page(0, 10), ["extract    |    interrupted    |    source-a"])
        self.assertIn("Revision 8", original.summary)
        self.assertEqual(original.cursor, ("", ""))
        session.start("Save", original.save, "frame-a", "bad")
        self.finish("sample ID")
        self.assertIs(session.project, original)
        session.start("Save", original.save, "frame-a", "label-a")
        self.finish()
        session.start("Duplicate", select_project, str(self.second), None, source=session.project)
        self.finish()
        self.assertNotEqual(original.data["snapshot"]["project_id"],
                            session.project.data["snapshot"]["project_id"])
        self.assertEqual(session.project.cursor, ("frame-a", "label-a"))
        session.start("Save", session.project.save, "", "")
        self.finish()
        session.start("Open", select_project, str(self.first), None)
        self.finish()
        self.assertEqual(session.project.data["progress"]["sample_id"], "label-a")
        self.assertIsNone(Workspace(LocalStore(self.second)).open()["progress"]["sample_id"])
        session.start("Save", original.save, "", "")
        self.finish("conflict")

    def test_worker_failure_preserves_active_project_and_allows_retry(self):
        release = Event()

        def fail():
            release.wait(5)
            raise RuntimeError("private details")

        session = self.session
        session.start("Create", select_project, str(self.first), None, name="Review")
        self.finish()
        active = session.project
        session.start("Open", fail)
        session.start("Create", select_project, str(self.second), None, name="Unwanted")
        self.assertFalse(session.poll())
        self.assertEqual(session.status, "Open")
        release.set()
        self.finish("retry")
        self.assertNotIn("private", session.status)
        self.assertIs(session.project, active)
        session.start("Create", select_project, str(self.second), None, name="Retry")
        self.finish()
        self.assertEqual(session.project.data["name"], "Retry")
