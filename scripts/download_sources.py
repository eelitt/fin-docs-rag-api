"""Download the public PDFs listed in sources/manifest.json."""

import json
import urllib.request
from pathlib import Path
from tempfile import NamedTemporaryFile

from fin_docs_rag.domain.sources import verify_pdf

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "sources" / "manifest.json"
DESTINATION = ROOT / "data" / "pdfs"
REQUIRED = ("id", "title", "publisher", "url", "retrieved", "license_note", "language", "kind", "file", "isins")


def main() -> None:
    documents = json.loads(MANIFEST.read_text(encoding="utf-8"))
    DESTINATION.mkdir(parents=True, exist_ok=True)
    for document in documents:
        missing = [field for field in REQUIRED if field not in document]
        if missing:
            raise SystemExit(f"{document.get('id', '?')} is missing {missing}")
        path = DESTINATION / document["file"]
        if path.is_file():
            _verify(document, path.read_bytes())
            print(f"keep {path.name}")
            continue
        request = urllib.request.Request(document["url"], headers={"User-Agent": "fin-docs-rag"})
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read()
        _verify(document, data)
        with NamedTemporaryFile(dir=path.parent, delete=False) as pending:
            temporary = Path(pending.name)
            try:
                pending.write(data)
                pending.close()
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
        print(f"saved {path.name} ({len(data)} bytes)")


def _verify(document: dict, data: bytes) -> None:
    try:
        verify_pdf(document, data)
    except ValueError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
