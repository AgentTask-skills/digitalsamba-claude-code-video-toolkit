"""Resting gaze on an existing painted pair, in units of each opening."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib/blender"))
import facepaint


def eye(dx, width=0.04, radius=0.011):
    return {
        "corner": [0.021, 0.021 + width],
        "open": [width, 0.02],
        "iris": [0.021 + width * (0.5 + dx), 0.009],
        "iris_r": radius,
    }


class RestGazeTests(unittest.TestCase):
    def test_balance_with_unequal_openings(self):
        for left, right in ((0.17, -0.11), (0.14, -0.16), (0.12, -0.09)):
            a, b = facepaint.rest_offsets([eye(left), eye(right, 0.035)])
            self.assertLess(a, 0)
            self.assertGreater(b, 0)
            self.assertAlmostEqual(a / 0.04 + b / 0.035, 0)
            self.assertAlmostEqual((left + a / 0.04 - right - b / 0.035) / 2, 0.045)

    def test_not_a_pair_or_already_looking_together(self):
        for eyes in (
            [None, eye(0.2)],
            [eye(0.1)],
            [eye(-0.15), eye(0.10)],
            [eye(0.18), eye(0.14)],
            [eye(0.03), eye(-0.02)],
            [eye(0.1, 0), eye(-0.1)],
        ):
            self.assertEqual(facepaint.rest_offsets(eyes), (0.0, 0.0))

    def test_cannot_push_the_other_iris_through_centre(self):
        a, b = facepaint.rest_offsets([eye(0.23), eye(-0.02)])
        self.assertAlmostEqual(-a / 0.04, 0.02)
        self.assertAlmostEqual(b / 0.04, 0.02)

    def test_limit_with_a_small_iris(self):
        a, b = facepaint.rest_offsets([eye(0.3, radius=0.004), eye(-0.3)])
        self.assertAlmostEqual(a, -0.002)
        self.assertAlmostEqual(b, 0.002)


def painted_eye(lash=False):
    z, x = np.mgrid[:96, :160]
    pixels = np.empty((96, 160, 3), float)
    pixels[:] = [0.79, 0.45, 0.26]
    white = ((x - 75) / 41) ** 2 + ((z - 48) / 15) ** 2 < 1
    iris = np.hypot(x - 103, z - 48) <= 18
    pixels[white] = 0.93
    pixels[iris] = 0.08
    if lash:
        pixels[(z == 56) & (x > 95) & (x < 137)] = 0.08
    return pixels, iris


class PaintedOpeningTests(unittest.TestCase):
    def test_isolated_iris_visible_white_on_one_side(self):
        image, mask = painted_eye()
        default = facepaint.measure_eye(image, step=0.0004)
        cleaned = facepaint.measure_eye(image, step=0.0004, moving_iris=True)
        # (asked for or not, the lid has to cover the whole of an iris with white on one side only)
        self.assertGreater(default["plates"]["data"][mask, 0].min(), 0.95)
        self.assertGreater(cleaned["plates"]["data"][mask, 0].min(), 0.95)
        self.assertGreater(cleaned["plates"]["fill"][mask].min(), 0.85)
        np.testing.assert_array_equal(default["iris"], cleaned["iris"])

    def almond(self, white_x, iris_z, wide, tall, cut=None):
        """White off to one side of an iris, in mm from the middle of the patch: the picture and the iris."""
        step = 0.2
        z, x = np.mgrid[:200, :300]
        x, z = (x - 150) * step, (z - 100) * step
        image = np.full((200, 300, 3), (0.72, 0.52, 0.42))
        image[np.abs(z) <= 4.2 * (1 - ((x - white_x) / 16) ** 2)] = 0.92
        mask = np.hypot(x / wide, (z - iris_z) / tall) <= 1
        if cut:
            mask &= np.abs(z - iris_z) <= cut
        image[mask] = 0.08
        return image, mask

    def assert_whole(self, image, mask, modes):
        for moving in modes:
            seen = facepaint.measure_eye(image, step=0.0002, moving_iris=moving)
            self.assertGreater(seen["plates"]["data"][mask, 0].min(), 0.9, f"moving_iris={moving}")

    def test_iris_taller_than_the_circle_read_from_its_rim(self):
        self.assert_whole(*self.almond(8.5, 1.9, 6.8, 7.7), (False, True))

    def test_iris_cut_flat_by_both_lids_or_oval_is_still_whole(self):
        for shape in ((7, 7, 0.85 * 7), (7, 7, 0.80 * 7), (6, 7.5)):
            with self.subTest(shape=shape):
                self.assert_whole(*self.almond(7, 0, *shape), (False, True))

    def test_shut_lids_follow_the_new_swatch_after_recentering(self):
        image, _ = painted_eye()
        args = dict(eyes=[[-0.04, 0.0], [0.04, 0.0]], eye_size=[0.04, 0.0256], moustache=True)
        for swatch in [[0.35, 0.17, 0.10], [0.7, 0.42, 0.29], [0.87, 0.71, 0.55]]:
            face = dict(args, centre_gaze=True, paint="keep", lid_colour=swatch)
            with patch.object(
                facepaint, "sample_front", side_effect=[(image, None), (image[:, ::-1], None)]
            ):
                seen = facepaint.measure(None, face, step=0.0004)
            self.assertIn("rest_offsets", seen)
            for eye in seen["eyes"]:
                self.assertEqual(eye["lid_colour"], swatch)
        for invalid in [[0.1, 0.2], [1.01, 0, 0], [0, -0.02, 0.2], [0.3, np.nan, 0.4]]:
            with patch.object(facepaint, "sample_front", return_value=(image, None)):
                with self.assertRaisesRegex(ValueError, "lid_colour"):
                    facepaint.measure(None, dict(args, paint="keep", lid_colour=invalid), step=0.0004)

    def test_attached_lash_does_not_extend_opening(self):
        image, _ = painted_eye(lash=True)
        original = facepaint.measure_eye(image, step=0.0004)
        cleaned = facepaint.measure_eye(image, step=0.0004, moving_iris=True)
        self.assertEqual(original["corner"], cleaned["corner"])
        np.testing.assert_array_equal(original["plates"]["data"], cleaned["plates"]["data"])

    def test_opt_in_and_only_with_two_corrected_plates(self):
        image, _ = painted_eye()
        face = dict(eyes=[[-0.04, 0.0], [0.04, 0.0]], eye_size=[0.04, 0.0256], moustache=True)
        for enabled, paint, inward in (
            (True, "keep", True),
            (False, "keep", True),
            (True, "erase", True),
            (True, "keep", False),
        ):
            second = image[:, ::-1] if inward else image
            with patch.object(facepaint, "sample_front", side_effect=[(image, None), (second, None)]):
                seen = facepaint.measure(None, dict(face, centre_gaze=enabled, paint=paint), step=0.0004)
            self.assertEqual("rest_offsets" in seen, enabled and paint == "keep" and inward)
            if "rest_offsets" in seen:
                self.assertLess(seen["rest_offsets"][0], 0)
                self.assertGreater(seen["rest_offsets"][1], 0)
        pair = [eye(0.15), eye(-0.15)]
        with (
            patch.object(facepaint, "sample_front", return_value=(image, None)),
            patch.object(facepaint, "measure_eye", side_effect=[*pair, eye(0.14), None]),
        ):
            seen = facepaint.measure(None, dict(face, centre_gaze=True, paint="keep"))
        self.assertNotIn("rest_offsets", seen)
        self.assertEqual(seen["eyes"], pair)
