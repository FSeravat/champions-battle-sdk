"""Exercise the public commands against a clean, disposable Studio tree."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import studio

# Install the hook before the entry point imports anything. A package installer
# or external downloader must not be needed even for first-time setup.
OFFLINE = """
import runpy, sys
def deny(event, args):
    if event.startswith("socket.") or event in ("subprocess.Popen", "os.system"):
        raise AssertionError(event)
sys.addaudithook(deny)
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


class StudioSmoke(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.checkout = root / "clean checkout"
        self.tool = self.checkout / "tools/dataset-studio"
        self.tool.mkdir(parents=True)
        for name in ("studio.py", studio.LOCK.name, ".gitignore"):
            shutil.copyfile(studio.ROOT / name, self.tool / name)
        shutil.copytree(studio.ROOT / "dataset_studio", self.tool / "dataset_studio")
        self.base = Path(sys.base_prefix) / "python.exe"
        self.env = root / "local environment"
        self.python = self.env / "Scripts/python.exe"

    def command(self, python, *args, expected=0):
        result = subprocess.run(
            [python, "-I", "-B", "-c", OFFLINE, self.tool / "studio.py", *args],
            cwd=self.checkout, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_offline_setup_and_launch(self):
        self.command(self.base, "setup", self.env)
        self.assertEqual(list((self.env / "Lib/site-packages").iterdir()), [])
        self.assertIn("headless", self.command(self.python, "launch"))
        self.assertFalse(list(self.checkout.rglob("__pycache__")))

    def test_reject_checkout_and_preserve_existing_directory(self):
        local = self.tool / ".venv"
        self.assertIn("outside", self.command(self.base, "setup", local, expected=2))
        self.assertFalse(local.exists())
        self.env.mkdir()
        sentinel = self.env / "keep"
        sentinel.touch()
        self.assertIn("exists", self.command(self.base, "setup", self.env, expected=2))
        self.assertEqual(list(self.env.iterdir()), [sentinel])

    def test_require_provisioned_environment_and_current_lock(self):
        self.assertIn("Run setup", self.command(self.base, "launch", expected=2))
        self.command(self.base, "setup", self.env)
        lock = self.tool / studio.LOCK.name
        lock.write_bytes(lock.read_bytes() + b"\n")
        self.assertIn("changed", self.command(self.python, "launch", expected=2))
        lock.write_text(json.dumps({"runtime": [], "development": ["unapproved"]}))
        self.assertIn("Unsupported", self.command(self.base, "setup", self.env, expected=2))

    def test_reject_changed_environment(self):
        self.command(self.base, "setup", self.env)
        extra = self.env / "Lib/site-packages/unapproved.py"
        extra.touch()
        self.assertIn("changed", self.command(self.python, "launch", expected=2))
        extra.unlink()
        marker = self.env / studio.RECEIPT
        receipt = json.loads(marker.read_text())
        receipt["dll_sha256"] = "0" * 64
        marker.write_text(json.dumps(receipt))
        self.assertIn("changed", self.command(self.python, "launch", expected=2))

    def test_ignore_local_artifacts(self):
        subprocess.run(["git", "init", "-q"], cwd=self.checkout, check=True)
        ignored = [
            "workspaces/sample/data.sqlite-wal", "workspace/notes", "capture.MP4",
            "frames/1.png", "generated/index.json", "reports/check.txt",
            "assets/frame", "exports/review.json", ".venv/Scripts/python.exe",
        ]
        result = subprocess.run(
            ["git", "-c", "core.ignoreCase=true", "check-ignore", "--",
             *ignored, "studio.py", studio.LOCK.name],
            cwd=self.tool, check=True, text=True, capture_output=True)
        self.assertEqual(result.stdout.splitlines(), ignored)
