import re
from hashlib import sha256

_DIGEST = re.compile(r"[0-9a-f]{64}")


def verify_pdf(document: dict, data: bytes) -> None:
    expected = document.get("sha256")
    if not isinstance(expected, str) or not _DIGEST.fullmatch(expected):
        raise ValueError(f"{document['id']} needs an approved SHA-256 digest")
    if not data.startswith(b"%PDF"):
        raise ValueError(f"{document['id']} is not a PDF")
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"{document['id']} differs from the manifest version")
