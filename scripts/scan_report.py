"""Print a Trivy report. Exit 1 when any finding is critical."""

import json
import sys
from pathlib import Path


def main() -> None:
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    findings = 0
    critical = False
    for result in report.get("Results") or []:
        for vuln in result.get("Vulnerabilities") or []:
            findings += 1
            severity = str(vuln.get("Severity", ""))
            print(
                f"{severity} {vuln.get('VulnerabilityID', '')} "
                f"{vuln.get('PkgName', '')} {vuln.get('InstalledVersion', '')} "
                f"{vuln.get('Title', '')}"
            )
            if severity == "CRITICAL":
                critical = True
    if findings == 0:
        print("no findings")
    if critical:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
