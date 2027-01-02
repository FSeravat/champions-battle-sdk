"""Offline development entry point for Dataset Studio."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import sysconfig
import unittest
import venv

ROOT = Path(__file__).resolve().parent
CHECKOUT = ROOT.parents[1]
LOCK = ROOT / "dependencies.lock.json"
RECEIPT = "studio-environment.json"
PROJECT_ACTIONS = {
    "create": "Create a local workspace.",
    "open": "Report the current project ID, revision and progress.",
    "duplicate": "Copy the workspace to another directory.",
    "migrate": "Upgrade a legacy workspace.",
    "save-progress": "Save the current frame and optional sample.",
    "probe": "Inspect local video headers without registration.",
    "import": "Register authorized local videos and return source IDs.",
    "relocate": "Update the path of a registered source.",
    "extract": "Extract or resume MP4 frames with the verified external decoder.",
    "frames": "List frames and cache state.",
    "inspect-frame": "Show frame details and extraction settings.",
    "taxonomy": "Inspect or edit OCR categories, languages and layouts.",
    "review-frames": "Inspect quality and duplicate signals.",
    "select-frame": "Record a frame selection decision.",
    "review-source": "Record a source permission review.",
    "check-export": "Check source and label grants for selected samples.",
    "stats": "Report OCR readiness, coverage and advisory gaps.",
    "split": "Save a deterministic plan using one or more positive split weights.",
    "check-split": "Recompute and check the saved assignments.",
    "validate": "Check approval and print the report required by export.",
    "export": "Read the approved validate JSON from stdin and publish a new OCR package.",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prerequisites():
    if (sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 13)
            or sysconfig.get_platform() != "win-amd64"):
        raise ValueError("Use an external Windows x64 CPython 3.13 installation.")
    if not sys.flags.isolated or not sys.dont_write_bytecode:
        raise ValueError("Run Python with -I -B as shown in README.md.")
    # No wheel builds have feasibility and license approval yet.
    external = {"ffmpeg-win-x86_64-v7.1.exe":
                "2ce797a0f88d7f067180338fb227f7b1928ea727bd9a4d7a1d022f7c52af71a3"}
    if json.loads(LOCK.read_text(encoding="utf-8")) != {
            "runtime": [], "development": [], "external": external}:
        raise ValueError("Unsupported dependencies. Restore the reviewed Studio lock.")
    base = Path(sys.base_prefix)
    return {
        "lock_sha256": digest(LOCK),
        "python": sys.version,
        "exe_sha256": digest(base / "python.exe"),
        "dll_sha256": digest(base / "python313.dll"),
    }


def setup(destination, receipt):
    destination = destination.resolve()
    if destination.is_relative_to(CHECKOUT):
        raise ValueError("Choose a new environment directory outside the checkout.")
    if sys.prefix != sys.base_prefix:
        raise ValueError("Run setup with the external base interpreter.")
    destination.mkdir(parents=True, exist_ok=False)
    venv.EnvBuilder(with_pip=False).create(destination)
    receipt["config_sha256"] = digest(destination / "pyvenv.cfg")
    (destination / RECEIPT).write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print("Dataset Studio environment created offline.")


def verify(receipt):
    prefix = Path(sys.prefix).resolve()
    marker = prefix / RECEIPT
    if sys.prefix == sys.base_prefix or prefix.is_relative_to(CHECKOUT) or not marker.is_file():
        raise ValueError("Missing Studio environment. Run setup in a new directory.")
    receipt["config_sha256"] = digest(prefix / "pyvenv.cfg")
    if (json.loads(marker.read_text(encoding="utf-8")) != receipt
            or any((prefix / "Lib/site-packages").iterdir())):
        raise ValueError("Studio environment changed. Run setup in a new directory.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="Create an offline environment").add_argument(
        "destination", type=Path)
    commands.add_parser("launch", help="Open the Windows desktop").add_argument(
        "--smoke", action="store_true", help="Initialize a hidden window and exit")
    project = commands.add_parser("project", help="Manage local editing projects")
    actions = project.add_subparsers(dest="action", required=True, metavar="ACTION")
    for action, description in PROJECT_ACTIONS.items():
        command = actions.add_parser(action, help=description, description=description)
        command.add_argument("directory", type=Path, help="Absolute local workspace directory")
        if action == "create":
            command.add_argument("name")
        elif action == "duplicate":
            command.add_argument("destination", type=Path)
        elif action == "open":
            command.add_argument("--media-root", type=Path)
        elif action in ("split", "check-split", "stats", "validate", "export"):
            command.add_argument("project_id", help="Expected ID from project open")
            command.add_argument("revision", type=int, help="Current workspace snapshot revision")
            if action != "check-split":
                command.add_argument("--distribution", choices=("local", "redistributable"),
                                     default="local", help="Intended use (default local)")
            if action == "export":
                command.add_argument("destination", type=Path, help="New absolute directory outside Git")
                command.add_argument("--dataset-id", required=True, help="Opaque dataset identifier")
                command.add_argument("--dataset-revision", type=int, required=True,
                                     help="Positive package revision, independent of the workspace")
                command.add_argument("--quota-bytes", type=int,
                                     help="Positive staging limit in bytes (default 8 GiB)")
            if action == "validate":
                command.add_argument("--human", action="store_true", help="Print readable findings")
            if action in ("stats", "validate"):
                for dimension in ("category", "language", "layout", "split"):
                    command.add_argument("--min-" + dimension, type=int, default=1, metavar="COUNT",
                                         help="Minimum ready crops per value (default 1, 0 disables)")
            if action == "split":
                command.add_argument("--seed", type=int, required=True, help="Nonnegative replay seed")
                for name in ("development", "validation", "holdout", "training"):
                    command.add_argument("--" + name, type=int, metavar="WEIGHT",
                                         help="Positive target weight (omitted sets unused)")
                for kind in ("exact", "near"):
                    command.add_argument("--" + kind, nargs=2, action="append", default=[],
                                         metavar=("FRAME", "FRAME"),
                                         help="Persist a confirmed duplicate link (repeatable)")
        elif action in ("review-source", "check-export"):
            command.add_argument("project_id")
            command.add_argument("revision", type=int)
            if action == "review-source":
                command.add_argument("source_id")
                command.add_argument("status", choices=("granted", "denied", "disputed",
                                                        "revoked", "unknown"))
                command.add_argument("--scope", nargs="+", default=[])
                command.add_argument("--labels", nargs="+", default=[])
                command.add_argument("--expires", default="unknown")
                command.add_argument("--sequence-id")
                command.add_argument("--transformations", nargs="+")
            else:
                command.add_argument("distribution", choices=("local", "redistributable"))
                command.add_argument("sample_ids", nargs="+")
        elif action == "taxonomy":
            operations = command.add_subparsers(dest="operation")
            for operation in ("add", "rename", "retire"):
                edit = operations.add_parser(operation)
                edit.add_argument("project_id")
                edit.add_argument("revision", type=int)
                edit.add_argument("group", choices=("categories", "languages", "layouts"))
                edit.add_argument("key")
                if operation != "retire":
                    edit.add_argument("label")
        elif action == "frames":
            command.add_argument("--source-id")
            command.add_argument("--start-ms", type=int, default=0)
            command.add_argument("--end-ms", type=int)
            command.add_argument("--state")
            command.add_argument("--offset", type=int, default=0)
            command.add_argument("--limit", type=int, default=50)
        elif action == "inspect-frame":
            command.add_argument("frame_id")
        elif action == "review-frames":
            command.add_argument("source_id")
            command.add_argument("--offset", type=int, default=0)
            command.add_argument("--limit", type=int, default=64)
            command.add_argument("--max-distance", type=int, default=4)
            command.add_argument("--min-sharpness", type=int, default=8)
        elif action == "select-frame":
            command.add_argument("project_id")
            command.add_argument("revision", type=int)
            command.add_argument("frame_id")
            command.add_argument("choice", choices=("include", "exclude", "reset"))
            command.add_argument("reason")
        elif action == "extract":
            command.add_argument("source_id", help="Registered MP4 source ID")
            command.add_argument("job_id", help="Reuse with identical sampling to resume")
            command.add_argument("--media-root", type=Path, required=True, help="Absolute media root")
            command.add_argument("--ffmpeg", type=Path, required=True, help="Absolute approved executable")
            command.add_argument("--quota-bytes", type=int, required=True, help="Nonnegative cache limit")
            sampling = command.add_mutually_exclusive_group(required=True)
            sampling.add_argument("--interval-ms", type=int, help="Positive interval from time zero")
            sampling.add_argument("--timestamps-ms", type=int, nargs="+",
                                  help="1 to 4096 nonnegative timestamps in milliseconds")
        elif action in ("probe", "import", "relocate"):
            command.add_argument("--media-root", type=Path, required=True, help="Absolute media root")
            if action == "relocate":
                command.add_argument("source_id")
                command.add_argument("path")
            else:
                command.add_argument("paths", nargs="+", help="Relative paths under the media root")
            if action == "import":
                command.add_argument("--origin", choices=("recording", "synthetic"), required=True)
                command.add_argument("--created", required=True, help="Creation date YYYY-MM-DD")
                command.add_argument("--retain-decision", required=True, help="Existing retention grant ID")
                command.add_argument("--expires", required=True, help="Future YYYY-MM-DD or never")
        elif action == "save-progress":
            command.add_argument("project_id")
            command.add_argument("revision", type=int)
            command.add_argument("frame_id")
            command.add_argument("sample_id", nargs="?")
    commands.add_parser("test", help="Run only Studio checks")
    args = parser.parse_args()

    try:
        receipt = prerequisites()
        if args.command == "setup":
            setup(args.destination, receipt)
            return 0
        verify(receipt)
    except FileExistsError:
        parser.error("Destination exists. Choose a new directory outside the checkout.")
    except OSError:
        parser.error("Cannot access local prerequisites. Check paths and permissions "
                     "and repeat setup as described in the Studio README.md.")
    except ValueError as error:
        parser.error(f"{error} See the Studio README.md for local setup.")

    sys.path.insert(0, str(ROOT))
    if args.command == "test":
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        return 0 if unittest.TextTestRunner().run(suite).wasSuccessful() else 1

    if args.command == "launch":
        try:
            from dataset_studio.desktop.window import launch
            return launch(args.smoke)
        except OSError:
            parser.error("Cannot open Dataset Studio. Check the Windows desktop session and retry.")

    from dataset_studio import cli
    return cli.main(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("Cancelled.", file=sys.stderr)
        sys.exit(130)
