const video = document.querySelector("#camera");
const stage = document.querySelector("#cameraStage");
const placeholder = document.querySelector("#cameraPlaceholder");
const startCameraButton = document.querySelector("#startCamera");
const captureButton = document.querySelector("#captureImage");
const uploadInput = document.querySelector("#imageUpload");
const referenceGrid = document.querySelector("#referenceGrid");
const referenceCount = document.querySelector("#referenceCount");
const resultPanel = document.querySelector("#resultPanel");
const resultImage = document.querySelector("#resultImage");
const resultBadge = document.querySelector("#resultBadge");
const defectCount = document.querySelector("#defectCount");
const defectPercentage = document.querySelector("#defectPercentage");
const busyOverlay = document.querySelector("#busyOverlay");
const notice = document.querySelector("#notice");
let cameraStream = null;
let noticeTimeout = null;
const MAX_ANALYSIS_DIMENSION = 960;

document.querySelector("#footerYear").textContent = new Date().getFullYear();

function showNotice(message) {
  notice.textContent = message;
  notice.hidden = false;
  window.clearTimeout(noticeTimeout);
  noticeTimeout = window.setTimeout(() => {
    notice.hidden = true;
  }, 6500);
}

function stopCamera() {
  if (cameraStream) {
    cameraStream.getTracks().forEach((track) => track.stop());
    cameraStream = null;
  }
  video.srcObject = null;
  stage.classList.remove("camera-active");
  captureButton.disabled = true;
  startCameraButton.querySelector("span").textContent = "Start camera";
}

async function startCamera() {
  if (!navigator.mediaDevices?.getUserMedia) {
    showNotice("Camera access is unavailable here. Use Upload photo to select an image.");
    return;
  }

  stopCamera();
  try {
    cameraStream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: {
        facingMode: { ideal: "environment" },
        width: { ideal: 1280 },
        height: { ideal: 960 },
      },
    });
    video.srcObject = cameraStream;
    await video.play();
    stage.classList.add("camera-active");
    captureButton.disabled = false;
    startCameraButton.querySelector("span").textContent = "Restart camera";
    notice.hidden = true;
  } catch (error) {
    stopCamera();
    if (error.name === "NotAllowedError" || error.name === "PermissionDeniedError") {
      showNotice("Camera permission was denied. Allow camera access or choose Upload photo.");
    } else if (error.name === "NotFoundError" || error.name === "DevicesNotFoundError") {
      showNotice("No camera was found. Choose Upload photo to select an image.");
    } else {
      showNotice("Could not start the camera. Check browser permissions or choose Upload photo.");
    }
  }
}

async function loadReferences() {
  try {
    const response = await fetch("/api/references");
    if (!response.ok) {
      throw new Error("Reference images could not be loaded.");
    }
    const references = await response.json();
    referenceGrid.replaceChildren();
    referenceCount.textContent = `${references.length} ${references.length === 1 ? "photo" : "photos"}`;

    references.forEach((reference, index) => {
      const card = document.createElement("div");
      card.className = "reference-card";
      const image = document.createElement("img");
      image.src = reference.url;
      image.alt = `Arduino reference view ${index + 1}`;
      image.loading = index < 2 ? "eager" : "lazy";
      const caption = document.createElement("span");
      caption.textContent = `Reference ${String(index + 1).padStart(2, "0")}`;
      card.append(image, caption);
      referenceGrid.append(card);
    });
  } catch (error) {
    referenceGrid.textContent = error.message;
    showNotice(error.message);
  }
}

async function prepareImageForAnalysis(imageBlob) {
  let bitmap;
  try {
    bitmap = await createImageBitmap(imageBlob);
  } catch {
    throw new Error("This image could not be opened. Try a JPG, PNG, WebP, or AVIF photo.");
  }

  try {
    const longestSide = Math.max(bitmap.width, bitmap.height);
    if (longestSide <= MAX_ANALYSIS_DIMENSION) {
      return imageBlob;
    }

    const scale = MAX_ANALYSIS_DIMENSION / longestSide;
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    const context = canvas.getContext("2d");
    if (!context) {
      throw new Error("Could not prepare this image for analysis.");
    }
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);

    const resizedImage = await new Promise((resolve) => {
      canvas.toBlob(resolve, "image/jpeg", 0.9);
    });
    if (!resizedImage) {
      throw new Error("Could not prepare this image for analysis.");
    }
    return resizedImage;
  } finally {
    bitmap.close();
  }
}

async function analyzeImage(imageBlob) {
  stopCamera();
  resultPanel.hidden = true;
  busyOverlay.hidden = false;

  try {
    const preparedImage = await prepareImageForAnalysis(imageBlob);
    const form = new FormData();
    form.append("image_file", preparedImage, "arduino-capture.jpg");
    const response = await fetch("/api/analyze", {
      method: "POST",
      body: form,
    });
    const responseText = await response.text();
    let data;
    try {
      data = JSON.parse(responseText);
    } catch {
      const detail = response.ok
        ? "The analysis service returned an invalid response. Please retry."
        : `The analysis service could not complete this upload (HTTP ${response.status}). Try a smaller photo or retry.`;
      throw new Error(detail);
    }
    if (!response.ok) {
      throw new Error(data.detail || "The image could not be analyzed.");
    }
    if (typeof data.result_image !== "string") {
      throw new Error("The analysis service returned an incomplete result. Please retry.");
    }

    resultImage.src = `data:image/jpeg;base64,${data.result_image}`;
    defectCount.textContent = data.defect_count;
    defectPercentage.textContent = `${Number(data.defect_percentage).toFixed(2)}%`;
    resultBadge.textContent = data.status;
    resultBadge.className = `result-badge ${data.status.toLowerCase()}`;
    resultPanel.hidden = false;
    resultPanel.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    const message = error instanceof TypeError
      ? "The connection to the analysis service was interrupted. Try a smaller photo or retry."
      : error.message || "The image could not be analyzed. Please try again.";
    showNotice(message);
  } finally {
    busyOverlay.hidden = true;
  }
}

function captureFromCamera() {
  if (!video.videoWidth || !video.videoHeight) {
    showNotice("The camera is not ready yet. Please wait a moment and try again.");
    return;
  }

  const canvas = document.createElement("canvas");
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
  canvas.toBlob((blob) => {
    if (!blob) {
      showNotice("Could not capture an image. Please try again.");
      return;
    }
    analyzeImage(blob);
  }, "image/jpeg", 0.92);
}

startCameraButton.addEventListener("click", startCamera);
captureButton.addEventListener("click", captureFromCamera);
uploadInput.addEventListener("change", () => {
  const [image] = uploadInput.files;
  if (image) {
    analyzeImage(image);
    uploadInput.value = "";
  }
});
document.querySelector("#retakeImage").addEventListener("click", () => {
  resultPanel.hidden = true;
  window.scrollTo({ top: 0, behavior: "smooth" });
});
window.addEventListener("pagehide", stopCamera);

loadReferences();
