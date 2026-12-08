"""Pylint static analysis service for Python code quality checks."""

import json
import logging
import subprocess
import sys

from app.schemas.review import IssueSeverity
from app.schemas.static_analysis import StaticFinding
from app.services.temp_file import temporary_python_file

logger = logging.getLogger(__name__)

_PYLINT_SEVERITY_MAP: dict[str, IssueSeverity] = {
    "fatal": IssueSeverity.CRITICAL,
    "error": IssueSeverity.HIGH,
    "warning": IssueSeverity.MEDIUM,
    "refactor": IssueSeverity.LOW,
    "convention": IssueSeverity.LOW,
    "info": IssueSeverity.LOW,
}


class PylintAnalyzer:
    """Runs Pylint in an isolated subprocess without executing submitted code."""

    def __init__(self, timeout_seconds: float = 15.0) -> None:
        self._timeout_seconds = timeout_seconds

    def analyze(
        self, code: str, filename: str | None = None
    ) -> list[StaticFinding]:
        """Analyze Python source code with Pylint and return normalized findings."""
        findings, _ = self.analyze_with_status(code, filename)
        return findings

    def analyze_with_status(
        self, code: str, filename: str | None = None
    ) -> tuple[list[StaticFinding], str | None]:
        """Return findings plus a reason when Pylint could not complete."""
        if not code.strip():
            return [], None

        with temporary_python_file(code, filename) as temp_path:
            cmd = [
                sys.executable,
                "-m",
                "pylint",
                "--output-format=json",
                "--score=n",
                "--persistent=n",
                "--disable=C,R,E0401,E0611,W0511,W0613,W0718,W1203,W1514",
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
                logger.warning("Pylint timed out after %.1fs", self._timeout_seconds)
                return [], f"Pylint timed out after {self._timeout_seconds:.1f}s."
            except OSError as exc:
                logger.error("Failed to launch Pylint: %s", exc)
                return [], f"Pylint could not start: {exc.__class__.__name__}."

        raw_stdout = (completed.stdout or "").strip()
        if not raw_stdout:
            return [], "Pylint returned no output."

        try:
            messages = json.loads(raw_stdout)
        except json.JSONDecodeError as exc:
            logger.warning("Pylint returned non-JSON output: %s", exc)
            return [], "Pylint returned malformed JSON."

        if not isinstance(messages, list):
            return [], "Pylint returned an unexpected response shape."

        findings: list[StaticFinding] = []
        for item in messages:
            if not isinstance(item, dict):
                continue
            msg_id = str(item.get("message-id") or "PYLINT")
            msg_type = str(item.get("type") or "warning").lower()
            symbol = str(item.get("symbol") or "")
            line_raw = item.get("line")
            line_number = line_raw if isinstance(line_raw, int) and line_raw >= 1 else None
            description = str(item.get("message") or symbol or "Pylint issue").strip()

            category = self._map_category(msg_id, msg_type, symbol)
            severity = _PYLINT_SEVERITY_MAP.get(msg_type, IssueSeverity.LOW)

            findings.append(
                StaticFinding(
                    tool="pylint",
                    category=category,
                    severity=severity,
                    line_number=line_number,
                    error_code=msg_id,
                    description=description,
                )
            )
        return findings, None

    @staticmethod
    def _map_category(msg_id: str, msg_type: str, symbol: str) -> str:
        """Map Pylint message metadata to a clear issue category."""
        if msg_id == "E0001" or symbol == "syntax-error":
            return "Syntax Error"
        if symbol == "unused-import" or msg_id == "W0611":
            return "Unused Import"
        if symbol == "unused-variable" or msg_id == "W0612":
            return "Unused Variable"
        if symbol in {"eval-used", "exec-used"} or msg_id in {"W0123", "W0122"}:
            return "Security"
        if msg_type in {"fatal", "error"}:
            return "Runtime Error"
        if msg_type == "convention":
            return "Readability"
        return "Code Quality"
