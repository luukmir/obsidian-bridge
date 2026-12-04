from __future__ import annotations

import fcntl
import hashlib
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path

SCHEDULE_HEADING = "## 📅 Schedule"
SCHEDULE_HEADING_PATTERN = r"## (?:📅|🗓️?)[ \t]+Schedule"

LABLOG_HEADING = "## 🧪 Laboratory Log"
LABLOG_HEADING_PATTERN = r"## 🧪 Laboratory Log"


def daily_note_path(daily_dir: Path, target_date: date) -> Path:
    """Return the expected path for a daily note under daily_dir/YYYY/YYYY-MM-DD.md."""
    return daily_dir / target_date.strftime("%Y") / f"{target_date:%Y-%m-%d}.md"


def build_new_daily_note(target_date: date, template_path: Path) -> str:
    """Create a new daily note from the configured template or a fallback structure."""
    date_str = f"{target_date:%Y-%m-%d}"
    if template_path.exists():
        content = template_path.read_text(encoding="utf-8")
        return content.replace("{{date}}", date_str).replace("{{title}}", date_str)

    return (
        f"---\ndate: {date_str}\ntags: [daily]\n---\n\n"
        f"# {date_str}\n\n"
        f"{SCHEDULE_HEADING}\n\n"
        f"## ✅️ ToDo\n\n"
        f"## 📒 Comment\n\n"
        f"{LABLOG_HEADING}\n"
    )


def replace_section(
    text: str,
    *,
    heading_pattern: str,
    default_heading: str,
    new_body: str,
) -> str:
    """Replace the content under a level-2 heading until the next level-2 heading or EOF."""
    pattern = re.compile(
        rf"(^{heading_pattern}[ \t]*(?:\r?\n|$))(.*?)(?=^## |\Z)",
        flags=re.MULTILINE | re.DOTALL,
    )
    if pattern.search(text):
        def _replacement(match: re.Match[str]) -> str:
            heading_line = match.group(1)
            if not heading_line.endswith("\n"):
                heading_line += "\n"
            return f"{heading_line}{new_body}\n\n"

        return pattern.sub(_replacement, text, count=1)

    prefix = text.rstrip()
    if not prefix:
        return f"{default_heading}\n{new_body}\n"
    return f"{prefix}\n\n{default_heading}\n{new_body}\n"


@contextmanager
def daily_note_lock(daily_dir: Path) -> Iterator[None]:
    """Serialize concurrent writers targeting the same daily notes directory.

    The lock file is placed in the system temp directory rather than inside the
    Obsidian vault so it is never synced by Nextcloud or Obsidian.
    """
    digest = hashlib.sha256(str(daily_dir.resolve()).encode("utf-8")).hexdigest()[:16]
    lock_path = Path(tempfile.gettempdir()) / f"obsidian-bridge-daily-{digest}.lock"
    with lock_path.open("a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
