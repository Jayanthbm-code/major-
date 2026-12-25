import base64
import tempfile
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError

from detect_defects import detect_defects, get_reference_paths


ROOT = Path(__file__).resolve().parent
REFERENCE_DIRECTORY = ROOT / "image" / "references"
STATIC_DIRECTORY = ROOT / "static"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
MAX_ANALYSIS_DIMENSION = 960
SUPPORTED_IMAGE_FORMATS = {"AVIF", "BMP", "JPEG", "PNG", "WEBP"}


def normalize_upload(contents: bytes) -> bytes:
    try:
        with Image.open(BytesIO(contents)) as uploaded_image:
            if uploaded_image.format not in SUPPORTED_IMAGE_FORMATS:
                raise HTTPException(
                    status_code=400,
                    detail="Upload a JPEG, PNG, WebP, AVIF, or BMP image.",
                )
            if uploaded_image.width * uploaded_image.height > MAX_IMAGE_PIXELS:
                raise HTTPException(
                    status_code=413,
                    detail="Image dimensions are too large to analyze.",
                )
            uploaded_image.load()
            oriented_image = ImageOps.exif_transpose(uploaded_image)
            oriented_image.thumbnail(
                (MAX_ANALYSIS_DIMENSION, MAX_ANALYSIS_DIMENSION),
                Image.Resampling.LANCZOS,
            )
            normalized_image = BytesIO()
            oriented_image.convert("RGB").save(
                normalized_image, format="JPEG", quality=90
            )
            return normalized_image.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise HTTPException(
            status_code=400,
            detail="Upload a valid image file (JPEG, PNG, WebP, AVIF, or BMP).",
        ) from error


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    get_reference_paths(REFERENCE_DIRECTORY)
    yield


app = FastAPI(title="Arduino PCB Inspector", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIRECTORY), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "templates" / "index.html")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/references")
def references() -> list[dict[str, str]]:
    return [
        {"name": path.name, "url": f"/references/{path.name}"}
        for path in get_reference_paths(REFERENCE_DIRECTORY)
    ]


@app.get("/references/{filename}")
def reference_image(filename: str) -> FileResponse:
    reference_paths = {
        path.name: path for path in get_reference_paths(REFERENCE_DIRECTORY)
    }
    path = reference_paths.get(filename)
    if path is None:
        raise HTTPException(status_code=404, detail="Reference image not found.")
    return FileResponse(path)


@app.post("/api/analyze")
def analyze(
    image_file: Annotated[UploadFile, File()],
) -> dict[str, int | float | str]:
    contents = image_file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Image is too large. Choose an image under 10 MB.",
        )
    if not contents:
        raise HTTPException(status_code=400, detail="The uploaded image is empty.")

    normalized_capture = normalize_upload(contents)

    with tempfile.TemporaryDirectory() as temp_directory:
        capture_path = Path(temp_directory) / "capture.jpg"
        result_path = Path(temp_directory) / "result.jpg"
        capture_path.write_bytes(normalized_capture)

        try:
            defect_count, defect_percentage, _ = detect_defects(
                REFERENCE_DIRECTORY,
                capture_path,
                output_path=result_path,
            )
        except (FileNotFoundError, ValueError) as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

        result_image = result_path.read_bytes()

    return {
        "defect_count": defect_count,
        "defect_percentage": round(defect_percentage, 2),
        "status": "PASS" if defect_count == 0 else "FAIL",
        "result_image": base64.b64encode(result_image).decode("ascii"),
    }


