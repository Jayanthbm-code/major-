import argparse
import time
from pathlib import Path
 
import cv2
import numpy as np
from PIL import Image

try:
    import pillow_avif  # type: ignore
except ImportError:
    pass
 
from capture_image import capture_with_picamera, capture_with_webcam
from detect_defects import detect_defects, get_reference_paths
from gpio_output import HardwareIO
 
 
def show_camera_with_reference(reference_path, output_path, cam_index=0):
    """Show live camera feed with reference image overlay for alignment."""
    # Load image using PIL to support AVIF format
    try:
        reference_pil = Image.open(reference_path).convert("RGB")
        reference = cv2.cvtColor(np.array(reference_pil), cv2.COLOR_RGB2BGR)
    except Exception as e:
        raise RuntimeError(f"Could not read reference image '{reference_path}': {e}")
    
    cap = cv2.VideoCapture(cam_index)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open webcam at index {cam_index}.")
    
    print("Camera opened. Position the Arduino matching the reference image.")
    print("Press SPACE to capture, or Q to cancel.")
    window_name = "PCB Inspection - Align with Reference"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    
    frame_captured = None
    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                raise RuntimeError("Failed to read frame from webcam.")
            
            # Fit the side-by-side preview on screen, including high-resolution cameras.
            scale = min(1200 / (frame.shape[1] * 2), 650 / frame.shape[0], 1.0)
            panel_size = (
                max(1, int(frame.shape[1] * scale)),
                max(1, int(frame.shape[0] * scale)),
            )
            ref_resized = cv2.resize(reference, panel_size)
            frame_resized = cv2.resize(frame, panel_size)

            # Draw a centered placement area so the Arduino can be aligned consistently.
            guide_width = max(1, int(panel_size[0] * 0.55))
            guide_height = max(1, int(panel_size[1] * 0.62))
            guide_x = (panel_size[0] - guide_width) // 2
            guide_y = (panel_size[1] - guide_height) // 2
            guide_top_left = (guide_x, guide_y)
            guide_bottom_right = (
                guide_x + guide_width,
                guide_y + guide_height,
            )
            cv2.rectangle(
                frame_resized,
                guide_top_left,
                guide_bottom_right,
                (0, 255, 255),
                2,
            )
            cv2.putText(
                frame_resized,
                "PLACE ARDUINO INSIDE THIS AREA",
                (max(10, guide_x), max(25, guide_y - 12)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (0, 255, 255),
                2,
            )
            
            # Create side-by-side display
            display = cv2.hconcat([ref_resized, frame_resized])
            
            # Add instruction text
            cv2.putText(
                display,
                "REFERENCE (Left) | CAMERA (Right)",
                (20, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 255, 255),
                2,
            )
            cv2.putText(
                display,
                "SPACE=Capture  Q=Cancel",
                (20, 70),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 255, 0),
                2,
            )
            
            cv2.imshow(window_name, display)
            cv2.resizeWindow(window_name, display.shape[1], display.shape[0])
            
            key = cv2.waitKey(50) & 0xFF
            if key == ord(' '):  # SPACE to capture
                frame_captured = frame
                print("Image captured!")
                break
            elif key == ord('q'):  # Q to cancel
                print("Capture cancelled.")
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()
    
    if frame_captured is not None:
        cv2.imwrite(output_path, frame_captured)
        return True
    return False




def main():
    parser = argparse.ArgumentParser(description="Run the full PCB inspection demo loop.")
    default_reference = Path(__file__).resolve().parent / "image" / "references"
    parser.add_argument(
        "--ref",
        default=str(default_reference),
        help="Reference image or directory of reference images",
    )
    parser.add_argument("--cam-index", type=int, default=0, help="Webcam index (default 0)")
    parser.add_argument("--min-area", type=int, default=40, help="Minimum blob area to count as a defect")
    args = parser.parse_args()
 
    reference_paths = get_reference_paths(args.ref)
 
    hw = HardwareIO()
 
    try:
        run_number = 1
        while True:
            hw.wait_for_trigger()
 
            test_path = f"test_{run_number}.jpg"
            result_path = f"result_{run_number}.jpg"
 
            print(f"\n--- Run {run_number} ---")
            print(f"Align the Arduino with the reference image and press SPACE to capture...")
            capture_success = show_camera_with_reference(
                str(reference_paths[0]), test_path, cam_index=args.cam_index
            )
            
            if not capture_success:
                print(f"Skipping this run due to capture cancellation.")
                continue

            print("Running defect detection...")
            defect_count, defect_pct, _ = detect_defects(
                args.ref, test_path, output_path=result_path, min_area=args.min_area
            )
            print(
                f"Candidate defects: {defect_count} "
                f"({defect_pct:.2f}% of the compared board area)."
            )
 
            passed = defect_count == 0
            hw.show_result(passed)
 
            # Show the annotated result in a window (skip if running headless over SSH
            # without X forwarding -- comment this block out if it errors)
            try:
                img = cv2.imread(result_path)
                cv2.imshow("PCB Inspection Result", img)
                cv2.waitKey(3000)  # show for 3 seconds
                cv2.destroyAllWindows()
            except cv2.error:
                print("(Display not available -- check result_*.jpg files instead.)")
 
            run_number += 1
            time.sleep(0.5)
 
    except KeyboardInterrupt:
        print("\nStopping.")
    finally:
        hw.cleanup()
 
 
if __name__ == "__main__":
    main()
 