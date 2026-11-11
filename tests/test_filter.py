import unittest
from datetime import date

from icalendar import Calendar

from filter_calendars import filter_calendar, summary_matches

PATTERNS = [
    "field trip",
    "early release",
    "early dismissal",
    "recess",
    "fall break",
    "winter break",
    "spring break",
    "no school",
    "cimi",
    "campway",
    "sunsplash",
    "kindergarten half day",
    "half day",
]

SAMPLE = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//EN
CALSCALE:GREGORIAN
METHOD:PUBLISH
X-WR-CALNAME:Original Name
X-WR-TIMEZONE:America/Phoenix
X-WR-CALDESC:District dates and events starting with the 2019-20 school year.
BEGIN:VTIMEZONE
TZID:America/Phoenix
X-LIC-LOCATION:America/Phoenix
BEGIN:STANDARD
DTSTART:19700101T000000
TZOFFSETFROM:-0700
TZOFFSETTO:-0700
TZNAME:MST
END:STANDARD
END:VTIMEZONE
BEGIN:VEVENT
UID:master-early
DTSTART;VALUE=DATE:20260803
DTEND;VALUE=DATE:20260804
SUMMARY:Early dismissal 12:30
RRULE:FREQ=WEEKLY;COUNT=4
EXDATE;VALUE=DATE:20260817
END:VEVENT
BEGIN:VEVENT
UID:master-early
DTSTART;VALUE=DATE:20260824
DTEND;VALUE=DATE:20260825
SUMMARY:Staff meeting
RECURRENCE-ID;VALUE=DATE:20260824
END:VEVENT
BEGIN:VEVENT
UID:series-msip
DTSTART;VALUE=DATE:20260901
SUMMARY:MSIP Team Meeting
RRULE:FREQ=WEEKLY;COUNT=3
END:VEVENT
BEGIN:VEVENT
UID:series-msip
DTSTART;VALUE=DATE:20260908
SUMMARY:MSIP Team Meeting (time adjusted this afternoon due to early dismissal)
RECURRENCE-ID;VALUE=DATE:20260908
END:VEVENT
BEGIN:VEVENT
UID:breakfast
DTSTART;VALUE=DATE:20260915
SUMMARY:Freshman Honor Roll Breakfast
END:VEVENT
BEGIN:VEVENT
UID:snowflake
DTSTART;VALUE=DATE:20261210
SUMMARY:Holiday Snowflake drive
END:VEVENT
BEGIN:VEVENT
UID:workday
DTSTART;VALUE=DATE:20261005
SUMMARY:Teacher Work Day
END:VEVENT
BEGIN:VEVENT
UID:winter
DTSTART;VALUE=DATE:20261221
DTEND;VALUE=DATE:20270104
SUMMARY:Winter Break
END:VEVENT
BEGIN:VEVENT
UID:trip
DTSTART;VALUE=DATE:20261002
SUMMARY:5th Grade Field Trip to the Zoo
END:VEVENT
END:VCALENDAR
""".replace("\n", "\r\n").encode()


def events(raw: bytes):
    calendar = Calendar.from_ical(raw)
    return [component for component in calendar.subcomponents if component.name == "VEVENT"]


class FilterTests(unittest.TestCase):
    def test_phrase_match_is_case_insensitive_substring(self):
        self.assertTrue(summary_matches("NO SCHOOL - Spring Break", PATTERNS))
        self.assertTrue(summary_matches("6th Grade CIMI", PATTERNS))
        self.assertFalse(summary_matches("Freshman Honor Roll Breakfast", PATTERNS))
        self.assertFalse(summary_matches("Holiday Snowflake drive", PATTERNS))
        self.assertFalse(summary_matches("Teacher Work Day", PATTERNS))
        self.assertFalse(summary_matches("Walking Trip to the park", PATTERNS))

    def test_keeps_matching_events_timezone_and_renames_calendar(self):
        content, total, kept = filter_calendar(SAMPLE, "Mercury Mine (filtered)", PATTERNS)
        self.assertEqual(total, 9)
        self.assertEqual(kept, 5)
        calendar = Calendar.from_ical(content)
        self.assertEqual(str(calendar["X-WR-CALNAME"]), "Mercury Mine (filtered)")
        self.assertEqual(
            str(calendar["X-WR-CALDESC"]),
            "District dates and events starting with the 2019-20 school year.",
        )
        self.assertEqual(str(calendar["X-WR-TIMEZONE"]), "America/Phoenix")
        timezones = [component for component in calendar.subcomponents if component.name == "VTIMEZONE"]
        self.assertEqual([str(component["TZID"]) for component in timezones], ["America/Phoenix"])
        summaries = [str(component.get("SUMMARY")) for component in events(content)]
        self.assertEqual(
            summaries,
            [
                "Early dismissal 12:30",
                "Staff meeting",
                "MSIP Team Meeting (time adjusted this afternoon due to early dismissal)",
                "5th Grade Field Trip to the Zoo",
                "Winter Break",
            ],
        )

    def test_preserves_rrule_exdate_and_override_linkage(self):
        content, _, _ = filter_calendar(SAMPLE, "Mercury Mine (filtered)", PATTERNS)
        kept = events(content)
        master = kept[0]
        self.assertIn("RRULE", master)
        self.assertEqual(master["RRULE"]["COUNT"][0], 4)
        self.assertIn("EXDATE", master)
        exdates = master["EXDATE"]
        exdate = exdates[0] if isinstance(exdates, list) else exdates
        self.assertEqual(exdate.dts[0].dt, date(2026, 8, 17))
        override = kept[1]
        self.assertEqual(str(override["UID"]), "master-early")
        self.assertEqual(override["RECURRENCE-ID"].dt, date(2026, 8, 24))
        orphan = kept[2]
        self.assertEqual(str(orphan["UID"]), "series-msip")
        self.assertEqual(orphan["RECURRENCE-ID"].dt, date(2026, 9, 8))
        self.assertNotIn("RRULE", orphan)

    def test_empty_match_is_still_a_valid_calendar(self):
        raw = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//EN
X-WR-CALNAME:Original
BEGIN:VTIMEZONE
TZID:America/Phoenix
END:VTIMEZONE
BEGIN:VEVENT
UID:only
DTSTART;VALUE=DATE:20260901
SUMMARY:Choir concert
END:VEVENT
END:VCALENDAR
""".replace("\n", "\r\n").encode()
        content, total, kept = filter_calendar(raw, "Shadow Mountain (filtered)", PATTERNS)
        self.assertEqual((total, kept), (1, 0))
        calendar = Calendar.from_ical(content)
        self.assertEqual(calendar.name, "VCALENDAR")
        self.assertEqual(str(calendar["X-WR-CALNAME"]), "Shadow Mountain (filtered)")
        self.assertEqual(events(content), [])
        self.assertEqual(
            [component.name for component in calendar.subcomponents],
            ["VTIMEZONE"],
        )

    def test_output_is_stable(self):
        once, _, _ = filter_calendar(SAMPLE, "PV District (filtered)", PATTERNS)
        twice, _, _ = filter_calendar(once, "PV District (filtered)", PATTERNS)
        self.assertEqual(once, twice)

    def test_download_order_and_dtstamp_do_not_change_output(self):
        def build(order: list[str], stamp: str) -> bytes:
            body = "\n".join(order)
            text = f"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//EN
