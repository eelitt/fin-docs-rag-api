from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

_PAGE = """<!doctype html>
<meta charset="utf-8">
<title>fin-docs-rag</title>
<p>Research aid over public fund documents. Not investment advice, and not a product of any bank or fund company.</p>
<p>Upload a public or synthetic PDF.</p>
<p>The fact sheet page is not here yet.</p>
"""


def built_page() -> Path | None:
    page = Path(__file__).resolve().parents[3] / "frontend" / "dist"
    if (page / "index.html").is_file():
        return page
    return None


def register_page(app: FastAPI, page: Path | None) -> None:
    if isinstance(page, Path) and (page / "index.html").is_file():
        index = page / "index.html"

        @app.get("/")
        def home() -> FileResponse:
            return FileResponse(index)

        assets = page / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")
        return

    @app.get("/")
    def home() -> HTMLResponse:
        return HTMLResponse(_PAGE)
