import re
import yaml
from .utils import filename_lower

def load_rules(path: str) -> dict:
    with open(path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)

def score_report(rec: dict, rules: dict) -> dict:
    norm = rec.get("normalized", {})
    filename = filename_lower(rec["file"])
    flags = []
    score = 0

    sw = (norm.get("software") or "") + " " + (norm.get("pdf_producer") or "") + " " + (norm.get("pdf_creator") or "")
    for s in rules.get("suspicious_software_list", []):
        if s.lower() in sw.lower():
            score += rules["weights"]["suspicious_software"]
            flags.append(f"Software suspeito detectado: {s}")
            break

    prod = (norm.get("pdf_producer") or "")
    for p in rules.get("suspicious_pdf_producers", []):
        if p.lower() in prod.lower():
            score += rules["weights"]["pdf_producer_online"]
            flags.append(f"PDF Producer indica serviço online: {p}")
            break

    if norm.get("has_exif") and not norm.get("created_original"):
        score += rules["weights"]["missing_datetime_original"]
        flags.append("EXIF presente mas DateTimeOriginal ausente")

    hist = norm.get("xmp_history") or []
    if len(hist) >= 2:
        score += rules["weights"]["xmp_history_multiple"]
        flags.append("XMP History com múltiplas edições")

    if any(x for x in hist if re.search(r"WhatsApp|Photoshop|Canva", x, re.I)):
        score += rules["weights"]["jpeg_multirecompress"]
        flags.append("Evidência de cadeia de edição/recompressão (XMP History)")

    gps = norm.get("gps")
    if gps and any(pat in filename for pat in rules.get("doc_patterns", [])):
        score += rules["weights"]["gps_on_doc"]
        flags.append("GPS presente em arquivo de documento (suspeito)")

    co = (norm.get("created_original") or "")
    cm = (norm.get("created_modified") or "")
    if co and cm and (co > cm):
        score += rules["weights"]["date_inconsistency"]
        flags.append("Inconsistência temporal: Original > Modificado")

    if (not norm.get("has_exif")) and any(pat in filename for pat in rules.get("doc_patterns", [])):
        score += rules["weights"]["no_exif_when_expected"]
        flags.append("Sem EXIF em arquivo que parece ser documento fotografado")

    threshold = rules.get("threshold", 50)
    label = "ALTO" if score >= threshold else ("MÉDIO" if score >= threshold * 0.6 else "BAIXO")

    return {"score": int(score), "flags": flags, "label": label}
