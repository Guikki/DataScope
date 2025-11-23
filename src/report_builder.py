from jinja2 import Environment, FileSystemLoader, select_autoescape
from pathlib import Path

def render_html(results: list[dict]) -> str:
    base = Path(__file__).resolve().parent
    env = Environment(
        loader=FileSystemLoader(str(base / "templates")),
        autoescape=select_autoescape()
    )
    tpl = env.get_template("report.html")
    return tpl.render(results=results, app_name="DataScope")
