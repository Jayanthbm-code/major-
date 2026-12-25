import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from detect_defects import (
    _board_mask,
    _capture_board_mask,
    _load_reference_features,
    detect_defects,
    load_image,
)


ROOT = Path(__file__).resolve().parents[1]
REFERENCE_DIRECTORY = ROOT / "image" / "references"


class DetectDefectsTests(unittest.TestCase):
    def test_capture_mask_excludes_low_saturation_blue_background(self):
        hsv = np.full((240, 320, 3), (105, 96, 68), dtype=np.uint8)
        hsv[60:180, 80:240] = (101, 180, 90)
        image = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)

        mask, background_reduced = _capture_board_mask(image)

        self.assertIsNotNone(mask)
        self.assertTrue(background_reduced)
        self.assertLess(cv2.countNonZero(mask), mask.size // 3)
        self.assertEqual(cv2.countNonZero(mask[:40, :]), 0)

    def test_ignores_blue_fabric_and_detects_a_defect(self):
        reference_path = REFERENCE_DIRECTORY / "41ad2b9075567a59340f93ab68b6c63e.png"
        reference = load_image(reference_path)
        board_mask = _board_mask(reference)
        board_mask = cv2.dilate(
            board_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (81, 81))
        )
        x, y, width, height = cv2.boundingRect(board_mask)
        board = reference[y : y + height, x : x + width]
        board_mask = board_mask[y : y + height, x : x + width]
        scale = min(760 / width, 600 / height)
        size = (int(width * scale), int(height * scale))
        board = cv2.resize(board, size, interpolation=cv2.INTER_AREA)
        board_mask = cv2.resize(board_mask, size, interpolation=cv2.INTER_NEAREST)

        fabric = np.full((720, 960, 3), (105, 96, 68), dtype=np.int16)
        noise = np.random.default_rng(13).integers(-8, 9, (720, 960))
        fabric[:, :, 2] = np.clip(fabric[:, :, 2] + noise, 0, 255)
        fabric[:, ::4, 2] = np.clip(fabric[:, ::4, 2] - 8, 0, 255)
        capture = cv2.cvtColor(fabric.astype(np.uint8), cv2.COLOR_HSV2BGR)
        offset_x = (capture.shape[1] - size[0]) // 2
        offset_y = (capture.shape[0] - size[1]) // 2
        board_area = capture[
            offset_y : offset_y + size[1], offset_x : offset_x + size[0]
        ]
        board_area[board_mask > 0] = board[board_mask > 0]

        with tempfile.TemporaryDirectory() as temp_dir:
            capture_path = Path(temp_dir) / "capture.jpg"
            self.assertTrue(cv2.imwrite(str(capture_path), capture))
            clean_count, _, _ = detect_defects(REFERENCE_DIRECTORY, capture_path)
            self.assertEqual(clean_count, 0)

            mask, background_reduced = _capture_board_mask(capture)
            self.assertTrue(background_reduced)
            ys, xs = np.nonzero(mask)
            defect_x = int(xs.min() + (xs.max() - xs.min()) * 0.43)
            defect_y = int(ys.min() + (ys.max() - ys.min()) * 0.43)
            marked_capture = capture.copy()
            cv2.rectangle(
                marked_capture,
                (defect_x, defect_y),
                (defect_x + 25, defect_y + 19),
                (0, 0, 0),
                -1,
            )
            self.assertTrue(cv2.imwrite(str(capture_path), marked_capture))
            defect_count, _, _ = detect_defects(
                REFERENCE_DIRECTORY, capture_path
            )
            self.assertGreater(defect_count, 0)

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
