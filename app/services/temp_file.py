"""Safe temporary file helper for static analysis tools."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import tempfile


@contextmanager
def temporary_python_file(code: str, filename: str | None = None) -> Iterator[Path]:
    """Write Python source code to an isolated temp file and always clean it up."""
    safe_name = "snippet.py"
    if filename:
        candidate = Path(filename).name
        if candidate.endswith(".py") and candidate not in {".", ".."}:
            safe_name = candidate

    with tempfile.TemporaryDirectory(prefix="codereviewer_") as tmp_dir:
        file_path = Path(tmp_dir) / safe_name
        file_path.write_text(code, encoding="utf-8")
        yield file_path
