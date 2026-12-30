import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from tools.measure_opencv import (
    SOURCE_SHA512, WINDOWS_PACKAGE_SHA256, analyze_install, classify_notice,
    decide, load_evidence, main, validate_document,
)


ROOT = Path(__file__).resolve().parents[1]
APACHE = "Apache License\nVersion 2.0, January 2004\n"
BSD = (
    "Redistribution and use in source and binary forms, with or without\n"
    "modification, are permitted provided that the following conditions are met:\n"
)
OPS = "void cvtColor(); void matchTemplate(); void resize();\n"


def write_install(root, *, core=b"core", imgproc=b"imgproc", header=OPS,
                  extra=None, shared=None):
    include = root / "include" / "opencv2"
    lib = root / "lib"
    include.mkdir(parents=True, exist_ok=True)
    lib.mkdir(exist_ok=True)
    (include / "imgproc.hpp").write_text(header, encoding="utf-8")
    (lib / "libopencv_core.a").write_bytes(core)
    (lib / "libopencv_imgproc.a").write_bytes(imgproc)
    (root / "LICENSE").write_text(APACHE, encoding="utf-8")
    if shared:
        (lib / "libopencv_core.so").write_bytes(shared)
    for name, content in (extra or {}).items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")


def clean_row(target, linkage, **overrides):
    row = {
        "target": target,
        "linkage": linkage,
        "configuration": "sdk-minimal",
        "release_toolchain": True,
        "built": True,
        "probe_ran": True,
        "probe_ok": True,
        "forbidden_modules": [],
        "licenses": ["Apache-2.0", "BSD-3-Clause"],
        "apache_notice_installed": True,
        "public_headers": False,
        "max_load_align": 16384,
    }
    row.update(overrides)
    return row


def clean_evidence():
    return {
        "measurements": [
            clean_row("windows-x64", "static"),
            clean_row("windows-x64", "shared"),
            clean_row("android-arm64", "static"),
            clean_row("android-arm64", "shared"),
        ],
        "unknowns": [],
    }


