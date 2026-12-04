#!/usr/bin/env python3
from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import psycopg

from obsidian_bridge.config import JST, UTC, LablogConfig, load_lablog_config
from obsidian_bridge.daily_note import (
    LABLOG_HEADING,
    LABLOG_HEADING_PATTERN,
    build_new_daily_note,
    daily_note_lock,
    daily_note_path,
    replace_section,
)
from obsidian_bridge.nextcloud import fix_nextcloud_owner, scan_nextcloud

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AttendanceRecord:
    day: date
    check_in_at: datetime | None
    check_in_note: str | None
    check_out_at: datetime | None
    check_out_note: str | None
    stay_minutes: int


def sanitize_postgres_url(url: str) -> str:
    """Remove Prisma-specific ?schema= query parameter for psycopg."""
    parsed = urlparse(url)
    if not parsed.query:
        return url
    filtered_query = [
        (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if k != "schema"
    ]
    return urlunparse(parsed._replace(query=urlencode(filtered_query)))


def fetch_attendance_records(
    database_url: str,
    since_date: date | None = None,
) -> list[AttendanceRecord]:
    """Fetch attendance records from lab-dashboard's PostgreSQL database."""
    clean_url = sanitize_postgres_url(database_url)

    with psycopg.connect(clean_url) as connection:
        with connection.cursor() as cursor:
            if since_date is not None:
                query = """
                    SELECT date, "checkInAt", "checkInNote", "checkOutAt", "checkOutNote", "stayMinutes"
                    FROM "Attendance"
                    WHERE date >= %s
                    ORDER BY date
                """
                cursor.execute(query, (since_date,))
            else:
                query = """
                    SELECT date, "checkInAt", "checkInNote", "checkOutAt", "checkOutNote", "stayMinutes"
                    FROM "Attendance"
                    ORDER BY date
                """
                cursor.execute(query)

            return [
                AttendanceRecord(
                    day=row[0],
                    check_in_at=row[1],
                    check_in_note=row[2],
                    check_out_at=row[3],
                    check_out_note=row[4],
                    stay_minutes=row[5],
                )
                for row in cursor.fetchall()
            ]


def format_time(value: datetime) -> str:
    """Format timestamps in Japan Standard Time."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(JST).strftime("%H:%M")


def format_laboratory_log(record: AttendanceRecord) -> str:
    """Render one attendance record as a concise Markdown block."""
    lines: list[str] = []
    for label, value, note in (
        ("出勤", record.check_in_at, record.check_in_note),
        ("退勤", record.check_out_at, record.check_out_note),
    ):
        cleaned_note = " ".join(note.split()) if note else ""
        if value is None and not cleaned_note:
            continue

        line = f"- **{label}**"
        if value is not None:
            line += f" {format_time(value)}"
        if cleaned_note:
            line += f" — {cleaned_note}"
        lines.append(line)

    if record.check_in_at and record.check_out_at:
        hours, minutes = divmod(max(record.stay_minutes, 0), 60)
        lines.append(f"- **滞在時間** {hours}時間{minutes:02d}分")
    elif record.check_in_at:
        lines.append("- **滞在時間** 計測中")

    return "\n".join(lines) if lines else "- 出退勤記録なし"


def replace_laboratory_log_section(text: str, new_body: str) -> str:
    return replace_section(
        text,
        heading_pattern=LABLOG_HEADING_PATTERN,
        default_heading=LABLOG_HEADING,
        new_body=new_body,
    )


def sync(
    config: LablogConfig | None = None,
    *,
    dry_run: bool = False,
    env_file: Path | None = None,
    today: date | None = None,
) -> int:
    """Sync lab-dashboard attendance logs into Obsidian daily notes."""
    cfg = config or load_lablog_config(env_file)

    base_today = today or datetime.now(JST).date()
    since_date = (base_today - timedelta(days=cfg.days_back)) if cfg.days_back > 0 else None
    records = fetch_attendance_records(cfg.database_url, since_date=since_date)
    updated_count = 0

    with daily_note_lock(cfg.vault.daily_dir):
        for record in records:
            note_path = daily_note_path(cfg.vault.daily_dir, record.day)
            if note_path.exists():
                text = note_path.read_text(encoding="utf-8")
            else:
                text = build_new_daily_note(record.day, cfg.vault.daily_template_path)

            updated_text = replace_laboratory_log_section(text, format_laboratory_log(record))
            if updated_text == text:
                continue

            if not dry_run:
                note_path.parent.mkdir(parents=True, exist_ok=True)
                note_path.write_text(updated_text, encoding="utf-8")
            updated_count += 1
            logger.info("[Updated] %s/%s", note_path.parent.name, note_path.name)

    if updated_count > 0:
        fix_nextcloud_owner(cfg.vault.daily_dir, cfg.vault.nextcloud, recursive=True, dry_run=dry_run)
        scan_nextcloud(
            cfg.vault.nextcloud,
            delay_seconds=cfg.scan_delay_seconds,
            dry_run=dry_run,
        )

    logger.info("Lab log sync finished (%d note(s) updated)", updated_count)
    return updated_count


def main(argv: Sequence[str] | None = None) -> int:
    from obsidian_bridge.cli import run_single_target

    return run_single_target("lablog", argv)


if __name__ == "__main__":
    raise SystemExit(main())
