import os
import threading
from hmac import compare_digest

from fastapi import FastAPI, File, Header, UploadFile, HTTPException
from fastapi.responses import JSONResponse
import easyocr
import logging
import io
import fitz  # 🔥 NEU: PyMuPDF importieren
from PIL import Image

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="EasyOCR-Service")
API_KEY = os.getenv("OCR_RECOGNITION_API_KEY", "").strip()
MAX_UPLOAD_BYTES = int(os.getenv("OCR_MAX_UPLOAD_BYTES", str(20 * 1024 * 1024)))
MAX_PDF_PAGES = int(os.getenv("OCR_MAX_PDF_PAGES", "50"))
MAX_IMAGE_PIXELS = int(os.getenv("OCR_MAX_IMAGE_PIXELS", "40000000"))
MAX_IMAGE_EDGE = int(os.getenv("OCR_MAX_IMAGE_EDGE", "10000"))
MAX_OUTPUT_CHARS = int(os.getenv("OCR_MAX_OUTPUT_CHARS", "1000000"))
_ocr_lock = threading.BoundedSemaphore(1)

logger.info("Lade EasyOCR Modelle (CPU)...")
reader = easyocr.Reader(
    ['de', 'en'], 
    gpu=False,
    model_storage_directory='/app/.EasyOCR/model'  # Expliziter, rootless Pfad
)
logger.info("Modelle geladen! Server ist bereit.")

def _require_api_key(x_api_key: str | None) -> None:
    if not API_KEY:
        raise HTTPException(status_code=503, detail="Dienst ist nicht sicher konfiguriert.")
    if not compare_digest((x_api_key or "").strip(), API_KEY):
        raise HTTPException(status_code=401, detail="Nicht autorisiert.")


def _read_upload(file: UploadFile) -> bytes:
    contents = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Datei ist zu groß.")
    return contents


def _validate_image(contents: bytes) -> Image.Image:
    with Image.open(io.BytesIO(contents)) as verified:
        verified.verify()
    image = Image.open(io.BytesIO(contents))
    if image.width > MAX_IMAGE_EDGE or image.height > MAX_IMAGE_EDGE or image.width * image.height > MAX_IMAGE_PIXELS:
        image.close()
        raise HTTPException(status_code=413, detail="Bildabmessungen sind zu groß.")
    return image


@app.post("/extract")
def extract_text(
    file: UploadFile = File(...),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
):
    _require_api_key(x_api_key)
    if not _ocr_lock.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Dienst ist ausgelastet. Bitte erneut versuchen.")
    try:
        contents = _read_upload(file)
        all_text = []

        if file.filename.lower().endswith(".pdf"):
            with fitz.open(stream=contents, filetype="pdf") as doc:
                if doc.page_count > MAX_PDF_PAGES:
                    raise HTTPException(status_code=413, detail="PDF hat zu viele Seiten.")
                for page_num in range(doc.page_count):
                    page = doc.load_page(page_num)
                    width = int(page.rect.width * 150 / 72)
                    height = int(page.rect.height * 150 / 72)
                    if width * height > MAX_IMAGE_PIXELS:
                        raise HTTPException(status_code=413, detail="PDF-Seite ist zu groß.")
                    results = reader.readtext(
                        page.get_pixmap(dpi=150).tobytes("png"),
                        detail=0,
                        paragraph=True,
                    )
                    all_text.extend(results)
        else:
            image = _validate_image(contents)
            try:
                max_size = 1600
                if image.width > max_size or image.height > max_size:
                    image.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
                    buffer = io.BytesIO()
                    image.save(buffer, format=image.format or "JPEG")
                    contents = buffer.getvalue()
                all_text.extend(reader.readtext(contents, detail=0, paragraph=True))
            finally:
                image.close()
        extracted_string = "\n\n".join(all_text)[:MAX_OUTPUT_CHARS]
        return JSONResponse(content={"text": extracted_string})
    except HTTPException:
        raise
    except Exception:
        logger.exception("OCR-Verarbeitung fehlgeschlagen")
        raise HTTPException(status_code=400, detail="Datei konnte nicht verarbeitet werden.")
    finally:
        _ocr_lock.release()