X-WR-CALNAME:Original
BEGIN:VTIMEZONE
TZID:America/Phoenix
END:VTIMEZONE
{body}
END:VCALENDAR
"""
            return text.replace("\n", "\r\n").encode().replace(b"__STAMP__", stamp.encode())

        fall = """BEGIN:VEVENT
UID:fall
DTSTART;VALUE=DATE:20261012
SUMMARY:Fall Break
DTSTAMP:__STAMP__
LAST-MODIFIED:20200101T000000Z
END:VEVENT"""
        school = """BEGIN:VEVENT
UID:closed
DTSTART;VALUE=DATE:20260907
SUMMARY:No School
DTSTAMP:__STAMP__
LAST-MODIFIED:20200202T030405Z
END:VEVENT"""
        first, _, _ = filter_calendar(
            build([school, fall], "20261111T010000Z"),
            "PV District (filtered)",
            PATTERNS,
        )
        second, _, _ = filter_calendar(
            build([fall, school], "20261111T020000Z"),
            "PV District (filtered)",
            PATTERNS,
        )
        self.assertEqual(first, second)
        kept = events(first)
        self.assertEqual([str(event.get("SUMMARY")) for event in kept], ["No School", "Fall Break"])
        self.assertEqual(kept[0]["DTSTAMP"].to_ical(), b"20200202T030405Z")
        self.assertEqual(kept[1]["DTSTAMP"].to_ical(), b"20200101T000000Z")


if __name__ == "__main__":
    unittest.main()
