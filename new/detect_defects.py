from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

try:
    import pillow_avif
except ImportError:
    pass


IMAGE_EXTENSIONS = {".avif", ".bmp", ".jpeg", ".jpg", ".png"}


def get_reference_paths(reference_path):
    path = Path(reference_path)
    if path.is_dir():
        paths = sorted(
            item for item in path.iterdir()
            if item.is_file() and item.suffix.lower() in IMAGE_EXTENSIONS
        )
        if not paths:
            raise FileNotFoundError(f"No reference images found in '{path}'.")
        return paths
    if not path.is_file():
        raise FileNotFoundError(f"Reference image '{path}' not found.")
    return [path]


def load_image(path):
    with Image.open(path) as image:
        image = image.convert("RGB")
        return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


def _board_mask(
    image, min_saturation=35, min_value=25, closing_kernel_size=15
):
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    blue = cv2.inRange(
        hsv,
        np.array([85, min_saturation, min_value]),
        np.array([140, 255, 255]),
    )
    kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (closing_kernel_size, closing_kernel_size)
    )
    blue = cv2.morphologyEx(blue, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(blue, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None

    board = np.zeros(blue.shape, dtype=np.uint8)
    cv2.drawContours(board, [max(contours, key=cv2.contourArea)], -1, 255, cv2.FILLED)
    return cv2.dilate(board, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))


def _capture_board_mask(image):
    board_mask = _board_mask(image)
    if board_mask is None:
        return None, False

    edges = (board_mask[0], board_mask[-1], board_mask[:, 0], board_mask[:, -1])
    touches_background = any(
        np.count_nonzero(edge) > edge.size * 0.1
        for edge in edges
    )
    if not touches_background:
        return board_mask, False

    return (
        _board_mask(
            image, min_saturation=125, min_value=50, closing_kernel_size=11
        ),
        True,
    )


@lru_cache(maxsize=64)
def _load_reference_features(reference_path, _modified_ns):
    reference = load_image(reference_path)
    reference_mask = _board_mask(reference)
    if reference_mask is None:
        return reference, None, None, None

    reference_gray = cv2.cvtColor(reference, cv2.COLOR_BGR2GRAY)
    detector = cv2.SIFT_create(nfeatures=5000)
    reference_keypoints, reference_descriptors = detector.detectAndCompute(
        reference_gray, reference_mask
    )
    return reference, reference_mask, reference_keypoints, reference_descriptors


def _align_reference(
    reference,
    reference_mask,
    reference_keypoints,
    reference_descriptors,
    test,
    test_mask,
    test_keypoints,
    test_descriptors,
    matcher,
):
    if reference_descriptors is None or test_descriptors is None:
        return None

    candidate_matches = matcher.knnMatch(reference_descriptors, test_descriptors, k=2)
    good_matches = [
        first
        for pair in candidate_matches
        if len(pair) == 2
        for first, second in [pair]
        if first.distance < 0.75 * second.distance
    ]
    if len(good_matches) < 6:
        return None

    source_points = np.float32(
        [reference_keypoints[match.queryIdx].pt for match in good_matches]
    )
    target_points = np.float32(
        [test_keypoints[match.trainIdx].pt for match in good_matches]
    )
    homography, inlier_mask = cv2.findHomography(
        source_points, target_points, cv2.RANSAC, 5.0
    )
    if homography is None or inlier_mask is None:
        return None

    inlier_count = int(np.count_nonzero(inlier_mask))
    if inlier_count < 6:
        return None

    height, width = test.shape[:2]
    aligned = cv2.warpPerspective(reference, homography, (width, height))
    board_mask = cv2.warpPerspective(
        reference_mask,
        homography,
        (width, height),
        flags=cv2.INTER_NEAREST,
    )
    overlap = cv2.bitwise_and(board_mask, test_mask)
    overlap_ratio = cv2.countNonZero(overlap) / max(
        1, cv2.countNonZero(test_mask)
    )
    return aligned, overlap, inlier_count, overlap_ratio


def _match_histogram(source, target, mask):
    source_histogram = cv2.calcHist([source], [0], mask, [256], [0, 256]).ravel()
    target_histogram = cv2.calcHist([target], [0], mask, [256], [0, 256]).ravel()
    source_cdf = np.cumsum(source_histogram) / np.sum(source_histogram)
    target_cdf = np.cumsum(target_histogram) / np.sum(target_histogram)
    lookup = np.interp(source_cdf, target_cdf, np.arange(256)).clip(0, 255)
    return cv2.LUT(source, lookup.astype(np.uint8))


def detect_defects(ref_path, test_path, output_path=None, min_area=40):
    test = load_image(test_path)
    test_board_mask, background_reduced = _capture_board_mask(test)
    if test_board_mask is None:
        raise ValueError("Could not locate a blue PCB in the captured image.")

    detector = cv2.SIFT_create(nfeatures=5000)
    matcher = cv2.BFMatcher(cv2.NORM_L2)
    test_gray = cv2.cvtColor(test, cv2.COLOR_BGR2GRAY)
    test_keypoints, test_descriptors = detector.detectAndCompute(
        test_gray, test_board_mask
    )

    best_match = None
    for reference_path in get_reference_paths(ref_path):
        modified_ns = reference_path.stat().st_mtime_ns
        (
            reference,
            reference_board_mask,
            reference_keypoints,
            reference_descriptors,
        ) = _load_reference_features(str(reference_path.resolve()), modified_ns)
        if reference_board_mask is None:
            continue
        match = _align_reference(
            reference,
            reference_board_mask,
            reference_keypoints,
            reference_descriptors,
            test,
            test_board_mask,
            test_keypoints,
            test_descriptors,
            matcher,
        )
        if match is not None and (
            best_match is None
            or (match[2], match[3]) > (best_match[2], best_match[3])
        ):
            best_match = match

    if best_match is None or best_match[3] < 0.2:
        raise ValueError(
            "Could not align the captured image with any reference. "
            "Check that the board is visible and use a clearer, closer capture."
        )

    aligned_reference, board_mask, _, _ = best_match
    hsv = cv2.cvtColor(test, cv2.COLOR_BGR2HSV)
    skin_mask = cv2.inRange(
        hsv, np.array([0, 35, 20]), np.array([25, 255, 255])
    )
    board_mask = cv2.bitwise_and(board_mask, cv2.bitwise_not(skin_mask))
    board_mask = cv2.erode(
        board_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    )
    reference_gray = cv2.cvtColor(aligned_reference, cv2.COLOR_BGR2GRAY)
    if background_reduced:
        comparison_reference = cv2.GaussianBlur(reference_gray, (0, 0), 3.5)
        comparison_test = cv2.GaussianBlur(test_gray, (0, 0), 3.5)
        difference_threshold = 85
        minimum_area = max(min_area, 60)
    else:
        comparison_reference = reference_gray
        comparison_test = test_gray
        difference_threshold = 65
        minimum_area = min_area
    normalized_reference = _match_histogram(
        comparison_reference, comparison_test, board_mask
    )
    difference = cv2.absdiff(normalized_reference, comparison_test)
    _, threshold = cv2.threshold(
        difference, difference_threshold, 255, cv2.THRESH_BINARY
    )
    threshold = cv2.bitwise_and(threshold, board_mask)

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    threshold = cv2.morphologyEx(threshold, cv2.MORPH_OPEN, kernel)
    threshold = cv2.morphologyEx(threshold, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(
        threshold, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    defects = [
        contour for contour in contours
        if cv2.contourArea(contour) >= minimum_area
    ]

    board_pixels = int(cv2.countNonZero(board_mask))
    defect_mask = np.zeros_like(threshold)
    if defects:
        cv2.drawContours(defect_mask, defects, -1, 255, cv2.FILLED)
    defect_pixels = int(cv2.countNonZero(defect_mask))
    defect_pct = (defect_pixels / board_pixels * 100) if board_pixels else 0.0

    annotated = test.copy()
    for contour in defects:
        x, y, width, height = cv2.boundingRect(contour)
        cv2.rectangle(annotated, (x, y), (x + width, y + height), (0, 0, 255), 2)

    label = f"Candidate defects: {len(defects)} ({defect_pct:.2f}%)"
    color = (0, 0, 255) if defects else (0, 200, 0)
    cv2.putText(annotated, label, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2)

    if output_path and not cv2.imwrite(output_path, annotated):
        raise OSError(f"Could not write annotated result to '{output_path}'.")

    return len(defects), defect_pct, annotated
