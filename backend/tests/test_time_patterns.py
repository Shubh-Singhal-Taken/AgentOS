"""One-tap suggestions learn when a recurring goal is usually run. Fixed synthetic times in a fixed time zone."""
from datetime import datetime, timedelta, timezone

from agentos.adaptation import time_pattern

IST = timezone(timedelta(hours=5, minutes=30))


def _utc(local: str) -> str:
    """A local IST time as the UTC timestamp the runs table stores."""
    moment = datetime.fromisoformat(local).replace(tzinfo=IST).astimezone(timezone.utc)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


FRIDAY_MORNINGS = [_utc("2026-12-04T09:10"), _utc("2026-12-11T09:40"), _utc("2026-12-18T10:05")]


def test_a_goal_run_on_friday_mornings_is_due_on_a_friday_morning() -> None:
    pattern = time_pattern(FRIDAY_MORNINGS, datetime(2026, 12, 25, 9, 30, tzinfo=IST))

    assert pattern["weekday"] == "Friday" and pattern["part_of_day"] == "morning"
    assert pattern["due_now"] is True
    assert pattern["reason"] == "You usually run this on Fridays in the morning."


def test_it_is_not_due_on_another_day_or_later_in_the_day() -> None:
    assert time_pattern(FRIDAY_MORNINGS, datetime(2026, 12, 24, 9, 30, tzinfo=IST))["due_now"] is False
    assert time_pattern(FRIDAY_MORNINGS, datetime(2026, 12, 25, 15, 0, tzinfo=IST))["due_now"] is False


def test_it_is_not_due_again_once_it_ran_today() -> None:
    times = [_utc("2026-12-25T08:30"), *FRIDAY_MORNINGS]

    assert time_pattern(times, datetime(2026, 12, 25, 11, 0, tzinfo=IST))["due_now"] is False


def test_scattered_runs_have_no_pattern_and_are_never_due() -> None:
    times = [_utc("2026-12-01T09:00"), _utc("2026-12-03T14:00"), _utc("2026-12-06T20:00")]

    pattern = time_pattern(times, datetime(2026, 12, 25, 9, 0, tzinfo=IST))

    assert pattern == {"weekday": None, "part_of_day": None, "due_now": False, "reason": ""}


def test_days_are_judged_in_local_time_not_utc() -> None:
    # 02:00 IST on a Saturday is still Friday in UTC; the person's Saturday is what counts.
    times = [_utc("2026-12-05T02:00"), _utc("2026-12-12T02:30"), _utc("2026-12-19T01:45")]

    pattern = time_pattern(times, datetime(2026, 12, 26, 1, 0, tzinfo=IST))

    assert pattern["weekday"] == "Saturday" and pattern["part_of_day"] == "night" and pattern["due_now"] is True
