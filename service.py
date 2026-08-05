from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.responses import JSONResponse
import easyocr
import logging
import io
import fitz  # 🔥 NEU: PyMuPDF importieren
from PIL import Image

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="EasyOCR-Service")

logger.info("Lade EasyOCR Modelle (CPU)...")
reader = easyocr.Reader(
    ['de', 'en'], 
    gpu=False,
    model_storage_directory='/app/.EasyOCR/model'  # Expliziter, rootless Pfad
)
logger.info("Modelle geladen! Server ist bereit.")

@app.post("/extract")
def extract_text(file: UploadFile = File(...)):
    logger.info(f"Empfange Datei: {file.filename}")
    
    try:
        contents = file.file.read()
        logger.info(f"Datei gelesen ({len(contents)} Bytes).")
        
        all_text = []

        # ---------------------------------------------------------
        # 1. PDF-Verarbeitung
        # ---------------------------------------------------------
        if file.filename.lower().endswith(".pdf"):
            logger.info("PDF erkannt. Konvertiere Seiten in Bilder...")
            
            # Öffne das PDF aus dem Arbeitsspeicher
            doc = fitz.open(stream=contents, filetype="pdf")
            
            for page_num in range(len(doc)):
                logger.info(f"Verarbeite PDF-Seite {page_num + 1} von {len(doc)}...")
                page = doc.load_page(page_num)
                
                # Rendere die Seite als Bild (dpi=150 reicht meist für OCR und spart RAM)
                pix = page.get_pixmap(dpi=150)
                img_bytes = pix.tobytes("png")
                
                # Führe OCR auf diesem Seitenbild aus
                results = reader.readtext(img_bytes, detail=0, paragraph=True)
                all_text.extend(results)
                
        # ---------------------------------------------------------
        # 2. Standard-Bildverarbeitung (Dein bisheriger Code)
        # ---------------------------------------------------------
        else:
            image = Image.open(io.BytesIO(contents))
            
            max_size = 1600
            if image.width > max_size or image.height > max_size:
                image.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
                logger.info(f"Bild auf {image.width}x{image.height} verkleinert.")
                
                img_byte_arr = io.BytesIO()
                image.save(img_byte_arr, format=image.format or 'JPEG')
                contents = img_byte_arr.getvalue()

            logger.info("Starte OCR-Analyse...")
            results = reader.readtext(contents, detail=0, paragraph=True)
            all_text.extend(results)
            
        logger.info("OCR-Analyse erfolgreich beendet!")
        
        # Alle gefundenen Textblöcke (aus allen Seiten) zusammensetzen
        extracted_string = "\n\n".join(all_text)
        return JSONResponse(content={"text": extracted_string})
        
    except Exception as exc:
        logger.error(f"Fehler bei der Analyse: {exc}")
        raise HTTPException(status_code=500, detail=f"OCR-Fehler: {exc}")