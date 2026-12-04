"""Bandit static analysis service for Python security vulnerability checks."""

import json
import logging
import subprocess
import sys

from app.schemas.review import IssueSeverity
from app.schemas.static_analysis import StaticFinding
from app.services.temp_file import temporary_python_file

logger = logging.getLogger(__name__)

_BANDIT_SEVERITY_MAP: dict[str, IssueSeverity] = {
    "HIGH": IssueSeverity.HIGH,
    "MEDIUM": IssueSeverity.MEDIUM,
    "LOW": IssueSeverity.LOW,
}
_CRITICAL_TEST_IDS = {"B102", "B307", "B602", "B605"}


class BanditAnalyzer:
    """Runs Bandit in an isolated subprocess without executing submitted code."""

    def __init__(self, timeout_seconds: float = 15.0) -> None:
        self._timeout_seconds = timeout_seconds

    def analyze(
        self, code: str, filename: str | None = None
    ) -> list[StaticFinding]:
        """Scan Python source code with Bandit and return normalized findings."""
        if not code.strip():
            return []

        with temporary_python_file(code, filename) as temp_path:
            cmd = [
                sys.executable,
                "-m",
                "bandit",
                "-f",
                "json",
                "-q",
                str(temp_path),
            ]
            try:
                completed = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=self._timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                logger.warning("Bandit timed out after %.1fs", self._timeout_seconds)
                return []
            except OSError as exc:
                logger.error("Failed to launch Bandit: %s", exc)
                return []

        raw_stdout = (completed.stdout or "").strip()
        if not raw_stdout:
            return []

        try:
            payload = json.loads(raw_stdout)
        except json.JSONDecodeError as exc:
            logger.warning("Bandit returned non-JSON output: %s", exc)
            return []

        if not isinstance(payload, dict):
            return []

        results = payload.get("results") or []
        if not isinstance(results, list):
            return []

        findings: list[StaticFinding] = []
        for item in results:
            if not isinstance(item, dict):
                continue
            test_id = str(item.get("test_id") or "BANDIT")
            raw_sev = str(item.get("issue_severity") or "LOW").upper()
            raw_conf = str(item.get("issue_confidence") or "MEDIUM").upper()
            line_raw = item.get("line_number")
            line_number = line_raw if isinstance(line_raw, int) and line_raw >= 1 else None
            description = str(item.get("issue_text") or item.get("test_name") or "Security issue").strip()

            severity = _BANDIT_SEVERITY_MAP.get(raw_sev, IssueSeverity.LOW)
            if raw_sev == "HIGH" and raw_conf == "HIGH" and test_id in _CRITICAL_TEST_IDS:
                severity = IssueSeverity.CRITICAL

            findings.append(
                StaticFinding(
                    tool="bandit",
                    category="Security",
                    severity=severity,
                    line_number=line_number,
                    error_code=test_id,
                    description=description,
                )
            )
        return findings
