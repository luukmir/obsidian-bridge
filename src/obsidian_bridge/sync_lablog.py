#!/usr/bin/env python3
import os
import re
import subprocess
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import psycopg
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
JST = timezone(timedelta(hours=9))
UTC = timezone.utc
HEADING = "## 🧪 Laboratory Log"

# 直近何日分を同期対象にするか（0 を指定すると全期間のレコードを同期）
DAYS_BACK = 0


@dataclass(frozen=True)
class AttendanceRecord:
    day: date
    check_in_at: datetime | None
    check_in_note: str | None
    check_out_at: datetime | None
    check_out_note: str | None
    stay_minutes: int


def sanitize_postgres_url(url: str) -> str:
    """Prisma固有の ?schema=public パラメータを psycopg 用に除去する"""
    parsed = urlparse(url)
    if not parsed.query:
        return url
    filtered_query = [
        (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if k != "schema"
    ]
    return urlunparse(parsed._replace(query=urlencode(filtered_query)))


def fetch_attendance_records(database_url: str, since_date: date | None = None) -> list[AttendanceRecord]:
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
    """Format Prisma timestamps as Japan local time."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(JST).strftime("%H:%M")


def format_laboratory_log(record: AttendanceRecord) -> str:
    """Render one attendance record as a concise Markdown block."""
    lines = []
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
    """Replace only the Laboratory Log section, or append it if missing."""
    pattern = re.compile(
        r"(^## 🧪 Laboratory Log[ \t]*(?:\r?\n|$))(.*?)(?=^## |\Z)",
        flags=re.MULTILINE | re.DOTALL,
    )
    if pattern.search(text):
        return pattern.sub(lambda match: f"{match.group(1)}{new_body}\n\n", text, count=1)
    return text.rstrip() + f"\n\n{HEADING}\n{new_body}\n"


def build_new_daily_note(target_date: date, template_path: Path) -> str:
    """Create a note from the configured daily template."""
    date_str = target_date.strftime("%Y-%m-%d")
    if template_path.exists():
        content = template_path.read_text(encoding="utf-8")
        return content.replace("{{date}}", date_str).replace("{{title}}", date_str)

    return (
        f"---\ndate: {date_str}\ntags: [daily]\n---\n\n"
        f"# {date_str}\n\n## 📅 Schedule\n\n## ✅️ ToDo\n\n"
        f"## 📒 Comment\n\n{HEADING}\n"
    )


def sync() -> None:
    load_dotenv(REPO_ROOT / ".env")
    obsidian_root = Path(os.environ["OBSIDIAN_ROOT"])
    database_url = os.getenv("LAB_DASHBOARD_DATABASE_URL")
    if not database_url:
        raise RuntimeError("LAB_DASHBOARD_DATABASE_URL is not set in .env")

    daily_dir = obsidian_root / "04_daily"
    template_path = obsidian_root / "00_templates/03_daily.md"
    nextcloud_container = os.getenv("NEXTCLOUD_CONTAINER", "nextcloud")
    nextcloud_scan_path = os.getenv("NEXTCLOUD_SCAN_PATH", "/ruk3k/files/03.Obsidian")

    since_date = (datetime.now(JST).date() - timedelta(days=DAYS_BACK)) if DAYS_BACK > 0 else None
    updated_count = 0

    for record in fetch_attendance_records(database_url, since_date=since_date):
        year_dir = daily_dir / record.day.strftime("%Y")
        note_path = year_dir / f"{record.day:%Y-%m-%d}.md"
        year_dir.mkdir(parents=True, exist_ok=True)

        if note_path.exists():
            text = note_path.read_text(encoding="utf-8")
        else:
            text = build_new_daily_note(record.day, template_path)

        updated_text = replace_laboratory_log_section(text, format_laboratory_log(record))
        if updated_text == text:
            continue

        note_path.write_text(updated_text, encoding="utf-8")
        updated_count += 1
        print(f"[Updated] {year_dir.name}/{note_path.name}")

    if updated_count:
        subprocess.run(["chown", "-R", "33:33", str(daily_dir)], check=False)
        time.sleep(2)
        subprocess.run(
            [
                "docker", "exec", "-u", "www-data", nextcloud_container,
                "php", "occ", "files:scan", f"--path={nextcloud_scan_path}",
            ],
            check=False,
            stdout=subprocess.DEVNULL,
        )


def main() -> None:
    sync()


if __name__ == "__main__":
    main()
