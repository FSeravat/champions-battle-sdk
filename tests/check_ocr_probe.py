"""Run the Windows OCR probe and its failure cases after preparing build/ocr."""

from pathlib import Path
import shutil
import subprocess
import tempfile


def reject(exe, folder, args, message):
    run = subprocess.run([exe, *args], cwd=folder, capture_output=True, timeout=30)
    if run.returncode != 1 or run.stdout or message not in run.stderr:
        raise RuntimeError(f"expected {message!r}, got {run}")


def check(folder):
    exe = folder / "ocr.exe"
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        work = Path(temp)
        for args in ([], ["other"], ["v3", "v4"]):
            reject(exe, work, args, b"ocr-probe: expected v3 or v4")
        model = work / "v3.onnx"
        model.write_bytes(b"x")
        reject(exe, work, ["v3"], b"unexpected model size")
        shutil.copyfile(folder / model.name, model)
        size = 20 * 320 * 48
        for length in (0, size - 1, size + 1):
            (work / "crops.bin").write_bytes(bytes(length))
            reject(exe, work, ["v3"], b"expected 20 grayscale")
    # Capture UTF-8 directly, independent of the shell's output encoding.
    for name in ("v3", "v4"):
        data = subprocess.check_output([exe, name], cwd=folder, timeout=60)
        (folder / f"{name}.json").write_bytes(data)


if __name__ == "__main__":
    check(Path("build/ocr").resolve())
