# Family hub calendars

Keep-only ICS feeds for a family DAKboard. GitHub Actions downloads the public Google calendars below, keeps events whose titles match the phrases in [`config.yaml`](config.yaml), and commits the filtered files under `docs/`.

Matching is a case-insensitive substring of `SUMMARY`. Recurring events keep their `RRULE`, `EXDATE`, and `RECURRENCE-ID` overrides. An override is kept when its own title matches, or when its master event matches. Edit `keep_patterns` to change what is kept.

The workflow runs every 3 hours, on manual dispatch, and on pushes to `main`. If one source fails to download, its previous file is left unchanged, the other calendars are still updated, and the run fails.

## Filtered feeds

- Mercury Mine: https://raw.githubusercontent.com/alphabavo/family-hub-calendars/main/docs/mercury-mine.ics
- Shadow Mountain: https://raw.githubusercontent.com/alphabavo/family-hub-calendars/main/docs/shadow-mountain.ics
- PV District: https://raw.githubusercontent.com/alphabavo/family-hub-calendars/main/docs/pv-district.ics

## Source calendars

- Mercury Mine (`MMES School Event Calendar`): https://calendar.google.com/calendar/ical/pvlearners.net_5mf0btfeb9pion7gkq0lldvnag%40group.calendar.google.com/public/basic.ics
- Shadow Mountain (`SMHS Community Calendar`): https://calendar.google.com/calendar/ical/pvlearners.net_gs8kuj9ssj4v9l7ce0dotipoio%40group.calendar.google.com/public/basic.ics
- PV District (`PVSchools Yearly Calendar`): https://calendar.google.com/calendar/ical/pvlearners.net_aqf1qdvbag83110f3k5o7u91vg%40group.calendar.google.com/public/basic.ics

The district feed is the Google calendar linked from [pvschools.net/calendar](https://www.pvschools.net/calendar) (“Subscribe to District Google Calendar”). Its `X-WR-CALNAME` is `PVSchools Yearly Calendar` and its description is “District dates and events starting with the 2019-20 school year.”
