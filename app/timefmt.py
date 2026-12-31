from datetime import datetime, timezone


def as_utc(value: datetime) -> datetime:
    """SQLite returns datetimes without a timezone. Everything stored is UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def iso_utc(value: datetime | None) -> str | None:
    return as_utc(value).isoformat().replace('+00:00', 'Z') if value else None


def month_start() -> datetime:
    return datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
