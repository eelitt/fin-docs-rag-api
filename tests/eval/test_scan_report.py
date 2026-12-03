import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "scan_report.py"


def _report(path: Path, vulnerabilities: list[dict]) -> None:
    path.write_text(
        json.dumps({"Results": [{"Vulnerabilities": vulnerabilities}]}),
        encoding="utf-8",
    )


def _run(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(path)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_a_critical_finding_fails_and_every_finding_is_printed(tmp_path):
    path = tmp_path / "report.json"
    _report(
        path,
        [
            {
                "Severity": "HIGH",
                "VulnerabilityID": "CVE-2026-1",
                "PkgName": "left",
                "InstalledVersion": "1",
                "Title": "a high finding",
            },
            {
                "Severity": "CRITICAL",
                "VulnerabilityID": "CVE-2026-2",
                "PkgName": "right",
                "InstalledVersion": "2",
                "Title": "a critical finding",
            },
        ],
    )
    result = _run(path)
    assert result.returncode == 1
    assert "HIGH CVE-2026-1 left 1 a high finding" in result.stdout
    assert "CRITICAL CVE-2026-2 right 2 a critical finding" in result.stdout


def test_a_report_without_a_critical_finding_exits_zero(tmp_path):
    path = tmp_path / "report.json"
    _report(
        path,
        [
            {
                "Severity": "HIGH",
                "VulnerabilityID": "CVE-2026-1",
                "PkgName": "left",
                "InstalledVersion": "1",
                "Title": "a high finding",
            }
        ],
    )
    result = _run(path)
    assert result.returncode == 0
    assert "CVE-2026-1" in result.stdout


def test_an_empty_report_exits_zero(tmp_path):
    path = tmp_path / "report.json"
    path.write_text(json.dumps({"Results": []}), encoding="utf-8")
    result = _run(path)
    assert result.returncode == 0
    assert result.stdout.strip() == "no findings"
