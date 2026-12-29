"""Run from the repository root with the pinned LLVM tools on PATH."""
from pathlib import Path
import subprocess
import tempfile


def probe(command, source, violation, diagnostic):
    source.write_text("", encoding="utf8")
    subprocess.run(command, check=True)
    source.write_text("int *pointer = nullptr;\n", encoding="utf8")
    subprocess.run(command, check=True)
    source.write_text(violation, encoding="utf8")
    result = subprocess.run(command, capture_output=True, text=True)
    if not result.returncode or diagnostic not in result.stdout + result.stderr:
        raise RuntimeError(f"Expected {diagnostic}: {result.stdout}{result.stderr}")


for pin in Path("tests/requirements-quality.txt").read_text().splitlines():
    tool, version = pin.split("==")
    output = subprocess.check_output([tool, "--version"], text=True)
    if version not in output.split():
        raise RuntimeError(f"Expected {pin}, got {output}")

formatter = ["clang-format", "--dry-run", "--Werror"]
with tempfile.TemporaryDirectory(dir=".") as directory:
    source = Path(directory).resolve() / "probe.cpp"
    probe([*formatter, source], source, "int  value=1;\n", "clang-format-violations")
    probe(["clang-tidy", source, "--", "-std=c++20"], source,
          "int *pointer = 0;\n", "modernize-use-nullptr")

tracked = subprocess.check_output(["git", "ls-files", "-z", "--", "modules", "bindings",
                                   "samples", "tests", "cmake"]).decode().split("\0")
for name in tracked:
    path = Path(name)
    if (path.suffix in {".cpp", ".cc", ".cxx", ".hpp", ".h", ".hh", ".hxx"}
            and not {"generated", "third_party", "vendor"}.intersection(path.parts)):
        subprocess.run([*formatter, name], check=True)