class OpenCVSpikeTests(unittest.TestCase):
    def test_valid_install_and_license_classes(self):
        self.assertEqual(classify_notice("LICENSE", APACHE), "Apache-2.0")
        self.assertEqual(classify_notice("SoftFloat-COPYING.txt", BSD), "BSD-3-Clause")
        self.assertEqual(classify_notice(
            "ffmpeg-license.txt", "GNU Lesser General Public License"), "LGPL")
        self.assertEqual(classify_notice(
            "ittnotify-LICENSE.GPL", "The GNU General Public License (GPL)"), "GPL")
        self.assertEqual(classify_notice("ippicv-EULA.rtf", "binary terms"), "proprietary")
        self.assertEqual(classify_notice("LICENSE", "custom terms"), "unknown")
        self.assertEqual(classify_notice(
            "haarcascade_license_plate.xml", "<?xml version=\"1.0\"?>"), "not-a-notice")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_install(root, extra={
                "share/licenses/SoftFloat-COPYING.txt": BSD,
                "share/opencv4/haarcascade_license_plate.xml": "<?xml version=\"1.0\"?>",
            })
            result = analyze_install(root)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["failures"], [])
            self.assertEqual(result["libraries"], {"core": 4, "imgproc": 7})
            self.assertEqual(
                {item["license"] for item in result["licenses"]},
                {"Apache-2.0", "BSD-3-Clause"})

    def test_empty_missing_and_invalid_installs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(analyze_install(root / "missing")["failures"], ["empty"])
            self.assertEqual(analyze_install(root)["failures"], ["empty"])
            write_install(root, core=b"")
            self.assertIn("zero-byte", analyze_install(root)["failures"])
            (root / "lib" / "libopencv_core.a").write_bytes(b"core")
            (root / "lib" / "libopencv_core.a").unlink()
            self.assertIn("missing-core", analyze_install(root)["failures"])
            write_install(root, header="void cvtColor();\n")
            self.assertIn("missing-op", analyze_install(root)["failures"])
            write_install(root, extra={"include/opencv2/videoio.hpp": "no capture\n"})
            self.assertIn("forbidden-module", analyze_install(root)["failures"])
            write_install(root, shared=b"not-a-library")
            shared = analyze_install(root)
            self.assertIn("unreadable-shared", shared["failures"])
            self.assertFalse(shared["ok"])

    def test_readable_shared_magic_is_not_a_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_install(root, shared=b"\x7fELFrest")
            self.assertNotIn("unreadable-shared", analyze_install(root)["failures"])
            write_install(root, extra={"lib/opencv_world4110.dll": b"MZrest"})
            self.assertIn("forbidden-module", analyze_install(root)["failures"])

    def test_msvc_libraries_and_missing_imgproc(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_install(root)
            lib = root / "lib"
            (lib / "libopencv_imgproc.a").unlink()
            self.assertIn("missing-imgproc", analyze_install(root)["failures"])
            (lib / "libopencv_core.a").rename(lib / "opencv_core4110.lib")
            (lib / "opencv_imgproc4110.lib").write_bytes(b"imgproc")
            self.assertTrue(analyze_install(root)["ok"])
            (lib / "opencv_imgproc4110.dll").write_bytes(b"")
            self.assertIn("zero-byte", analyze_install(root)["failures"])
            (lib / "opencv_imgproc4110.dll").write_bytes(b"MZruntime")
            self.assertEqual(analyze_install(root)["libraries"], {"core": 4, "imgproc": 9})

    def test_missing_abi_or_module_evidence_blocks_adoption(self):
        for key in ("public_headers", "forbidden_modules", "licenses"):
            with self.subTest(key=key):
                evidence = clean_evidence()
                del evidence["measurements"][0][key]
                self.assertEqual(decide(evidence), "no-go")

    def test_decide_accepts_only_complete_release_evidence(self):
        self.assertEqual(decide(clean_evidence()), "go")
        blocked = {
            "unknowns": (clean_evidence() | {"unknowns": ["device run missing"]}),
            "windows static": self._without("windows-x64", "static"),
            "duplicate": self._duplicate(),
            "upstream": self._override("windows-x64", "shared",
                                       configuration="upstream-prebuilt"),
            "toolchain": self._override("windows-x64", "static", release_toolchain=False),
            "not built": self._override("android-arm64", "static", built=False),
            "probe not run": self._override("android-arm64", "static", probe_ran=False),
            "probe failed": self._override("android-arm64", "static", probe_ok=False),
            "forbidden": self._override("windows-x64", "shared",
                                        forbidden_modules=["world"]),
            "gpl": self._override("windows-x64", "shared",
                                  licenses=["Apache-2.0", "GPL"]),
            "invalid license list": self._override("windows-x64", "shared",
                                                   licenses=["Apache-2.0", {}]),
            "no apache": self._override("windows-x64", "static", licenses=["BSD-3-Clause"]),
            "notice": self._override("android-arm64", "static",
                                     apache_notice_installed=False),
            "page size": self._override("android-arm64", "shared", max_load_align=4096),
            "public abi": self._override("windows-x64", "shared", public_headers=True),
            "linux only": {"measurements": [clean_row("linux-x64", "static"),
                                            clean_row("linux-x64", "shared")],
                           "unknowns": []},
        }
        for name, evidence in blocked.items():
            with self.subTest(name=name):
                self.assertEqual(decide(evidence), "no-go")
        for evidence in (None, [], {"measurements": []}, {"unknowns": []}):
            with self.subTest(evidence=evidence), self.assertRaises(ValueError):
                decide(evidence)

    def test_recorded_evidence_is_a_no_go_and_sdk_stays_independent(self):
        evidence = load_evidence(ROOT / "docs" / "opencv-spike-evidence.json")
        self.assertEqual(validate_document(evidence), "no-go")
        self.assertEqual(evidence["source_sha512"], SOURCE_SHA512)
        self.assertEqual(evidence["windows_package_sha256"], WINDOWS_PACKAGE_SHA256)
        self.assertTrue(evidence["unknowns"])
        self.assertNotIn("opencv", json.loads((ROOT / "vcpkg.json").read_text())["dependencies"])
        probe = (ROOT / "tests" / "opencv_probe.cpp").read_text(encoding="utf-8")
        self.assertNotIn("videoio", probe.lower())
        self.assertIn("setNumThreads(1)", probe)
        self.assertIn("reject_oversized_template", probe)
        self.assertIn("opencv-oversized no-throw", probe)
        adr = (ROOT / "docs" / "008-opencv-spike.md").read_text(encoding="utf-8")
        self.assertIn("no-go", adr)
        self.assertIn("opencv-spike-evidence.json", adr)
        self.assertIn("not cancellable", adr)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evidence.json"
            path.write_text("{", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_evidence(path)
            path.write_text(json.dumps(clean_evidence() | {
                "schema": "champions-opencv-spike/1",
                "opencv_version": "4.11.0",
                "source_sha512": SOURCE_SHA512,
                "windows_package_sha256": WINDOWS_PACKAGE_SHA256,
                "decision": "go",
            }), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as output:
                status = main(["measure_opencv.py", "decide", str(path)])
            self.assertEqual((status, output.getvalue().strip()), (0, "go"))

    def _without(self, target, linkage):
        evidence = clean_evidence()
        evidence["measurements"] = [
            row for row in evidence["measurements"]
            if (row["target"], row["linkage"]) != (target, linkage)
        ]
        return evidence

    def _duplicate(self):
        evidence = clean_evidence()
        evidence["measurements"].append(clean_row("windows-x64", "static"))
        return evidence

    def _override(self, target, linkage, **overrides):
        evidence = clean_evidence()
        for row in evidence["measurements"]:
            if row["target"] == target and row["linkage"] == linkage:
                row.update(overrides)
        return evidence
