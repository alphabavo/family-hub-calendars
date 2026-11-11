#!/usr/bin/env python3
"""Keep-only filter for public school ICS feeds.

Downloads each source calendar, keeps events whose SUMMARY contains one of
the phrases in config.yaml, and writes a valid iCalendar file. Recurring
series stay intact: RRULE, EXDATE, RDATE, and RECURRENCE-ID overrides are
copied with the event. An override is kept when its own summary matches, or
when the master event (same UID, no RECURRENCE-ID) matches.

Output is stable across downloads: events are sorted, and DTSTAMP is taken
from LAST-MODIFIED because Google sets DTSTAMP to the feed generation time.

If a download fails, the previous output file is left untouched and the
process exits non-zero after the remaining calendars are filtered.
"""

from __future__ import annotations

import logging
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import yaml
from icalendar import Calendar
from icalendar.prop import vDDDTypes

LOG = logging.getLogger("filter_calendars")
ROOT = Path(__file__).resolve().parent
USER_AGENT = "family-hub-calendars/1.0"
TIMEOUT_SECONDS = 90


def load_config(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        config = yaml.safe_load(handle)
    if not isinstance(config, dict):
        raise ValueError(f"{path} must be a mapping")
    patterns = config.get("keep_patterns")
    calendars = config.get("calendars")
    if not isinstance(patterns, list) or not patterns:
        raise ValueError("keep_patterns must be a non-empty list")
    if not isinstance(calendars, list) or not calendars:
        raise ValueError("calendars must be a non-empty list")
    config["keep_patterns"] = [str(pattern).strip() for pattern in patterns if str(pattern).strip()]
    if not config["keep_patterns"]:
        raise ValueError("keep_patterns must contain at least one phrase")
    return config


def summary_text(component) -> str:
    value = component.get("SUMMARY")
    if value is None:
        return ""
    return str(value)


def summary_matches(summary: str, patterns: list[str]) -> bool:
    haystack = summary.casefold()
    return any(pattern.casefold() in haystack for pattern in patterns)


def is_recurrence_override(component) -> bool:
    return component.get("RECURRENCE-ID") is not None


def component_uid(component, index: int) -> str:
    value = component.get("UID")
    if value is None or str(value) == "":
        return f"__no_uid_{index}"
    return str(value)


def event_sort_key(event) -> tuple:
    """Chronological, deterministic order. Google's feed shuffles events."""
    dtstart = event.get("DTSTART")
    value = dtstart.dt if dtstart is not None else None
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        start = (value.date().isoformat(), 1, value.time().isoformat())
    elif isinstance(value, date):
        start = (value.isoformat(), 0, "")
    else:
        start = ("", 0, "")
    uid = str(event.get("UID") or "")
    recurrence = event.get("RECURRENCE-ID")
    recurrence_key = recurrence.to_ical().decode() if recurrence is not None else ""
    return (*start, uid, recurrence_key)


def stabilize_dtstamp(event) -> None:
    """Replace Google's per-download DTSTAMP with LAST-MODIFIED.

    The public feed stamps every event with the time the ICS was generated,
    so an unchanged calendar would otherwise differ on every run.
    """
    source = event.get("LAST-MODIFIED") or event.get("CREATED")
    if source is None or not hasattr(source, "dt"):
        return
    event["DTSTAMP"] = vDDDTypes(source.dt)


def select_events(events: list, patterns: list[str]) -> list:
    """Keep matching events, plus overrides of a matching master event."""
    matching_masters: set[str] = set()
    for index, event in enumerate(events):
        if is_recurrence_override(event):
            continue
        if summary_matches(summary_text(event), patterns):
            matching_masters.add(component_uid(event, index))

    kept = []
    for index, event in enumerate(events):
        uid = component_uid(event, index)
        own_match = summary_matches(summary_text(event), patterns)
        if is_recurrence_override(event):
            if own_match or uid in matching_masters:
                kept.append(event)
        elif own_match:
            kept.append(event)
    return kept


def filter_calendar(raw: bytes, display_name: str, patterns: list[str]) -> tuple[bytes, int, int]:
    source = Calendar.from_ical(raw)
    if getattr(source, "name", None) != "VCALENDAR":
        raise ValueError("input is not a VCALENDAR")

    output = Calendar()
    for name in source.keys():
        values = source[name]
        if isinstance(values, list):
            for value in values:
                output.add(name, value)
        else:
            output.add(name, values)
    output["X-WR-CALNAME"] = display_name

    events = [component for component in source.subcomponents if component.name == "VEVENT"]
    kept = select_events(events, patterns)
    for event in kept:
        stabilize_dtstamp(event)
    kept.sort(key=event_sort_key)

    for component in source.subcomponents:
        if component.name != "VEVENT":
            output.add_component(component)
    for event in kept:
        output.add_component(event)

    content = output.to_ical()
    if not content.startswith(b"BEGIN:VCALENDAR"):
        raise ValueError("filtered calendar is missing BEGIN:VCALENDAR")
    if not content.endswith(b"\n"):
        content += b"\n"
    return content, len(events), len(kept)


def fetch_ics(url: str) -> bytes:
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/calendar, text/plain, */*",
        },
    )
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            data = response.read()
    except HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} {exc.reason}") from exc
    except URLError as exc:
        raise RuntimeError(f"request failed: {exc.reason}") from exc
    if not data.lstrip().startswith(b"BEGIN:VCALENDAR"):
        raise RuntimeError("response is not an iCalendar file")
    return data


def output_path(path_str: str) -> Path:
    path = Path(path_str)
    if not path.is_absolute():
        path = ROOT / path
    return path


def write_ics(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)


def filter_one(calendar: dict, patterns: list[str]) -> bool:
    """Filter one source. Return False when the download or parse fails."""
    calendar_id = str(calendar.get("id", calendar.get("output", "calendar")))
    url = calendar.get("url")
    display_name = calendar.get("x_wr_calname")
    destination = output_path(str(calendar.get("output", "")))
    if not url or not display_name or not calendar.get("output"):
        LOG.error("::error::Calendar %s is missing id, url, x_wr_calname, or output", calendar_id)
        return False

    try:
        raw = fetch_ics(str(url))
        content, total, kept = filter_calendar(raw, str(display_name), patterns)
    except Exception as exc:
        LOG.error("::error::FAILED %s (%s): %s", calendar_id, url, exc)
        if destination.exists():
            LOG.error("Keeping previous output %s", destination.relative_to(ROOT) if destination.is_relative_to(ROOT) else destination)
        else:
            LOG.error("No previous output to keep at %s", destination)
        return False

    write_ics(destination, content)
    LOG.info("%s: kept %d of %d events -> %s", calendar_id, kept, total, destination.relative_to(ROOT))
    return True


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = list(sys.argv[1:] if argv is None else argv)
    config_path = Path(args[0]) if args else ROOT / "config.yaml"
    if not config_path.is_absolute():
        config_path = ROOT / config_path
    try:
        config = load_config(config_path)
    except Exception as exc:
        LOG.error("::error::Could not read %s: %s", config_path, exc)
        return 1

    failures = []
    for calendar in config["calendars"]:
        calendar_id = str(calendar.get("id", "calendar"))
        if not filter_one(calendar, config["keep_patterns"]):
            failures.append(calendar_id)

    if failures:
        LOG.error(
            "::error::%d calendar source(s) failed: %s. Previous files were kept for those sources.",
            len(failures),
            ", ".join(failures),
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
