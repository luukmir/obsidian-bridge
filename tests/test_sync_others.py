from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from obsidian_bridge.config import (
    DocxConfig,
    GcalConfig,
    LablogConfig,
    NextcloudConfig,
    VaultConfig,
)
from obsidian_bridge.sync_docx import sync as sync_docx
from obsidian_bridge.sync_gcal import (
    CalendarEventItem,
    fetch_events_by_date,
    format_calendar_block,
    sync as sync_gcal,
)
from obsidian_bridge.sync_lablog import (
    AttendanceRecord,
    format_laboratory_log,
    sanitize_postgres_url,
    sync as sync_lablog,
)


def _make_vault(tmp_path: Path) -> VaultConfig:
    return VaultConfig(
        obsidian_root=tmp_path / "vault",
        nextcloud=NextcloudConfig(container="nc", scan_path="/ruk3k/files/03.Obsidian"),
    )


def test_gcal_fetch_handles_all_day_without_dtend_and_timed_events() -> None:
    ics = (
        b"BEGIN:VCALENDAR\r\n"
        b"VERSION:2.0\r\n"
        b"PRODID:-//test//EN\r\n"
        b"BEGIN:VEVENT\r\n"
        b"UID:allday-no-end\r\n"
        b"DTSTART;VALUE=DATE:20261205\r\n"
        b"SUMMARY:Conference Day\r\n"
        b"END:VEVENT\r\n"
        b"BEGIN:VEVENT\r\n"
        b"UID:timed-utc\r\n"
        b"DTSTART:20261205T010000Z\r\n"
        b"DTEND:20261205T023000Z\r\n"
        b"SUMMARY:Standup\r\n"
        b"LOCATION:Room A\r\n"
        b"END:VEVENT\r\n"
        b"END:VCALENDAR\r\n"
    )
    fake_resp = SimpleNamespace(content=ics, raise_for_status=lambda: None)

    with patch("obsidian_bridge.sync_gcal.requests.get", return_value=fake_resp):
        events = fetch_events_by_date(
            ("https://example.com/cal.ics",),
            date(2026, 12, 4),
            date(2026, 12, 6),
        )

    day_events = events[date(2026, 12, 5)]
    assert day_events == [
        CalendarEventItem(True, "00:00", "終日", "Conference Day", ""),
        CalendarEventItem(False, "10:00", "10:00 - 11:30", "Standup", "Room A"),
    ]
    rendered = format_calendar_block(day_events)
    assert "- **終日** Conference Day" in rendered
    assert "- **10:00 - 11:30** Standup（📍 Room A）" in rendered


def test_sync_gcal_updates_daily_note_and_skips_empty_future(tmp_path: Path) -> None:
    vault = _make_vault(tmp_path)
    cfg = GcalConfig(
        vault=vault,
        sources=("https://example.com/cal.ics",),
        days_back=0,
        days_ahead=1,
    )
    events = {
        date(2026, 12, 5): [CalendarEventItem(False, "09:00", "09:00 - 10:00", "Sync", "")],
    }

    with (
        patch("obsidian_bridge.sync_gcal.fetch_events_by_date", return_value=events),
        patch("obsidian_bridge.sync_gcal.fix_nextcloud_owner") as mock_chown,
        patch("obsidian_bridge.sync_gcal.scan_nextcloud") as mock_scan,
    ):
        updated = sync_gcal(cfg, today=date(2026, 12, 5))

    assert updated == 1
    note = vault.daily_dir / "2026" / "2026-12-05.md"
    assert note.exists()
    assert "- **09:00 - 10:00** Sync" in note.read_text(encoding="utf-8")
    assert not (vault.daily_dir / "2026" / "2026-12-06.md").exists()
    mock_chown.assert_called_once()
    mock_scan.assert_called_once()


def test_lablog_sanitize_url_and_format() -> None:
    assert (
        sanitize_postgres_url("postgresql://u:p@host:5432/db?schema=public&sslmode=require")
        == "postgresql://u:p@host:5432/db?sslmode=require"
    )
    rec = AttendanceRecord(
        day=date(2026, 12, 5),
        check_in_at=datetime(2026, 12, 5, 0, 30, tzinfo=timezone.utc),
        check_in_note="  morning\nstart ",
        check_out_at=datetime(2026, 12, 5, 9, 15, tzinfo=timezone.utc),
        check_out_note=None,
        stay_minutes=525,
    )
    block = format_laboratory_log(rec)
    assert block == "- **出勤** 09:30 — morning start\n- **退勤** 18:15\n- **滞在時間** 8時間45分"


def test_sync_lablog_writes_section(tmp_path: Path) -> None:
    vault = _make_vault(tmp_path)
    cfg = LablogConfig(
        vault=vault,
        database_url="postgresql://u:p@localhost/db",
        days_back=0,
        scan_delay_seconds=0.0,
    )
    records = [
        AttendanceRecord(
            day=date(2026, 12, 5),
            check_in_at=datetime(2026, 12, 5, 1, 0, tzinfo=timezone.utc),
            check_in_note=None,
            check_out_at=None,
            check_out_note=None,
            stay_minutes=0,
        )
    ]

    with (
        patch("obsidian_bridge.sync_lablog.fetch_attendance_records", return_value=records),
        patch("obsidian_bridge.sync_lablog.fix_nextcloud_owner") as mock_chown,
        patch("obsidian_bridge.sync_lablog.scan_nextcloud") as mock_scan,
    ):
        updated = sync_lablog(cfg, today=date(2026, 12, 5))

    assert updated == 1
    content = (vault.daily_dir / "2026" / "2026-12-05.md").read_text(encoding="utf-8")
    assert "## 🧪 Laboratory Log\n- **出勤** 10:00\n- **滞在時間** 計測中" in content
    mock_chown.assert_called_once()
    mock_scan.assert_called_once()


def test_sync_docx_converts_and_skips_temp_and_uptodate(tmp_path: Path) -> None:
    vault = _make_vault(tmp_path)
    src_dir = tmp_path / "02.rawdata" / "docx"
    dst_dir = vault.obsidian_root / "03_research" / "work"
    (src_dir / "sub").mkdir(parents=True)
    (src_dir / "sub" / "report.docx").write_bytes(b"dummy")
    (src_dir / "sub" / "~$lock.docx").write_bytes(b"temp")

    cfg = DocxConfig(vault=vault, src_dir=src_dir, dst_dir=dst_dir)

    class FakeConverter:
        def convert(self, path: str) -> SimpleNamespace:
            return SimpleNamespace(text_content="# Converted Body\n")

    with (
        patch("obsidian_bridge.sync_docx.MarkItDown", return_value=FakeConverter()),
        patch("obsidian_bridge.sync_docx.fix_nextcloud_owner") as mock_chown,
        patch("obsidian_bridge.sync_docx.scan_nextcloud") as mock_scan,
    ):
        first = sync_docx(cfg)
        second = sync_docx(cfg)

    assert first == 1
    assert second == 0
    out_md = dst_dir / "sub" / "report.md"
    assert out_md.exists()
    assert out_md.read_text(encoding="utf-8") == (
        '---\nsource_docx: "sub/report.docx"\n---\n\n# Converted Body\n'
    )
    assert not (dst_dir / "sub" / "~$lock.md").exists()
    mock_chown.assert_called_once()
    mock_scan.assert_called_once_with(
        vault.nextcloud,
        subpath="03_research/work",
        dry_run=False,
    )
