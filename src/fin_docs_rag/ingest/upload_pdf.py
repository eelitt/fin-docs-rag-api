import pymupdf

MAX_PDF_BYTES = 15 * 1024 * 1024


def upload_error(data: bytes) -> str | None:
    if len(data) > MAX_PDF_BYTES:
        return "too_large"
    if not data.startswith(b"%PDF"):
        return "not_pdf"
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except (pymupdf.FileDataError, pymupdf.EmptyFileError):
        return "corrupt"
    if document.needs_pass:
        document.close()
        return "password_protected"
    document.close()
    return None
