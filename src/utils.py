import hashlib
import mimetypes
from pathlib import Path
import json

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(8192), b''):
            h.update(chunk)
    return h.hexdigest()

def guess_mime(path: str) -> str:
    mime, _ = mimetypes.guess_type(path)
    return mime or 'application/octet-stream'

def is_image_mime(mime: str) -> bool:
    return mime.startswith('image/')

def is_pdf_mime(mime: str) -> bool:
    return mime == 'application/pdf'

def filename_lower(path: str) -> str:
    return Path(path).name.lower()

def safe_pretty_json(obj) -> str:
    """
    Converte dict/list recursivamente para evitar TypeError de comparação
    entre chaves int/str durante serialização. Não ordena chaves.
    """
    def _convert(o):
        if isinstance(o, dict):
            return {str(k): _convert(v) for k, v in o.items()}
        if isinstance(o, list):
            return [_convert(x) for x in o]
        return o

    try:
        return json.dumps(_convert(obj), ensure_ascii=False, indent=2)
    except Exception as e:
        return f"<<Erro ao serializar JSON: {e}>>"
