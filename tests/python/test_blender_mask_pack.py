"""Packed masks must draw the same picture in EEVEE and Cycles."""
import subprocess
import unittest
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import blender_render  # noqa: E402


class MaskPackTests(unittest.TestCase):
    @unittest.skipUnless(blender_render.installed_blender(), "Blender required")
    def test_a_skin_with_24_masks_looks_the_same_packed(self):
        run = subprocess.run([blender_render.installed_blender(), "-b", "-noaudio", "--factory-startup", "--python-exit-code", "1",
                              "-P", str(ROOT / "tests" / "blender_mask_pack.py")], capture_output=True, text=True, errors="replace", timeout=240)
        self.assertEqual(run.returncode, 0, (run.stdout + run.stderr)[-1500:])
        self.assertIn("PACK layers", run.stdout)


if __name__ == "__main__":
    unittest.main()
