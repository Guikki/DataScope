import argparse
import sys
from pathlib import Path
from datetime import datetime
from io import BytesIO

import pandas as pd
from xhtml2pdf import pisa

# Reutilizamos tudo do DataScope
from .analyzer import analyze_file
from .rules_engine import load_rules, score_report
from .report_builder import render_html
from .utils import safe_pretty_json

BASE_DIR = Path(__file__).resolve().parent.parent
RULES_PATH = str(BASE_DIR / "rules.yaml")

def iter_files(root: Path, exts: set[str], recursive: bool):
    if recursive:
        files = root.rglob("*")
    else:
        files = root.glob("*")
    for p in files:
        if p.is_file():
            if not exts:
                yield p
            else:
                if p.suffix.lower() in exts:
                    yield p

def save_outputs(results: list[dict], outdir: Path, make_pdf: bool):
    outdir.mkdir(parents=True, exist_ok=True)

    # 1) HTML
    html = render_html(results)
    (outdir / "report.html").write_text(html, encoding="utf-8")

    # 2) CSV/XLSX
    rows = []
    for r in results:
        n = r.get("normalized", {})
        h = r.get("heuristics", {})
        rows.append({
            "arquivo": r.get("file"),
            "sha256": r.get("sha256"),
            "mime": r.get("mime"),
            "tamanho_bytes": r.get("size_bytes"),
            "original_datetime": n.get("created_original"),
            "modified_datetime": n.get("created_modified"),
            "software": n.get("software"),
            "pdf_producer": n.get("pdf_producer"),
            "pdf_creator": n.get("pdf_creator"),
            "gps": str(n.get("gps")),
            "icc_profile": n.get("icc_profile"),
            "score": h.get("score"),
            "risco": h.get("label"),
            "flags": " | ".join(h.get("flags", [])),
            "exiftool": r.get("used_exiftool"),
        })
    df = pd.DataFrame(rows)
    df.to_csv(outdir / "datascope.csv", index=False, encoding="utf-8")
    with pd.ExcelWriter(outdir / "datascope.xlsx", engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Relatorio")

    # 3) PDF (opcional)
    if make_pdf:
        pdf_buf = BytesIO()
        pisa.CreatePDF(html, dest=pdf_buf)
        pdf_buf.seek(0)
        (outdir / "datascope.pdf").write_bytes(pdf_buf.read())

def process_batch(batch_files: list[Path], rules: dict) -> list[dict]:
    results = []
    for fp in batch_files:
        rec = analyze_file(str(fp))
        sc = score_report(rec, rules)
        rec["heuristics"] = sc
        rec["meta_raw_pretty"] = safe_pretty_json(rec.get("meta_raw", {}))
        results.append(rec)
        print(f"[OK] {fp}")
    return results

def main():
    parser = argparse.ArgumentParser(
        description="DataScope CLI — análise de metadados em lote (pasta)."
    )
    parser.add_argument("--input", "-i", required=True, help="Pasta com os arquivos")
    parser.add_argument("--recursive", "-r", action="store_true", help="Varredura recursiva")
    parser.add_argument("--ext", help="Extensões separadas por vírgula (ex: .pdf,.jpg,.png,.webp). Vazio = todas.")
    parser.add_argument("--batch-size", "-b", type=int, default=25, help="Tamanho do lote (padrão=25)")
    parser.add_argument("--pdf", action="store_true", help="Gerar PDF além de HTML/CSV/XLSX")
    parser.add_argument("--out", help="Pasta de saída. Padrão: outputs/run-AAAAmmdd-HHMMSS")

    args = parser.parse_args()

    root = Path(args.input).resolve()
    if not root.exists() or not root.is_dir():
        print(f"ERRO: pasta não encontrada: {root}")
        sys.exit(1)

    exts = set()
    if args.ext:
        exts = {e.strip().lower() for e in args.ext.split(",") if e.strip()}

    rules = load_rules(RULES_PATH)
    all_files = list(iter_files(root, exts, args.recursive))
    if not all_files:
        print("Nenhum arquivo encontrado com os critérios informados.")
        sys.exit(0)

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    outdir = Path(args.out) if args.out else (BASE_DIR / "outputs" / f"run-{ts}")
    outdir.mkdir(parents=True, exist_ok=True)

    print(f"Arquivos encontrados: {len(all_files)}")
    print(f"Lote: {args.batch_size} | Saída: {outdir}")

    # Processa em lotes
    combined_results = []
    for i in range(0, len(all_files), args.batch_size):
        batch = all_files[i : i + args.batch_size]
        print(f"\n==> Processando {len(batch)} arquivos (itens {i+1}..{i+len(batch)})")
        res = process_batch(batch, rules)
        combined_results.extend(res)

    # Salva tudo
    save_outputs(combined_results, outdir, make_pdf=args.pdf)

    print("\nConcluído!")
    print(f"- HTML:  {outdir / 'report.html'}")
    print(f"- CSV:   {outdir / 'datascope.csv'}")
    print(f"- XLSX:  {outdir / 'datascope.xlsx'}")
    if args.pdf:
        print(f"- PDF:   {outdir / 'datascope.pdf'}")

if __name__ == "__main__":
    main()
