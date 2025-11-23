from flask import Flask, render_template, request, redirect, url_for, send_file, flash
from io import BytesIO
import pandas as pd
from xhtml2pdf import pisa
from pathlib import Path

from .analyzer import analyze_file
from .rules_engine import load_rules, score_report
from .report_builder import render_html
from .utils import safe_pretty_json  # << usamos para evitar TypeError no template

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = "datascope-dev"

app.config['MAX_CONTENT_LENGTH'] = 512 * 1024 * 1024

BASE_DIR = Path(__file__).resolve().parent.parent
RULES_PATH = str(BASE_DIR / "rules.yaml")

LAST_RESULTS: list[dict] = []

@app.route("/", methods=["GET"])
def index():
    return render_template("base.html", app_name="DataScope")

@app.route("/analyze", methods=["POST"])
def analyze():
    global LAST_RESULTS
    files = request.files.getlist("files")
    if not files or files[0].filename == "":
        flash("Selecione ao menos um arquivo.")
        return redirect(url_for("index"))

    rules = load_rules(RULES_PATH)
    results = []

    tmp_dir = BASE_DIR / "tmp_uploads"
    tmp_dir.mkdir(exist_ok=True)

    for f in files:
        save_path = tmp_dir / f.filename
        f.save(save_path)

        rec = analyze_file(str(save_path))
        sc = score_report(rec, rules)
        rec["heuristics"] = sc

        # pré-serializa o JSON bruto dos metadados para exibição segura no HTML
        rec["meta_raw_pretty"] = safe_pretty_json(rec.get("meta_raw", {}))

        results.append(rec)

    LAST_RESULTS = results
    html = render_html(results)
    return html

@app.route("/export/csv", methods=["GET"])
def export_csv():
    if not LAST_RESULTS:
        flash("Sem resultados para exportar.")
        return redirect(url_for("index"))
    df = _results_to_dataframe(LAST_RESULTS)
    buf = BytesIO()
    df.to_csv(buf, index=False, encoding="utf-8")
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="datascope.csv", mimetype="text/csv")

@app.route("/export/xlsx", methods=["GET"])
def export_xlsx():
    if not LAST_RESULTS:
        flash("Sem resultados para exportar.")
        return redirect(url_for("index"))
    df = _results_to_dataframe(LAST_RESULTS)
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Relatorio")
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="datascope.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

@app.route("/export/pdf", methods=["GET"])
def export_pdf():
    if not LAST_RESULTS:
        flash("Sem resultados para exportar.")
        return redirect(url_for("index"))
    html = render_html(LAST_RESULTS)
    pdf_buf = BytesIO()
    pisa.CreatePDF(html, dest=pdf_buf)
    pdf_buf.seek(0)
    return send_file(pdf_buf, as_attachment=True, download_name="datascope.pdf", mimetype="application/pdf")

def _results_to_dataframe(results: list[dict]) -> pd.DataFrame:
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
    return pd.DataFrame(rows)

if __name__ == "__main__":
    # Rode SEMPRE como módulo para evitar erro de import:
    #   python -m src.webapp
    app.run(host="127.0.0.1", port=5000, debug=True)
