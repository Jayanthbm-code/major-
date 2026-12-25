import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from detect_defects import _load_reference_features, detect_defects, load_image


ROOT = Path(__file__).resolve().parents[1]
REFERENCE_DIRECTORY = ROOT / "image" / "references"


class DetectDefectsTests(unittest.TestCase):
    def test_reference_features_are_cached(self):
        reference_path = sorted(REFERENCE_DIRECTORY.glob("*.jpg"))[0]
        _load_reference_features.cache_clear()
        cache_key = (str(reference_path.resolve()), reference_path.stat().st_mtime_ns)

        try:
            first = _load_reference_features(*cache_key)
            second = _load_reference_features(*cache_key)

            self.assertIs(first, second)
            self.assertEqual(_load_reference_features.cache_info().hits, 1)
        finally:
            _load_reference_features.cache_clear()

    def test_ignores_lighting_change_and_detects_added_mark(self):
        reference_path = sorted(REFERENCE_DIRECTORY.glob("*.jpg"))[0]
        reference = load_image(reference_path)
        height, width = reference.shape[:2]

        transform = cv2.getRotationMatrix2D((width / 2, height / 2), 3, 0.96)
        transform[0, 2] += 5
        transform[1, 2] -= 4
        capture = cv2.warpAffine(reference, transform, (width, height))
        capture = np.clip(
            capture.astype(np.float32) * 0.65 + 30, 0, 255
        ).astype(np.uint8)

        with tempfile.TemporaryDirectory() as temp_dir:
            capture_path = Path(temp_dir) / "capture.jpg"
            self.assertTrue(cv2.imwrite(str(capture_path), capture))

            clean_count, _, _ = detect_defects(REFERENCE_DIRECTORY, capture_path)
            self.assertEqual(clean_count, 0)

            cv2.rectangle(
                capture,
                (width // 2, height // 2),
                (width // 2 + 25, height // 2 + 18),
                (0, 0, 0),
                -1,
            )
            self.assertTrue(cv2.imwrite(str(capture_path), capture))

            defect_count, _, _ = detect_defects(REFERENCE_DIRECTORY, capture_path)
            self.assertGreater(defect_count, 0)


if __name__ == "__main__":
    unittest.main()
