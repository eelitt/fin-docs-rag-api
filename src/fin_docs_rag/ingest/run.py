"""Upload the corpus, embed it, and push the search index."""

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from fin_docs_rag.adapters.search import search_document
from fin_docs_rag.domain.scope import PUBLIC_OWNER
from fin_docs_rag.composition import build_chat, build_ingest
from fin_docs_rag.config import ConfigError, load_env_file, settings_from_env
from fin_docs_rag.domain.chunking import chunk_document
from fin_docs_rag.domain.isin import isins_in
from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.domain.sources import verify_pdf
from fin_docs_rag.ingest.parse_pdf import NoTextLayer, parse_pdf
from fin_docs_rag.ingest.sheet import build_sheet, sheet_bytes, write_grammar_sheet

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "sources" / "manifest.json"
PDFS = ROOT / "data" / "pdfs"
REQUIRED = (
    "id",
    "title",
    "publisher",
    "url",
    "retrieved",
    "license_note",
    "language",
    "kind",
    "file",
    "isins",
)


def upload_search(embedder, search) -> int:
    """Embed the local chunks and upload them. Does not call the chat model or write the sheet."""
    documents = list(iter_local_documents())
    search.create_index()
    total = 0
    for document, _data, chunks, document_isins in documents:
        doc_id = document["id"]
        kind = document["kind"]
        vectors = embedder.embed_many([chunk.text for chunk in chunks])
        search.replace_document(
            doc_id,
            [
                _document(
                    chunk,
                    vector,
                    document,
                    document_isins if kind == "kid" else isins_in(chunk.text),
                    index,
                )
                for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
            ],
        )
        total += len(chunks)
        print(f"indexed {doc_id} {len(chunks)}", file=sys.stderr)
    return total


def index_corpus(blob, embedder, search, chat) -> int:
    documents = list(iter_local_documents())
    kids = [
        (document["id"], document_isins, chunks)
        for document, _data, chunks, document_isins in documents if document["kind"] == "kid"
    ]
    try:
        replacement = sheet_bytes(build_sheet(kids, chat))
    except ValueError as error:
        raise SystemExit(f"sheet extract failed: {error}") from None
    blob.ensure_container()
    search.create_index()
    total = 0
    for document, data, chunks, document_isins in documents:
        doc_id = document["id"]
        kind = document["kind"]
        blob.put(document["file"], data)
        vectors = embedder.embed_many([chunk.text for chunk in chunks])
        search.replace_document(
            doc_id,
            [
                _document(
                    chunk,
                    vector,
                    document,
                    document_isins if kind == "kid" else isins_in(chunk.text),
                    index,
                )
                for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
            ],
        )
        total += len(chunks)
        print(f"indexed {doc_id} {len(chunks)}", file=sys.stderr)
    blob.put("sheet.json", replacement)
    return total


def rewrite_sheet(blob) -> int:
    kids = [
        (document["id"], document_isins, chunks)
        for document, _data, chunks, document_isins in iter_local_documents()
        if document["kind"] == "kid"
    ]
    try:
        updated = write_grammar_sheet(blob, kids)
    except ValueError as error:
        raise SystemExit(f"sheet grammar failed: {error}") from None
    return len(updated["funds"])


def iter_local_documents():
    documents = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for document in documents:
        missing = [field for field in REQUIRED if field not in document]
        if missing:
            raise SystemExit(f"{document.get('id', '?')} is missing {missing}")
        doc_id = document["id"]
        kind = document["kind"]
        if kind not in ("kid", "report"):
            raise SystemExit(f"{doc_id} has unknown kind {kind}")
        path = PDFS / document["file"]
        if not path.is_file() or path.stat().st_size == 0:
            raise SystemExit(f"{doc_id} is missing {path}. Run scripts/download_sources.py first.")
        data = path.read_bytes()
        try:
            verify_pdf(document, data)
            pages = parse_pdf(data)
        except NoTextLayer:
            raise SystemExit(f"{doc_id} has no text layer") from None
        except ValueError as error:
            raise SystemExit(str(error)) from None
        chunks = [
            replace(
                chunk, title=document["title"], source_publisher=document["publisher"],
                source_retrieved=document["retrieved"], source_version=document["sha256"],
            )
            for chunk in chunk_document(doc_id, [(page.number, page.text) for page in pages], kind)
        ]
        document_isins = isins_in("\n".join(page.text for page in pages))
        if kind == "kid" and not document_isins:
            raise SystemExit(f"{doc_id} has no parseable ISIN")
        yield document, data, chunks, document_isins


def _document(chunk: Chunk, vector: list[float], document: dict, isins: list[str], index: int) -> dict:
    row = search_document(
        chunk,
        vector,
        document["title"],
        isins,
        document["language"],
        index,
        PUBLIC_OWNER,
    )
    row.update(
        source_publisher=document["publisher"],
        source_retrieved=document["retrieved"],
        source_version=document["sha256"],
    )
    return row


def main() -> None:
    load_env_file(ROOT / ".env")
    parser = argparse.ArgumentParser(prog="ingest")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("index")
    sub.add_parser("search")
    sub.add_parser("sheet")
    query = sub.add_parser("query")
    query.add_argument("text")
    query.add_argument("--isin", action="append")
    args = parser.parse_args()
    try:
        settings = settings_from_env()
        blob, embedder, search = build_ingest(settings)
    except ConfigError as error:
        raise SystemExit(str(error)) from None
    if args.command == "sheet":
        count = rewrite_sheet(blob)
        print(f"sheet {count} rows")
        return
    if args.command == "search":
        count = upload_search(embedder, search)
        print(f"indexed {count} chunks")
        return
    if args.command == "index":
        try:
            chat = build_chat(settings)
        except ConfigError as error:
            raise SystemExit(str(error)) from None
        count = index_corpus(blob, embedder, search, chat)
        print(f"indexed {count} chunks")
        return
    hits = search.hybrid(args.text, embedder.embed(args.text), args.isin)
    for hit in hits:
        print(f"{hit.id}\n{hit.text}\n")


if __name__ == "__main__":
    main()
