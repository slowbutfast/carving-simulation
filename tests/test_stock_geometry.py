"""Stock shape configuration and the shared stock-geometry helpers.

`stock-shape-box`: ``stock.shape`` is ``"cylinder"`` (default) or ``"box"``; the
helpers in ``stock_geometry`` are the only place Python branches on the shape.
"""

from __future__ import annotations

import copy
import math
import sys
import tempfile
import tokenize
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import kinematics  # noqa: E402
import stock_geometry  # noqa: E402

from tests._fixtures import box_stock, legacy_cylinder_config  # noqa: E402

#: The only modules allowed to name the per-shape dimension keys.
STOCK_DIMENSION_KEYS = ("R_stock_mm", "X_stock_mm", "Y_stock_mm")
ALLOWED_MODULES = {
    "stock_geometry.py",
    "machine_config.py",
    "server_support/models.py",
}


def with_stock(stock: dict) -> dict:
    """The pinned legacy config with ``stock`` swapped in, re-validated."""

    config = copy.deepcopy(legacy_cylinder_config())
    config["stock"] = stock
    return kinematics.load_config(config)


def scanned_modules(root: Path) -> list[Path]:
    """Root ``*.py`` plus ``toolpath/`` and ``server_support/`` (the tree the
    single-branching-point rule covers)."""

    files = sorted(root.glob("*.py"))
    for package in ("toolpath", "server_support"):
        files.extend(sorted((root / package).glob("*.py")))
    return [path for path in files if path.is_file()]


def _literal_text(token: tokenize.TokenInfo) -> str:
    if token.type != tokenize.STRING:
        return ""
    text = token.string.strip()
    for quote in ('"""', "'''", '"', "'"):
        if text.startswith(quote) and text.endswith(quote) and len(text) >= 2 * len(quote):
            return text[len(quote) : -len(quote)]
    return text


def dimension_references(path: Path) -> set[str]:
    """Names and exact string literals that read a stock dimension."""

    found: set[str] = set()
    with path.open("rb") as handle:
        for token in tokenize.tokenize(handle.readline):
            if token.type == tokenize.NAME and token.string in STOCK_DIMENSION_KEYS:
                found.add(token.string)
            else:
                literal = _literal_text(token)
                if literal in STOCK_DIMENSION_KEYS:
                    found.add(literal)
    return found


def stock_dimension_offenders(root: Path) -> dict[str, list[str]]:
    """``relative path -> referenced keys`` for every module outside the allowlist."""

    offenders: dict[str, list[str]] = {}
    for path in scanned_modules(root):
        relative = path.relative_to(root).as_posix()
        if relative in ALLOWED_MODULES:
            continue
        found = dimension_references(path)
        if found:
            offenders[relative] = sorted(found)
    return offenders


