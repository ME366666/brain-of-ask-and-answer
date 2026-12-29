from datetime import datetime, timedelta, timezone

CST = timezone(timedelta(hours=8))


def now():
    return datetime.now(CST)


def cost_millis(started):
    return int((now() - started).total_seconds() * 1000)
