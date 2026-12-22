import json
import os
import subprocess
import sys

from fin_docs_rag.ingest.parse_pdf import NoTextLayer, PdfPage, parse_pdf

MAX_PDF_BYTES = 15 * 1024 * 1024
MAX_UPLOAD_CHUNKS = 1000
_MAX_PAGES = 100
_MAX_CHARACTERS = 500_000
_MAX_SECONDS = 20
_MAX_MEMORY = 512 * 1024 * 1024


def upload_error(data: bytes) -> str | None:
    if len(data) > MAX_PDF_BYTES:
        return "too_large"
    if not data.startswith(b"%PDF"):
        return "not_pdf"
    return None


def parse_upload(data: bytes, on_page=None) -> list[PdfPage]:
    if upload_error(data):
        raise ValueError("The upload is not a supported PDF.")
    try:
        process = subprocess.run(
            [sys.executable, "-m", "fin_docs_rag.ingest.upload_pdf"],
            input=data, capture_output=True, timeout=_MAX_SECONDS, check=False,
            env={name: os.environ[name] for name in ("PYTHONPATH", "SystemRoot") if name in os.environ},
        )
    except subprocess.TimeoutExpired:
        raise ValueError("The PDF took too long to parse.") from None
    if process.returncode:
        raise ValueError("The PDF is damaged or exceeded the parsing limits.")
    response = json.loads(process.stdout)
    if response.get("no_text"):
        raise NoTextLayer()
    if "error" in response:
        raise ValueError(response["error"])
    if on_page is not None:
        on_page(1, 1)
    return [PdfPage(*page) for page in response["pages"]]


def _main() -> None:
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (_MAX_MEMORY, _MAX_MEMORY))
        resource.setrlimit(resource.RLIMIT_CPU, (_MAX_SECONDS, _MAX_SECONDS))
    data = sys.stdin.buffer.read(MAX_PDF_BYTES + 1)
    if upload_error(data):
        print(json.dumps({"error": "The upload is not a supported PDF."}))
        return
    try:
        pages = parse_pdf(data, max_pages=_MAX_PAGES, max_chars=_MAX_CHARACTERS)
    except NoTextLayer:
        print(json.dumps({"no_text": True}))
    except ValueError as error:
        print(json.dumps({"error": str(error)}))
    else:
        print(json.dumps({"pages": [(page.number, page.text) for page in pages]}))


if __name__ == "__main__":
    _main()
