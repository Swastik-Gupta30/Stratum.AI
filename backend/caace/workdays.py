"""SEBI working days.

The Buy-Back Regulations count "any working day of the Board" (regulation 2(1)(s)). So these are
the holidays of SEBI's own Mumbai head office, which differ from the stock exchanges' trading
holidays. Source: https://www.sebi.gov.in/sebiweb/holiday/HolidayAction.do?doHoliday=yes for the
office "SEBI Bhavan BKC", read on 28 December 2026. Holidays on a weekend are left out.
"""

from datetime import date, timedelta

HOLIDAYS = {
    2023: "01-26 03-07 03-22 03-30 04-04 04-07 04-14 05-01 05-05 06-29 08-15 08-16 09-19 09-28 "
    "10-02 10-24 11-14 11-27 12-25",
    2024: "01-26 02-19 03-08 03-25 03-29 04-09 04-11 04-17 05-01 05-23 06-17 07-17 08-15 09-16 "
    "10-02 11-01 11-15 12-25",
    2025: "02-19 02-26 03-14 03-31 04-10 04-14 04-18 05-01 05-12 08-15 08-27 09-08 10-02 10-21 "
    "10-22 11-05 12-25",
    2026: "01-15 01-26 02-19 03-03 03-19 03-26 03-31 04-03 04-14 05-01 05-28 06-26 08-26 09-14 "
    "10-02 10-20 11-10 11-24 12-25",
    2027: "01-26 02-19 03-10 03-22 03-26 04-07 04-14 04-15 04-19 05-17 05-20 06-16 10-29",
}
_CLOSED = {date.fromisoformat(f"{y}-{day}") for y, days in HOLIDAYS.items() for day in days.split()}


class NoCalendar(Exception):
    """SEBI's holidays for this year aren't known here, so its working days can't be counted."""


def is_working_day(day: date) -> bool:
    if day.year not in HOLIDAYS:
        raise NoCalendar(f"SEBI's holiday list for {day.year} isn't in this version.")
    return day.weekday() < 5 and day not in _CLOSED


def count_working_days(first: date, last: date) -> int:
    """Working days from `first` to `last`, including both."""
    days = (last - first).days + 1
    return sum(is_working_day(first + timedelta(n)) for n in range(days))


def working_days_after(start: date, end: date) -> int:
    """Working days after `start`, up to and including `end`."""
    return count_working_days(start + timedelta(1), end)
