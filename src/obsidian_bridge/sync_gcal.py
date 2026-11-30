#!/usr/bin/env python3
import os
import re
import subprocess
from collections import defaultdict
from datetime import datetime, date, timedelta, timezone
from pathlib import Path

import icalendar
import recurring_ical_events
import requests
from dotenv import load_dotenv

# リポジトリルートの .env を読み込み
REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")

# === 環境設定 ===
OBSIDIAN_ROOT = Path(os.environ["OBSIDIAN_ROOT"])
DAILY_DIR = OBSIDIAN_ROOT / "04_daily"
TEMPLATE_PATH = OBSIDIAN_ROOT / "00_templates/03_daily.md"

NEXTCLOUD_CONTAINER = os.getenv("NEXTCLOUD_CONTAINER", "nextcloud")
NEXTCLOUD_SCAN_PATH = os.getenv("NEXTCLOUD_SCAN_PATH", "/ruk3k/files/03.Obsidian")

DAYS_BACK = 7
DAYS_AHEAD = 60

JST = timezone(timedelta(hours=9))
HEADING = "## 📅 Schedule"


def load_urls_from_env() -> list[str]:
    """環境変数 GCAL_SOURCES からiCalのURL一覧を取得する（'ラベル|URL' 形式にも対応）"""
    raw = os.getenv("GCAL_SOURCES", "").strip()
    if not raw:
        raise RuntimeError("GCAL_SOURCES is not set in .env")

    urls = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        url = line.split("|", 1)[1].strip() if "|" in line else line
        if url:
            urls.append(url)
    return urls


def fetch_events_by_date(start_dt: date, end_dt: date) -> dict[date, list[tuple]]:
    """指定期間の予定をiCalから取得し、繰り返し予定を展開して日付ごとに整理する"""
    events_by_day = defaultdict(list)

    for url in load_urls_from_env():
        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
        cal = icalendar.Calendar.from_ical(resp.content)
        events = recurring_ical_events.of(cal).between(start_dt, end_dt)

        for ev in events:
            summary = str(ev.get("SUMMARY", "(タイトルなし)"))
            location = str(ev.get("LOCATION", "")).strip()

            dtstart = ev.get("DTSTART").dt
            dtend = ev.get("DTEND").dt if ev.get("DTEND") else dtstart

            # 終日イベント (datetime.date型でdatetime型ではない場合)
            if isinstance(dtstart, date) and not isinstance(dtstart, datetime):
                cur = dtstart
                while cur < dtend:
                    if start_dt <= cur <= end_dt:
                        events_by_day[cur].append((True, "00:00", "終日", summary, location))
                    cur += timedelta(days=1)
            else:
                # 時刻指定イベント -> JSTに変換
                s_jst = dtstart.astimezone(JST) if dtstart.tzinfo else dtstart.replace(tzinfo=JST)
                e_jst = dtend.astimezone(JST) if dtend.tzinfo else dtend.replace(tzinfo=JST)
                day_key = s_jst.date()
                if start_dt <= day_key <= end_dt:
                    time_range = f"{s_jst.strftime('%H:%M')} - {e_jst.strftime('%H:%M')}"
                    events_by_day[day_key].append((False, s_jst.strftime("%H:%M"), time_range, summary, location))

    for d in events_by_day:
        events_by_day[d].sort(key=lambda x: (not x[0], x[1], x[3]))

    return events_by_day


def format_calendar_block(items: list[tuple]) -> str:
    """見出しの直下に挿入するMarkdownテキストを生成する"""
    if not items:
        return "- 予定なし"
    lines = []
    for _, _, time_range, summary, location in items:
        line = f"- **{time_range}** {summary}"
        if location:
            line += f"（📍 {location}）"
        lines.append(line)
    return "\n".join(lines)


def build_new_daily_note(target_date: date) -> str:
    """テンプレートから新規デイリーノート本文を生成する"""
    date_str = target_date.strftime("%Y-%m-%d")
    if TEMPLATE_PATH.exists():
        content = TEMPLATE_PATH.read_text(encoding="utf-8")
        content = content.replace("{{date}}", date_str).replace("{{title}}", date_str)
    else:
        content = (
            f"---\ndate: {date_str}\ntags: [daily]\n---\n\n# {date_str}\n\n"
            f"{HEADING}\n\n## ✅️ ToDo\n\n\n## 📒 Comment\n\n"
        )
    return content


def replace_schedule_section(text: str, new_body: str) -> str:
    """## 📅 Schedule または ## 🗓️ Schedule の直下から次の ## 見出しまでを置換する"""
    pattern = re.compile(
        r"(^## (?:📅|🗓️?)[ \t]+Schedule[ \t]*\n)(.*?)(?=^## |\Z)",
        flags=re.MULTILINE | re.DOTALL,
    )
    if pattern.search(text):
        return pattern.sub(rf"\g<1>{new_body}\n\n", text, count=1)
    else:
        return text.rstrip() + f"\n\n{HEADING}\n{new_body}\n"


def sync():
    today = datetime.now(JST).date()
    start_dt = today - timedelta(days=DAYS_BACK)
    end_dt = today + timedelta(days=DAYS_AHEAD)

    events_by_day = fetch_events_by_date(start_dt, end_dt)
    updated_count = 0

    cur = start_dt
    while cur <= end_dt:
        items = events_by_day.get(cur, [])
        year_dir = DAILY_DIR / cur.strftime("%Y")
        note_path = year_dir / f"{cur.strftime('%Y-%m-%d')}.md"

        # 未来日で予定が1件もない場合はファイルを新規作成しない
        if not note_path.exists() and not items:
            cur += timedelta(days=1)
            continue

        year_dir.mkdir(parents=True, exist_ok=True)

        if not note_path.exists():
            text = build_new_daily_note(cur)
        else:
            text = note_path.read_text(encoding="utf-8")

        new_body = format_calendar_block(items)
        updated_text = replace_schedule_section(text, new_body)

        if updated_text != text:
            note_path.write_text(updated_text, encoding="utf-8")
            updated_count += 1
            print(f"[Updated] {cur.strftime('%Y')}/{note_path.name} ({len(items)} events)")

        cur += timedelta(days=1)

    if updated_count > 0:
        subprocess.run(["chown", "-R", "33:33", str(DAILY_DIR)], check=False)
        subprocess.run(
            ["docker", "exec", "-u", "www-data", NEXTCLOUD_CONTAINER, "php", "occ", "files:scan", f"--path={NEXTCLOUD_SCAN_PATH}"],
            check=False,
        )


if __name__ == "__main__":
    sync()
