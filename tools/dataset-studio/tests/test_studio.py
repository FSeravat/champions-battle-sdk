"""Exercise the public commands against a clean, disposable Studio tree."""

import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

import studio
from dataset_studio.adapters.package import LocalPackage
from dataset_studio.services.export import export_dataset
from dataset_studio.services.splitting import split
from dataset_studio.services.validation import validate_dataset
from example_export import annotated, example
from test_videos import box, movie

# Install the hook before the entry point imports anything. A package installer
# or external downloader must not be needed even for first-time setup.
OFFLINE = """
import runpy, signal, sys
interrupt_on = sys.argv.pop(1)
def deny(event, args):
    global interrupt_on
    if interrupt_on and event == "open" and str(args[0]).endswith(interrupt_on):
        interrupt_on = ""
        signal.raise_signal(signal.SIGINT)
    if event.startswith("socket.") or event in ("subprocess.Popen", "os.system"):
        raise AssertionError(event)
    if event == "import" and "project" in sys.argv and args[0].startswith("dataset_studio.desktop"):
        raise AssertionError("Desktop imported by a project command")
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

    def invoke(self, python, *args, expected=0, stdin=None, interrupt_on=""):
        result = subprocess.run(
            [python, "-I", "-B", "-c", OFFLINE, interrupt_on, self.tool / "studio.py", *args],
            cwd=self.checkout, capture_output=True, text=True, input=stdin, timeout=30)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def command(self, *args, **kwargs):
        result = self.invoke(*args, **kwargs)
        return result.stdout + result.stderr

    def test_offline_setup_and_launch(self):
        self.command(self.base, "setup", self.env)
        self.assertEqual(list((self.env / "Lib/site-packages").iterdir()), [])
        self.assertIn("desktop ready (offline)", self.command(self.python, "launch", "--smoke"))
        self.assertFalse(list(self.checkout.rglob("__pycache__")))

    def test_project_commands_offline(self):
        self.command(self.base, "setup", self.env)
        root = self.checkout.parent / "private project"
        other = self.checkout.parent / "copy"
        root.mkdir()
        other.mkdir()
        shutil.copyfile(studio.ROOT / "tests/storage-v1.json", root / "project.studio.json")

        def project(*args):
            return json.loads(self.command(self.python, "project", *args))

        self.assertIn("migrate", self.command(self.python, "project", "open", root, expected=1))
        self.assertEqual(project("migrate", root)["revision"], 7)
        page = project("frames", root, "--source-id", "source-a", "--start-ms", "0",
                       "--end-ms", "0", "--state", "missing", "--limit", "1")
        self.assertEqual(page["total"], 1)
        detail = project("inspect-frame", root, "frame-a")
        self.assertEqual(detail["frame"], page["frames"][0])
        self.assertNotIn("clips", str(detail))
        self.command(self.python, "project", "frames", root, "--limit", "0", expected=1)
        report = project("save-progress", root, "legacy-example", "7", "frame-a", "label-a")
        self.assertEqual(report["revision"], 8)
        self.assertEqual(report["progress"]["sample_id"], "label-a")
        self.assertEqual(project("open", root), report)
        self.assertEqual(project("open", root, "--media-root", other)["missing_sources"], ["source-a"])
        copy = project("duplicate", root, other)
        self.assertNotEqual(copy["project_id"], report["project_id"])
        self.assertEqual(copy["progress"], report["progress"])
        self.assertNotIn("private", self.command(self.python, "project", "create", other,
                                                 "private name", expected=1))
        empty = self.checkout.parent / "new"
        empty.mkdir()
        self.assertEqual(project("create", empty, "name"), project("open", empty))

    def test_private_review_and_export_check_offline(self):
        self.command(self.base, "setup", self.env)
        root = self.checkout.parent / "review"
        root.mkdir()
        shutil.copyfile(studio.ROOT / "tests/storage-v1.json", root / "project.studio.json")
        self.command(self.python, "project", "migrate", root)
        review = [self.python, "project", "review-source", root, "legacy-example"]
        check = [self.python, "project", "check-export", root, "legacy-example"]
        private = '{"reviewer":"private-id","evidence":"private-proof"}'
        self.command(*check, "7", "local", "label-a", expected=1)
        failure = self.command(*review, "7", "source-a", "granted",
                               stdin="private-invalid", expected=1)
        self.assertNotIn("private", failure)
        report = self.command(*review, "7", "source-a", "granted", "--scope", "capture",
                              "retain", "annotate", "evaluate", "export", "--labels",
                              "evaluate", "export", "--expires", "never", stdin=private)
        self.assertNotIn("private", report)
        result = self.command(*check, "8", "local", "label-a")
        self.assertNotIn("private", result)
        self.assertEqual(json.loads(result)["sources"][0]["revision"], 2)
        self.command(*check, "8", "redistributable", "label-a", expected=1)
        self.command(*review, "8", "source-a", "revoked", stdin=private)
        self.command(*check, "9", "local", "label-a", expected=1)

    def test_offline_split_and_recheck(self):
        self.command(self.base, "setup", self.env)
        root = self.checkout.parent / "split"
        root.mkdir()
        fixture = json.loads((studio.ROOT / "tests/storage-v1.json").read_bytes())
        fixture["snapshot"]["annotations"][0]["review"] = "verified"
        (root / "project.studio.json").write_text(json.dumps(fixture), encoding="utf-8")
        self.command(self.python, "project", "migrate", root)
        args = [root, "legacy-example"]
        self.command(self.python, "project", "review-source", *args, "7", "source-a", "granted",
                     "--scope", "capture", "retain", "annotate", "evaluate", "export",
                     "--labels", "evaluate", "export", "--expires", "never",
                     stdin='{"reviewer":"private-id","evidence":"private-proof"}')
        command = [self.python, "project", "split", *args, "8", "--seed", "42", "--development", "1"]
        self.assertIn("independent", self.command(*command, "--holdout", "1", expected=1))
        result = self.command(*command)
        self.assertNotIn("private", result)
        self.assertEqual(json.loads(result)["memberships"], {"label-a": "development"})
        self.assertEqual(self.command(self.python, "project", "check-split", *args, "9"), result)
        stats = [self.python, "project", "stats", *args, "9", "--min-category", "2",
                 "--min-language", "0", "--min-layout", "0", "--min-split", "1"]
        output = self.command(*stats)
        self.assertEqual(self.command(*stats), output)
        self.assertNotIn("private", output)
        report = json.loads(output)
        self.assertEqual(report["coverage"]["splits"], {"development": 1})
        self.assertIn(dict(dimension="categories", value="message", count=1, minimum=2),
                      report["gaps"])
        self.command(*stats, "--min-split", "-1", expected=1)

        validate = [self.python, "project", "validate", *args, "9"]
        failure = self.command(*validate, expected=1)
        self.assertNotIn("private", failure)
        self.assertEqual({item["code"] for item in json.loads(failure)["errors"]},
                         {"missing-image", "unreviewed"})
        self.assertIn("BLOCKED", self.command(*validate, "--human", expected=1))
        images = root / "studio-frames"
        images.mkdir()
        (images / "image-frame-a.ppm").write_bytes(b"P6\n4 2\n255\n" + bytes(range(24)))
        path = root / "project.studio.json"
        project = json.loads(path.read_bytes())
        project["ocr_reviews"] = [dict(sample_id="label-a", review="verified", revision=3, reason=None)]
        path.write_text(json.dumps(project), encoding="utf-8")
        self.assertTrue(json.loads(self.command(*validate))["approved"])
        self.assertIn("APPROVED", self.command(*validate, "--human"))

    def test_offline_workflow_matches_services(self):
        self.command(self.base, "setup", self.env)
        root = self.checkout.parent / "annotated"
        root.mkdir()
        workspace, cache, snapshot = annotated(root)
        copy = shutil.copytree(root, root.parent / "copy")
        key, revision = snapshot["project_id"], snapshot["revision"]
        plan = split(workspace, key, revision, {"development": 1, "holdout": 1}, seed=42)
        report = validate_dataset(workspace, cache, key, plan["snapshot_revision"], min_split=2)
        reference = root.parent / "reference"
        receipt = export_dataset(workspace, cache, LocalPackage(reference), report,
                                 dataset_id="example", revision=3)

        def run(action, *args, **kwargs):
            result = self.invoke(self.python, "project", action, copy, key, *args, **kwargs)
            self.assertEqual(result.stderr, "")
            self.assertNotIn("private", result.stdout)
            return result.stdout

        weights = ["--seed", "42", "--development", "1", "--holdout", "1"]
        saved = json.loads(run("split", str(revision), *weights))
        self.assertEqual(saved, plan)
        current = str(saved["snapshot_revision"])
        self.assertEqual(json.loads(run("split", current, *weights)), plan)
        self.assertEqual(json.loads(run("check-split", current)), plan)
        stats = json.loads(run("stats", current, "--min-split", "2"))
        self.assertEqual(stats["coverage"], report["coverage"])
        approval = run("validate", current, "--min-split", "2")
        self.assertEqual(json.loads(approval), report)
        target = root.parent / "actual"
        output = run("export", current, target, "--dataset-id", "example",
                     "--dataset-revision", "3", stdin=approval)
        self.assertEqual(json.loads(output), receipt)

        def files(folder):
            return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}

        self.assertEqual(files(target), files(reference))

    def test_export_requires_current_approval_and_cleans_up_on_interrupt(self):
        self.command(self.base, "setup", self.env)
        root = self.checkout.parent / "annotated"
        root.mkdir()
        _, _, report = example(root)
        target = root.parent / "target"
        approval = json.dumps(report)
        identity = [root, report["project_id"], str(report["snapshot_revision"])]
        command = [self.python, "project", "export", *identity, target,
                   "--dataset-id", "reviewed", "--dataset-revision", "1"]

        def reject(*args, stdin=approval, expected=1, **kwargs):
            result = self.invoke(*command, *args, stdin=stdin, expected=expected, **kwargs)
            self.assertEqual(result.stdout, "")
            self.assertNotIn("private", result.stderr)
            self.assertFalse(target.exists())
            self.assertFalse(list(target.parent.glob(".studio-pending-*")))
            return result.stderr

        for data in ("", "private", "[]", '{"approved":false,"approved":true}',
                     json.dumps(dict(report, approved=False)), json.dumps(dict(report, input_sha256="0"))):
            reject(stdin=data)
        reject("--distribution", "redistributable")
        reject("--quota-bytes", "0")
        reject("--quota-bytes", "invalid", expected=2)
        self.assertIn("quota", reject("--quota-bytes", "1"))
        self.assertIn("Cancelled", reject(interrupt_on=".png", expected=130))
        denied = self.invoke(self.python, "project", "validate", *identity,
                             "--distribution", "redistributable", expected=1)
        self.assertIn("invalid-authorization", {e["code"] for e in json.loads(denied.stdout)["errors"]})
        reject("--distribution", "redistributable", stdin=denied.stdout)
        self.command(self.python, "project", "review-source", *identity, "source-a", "revoked",
                     stdin='{"reviewer":"private-id","evidence":"private-proof"}')
        reject()
        identity[-1] = str(int(identity[-1]) + 1)
        blocked = self.invoke(self.python, "project", "validate", *identity, expected=1)
        self.assertIn("invalid-authorization", {e["code"] for e in json.loads(blocked.stdout)["errors"]})

    def test_split_weights_and_confirmed_links(self):
        self.command(self.base, "setup", self.env)
        root = self.checkout.parent / "linked"
        root.mkdir()
        workspace, _, snapshot = annotated(root)
        command = [self.python, "project", "split", root, snapshot["project_id"],
                   str(snapshot["revision"]), "--seed", "0", "--validation", "2",
                   "--exact", "frame-a", "frame-b", "--near", "frame-b", "frame-a"]
        self.assertIn("independent", self.command(*command, "--training", "1", expected=1))
        plan = json.loads(self.command(*command))
        self.assertEqual(plan["weights"], {"validation": 2})
        self.assertEqual(workspace.open()["split_plan"]["links"],
                         [["exact", "frame-a", "frame-b"], ["near", "frame-a", "frame-b"]])

    def test_extract_signal_checkpoint_and_decoder_rejection(self):
        self.command(self.base, "setup", self.env)
        root = self.checkout.parent / "project"
        root.mkdir()
        media = root.parent / "media"
        media.mkdir()
        tables = box(b"stsz", struct.pack(">III", 0, 1, 4))
        tables += box(b"stts", struct.pack(">IIII", 0, 1, 4, 8000))
        (media / "private.mp4").write_bytes(movie(tables=tables))
        self.command(self.python, "project", "create", root, "Review")
        register = [self.python, "project", "import", root, "--media-root", media, "private.mp4",
                    "--origin", "synthetic", "--created", "2026-12-30",
                    "--retain-decision", "test", "--expires", "never"]
        self.command(*register, interrupt_on=".mp4", expected=130)
        source = json.loads(self.command(*register))["results"][0]
        self.assertEqual(source["status"], "imported")
        binary = media / "private.exe"
        binary.write_bytes(b"wrong build")
        args = [self.python, "project", "extract", root, source["source_id"], "job",
                "--media-root", media, "--ffmpeg", binary, "--quota-bytes", "50000"]
        periodic = [*args, "--interval-ms", "1000"]
        stopped = self.invoke(*periodic, interrupt_on=".mp4", expected=130)
        self.assertEqual(json.loads(stopped.stdout)["jobs"]["job"], "cancelled")
        self.assertIn("cancelled", self.command(self.python, "project", "open", root))
        failed = self.invoke(*periodic, expected=1)
        self.assertEqual(json.loads(failed.stderr)["phase"], "verify")
        self.assertIn("verified external", json.loads(failed.stdout)["results"][0]["message"])
        self.assertNotIn("private", failed.stdout + failed.stderr)
        self.command(*args, "--timestamps-ms", "-1", expected=1)
        self.command(*periodic, "--timestamps-ms", "0", expected=2)

    def test_workflow_help_and_usage_errors(self):
        for action in ("import", "extract", "stats", "split", "check-split", "validate", "export"):
            with self.subTest(action=action):
                command = [self.base, "project", action]
                self.assertIn("usage:", self.invoke(*command, "--help").stdout)
                self.assertIn("required", self.invoke(*command, expected=2).stderr)

    def test_reject_checkout_and_preserve_existing_directory(self):
        local = self.tool / ".venv"
        self.assertIn("outside", self.command(self.base, "setup", local, expected=2))
        self.assertFalse(local.exists())
        self.env.mkdir()
        sentinel = self.env / "keep"
        sentinel.touch()
        self.assertIn("exists", self.command(self.base, "setup", self.env, expected=2))
        self.assertEqual(list(self.env.iterdir()), [sentinel])

    def test_taxonomy_commands_offline(self):
        self.command(self.base, "setup", self.env)
        root = self.checkout.parent / "taxonomy"
        root.mkdir()
        created = json.loads(self.command(self.python, "project", "create", root, "Test"))
        self.assertNotIn("taxonomy", created)
        command = [self.python, "project", "taxonomy", root]
        project_id = created["project_id"]
        for revision, (operation, labels) in enumerate(
                (("add", ["Turn"]), ("rename", ["Round"]), ("retire", [])), 1):
            report = json.loads(self.command(*command, operation, project_id, str(revision),
                                             "categories", "turn", *labels))
            self.assertEqual(report["revision"], revision + 1)
        self.assertEqual(report["taxonomy"]["categories"]["turn"], {"label": "Round", "retired": True})
        self.assertEqual(json.loads(self.command(*command)), report)

    def test_video_commands_offline(self):
        self.command(self.base, "setup", self.env)
        project = self.checkout.parent / "project"
        media = self.checkout.parent / "media"
        project.mkdir()
        media.mkdir()
        (media / "private.mp4").write_bytes(movie())
        self.command(self.python, "project", "create", project, "Review")
        arguments = [project, "--media-root", media, "private.mp4", "missing.mp4"]
        output = self.command(self.python, "project", "probe", *arguments, expected=1)
        self.assertNotIn("private", output)
        report = json.loads(output)
        self.assertEqual(report["sources"], 0)
        self.assertEqual([r["status"] for r in report["results"]], ["probed", "missing"])
        grant = ["--origin", "synthetic", "--created", "2026-12-30",
                 "--retain-decision", "synthetic-test", "--expires", "never"]
        output = self.command(self.python, "project", "import", *arguments, *grant, expected=1)
        self.assertNotIn("private", output)
        report = json.loads(output)
        self.assertEqual(report["sources"], 1)
        self.assertEqual(report["frames"], 0)
        self.assertEqual([r["status"] for r in report["results"]], ["imported", "missing"])
        source = report["results"][0]
        self.assertEqual(source["video"]["decoder"], "metadata_only")

        (media / "private.mp4").rename(media / "moved.mp4")
        root = [project, "--media-root", media]
        moved = self.command(self.python, "project", "relocate", *root,
                             source["source_id"], "moved.mp4")
        reopened = json.loads(self.command(self.python, "project", "open", *root))
        self.assertEqual(reopened["missing_sources"], [])
        self.assertEqual(reopened["revision"], json.loads(moved)["revision"])
        retry = json.loads(self.command(self.python, "project", "import", *root,
                                        "moved.mp4", *grant))
        self.assertEqual(retry["results"][0]["status"], "duplicate")
        self.assertEqual(retry["results"][0]["source_id"], source["source_id"])
        self.assertEqual(retry["revision"], reopened["revision"])

    def test_frame_review_and_selection_offline(self):
        self.command(self.base, "setup", self.env)
        root = self.checkout.parent / "review"
        images = root / "studio-frames"
        images.mkdir(parents=True)
        legacy = json.loads((studio.ROOT / "tests/storage-v1.json").read_bytes())
        legacy["snapshot"]["sources"][0]["authorization"].update(
            status="granted", scope=["retain"], expires="never")
        (root / "project.studio.json").write_text(json.dumps(legacy), encoding="utf-8")
        (images / "image-frame-a.ppm").write_bytes(b"P6\n4 2\n255\n" + bytes(24))

        def project(action, *args):
            return json.loads(self.command(self.python, "project", action, root, *args))

        project("migrate")
        page = project("review-frames", "source-a", "--limit", "1", "--max-distance", "0",
                       "--min-sharpness", "5")
        self.assertEqual(page["settings"]["max_distance"], 0)
        self.assertEqual(page["settings"]["min_sharpness"], 5)
        self.assertEqual(page["frames"][0]["signals"], ["empty"])
        saved = project("select-frame", page["project_id"], str(page["revision"]),
                        "frame-a", "exclude", "confirmed-blank")
        detail = project("inspect-frame", "frame-a")
        self.assertFalse(detail["frame"]["included"])
        self.assertEqual(detail["decisions"], [saved["decision"]])
        self.assertEqual(project("frames")["frames"][0]["override"], "exclude")

    def test_require_provisioned_environment_and_current_lock(self):
        self.assertIn("Run setup", self.command(self.base, "launch", expected=2))
        self.command(self.base, "setup", self.env)
        lock = self.tool / studio.LOCK.name
        lock.write_bytes(lock.read_bytes() + b"\n")
        self.assertIn("changed", self.command(self.python, "launch", expected=2))
        changed = json.loads(lock.read_bytes())
        changed["development"] = ["unapproved"]
        lock.write_text(json.dumps(changed))
        self.assertIn("Unsupported", self.command(self.base, "setup", self.env, expected=2))
        changed["development"] = []
        changed["external"] = {}
        lock.write_text(json.dumps(changed))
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
            "local/project.studio.json", "local/project.studio.pending", "project.studio.v1.bak",
        ]
        result = subprocess.run(
            ["git", "-c", "core.ignoreCase=true", "check-ignore", "--",
             *ignored, "studio.py", studio.LOCK.name],
            cwd=self.tool, check=True, text=True, capture_output=True)
        self.assertEqual(result.stdout.splitlines(), ignored)
