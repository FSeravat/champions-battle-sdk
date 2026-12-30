"""Run the pinned offline recognition comparison from build/ocr."""

import hashlib
import json
from pathlib import Path
import sys


RUNTIMES = {
    "windows-x64": ("onnxruntime.dll",
                    "579b636403983254346a5c1d80bd28f1519cd1e284cd204f8d4ff41f8d711559"),
    "android-arm64": ("libonnxruntime.so",
                      "999ecfdb5b5a13e4097487773b6d71ce8a075408a237daab072e8f5e817bd78e"),
}
CROPS = "477e66297b95bc58e383c29c8db714ff822b6f91092e8982c979b250e6582175"
MODELS = {
    "v3": (10690752, "897a3ededb38fee0dae2c1ccee38241f37df202c9509e3abca02e9217c5ee615"),
    "v4": (10857958, "48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b"),
}
# Stable order is also the wire order of crops.bin and the native observations.
CASES = {
    "selection": "Choose a move",
    "switch": "Switch out?",
    "action": "Nova used Dash!",
    "faint": "Echo fainted!",
    "result": "Victory",
    "preview": "Team Preview",
    "health": "HP 128/160",
    "level": "Lv. 50",
    "repeats": "PP 11/22",
    "timer": "01:09",
    "status": "Asleep",
    "move": "Stone Wall",
    "jp-selection": "わざを選ぶ",
    "jp-switch": "交代",
    "jp-result": "勝利",
    "mixed": "残り HP 42",
    "selection-inverted": "Choose a move",
    "selection-small": "Choose a move",
    "selection-low-contrast": "Choose a move",
    "blank": "",
}


def render():
    from PIL import Image, ImageDraw, ImageFont

    crops = bytearray()
    for name, label in CASES.items():
        japanese = name.startswith("jp-") or name == "mixed"
        font = ImageFont.truetype("YuGothB.ttc" if japanese else "arialbd.ttf",
                                  15 if name == "selection-small" else 30)
        background, ink = 255, 0
        if name == "selection-inverted":
            background, ink = 0, 255
        if name == "selection-low-contrast":
            background, ink = 160, 128
        image = Image.new("L", (320, 48), background)
        draw = ImageDraw.Draw(image)
        box = draw.textbbox((8, 24), label, font=font, anchor="lm")
        if box[0] < 0 or box[1] < 0 or box[2] > 320 or box[3] > 48:
            raise ValueError(f"{name}: clipped label")
        draw.text((8, 24), label, ink, font=font, anchor="lm")
        crops.extend(image.tobytes())
    return bytes(crops)


def verify(path, digest):
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != digest:
            raise ValueError(f"{path}: digest mismatch")


def verify_inputs(root, target):
    library, digest = RUNTIMES[target]
    verify(root / library, digest)
    for name, (_, digest) in MODELS.items():
        verify(root / f"{name}.onnx", digest)
    verify(root / "crops.bin", CROPS)


def distance(expected, raw):
    """Unit-cost Levenshtein distance on verbatim Unicode code points."""
    row = list(range(len(raw) + 1))
    for i, left in enumerate(expected, 1):
        previous, row = row, [i]
        for j, right in enumerate(raw, 1):
            row.append(min(row[-1] + 1, previous[j] + 1,
                           previous[j - 1] + (left != right)))
    return row[-1]


def summarize(target, candidate, run):
    if (not isinstance(run, dict) or run.get("target") != target
            or run.get("candidate") != candidate or run.get("runtime") != "1.22.0"
            or run.get("model_bytes") != MODELS[candidate][0]):
        raise ValueError("unexpected target, candidate, runtime or model size")
    warm = run.get("warm")
    if not isinstance(warm, list) or len(warm) != len(CASES):
        raise ValueError("expected one warm result per crop")
    samples = []
    exact = edits = 0
    for (name, expected), result in zip(CASES.items(), warm):
        if not isinstance(result, dict) or set(result) != {"raw", "confidence", "ns"}:
            raise ValueError(f"{name}: missing or unexpected observation fields")
        raw, score = result["raw"], result["confidence"]
        if not isinstance(raw, str) or len(raw) > 320:
            raise ValueError(f"{name}: invalid text")
        if raw:
            if type(score) not in (float, int) or not 0 <= score <= 1:
                raise ValueError(f"{name}: invalid confidence")
        elif score is not None:
            raise ValueError(f"{name}: expected unknown confidence")
        samples.append(result["ns"])
        if expected:
            exact += raw == expected
            edits += distance(expected, raw)
    for value in (run.get("init_ns"), run.get("first_ns"), run.get("peak_bytes"), *samples):
        if type(value) is not int or value <= 0:
            raise ValueError("invalid measurement")
    ordered = sorted(samples)
    return {
        "exact": exact, "labels": len(CASES) - 1,
        "edits": edits, "characters": sum(map(len, CASES.values())),
        "blank_false_positive": bool(warm[-1]["raw"]),
        "p50_ns": ordered[9], "p95_ns": ordered[18],
    }


def collect(root):
    records = []
    for target, (_, digest) in RUNTIMES.items():
        folder = root if target == "windows-x64" else root / target
        verify_inputs(folder, target)
        for candidate, (_, model_hash) in MODELS.items():
            path = folder / f"{candidate}.json"
            if path.stat().st_size > 65536:
                raise ValueError(f"{path}: oversized report")
            run = json.loads(path.read_text(encoding="utf8"))
            records.append({"model_sha256": model_hash, "library_sha256": digest,
                            "summary": summarize(target, candidate, run), "probe": run})
    labels = [{"id": name, "expected": label} for name, label in CASES.items()]
    return {"crops_sha256": CROPS, "labels": labels, "records": records}


if __name__ == "__main__":
    root = Path("build/ocr")
    try:
        if sys.argv[1:] == ["prepare"]:
            crops = render()
            if hashlib.sha256(crops).hexdigest() != CROPS:
                raise ValueError("unexpected rendering, check fonts and Pillow")
            (root / "crops.bin").write_bytes(crops)
            verify_inputs(root, "windows-x64")
        elif sys.argv[1:] == ["collect"]:
            sys.stdout.reconfigure(encoding="utf8")
            print(json.dumps(collect(root), indent=2, ensure_ascii=False, allow_nan=False))
        else:
            raise ValueError("expected prepare or collect")
    except (ImportError, OSError, ValueError) as error:
        raise SystemExit(f"ocr evidence: {error}") from error
