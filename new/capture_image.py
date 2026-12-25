import cv2
import time


def capture_with_picamera(output_path):
    try:
        from picamera2 import Picamera2  # type: ignore
        cam = Picamera2()
        cam.start()
        time.sleep(2)
        cam.capture_file(output_path)
        cam.stop()
    except ImportError:
        raise RuntimeError("picamera2 is not installed.")


def capture_with_webcam(output_path, cam_index=0):
    cap = cv2.VideoCapture(cam_index)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open webcam at index {cam_index}.")
    time.sleep(0.5)
    ret, frame = cap.read()
    cap.release()
    if not ret:
        raise RuntimeError("Failed to capture frame from webcam.")
    cv2.imwrite(output_path, frame)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="reference.jpg")
    parser.add_argument("--cam-index", type=int, default=0)
    parser.add_argument("--force-webcam", action="store_true")
    args = parser.parse_args()

    if not args.force_webcam:
        try:
            capture_with_picamera(args.output)
            print(f"Captured with Pi Camera -> {args.output}")
        except Exception as e:
            print(f"Pi Camera failed ({e}); using webcam.")
            try:
                capture_with_webcam(args.output, args.cam_index)
                print(f"Captured with webcam -> {args.output}")
            except Exception as e:
                print(f"ERROR: Webcam capture failed ({e}). Exiting.")
                exit(1)
    else:
        try:
            capture_with_webcam(args.output, args.cam_index)
            print(f"Captured with webcam -> {args.output}")
        except Exception as e:
            print(f"ERROR: Webcam capture failed ({e}). Exiting.")
            exit(1)
