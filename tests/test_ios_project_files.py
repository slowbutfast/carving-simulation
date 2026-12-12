"""Text-level guards for ``ios/`` that need no Swift toolchain (Lane A).

These are not a substitute for Lane B/C; they only catch the mistakes that are
cheap to catch on Linux: the Kit importing a camera or UI framework, a manifest
gaining a dependency, a plist losing a key, a signing secret being committed,
the build products not being ignored, or a README step being dropped.
"""

from __future__ import annotations

import json
import plistlib
import re
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IOS = ROOT / "ios"
KIT = IOS / "CarverScanKit"
SOURCES = KIT / "Sources" / "CarverScanKit"
PACKAGE = KIT / "Package.swift"
PROJECT = IOS / "project.yml"
PLIST = IOS / "CarverScan" / "Info.plist"
README = IOS / "README.md"

KIT_IMPORTS = {
    "Foundation",
    "simd",
    "CoreVideo",
    "AVFoundation",
    "CoreGraphics",
    "Security",
    "os",
}
IMPORT_LINE = re.compile(r"^\s*(?:@_exported\s+)?import\s+([A-Za-z_][A-Za-z0-9_]*)", re.M)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def swift_sources() -> list[Path]:
    return sorted(SOURCES.glob("*.swift"))


def imports_of(path: Path) -> set[str]:
    return set(IMPORT_LINE.findall(read(path)))


class LayoutTest(unittest.TestCase):
    def test_the_ios_tree_exists(self):
        for path in (KIT, SOURCES, KIT / "Tests" / "CarverScanKitTests", IOS / "CarverScan"):
            self.assertTrue(path.is_dir(), f"{path} is missing")
        for path in (PACKAGE, PROJECT, PLIST, README):
            self.assertTrue(path.is_file(), f"{path} is missing")


class KitImportsTest(unittest.TestCase):
    def test_kit_imports_stay_platform_neutral(self):
        self.assertTrue(swift_sources(), "no Kit sources found")
        for path in swift_sources():
            for module in imports_of(path):
                self.assertIn(
                    module,
                    KIT_IMPORTS,
                    f"{path.relative_to(ROOT)} imports {module!r}, outside the allow-list",
                )

    def test_kit_has_no_app_only_framework(self):
        for path in swift_sources():
            text = read(path)
            for forbidden in ("ARKit", "UIKit", "SwiftUI", "SceneKit"):
                self.assertNotIn(
                    f"import {forbidden}",
                    text,
                    f"{path.relative_to(ROOT)} imports {forbidden}",
                )


class ManifestTest(unittest.TestCase):
    def test_package_manifest_has_no_external_dependencies(self):
        text = read(PACKAGE)
        self.assertIn("swift-tools-version: 5.9", text)
        self.assertIn(".iOS(.v17)", text)
        self.assertIn(".macOS(.v14)", text)
        self.assertNotIn(".package(", text)
        self.assertNotIn("url:", text)
        self.assertNotRegex(text, r"(?m)^\s*dependencies:\s*\[\s*\.package")

    def test_project_yml_references_only_the_local_kit(self):
        text = read(PROJECT)
        self.assertIn("CarverScanKit", text)
        self.assertIn("path: CarverScanKit", text)
        self.assertEqual(text.count("- package:"), 1)
        self.assertNotIn("url:", text)
        self.assertIn('deploymentTarget: "17.0"', text)
        self.assertIn("SWIFT_VERSION", text)
        self.assertIn("5.0", text)

    def test_no_team_id_or_signing_secret_is_committed(self):
        for path in IOS.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(ROOT).as_posix()
            self.assertFalse(
                path.name.endswith((".mobileprovision", ".p12", ".cer")),
                f"{relative} is a signing secret",
            )
            if path.suffix in {".yml", ".yaml", ".plist", ".swift", ".md"}:
                text = read(path)
                match = re.search(r"DEVELOPMENT_TEAM\s*[:=]\s*[\"']?([A-Z0-9]{6,})", text)
                self.assertIsNone(match, f"{relative} commits a DEVELOPMENT_TEAM value")


class PlistTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plist = plistlib.loads(PLIST.read_bytes())

    def test_usage_descriptions_are_exactly_camera_and_local_network(self):
        usage = sorted(
            key for key in self.plist if key.endswith("UsageDescription")
        )
        self.assertEqual(
            usage,
            ["NSCameraUsageDescription", "NSLocalNetworkUsageDescription"],
        )
        for key in usage:
            self.assertGreater(len(self.plist[key].strip()), 20)

    def test_transport_security_allows_only_local_networking(self):
        ats = self.plist["NSAppTransportSecurity"]
        self.assertIs(ats["NSAllowsLocalNetworking"], True)
        self.assertNotIn("NSAllowsArbitraryLoads", ats)

    def test_required_capabilities_and_portrait_only(self):
        capabilities = self.plist["UIRequiredDeviceCapabilities"]
        self.assertIn("front-facing-camera", capabilities)
        self.assertIn("arkit", capabilities)
        self.assertEqual(
            self.plist["UISupportedInterfaceOrientations"],
            ["UIInterfaceOrientationPortrait"],
        )

    def test_no_other_privacy_permission_is_requested(self):
        text = read(PLIST)
        for forbidden in (
            "NSMicrophoneUsageDescription",
            "NSPhotoLibraryUsageDescription",
            "NSPhotoLibraryAddUsageDescription",
            "NSCameraUsageDescriptionExtra",
        ):
            self.assertNotIn(forbidden, text)


class GitignoreTest(unittest.TestCase):
    PATHS = (
        "ios/CarverScan.xcodeproj",
        "ios/CarverScanKit/.build",
        "ios/DerivedData/output",
        "ios/CarverScan.xcodeproj/xcuserdata/me.xcuserdatad",
        "ios/CarverScan/foo.xcuserstate",
    )

    def test_build_products_are_ignored(self):
        for path in self.PATHS:
            result = subprocess.run(
                ["git", "-C", str(ROOT), "check-ignore", "-q", path],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, f"{path} is not ignored")


class ReadmeTest(unittest.TestCase):
    def test_readme_names_every_step_word(self):
        text = read(README)
        for word in (
            "Developer Mode",
            "xcodegen",
            "Personal Team",
            "7 days",
            "Simulator",
            "CARVER_ALLOW_SCAN_UPLOAD",
            "CARVER_SCAN_TOKEN",
            "--host 0.0.0.0",
            "ddiServices",
            "--auto-mount-ddis",
        ):
            self.assertIn(word, text)

    def test_readme_warns_about_plain_http_and_the_manual_fallback(self):
        text = read(README)
        self.assertIn("HTTP", text)
        self.assertIn("New iOS App", text)


class SecretLoggingTest(unittest.TestCase):
    LOG_CALL = re.compile(r"(?s)\b(print|NSLog)\s*\((.*?)\)")

    def test_no_log_statement_mentions_a_token(self):
        for path in list(swift_sources()) + list((IOS / "CarverScan").rglob("*.swift")):
            for call, arguments in self.LOG_CALL.findall(read(path)):
                self.assertNotIn(
                    "token",
                    arguments.lower(),
                    f"{path.relative_to(ROOT)} logs a token with {call}",
                )

    def test_kit_uses_os_logger_with_fixed_messages(self):
        texts = "\n".join(read(path) for path in swift_sources())
        self.assertNotIn("print(", texts)


class MetadataTest(unittest.TestCase):
    def test_asset_catalog_has_light_and_dark_colors(self):
        colors = IOS / "CarverScan" / "Assets.xcassets" / "Colors"
        self.assertTrue(colors.is_dir())
        versions = list(colors.glob("*.colorset/Contents.json"))
        self.assertGreaterEqual(len(versions), 8)
        tokens: set[str] = set()
        for path in versions:
            payload = json.loads(read(path))
            tokens.add(path.parent.stem)
            appearances = [
                entry.get("appearances", [{}])[0].get("value")
                for entry in payload["colors"]
            ]
            self.assertIn("dark", appearances, f"{path} has no dark value")
        for name in ("Primary", "Background", "Surface", "TextPrimary", "TextMuted"):
            self.assertIn(name, tokens)

    def test_app_icon_asset_is_present_and_valid(self):
        iconset = IOS / "CarverScan" / "Assets.xcassets" / "AppIcon.appiconset"
        payload = json.loads(read(iconset / "Contents.json"))
        filenames = [
            entry.get("filename")
            for entry in payload.get("images", [])
            if entry.get("size") == "1024x1024" and entry.get("platform") == "ios"
        ]
        self.assertEqual(len(filenames), 1)
        self.assertTrue(filenames[0], "AppIcon 1024x1024 entry has no filename")
        icon_path = iconset / filenames[0]
        self.assertTrue(icon_path.is_file(), f"{icon_path} is missing")
        header = icon_path.read_bytes()[:26]
        self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(header[12:16], b"IHDR")
        width, height, _bit_depth, color_type = struct.unpack(">IIBB", header[16:26])
        self.assertEqual((width, height), (1024, 1024))
        self.assertEqual(color_type, 2, "AppIcon.png must be opaque RGB (no alpha channel)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
