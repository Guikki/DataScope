import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

# --- suporte opcional a HEIC/HEIF (se pillow-heif estiver instalado) ---
try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except Exception:
    pass

from PIL import Image, ExifTags
import piexif
from hachoir.metadata import extractMetadata
from hachoir.parser import createParser
import pikepdf

from .utils import sha256_file, guess_mime, is_image_mime, is_pdf_mime

# ---------- EXIFTOOL (preferido) ----------
def has_exiftool() -> bool:
    return shutil.which("exiftool") is not None

def run_exiftool(path: str) -> dict | None:
    try:
        cmd = ["exiftool", "-json", "-n", "-G1", "-a", "-s", "-ee", "-u", path]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        data = json.loads(res.stdout)
        return data[0] if data else None
    except Exception:
        return None

# ---------- FALLBACKS PYTHON PURO ----------
def read_image_metadata_pure(path: str) -> dict:
    info = {}
    try:
        with Image.open(path) as im:
            info["Format"] = im.format
            info["Size"] = f"{im.size[0]}x{im.size[1]}"
            # EXIF básico via Pillow
            exif = im._getexif() or {}
            etags = {ExifTags.TAGS.get(k, k): v for k, v in exif.items()} if exif else {}
            info["EXIF_Pillow"] = etags

            # EXIF detalhado via piexif (APENAS para JPEG/TIFF)
            exif_full = {}
            try:
                if im.format in ("JPEG", "TIFF"):
                    exif_full = piexif.load(path)
            except Exception:
                exif_full = {}
            info["EXIF_piexif"] = exif_full
    except Exception as e:
        info["error"] = f"Pillow error: {e}"
    return info

def read_pdf_metadata(path: str) -> dict:
    out = {}
    try:
        with pikepdf.open(path) as pdf:
            di = pdf.docinfo or {}
            out["PDF_DocInfo"] = {str(k): str(v) for k, v in di.items()}
            try:
                xmp = pdf.open_metadata()
                out["PDF_XMP"] = dict(xmp)
            except Exception:
                out["PDF_XMP"] = None
    except Exception as e:
        out["error"] = f"pikepdf error: {e}"
    return out

def read_binary_overview(path: str) -> dict:
    try:
        parser = createParser(path)
        if not parser:
            return {}
        meta = extractMetadata(parser)
        return {"hachoir": meta.exportDictionary() if meta else {}}
    except Exception:
        return {}

# ---------- NORMALIZAÇÃO ----------
def normalize_fields(meta: dict, mime: str) -> dict:
    norm = {
        "created_original": None,
        "created_modified": None,
        "software": None,
        "pdf_producer": None,
        "pdf_creator": None,
        "xmp_history": [],
        "gps": None,
        "icc_profile": None,
        "has_exif": False
    }

    # Se veio do exiftool
    if meta.get("SourceFile") is not None or any(k.startswith("[") for k in meta.keys()):
        norm["created_original"] = meta.get("EXIF:DateTimeOriginal") or meta.get("QuickTime:CreateDate")
        norm["created_modified"] = meta.get("File:FileModifyDate") or meta.get("XMP:ModifyDate")
        norm["software"] = meta.get("EXIF:Software") or meta.get("XMP:CreatorTool") or meta.get("APP14:Adobe")
        norm["pdf_producer"] = meta.get("PDF:Producer")
        norm["pdf_creator"] = meta.get("PDF:Creator")

        lat = meta.get("EXIF:GPSLatitude")
        lon = meta.get("EXIF:GPSLongitude")
        if lat is not None and lon is not None:
            norm["gps"] = {"lat": lat, "lon": lon}

        icc = meta.get("ICC_Profile:ProfileDescription")
        if icc:
            norm["icc_profile"] = icc

        hist = []
        for k, v in meta.items():
            if "History" in k and isinstance(v, list):
                for step in v:
                    if isinstance(step, dict):
                        s = f'{step.get("stEvt:softwareAgent","")}'.strip()
                        t = f'{step.get("stEvt:when","")}'.strip()
                        if s or t:
                            hist.append(f"{s} {t}".strip())
        norm["xmp_history"] = hist
        norm["has_exif"] = any(kk.startswith("EXIF:") for kk in meta.keys())
        return norm

    # Fallback
    if is_image_mime(mime):
        exif_pillow = (meta.get("EXIF_Pillow") or {})
        exif_piexif = (meta.get("EXIF_piexif") or {})
        if exif_pillow:
            norm["has_exif"] = True
            norm["software"] = exif_pillow.get("Software")
            norm["created_original"] = exif_pillow.get("DateTimeOriginal")
        if exif_piexif.get("GPS"):
            norm["gps"] = "present"
    elif is_pdf_mime(mime):
        di = (meta.get("PDF_DocInfo") or {})
        norm["pdf_creator"] = di.get("/Creator")
        norm["pdf_producer"] = di.get("/Producer")
        if meta.get("PDF_XMP"):
            norm["xmp_history"] = ["XMP present"]
    return norm

# ---------- PIPELINE ----------
def analyze_file(path: str) -> dict:
    p = str(Path(path))
    mime = guess_mime(p)
    digest = sha256_file(p)

    raw_meta = None
    used_exiftool = False

    if has_exiftool():
        raw_meta = run_exiftool(p)
        used_exiftool = raw_meta is not None

    if not used_exiftool:
        if is_image_mime(mime):
            raw_meta = read_image_metadata_pure(p)
        elif is_pdf_mime(mime):
            raw_meta = read_pdf_metadata(p)
        else:
            raw_meta = read_binary_overview(p)

    normalized = normalize_fields(raw_meta or {}, mime)
    size_bytes = Path(p).stat().st_size

    return {
        "file": p,
        "sha256": digest,
        "mime": mime,
        "size_bytes": size_bytes,
        "meta_raw": raw_meta or {},
        "normalized": normalized,
        "used_exiftool": used_exiftool,
        "analyzed_at": datetime.utcnow().isoformat() + "Z"
    }