class TestStockShapeConfiguration(unittest.TestCase):
    """`machine_config.validate_config` accepts both shapes and names bad keys."""

    def test_a_box_config_validates(self):
        config = with_stock(box_stock())
        self.assertEqual(stock_geometry.stock_shape(config["stock"]), "box")
        self.assertEqual(stock_geometry.required_dimensions("box"), ("X_stock_mm", "Y_stock_mm"))

    def test_a_cylinder_config_validates(self):
        config = with_stock(
            {
                "shape": "cylinder",
                "R_stock_mm": 40.0,
                "H_stock_mm": 120.0,
                "z_plinth_mm": 10.0,
                "finish_allowance_mm": 1.5,
                "retract_clearance_mm": 6.0,
            }
        )
        self.assertEqual(stock_geometry.stock_shape(config["stock"]), "cylinder")

    def test_an_absent_shape_is_a_cylinder(self):
        stock = {
            "R_stock_mm": 40.0,
            "H_stock_mm": 120.0,
            "z_plinth_mm": 10.0,
            "finish_allowance_mm": 1.5,
            "retract_clearance_mm": 6.0,
        }
        config = with_stock(stock)
        self.assertEqual(stock_geometry.stock_shape(config["stock"]), "cylinder")

    def test_a_missing_box_dimension_is_rejected_naming_it(self):
        stock = box_stock()
        del stock["Y_stock_mm"]
        with self.assertRaises(ValueError) as caught:
            with_stock(stock)
        self.assertIn("Y_stock_mm", str(caught.exception))

    def test_a_missing_cylinder_radius_is_rejected_naming_it(self):
        with self.assertRaises(ValueError) as caught:
            with_stock(
                {
                    "shape": "cylinder",
                    "H_stock_mm": 120.0,
                    "z_plinth_mm": 10.0,
                    "finish_allowance_mm": 1.5,
                    "retract_clearance_mm": 6.0,
                }
            )
        self.assertIn("R_stock_mm", str(caught.exception))

    def test_a_non_positive_dimension_is_rejected_naming_it(self):
        for shape, key in (("cylinder", "R_stock_mm"), ("box", "X_stock_mm")):
            with self.subTest(shape=shape):
                stock = (
                    box_stock()
                    if shape == "box"
                    else {"shape": "cylinder", "R_stock_mm": 40.0, "H_stock_mm": 120.0}
                )
                stock[key] = 0.0
                with self.assertRaises(ValueError) as caught:
                    with_stock(stock)
                self.assertIn(key, str(caught.exception))

    def test_a_missing_height_is_rejected_naming_it(self):
        stock = box_stock()
        del stock["H_stock_mm"]
        with self.assertRaises(ValueError) as caught:
            with_stock(stock)
        self.assertIn("H_stock_mm", str(caught.exception))

    def test_an_unknown_shape_is_rejected_naming_the_key(self):
        stock = box_stock(shape="prism")
        with self.assertRaises(ValueError) as caught:
            with_stock(stock)
        self.assertIn("shape", str(caught.exception))


class TestStockRadiusHelpers(unittest.TestCase):
    """`stock_radius_at` and `stock_circumradius` for both shapes."""

    def test_box_radius_at_cardinal_and_diagonal_azimuths(self):
        stock = box_stock()
        hypot = math.hypot(50.0, 60.0)
        cases = {
            0.0: 50.0,
            math.pi / 2.0: 60.0,
            math.pi: 50.0,
            math.atan2(60.0, 50.0): hypot,
        }
        for azimuth, expected in cases.items():
            with self.subTest(azimuth=azimuth):
                self.assertAlmostEqual(
                    stock_geometry.stock_radius_at(azimuth, stock), expected, places=9
                )
        self.assertAlmostEqual(stock_geometry.stock_circumradius(stock), hypot, places=9)

    def test_cylinder_radius_at_is_constant_and_circumradius_is_the_radius(self):
        stock = legacy_cylinder_config()["stock"]
        for azimuth in (0.0, math.pi / 4.0, math.pi / 2.0, 2.0):
            self.assertAlmostEqual(
                stock_geometry.stock_radius_at(azimuth, stock), 40.0, places=12
            )
        self.assertAlmostEqual(stock_geometry.stock_circumradius(stock), 40.0, places=12)


class TestStockContainment(unittest.TestCase):
    """`stock_contains_points` shrinks the stock laterally by the allowance."""

    def test_box_containment_uses_the_faces(self):
        stock = box_stock()  # 100 x 120 x 56, centred on the axis, z in [0, 56]
        points = np.array(
            [
                [49.9, 0.0, 30.0],
                [-50.0, 0.0, 56.0],
                [0.0, 0.0, 0.0],
                [0.0, 0.0, 56.1],
                [50.1, 0.0, 30.0],
                [0.0, -60.1, 30.0],
                [-48.0, 58.0, 28.0],
            ]
        )
        expected = [True, True, True, False, False, False, True]
        self.assertEqual(
            stock_geometry.stock_contains_points(points, stock).tolist(), expected
        )
        # The allowance is lateral only: z stays [0, H].
        shrunk = stock_geometry.stock_contains_points(points, stock, allowance=1.5)
        self.assertEqual(
            shrunk.tolist(), [False, False, True, False, False, False, True]
        )

    def test_cylinder_containment_uses_the_radius(self):
        stock = legacy_cylinder_config()["stock"]
        points = np.array([[39.9, 0.0, 30.0], [40.1, 0.0, 30.0], [0.0, 0.0, 121.0]])
        self.assertEqual(
            stock_geometry.stock_contains_points(points, stock).tolist(),
            [True, False, False],
        )
        self.assertEqual(
            stock_geometry.stock_contains_points(
                np.array([[38.4, 0.0, 30.0]]), stock, allowance=1.5
            ).tolist(),
            [True],
        )


