from datetime import datetime, timezone

def utc_now() -> datetime:
    """Return an aware UTC timestamp; legacy SQLite DateTime columns store UTC-naive values."""
    return datetime.now(timezone.utc)
