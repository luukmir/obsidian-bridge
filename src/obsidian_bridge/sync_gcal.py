#!/usr/bin/env python3
from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import icalendar
import recurring_ical_events
import requests

from obsidian_bridge.config import JST, GcalConfig, load_gcal_config
from obsidian_bridge.daily_note import (
    SCHEDULE_HEADING,
    SCHEDULE_HEADING_PATTERN,
    build_new_daily_note,
    daily_note_lock,
    daily_note_path,
    replace_section,
)
from obsidian_bridge.nextcloud import fix_nextcloud_owner, scan_nextcloud

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CalendarEventItem:
    is_all_day: bool
    sort_time: str
    time_range: str
    summary: str
    location: str


def fetch_events_by_date(
    sources: Sequence[str],
    start_dt: date,
    end_dt: date,
    *,
    timeout: int = 15,
) -> dict[date, list[CalendarEventItem]]:
    """Fetch iCalendar feeds, expand recurring events, and group by JST date."""
    events_by_day: dict[date, list[CalendarEventItem]] = defaultdict(list)

    for url in sources:
        resp = requests.get(url, timeout=timeout)
        resp.raise_for_status()
        cal = icalendar.Calendar.from_ical(resp.content)
        events = recurring_ical_events.of(cal).between(start_dt, end_dt)

        for ev in events:
            raw_start = ev.get("DTSTART")
            if raw_start is None:
                continue

            summary = str(ev.get("SUMMARY", "(タイトルなし)"))
            location = str(ev.get("LOCATION", "")).strip()
            dtstart = raw_start.dt
            raw_end = ev.get("DTEND")
            dtend = raw_end.dt if raw_end is not None else dtstart

            if isinstance(dtstart, date) and not isinstance(dtstart, datetime):
                effective_end = dtend if isinstance(dtend, date) and dtend > dtstart else (dtstart + timedelta(days=1))
                cur = dtstart
                while cur < effective_end:
                    if start_dt <= cur <= end_dt:
                        events_by_day[cur].append(
                            CalendarEventItem(
                                is_all_day=True,
                                sort_time="00:00",
                                time_range="終日",
                                summary=summary,
                                location=location,
                            )
                        )
                    cur += timedelta(days=1)
            else:
                s_jst = dtstart.astimezone(JST) if dtstart.tzinfo else dtstart.replace(tzinfo=JST)
                e_jst = dtend.astimezone(JST) if dtend.tzinfo else dtend.replace(tzinfo=JST)
                day_key = s_jst.date()
                if start_dt <= day_key <= end_dt:
                    time_range = f"{s_jst:%H:%M} - {e_jst:%H:%M}"
                    events_by_day[day_key].append(
                        CalendarEventItem(
                            is_all_day=False,
                            sort_time=f"{s_jst:%H:%M}",
                            time_range=time_range,
                            summary=summary,
                            location=location,
                        )
                    )

    for items in events_by_day.values():
        items.sort(key=lambda item: (not item.is_all_day, item.sort_time, item.summary))

    return dict(events_by_day)


def format_calendar_block(items: Sequence[CalendarEventItem]) -> str:
    """Render calendar items into a Markdown bullet list."""
    if not items:
        return "- 予定なし"

    lines: list[str] = []
    for item in items:
        line = f"- **{item.time_range}** {item.summary}"
        if item.location:
            line += f"（📍 {item.location}）"
        lines.append(line)
    return "\n".join(lines)


def replace_schedule_section(text: str, new_body: str) -> str:
    return replace_section(
        text,
        heading_pattern=SCHEDULE_HEADING_PATTERN,
        default_heading=SCHEDULE_HEADING,
        new_body=new_body,
    )


def sync(
    config: GcalConfig | None = None,
    *,
    dry_run: bool = False,
    env_file: Path | None = None,
    today: date | None = None,
) -> int:
    """Sync Google Calendar iCal feeds into Obsidian daily notes."""
    cfg = config or load_gcal_config(env_file)

    base_today = today or datetime.now(JST).date()
    start_dt = base_today - timedelta(days=cfg.days_back)
    end_dt = base_today + timedelta(days=cfg.days_ahead)

    events_by_day = fetch_events_by_date(cfg.sources, start_dt, end_dt)
    updated_count = 0

    with daily_note_lock(cfg.vault.daily_dir):
        cur = start_dt
        while cur <= end_dt:
            items = events_by_day.get(cur, [])
            note_path = daily_note_path(cfg.vault.daily_dir, cur)

            if not note_path.exists() and not items:
                cur += timedelta(days=1)
                continue

            if note_path.exists():
                text = note_path.read_text(encoding="utf-8")
            else:
                text = build_new_daily_note(cur, cfg.vault.daily_template_path)

            updated_text = replace_schedule_section(text, format_calendar_block(items))
            if updated_text != text:
                if not dry_run:
                    note_path.parent.mkdir(parents=True, exist_ok=True)
                    note_path.write_text(updated_text, encoding="utf-8")
                updated_count += 1
                logger.info(
                    "[Updated] %s/%s (%d event(s))",
                    note_path.parent.name,
                    note_path.name,
                    len(items),
                )

            cur += timedelta(days=1)

    if updated_count > 0:
        fix_nextcloud_owner(cfg.vault.daily_dir, cfg.vault.nextcloud, recursive=True, dry_run=dry_run)
        scan_nextcloud(cfg.vault.nextcloud, dry_run=dry_run)

    logger.info("Google Calendar sync finished (%d note(s) updated)", updated_count)
    return updated_count


def main(argv: Sequence[str] | None = None) -> int:
    from obsidian_bridge.cli import run_single_target

    return run_single_target("gcal", argv)


if __name__ == "__main__":
    raise SystemExit(main())
