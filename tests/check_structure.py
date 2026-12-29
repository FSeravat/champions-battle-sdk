"""Check the documented SDK boundaries without a native toolchain."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAMES = set("core domain vision layouts ocr extractors parser live batch exporters sdk".split())
CAPTURE = re.compile(
    r'^\s*#\s*include\s*[<"](?:.*/)?(?:videoio(?:_c)?\.h(?:pp)?|dshow\.h|'
    r'vfw\.h|videodev2\.h|NdkCamera\w*\.h|NdkImageReader\.h|'
    r'winrt/Windows\.Graphics\.Capture\.h)[>"]', re.I | re.M
)


def check(root):
    modules = root / "modules"
    expected = {"champions-" + name for name in NAMES}
    actual = {p.name for p in modules.iterdir() if p.is_dir()}
    if actual != expected:
        raise ValueError(f"Unexpected or missing modules: {actual ^ expected}")

    guide = root / "docs/architecture.md"
    document = guide.read_text(encoding="utf8")
    template = guide.with_name("adr-template.md")
    parts = re.split(r"^## (.+)$", template.read_text(encoding="utf8"), flags=re.M)
    sections = dict(zip(parts[1::2], parts[2::2]))
    for heading in ("Approval status", "Context", "Options", "Decision", "Evidence",
                    "Consequences", "Licensing", "Reversibility"):
        if not sections.get(heading, "").strip():
            raise ValueError(f"Missing or empty ADR template section: {heading}")

    for path in [root / "README.md", guide, template, root / "fixtures/README.md"]:
        for link in re.findall(r'\]\(([^)]+)\)', path.read_text(encoding="utf8")):
            if "://" not in link and not (path.parent / link).exists():
                raise ValueError(f"Broken link in {path}: {link}")

    graph = {}
    for name in sorted(NAMES):
        path = modules / ("champions-" + name) / "README.md"
        parts = path.read_text(encoding="utf8").strip().split("\n\n")
        if len(parts) != 4 or not parts[1].strip() or parts[1] not in document:
            raise ValueError(f"Missing or inconsistent module description in {path}")
        deps = set() if parts[-1] == "-" else set(parts[-1].split(", "))
        if deps - NAMES:
            raise ValueError(f"Unknown dependencies in {path}: {deps - NAMES}")
        graph[name] = deps

    resolved = set()
    while resolved != NAMES:
        ready = {name for name, deps in graph.items() if deps <= resolved}
        if ready == resolved:
            raise ValueError(f"Dependency cycle blocks {NAMES - resolved}")
        resolved = ready

    for path in modules.rglob("*"):
        if path.suffix.lower() in {".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".hxx", ".inl"}:
            if CAPTURE.search(path.read_text(encoding="utf8")):
                raise ValueError(f"Capture dependency in {path}")


if __name__ == "__main__":
    try:
        check(ROOT)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
    print("SDK structure checks passed")
