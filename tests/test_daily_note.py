from __future__ import annotations

from datetime import date
from pathlib import Path

from obsidian_bridge.daily_note import (
    LABLOG_HEADING,
    LABLOG_HEADING_PATTERN,
    SCHEDULE_HEADING,
    SCHEDULE_HEADING_PATTERN,
    build_new_daily_note,
    daily_note_lock,
    daily_note_path,
    replace_section,
)


def test_daily_note_path(tmp_path: Path) -> None:
    assert daily_note_path(tmp_path, date(2026, 12, 5)) == tmp_path / "2026" / "2026-12-05.md"


def test_build_new_daily_note_from_template(tmp_path: Path) -> None:
    tpl = tmp_path / "daily.md"
    tpl.write_text("# {{title}}\ndate: {{date}}\n", encoding="utf-8")
    result = build_new_daily_note(date(2026, 5, 1), tpl)
    assert result == "# 2026-05-01\ndate: 2026-05-01\n"


def test_build_new_daily_note_fallback(tmp_path: Path) -> None:
    result = build_new_daily_note(date(2026, 5, 1), tmp_path / "missing.md")
    assert "# 2026-05-01" in result
    assert SCHEDULE_HEADING in result
    assert LABLOG_HEADING in result


def test_replace_section_updates_only_target_section() -> None:
    original = (
        "# 2026-12-05\n\n"
        "## 🗓️ Schedule\n- old event\n\n"
        "## ✅️ ToDo\n- keep me\n"
    )
    updated = replace_section(
        original,
        heading_pattern=SCHEDULE_HEADING_PATTERN,
        default_heading=SCHEDULE_HEADING,
        new_body="- **10:00 - 11:00** Meeting",
    )
    assert "- **10:00 - 11:00** Meeting" in updated
    assert "- old event" not in updated
    assert "## ✅️ ToDo\n- keep me\n" in updated


def test_replace_section_appends_when_missing() -> None:
    original = "# 2026-12-05\n\n## ✅️ ToDo\n- task\n"
    updated = replace_section(
        original,
        heading_pattern=LABLOG_HEADING_PATTERN,
        default_heading=LABLOG_HEADING,
        new_body="- **出勤** 09:30",
    )
    assert updated.endswith("## 🧪 Laboratory Log\n- **出勤** 09:30\n")


def test_daily_note_lock_does_not_create_files_in_vault(tmp_path: Path) -> None:
    daily_dir = tmp_path / "04_daily"
    daily_dir.mkdir()
    with daily_note_lock(daily_dir):
        pass
    assert list(daily_dir.iterdir()) == []
