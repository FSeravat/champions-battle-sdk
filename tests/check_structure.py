"""Check the documented SDK boundaries without a native toolchain."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAMES = set("core domain vision layouts ocr extractors parser live batch exporters sdk".split())
CAPTURE = re.compile(
    r'^\s*#\s*include\s*[<"](?:.*/)?(?:videoio(?:_c)?\.h(?:pp)?|dshow\.h|'
    r'vfw\.h|videodev2\.h|NdkCamera\w*\.h|NdkImageReader\.h|'
    r'winrt/Windows\.Graphics\.Capture\.h)[>"]', re.I | re.M
)


def check_sections(path, label, headings):
    parts = re.split(r"^## (.+)$", path.read_text(encoding="utf8"), flags=re.M)
    sections = dict(zip(parts[1::2], parts[2::2]))
    for heading in headings:
        if not sections.get(heading, "").strip():
            raise ValueError(f"Missing or empty {label} section: {heading}")
    return sections


def check_adr(path, label):
    headings = ("Approval status", "Context", "Options", "Decision", "Evidence",
                "Consequences", "Licensing", "Reversibility")
    return check_sections(path, label, headings)["Decision"]


def check_topics(decision, label, required):
    parts = re.split(r"^### (.+)$", decision, flags=re.M)
    topics = dict(zip(parts[1::2], parts[2::2]))
    for topic in required:
        if not topics.get(topic, "").strip():
            raise ValueError(f"Missing or empty {label} topic: {topic}")
    return topics


def check_memory_examples(examples, api_codes):
    lines = [line.strip() for line in examples.splitlines() if line.strip().startswith("|")]
    rows = [[cell.strip() for cell in line[1:-1].split("|")]
            if line.endswith("|") else [] for line in lines]
    if (len(rows) < 3 or rows[0] != ["Case", "Outcome", "Retained memory after call"]
            or len(rows[1]) != 3
            or not all(re.fullmatch(r":?-{3,}:?", cell) for cell in rows[1])):
        raise ValueError("Missing or malformed native memory example table")
    outcomes = {f"`{code}`" for code in api_codes}
    for row in rows[2:]:
        if len(row) != 3 or not row[0] or not row[2]:
            raise ValueError("Invalid native memory example: expected a case and retained memory")
        if row[1] not in outcomes:
            raise ValueError("Invalid native memory example outcome: expected one API status in backticks")


def check(root):
    modules = root / "modules"
    expected = {"champions-" + name for name in NAMES}
    actual = {p.name for p in modules.iterdir() if p.is_dir()}
    if actual != expected:
        raise ValueError(f"Unexpected or missing modules: {actual ^ expected}")

    guide = root / "docs/architecture.md"
    document = guide.read_text(encoding="utf8")
    template = guide.with_name("adr-template.md")
    check_adr(template, "ADR template")
    numbers = {"001": guide}
    for record in sorted(guide.parent.glob("[0-9][0-9][0-9]-*.md")):
        number = record.name[:3]
        if number in numbers:
            raise ValueError(f"Duplicate ADR {number}: {numbers[number]} and {record}")
        numbers[number] = record
    check_adr(guide.with_name("011-dependencies.md"), "ADR 011")
    check_adr(guide.with_name("007-json-events.md"), "ADR 007")
    pipeline = guide.with_name("003-offline-pipeline.md")
    check_adr(pipeline, "ADR 003")
    api = guide.with_name("002-public-api.md")
    decision = check_adr(api, "ADR 002")
    check_topics(decision, "API", (
        "Facade and languages", "Defaults and limits",
        "Synchronous calls and asynchronous delivery",
        "Timestamps and ordering", "Cancellation and errors", "Examples",
    ))
    versioning = guide.with_name("005-versioning.md")
    check_topics(check_adr(versioning, "ADR 005"), "versioning", (
        "Release numbers", "Public API", "Binary ABI", "Schemas", "Profiles",
        "Models", "Compatibility checks", "Deprecation", "Breaking changes",
    ))
    errors = guide.with_name("004-errors-and-logging.md")
    policy = check_adr(errors, "ADR 004")
    for heading in ("Status and recovery", "Structured diagnostics", "Privacy",
                    "Callback isolation"):
        if not re.search(rf"^### {heading}\n\s*[^#\s]", policy, re.M):
            raise ValueError(f"Missing or empty error topic: {heading}")
    codes = set(re.findall(r"^\| ([a-z_]+) \|", policy, re.M))
    api_codes = set(re.findall(r"`([a-z][a-z_]*)`", decision))
    if codes != api_codes:
        raise ValueError(f"Inconsistent error statuses: {codes ^ api_codes}")
    samples = re.findall(r"```json\n(.*?)\n```", policy, re.S)
    if len(samples) != 1 or json.loads(samples[0]) != {
        "mode": "batch", "stage": "decode", "severity": "error",
        "status": "decode_error", "timestamp_ms": None,
    }:
        raise ValueError("Invalid diagnostic example")

    memory = guide.with_name("006-native-memory.md")
    topics = check_topics(check_adr(memory, "ADR 006"), "native memory", (
        "Buffers", "Handle lifetimes", "Allocator boundaries", "Callback retention",
        "Disposal invariants", "Examples",
    ))
    check_memory_examples(topics["Examples"], api_codes)
    opencv = guide.with_name("008-opencv-spike.md")
    check_topics(check_adr(opencv, "ADR 008"), "OpenCV", (
        "Linking", "Packaging size", "Image operations", "ABI and runtime",
        "License notices", "Go or no-go",
    ))
    onnx = guide.with_name("012-onnx-runtime.md")
    check_topics(check_adr(onnx, "ADR 012"), "ONNX Runtime", (
        "Model and operators", "Measurements", "Ownership and failures",
    ))
    ocr = guide.with_name("013-ocr-models.md")
    check_topics(check_adr(ocr, "ADR 013"), "OCR models", (
        "Synthetic corpus", "Measurements", "Ownership and failures",
    ))
    ffmpeg = guide.with_name("009-ffmpeg.md")
    profile = check_topics(check_adr(ffmpeg, "ADR 009"), "FFmpeg", (
        "Decoder configuration", "Container and codec coverage", "Linking and distribution",
    ))["Decoder configuration"]
    flags = re.search(r"^```text\n(.*?)^```$", profile, re.M | re.S)
    expected_flags = [
        "--disable-all", "--disable-autodetect", "--disable-network", "--disable-static",
        "--enable-shared", "--disable-gpl", "--disable-version3", "--disable-nonfree",
        "--enable-avutil", "--enable-avcodec", "--enable-avformat", "--enable-swscale",
        "--enable-demuxer=mov,matroska", "--enable-parser=h264,hevc,vp8,vp9",
        "--enable-decoder=h264,hevc,vp8,vp9",
    ]
    if not flags or flags.group(1).split() != expected_flags:
        raise ValueError("Unexpected FFmpeg evaluation configuration")

    frame = guide.with_name("010-frame.md")
    check_adr(frame, "ADR 010")

    platforms = root / "PLATFORMS.md"
    matrix = "Decision (M01-004)"
    assessment = "Feasibility assessment (M01-022)"
    sections = check_sections(platforms, "platform policy", (
        matrix, "Release verification", assessment, "Documentation checks",
    ))
    check_topics(sections[assessment], "feasibility", (
        "Linux", "macOS", "iOS", "Shared runtime and failure checks",
        "Evidence and open questions",
    ))
    rows = [line.strip("|").split("|") for line in sections[matrix].splitlines()
            if line.startswith("|")]
    gates = [(row[0].strip(), row[-1].strip()) for row in rows[2:]]
    if sorted(gates) != sorted([
        ("Windows x64 (x86-64)", "Required"),
        ("Android ARM64 (arm64-v8a)", "Required"),
        ("All other OS or CPU combinations", "Never blocks release"),
    ]):
        raise ValueError("Unexpected platform release gates")

    contributing = root / "CONTRIBUTING.md"
    check_sections(contributing, "contribution guide", (
        "Local setup", "Test expectations", "Pull request scope",
    ))
    for name in ("bug", "feature", "contribution"):
        path = root / ".github/ISSUE_TEMPLATE" / f"{name}.md"
        if not re.match(r"^---\nname: \S.*\nabout: \S.*\n---\n\s*\S", path.read_text(encoding="utf8")):
            raise ValueError(f"Invalid issue template: {name}")

    security = root / "SECURITY.md"
    check_sections(security, "security policy", (
        "Private reporting and disclosure", "Supported versions",
        "Offline defaults", "Untrusted media and configuration",
    ))
    for number, record in numbers.items():
        if not record.read_text(encoding="utf8").startswith(f"# ADR {number} - "):
            raise ValueError(f"Expected ADR {number} title in {record}")

    for path in [*root.glob("*.md"), *guide.parent.glob("*.md"), root / "fixtures/README.md",
                 root / "bindings/README.md"]:
        for link in re.findall(r'\]\(([^)]+)\)', path.read_text(encoding="utf8")):
            if "://" not in link and not (path.parent / link.partition("#")[0]).exists():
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
        if path.suffix.lower() in {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".inl"}:
            if CAPTURE.search(path.read_text(encoding="utf8")):
                raise ValueError(f"Capture dependency in {path}")


if __name__ == "__main__":
    try:
        check(ROOT)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
    print("SDK structure checks passed")