class TestStockSignedDistance(unittest.TestCase):
    """The exact distance the JS `boxSDF`/`cylinderSDF` mirror."""

    def test_exact_box_distance_at_faces_edges_and_corners(self):
        stock = box_stock()
        diagonal = np.array([1.0, 1.0, -1.0]) / math.sqrt(3.0)
        points = np.array(
            [
                [50.0, 0.0, 28.0],  # +X face centre
                [0.0, -60.0, 28.0],  # -Y face centre
                [50.0, 60.0, 28.0],  # vertical edge
                [50.0, 60.0, 0.0],  # bottom corner
                [50.0, 60.0, 56.0],  # top corner
                np.array([50.0, 60.0, 0.0]) + 3.0 * diagonal,  # 3 mm out
                [0.0, 0.0, 28.0],  # centre
            ]
        )
        distances = stock_geometry.stock_signed_distance(points, stock)
        np.testing.assert_allclose(distances[:5], np.zeros(5), atol=1e-9)
        self.assertAlmostEqual(float(distances[5]), 3.0, places=9)
        self.assertAlmostEqual(float(distances[6]), -28.0, places=9)
        self.assertLess(float(distances[6]), 0.0)

    def test_exact_cylinder_distance(self):
        stock = legacy_cylinder_config()["stock"]
        distances = stock_geometry.stock_signed_distance(
            np.array([[0.0, 0.0, 60.0], [40.0, 0.0, 60.0], [0.0, 0.0, 120.0]]),
            stock,
        )
        np.testing.assert_allclose(distances, [-40.0, 0.0, 0.0], atol=1e-9)

    def test_the_shared_parity_fixture_matches_python(self):
        import json

        fixture = json.loads(
            (ROOT / "tests" / "fixtures" / "stock_sdf_parity.json").read_text()
        )
        distances = stock_geometry.stock_signed_distance(
            np.asarray(fixture["points"], dtype=np.float64), fixture["stock"]
        )
        np.testing.assert_allclose(
            distances,
            np.asarray(fixture["distances"], dtype=np.float64),
            atol=float(fixture["tolerance_mm"]),
        )


class TestStockSolid(unittest.TestCase):
    """`stock_trimesh` is the solid the stock claims to be."""

    def test_box_trimesh_volume_is_the_block(self):
        stock = box_stock()
        mesh = stock_geometry.stock_trimesh(stock)
        self.assertAlmostEqual(float(mesh.volume), 100.0 * 120.0 * 56.0, delta=1.0)
        bounds = np.asarray(mesh.bounds)
        np.testing.assert_allclose(bounds[0], [-50.0, -60.0, 0.0], atol=1e-9)
        np.testing.assert_allclose(bounds[1], [50.0, 60.0, 56.0], atol=1e-9)

    def test_cylinder_trimesh_volume_is_the_billet(self):
        stock = legacy_cylinder_config()["stock"]
        mesh = stock_geometry.stock_trimesh(stock)
        self.assertAlmostEqual(
            float(mesh.volume), math.pi * 40.0**2 * 120.0, delta=0.01 * math.pi * 40.0**2 * 120.0
        )


class TestSingleBranchingPoint(unittest.TestCase):
    """Only `stock_geometry`, `machine_config` and the request model may name
    `R_stock_mm`, `X_stock_mm` or `Y_stock_mm`."""

    def test_only_the_stock_modules_reference_the_dimensions(self):
        self.assertEqual(stock_dimension_offenders(ROOT), {})

    def test_a_direct_read_elsewhere_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "toolpath").mkdir()
            (root / "server_support").mkdir()
            (root / "face_sculpt.py").write_text(
                'radius = config["stock"]["R_stock_mm"]\n', encoding="utf-8"
            )
            (root / "toolpath" / "links.py").write_text(
                'H = config["stock"].get("H_stock_mm", 120.0)\n', encoding="utf-8"
            )
            offenders = stock_dimension_offenders(root)
        self.assertEqual(offenders, {"face_sculpt.py": ["R_stock_mm"]})


if __name__ == "__main__":
    unittest.main(verbosity=2)
