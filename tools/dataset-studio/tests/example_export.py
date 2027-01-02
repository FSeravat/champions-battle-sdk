"""Generate an interchange-only example with two independent synthetic sources."""

from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dataset_studio.adapters.frames import FrameCache
from dataset_studio.adapters.local import LocalStore
from dataset_studio.adapters.package import LocalPackage
from dataset_studio.services.annotations import verify
from dataset_studio.services.export import export_dataset
from dataset_studio.services.provenance import record
from dataset_studio.services.splitting import split
from dataset_studio.services.validation import validate_dataset
from dataset_studio.services.workspace import Workspace


def annotated(root):
    workspace = Workspace(LocalStore(root))
    cache = FrameCache(root)
    cache.root.mkdir()
    project = workspace.create("private-example")
    snapshot = project["snapshot"]
    key = snapshot["project_id"]
    template = json.loads((Path(__file__).parents[1] / "examples/workspace.json").read_bytes())
    first, last, excluded = template["annotations"][:3]
    second = dict(first, sample_id="region", frame_id="frame-b", box=[1, 0, 3, 2],
                  payload=dict(text='=1,"two"\r\nthree\r'))
    snapshot["annotations"] = [second, last, excluded, first]
    project["ocr_notes"] = {"label-a": "private-note"}
    for suffix, offset in (("a", 0), ("b", 128)):
        pixels = bytes(range(offset, offset + 24))
        source, frame = "source-" + suffix, "frame-" + suffix
        project["paths"][source] = f"private-{suffix}.raw"
        snapshot["sources"].append(dict(template["sources"][0], source_id=source,
                                        sha256=sha256(pixels).hexdigest()))
        snapshot["frames"].append(dict(template["frames"][0], frame_id=frame, source_id=source,
                                       sequence_id="sequence-" + suffix))
        (cache.root / f"image-{frame}.ppm").write_bytes(b"P6\n4 2\n255\n" + pixels)
    project = workspace.save(project)
    for source in ("source-a", "source-b"):
        project = record(workspace, key, project["snapshot"]["revision"], source,
                         status="granted", reviewer="private-reviewer", evidence="private-proof",
                         scope=["capture", "retain", "annotate", "export", "evaluate", "redistribute"],
                         labels=["export", "evaluate"], expires="never")
    for item in (first, last, second):
        project = verify(workspace, project, item["frame_id"], item["sample_id"])
    return workspace, cache, project["snapshot"]


def example(root):
    workspace, cache, snapshot = annotated(root)
    key = snapshot["project_id"]
    plan = split(workspace, key, snapshot["revision"],
                 {"development": 1, "holdout": 1}, seed=42)
    report = validate_dataset(workspace, cache, key, plan["snapshot_revision"], min_split=2)
    return workspace, cache, report


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        workspace, cache, report = example(Path(folder))
        receipt = export_dataset(workspace, cache, LocalPackage(sys.argv[1]), report,
                                 dataset_id="synthetic-ocr", revision=1)
        print(json.dumps(receipt))
