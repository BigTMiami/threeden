"""The words in notifications: "Maya Okafor added “Potluck” to Juniper ·
Sat, Dec 12, 6 pm". Times are in the event's own time zone."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from app.events.models import Event

ANSWER_WORDS = {
    # answer: (one person, several people)
    "going": ("is going to", "are going to"),
    "maybe": ("might go to", "might go to"),
    "no": ("can’t go to", "can’t go to"),
    "waitlist": ("joined the waitlist for", "joined the waitlist for"),
}


def clock(moment: datetime) -> str:
    """6 pm, 6:30 pm, 12 pm."""
    hour = moment.hour % 12 or 12
    minutes = f":{moment.minute:02d}" if moment.minute else ""
    return f"{hour}{minutes} {'am' if moment.hour < 12 else 'pm'}"


def day(moment: datetime, now: datetime | None = None) -> str:
    """Sat, Dec 12; with the year when it isn't this year."""
    now = (now or datetime.now(UTC)).astimezone(moment.tzinfo)
    text = f"{moment:%a}, {moment:%b} {moment.day}"
    return text if moment.year == now.year else f"{text}, {moment.year}"


def when(event: Event, now: datetime | None = None) -> str:
    """Sat, Dec 12, 6 pm (or just the day, for all-day events)."""
    start = event.starts_at.astimezone(ZoneInfo(event.time_zone))
    if event.all_day:
        return day(start, now)
    return f"{day(start, now)}, {clock(start)}"


def when_day(event: Event, now: datetime | None = None) -> str:
    return day(event.starts_at.astimezone(ZoneInfo(event.time_zone)), now)


def quoted(title: str) -> str:
    return f"“{title}”"


def first_name(name: str) -> str:
    return name.split()[0] if name.strip() else name


def several(names: list[str]) -> str:
    """Maya; Maya and Sam; Maya and 3 others (first names, as in the prototype)."""
    if len(names) == 1:
        return names[0]
    lead = first_name(names[0])
    if len(names) == 2:
        return f"{lead} and {first_name(names[1])}"
    return f"{lead} and {len(names) - 1} others"


def due_day(due: date, today: date | None = None) -> str:
    """Fri, Dec 12 (with the year when it isn't this year), for a task's due date."""
    today = today or datetime.now(UTC).date()
    text = f"{due:%a}, {due:%b} {due.day}"
    return text if due.year == today.year else f"{text}, {due.year}"
