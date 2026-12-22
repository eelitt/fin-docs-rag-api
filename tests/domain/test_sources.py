import io
import json
from hashlib import sha256
from pathlib import Path
from runpy import run_path

import pytest

def test_downloader_refuses_changed_downloads_and_cache_until_the_source_version_is_approved(tmp_path, monkeypatch):
    script = Path(__file__).resolve().parents[2] / "scripts" / "download_sources.py"
    main = run_path(str(script))["main"]
    source = {
        "id": "public-sample", "title": "Sample", "publisher": "Example", "url": "https://example.test/sample",
        "retrieved": "2026-12-21", "license_note": "Synthetic", "language": "en", "kind": "kid",
        "file": "sample.pdf", "isins": ["FI0008804729"], "sha256": sha256(b"%PDF original").hexdigest(),
    }
    manifest = tmp_path / "manifest.json"
    destination = tmp_path / "pdfs"
    changed = b"%PDF new version"
    manifest.write_text(json.dumps([source]), encoding="utf-8")
    monkeypatch.setitem(main.__globals__, "MANIFEST", manifest)
    monkeypatch.setitem(main.__globals__, "DESTINATION", destination)
    monkeypatch.setattr("urllib.request.urlopen", lambda *_args, **_kwargs: io.BytesIO(changed))

    with pytest.raises(SystemExit, match="differs"):
        main()
    cached = destination / source["file"]
    assert not cached.exists()
    cached.write_bytes(changed)
    with pytest.raises(SystemExit, match="differs"):
        main()

    source["sha256"] = sha256(changed).hexdigest()
    manifest.write_text(json.dumps([source]), encoding="utf-8")
    main()
    cached.unlink()
    main()
    assert cached.read_bytes() == changed
