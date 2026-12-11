"""Period filtering (WIB -> UTC) for admin pages: presets and custom date range."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

WIB_TZ = timezone(timedelta(hours=7))

PERIOD_PRESETS = [
    ("today", "Hari Ini"),
    ("7d", "7 Hari"),
    ("30d", "30 Hari"),
    ("90d", "90 Hari"),
    ("custom", "Kustom"),
    ("all", "Semua"),
]


@dataclass
class Period:
    key: str
    label: str
    start_utc: Optional[datetime]
    end_utc: Optional[datetime]
    date_from: str = ""
    date_to: str = ""

    @property
    def start_date(self) -> Optional[str]:
        return self.start_utc.replace(tzinfo=timezone.utc).astimezone(WIB_TZ).strftime("%Y-%m-%d") if self.start_utc else None

    @property
    def end_date(self) -> Optional[str]:
        return self.end_utc.replace(tzinfo=timezone.utc).astimezone(WIB_TZ).strftime("%Y-%m-%d") if self.end_utc else None


def _to_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def resolve_period(period: str = "30d", date_from: str = "", date_to: str = "") -> Period:
    now_wib = datetime.now(WIB_TZ)
    sod = now_wib.replace(hour=0, minute=0, second=0, microsecond=0)
    key = (period or "30d").strip().lower()

    if key == "all":
        return Period("all", "Semua Waktu", None, None)
    if key == "today":
        return Period("today", "Hari Ini", _to_utc(sod), None)
    if key == "7d":
        return Period("7d", "7 Hari Terakhir", _to_utc(sod - timedelta(days=6)), None)
    if key == "90d":
        return Period("90d", "90 Hari Terakhir", _to_utc(sod - timedelta(days=89)), None)
    if key == "custom":
        start = end = None
        try:
            if date_from:
                start = _to_utc(datetime.strptime(date_from[:10], "%Y-%m-%d").replace(tzinfo=WIB_TZ))
        except ValueError:
            date_from = ""
        try:
            if date_to:
                end = _to_utc(datetime.strptime(date_to[:10], "%Y-%m-%d").replace(hour=23, minute=59, second=59, tzinfo=WIB_TZ))
        except ValueError:
            date_to = ""
        if start and end and start > end:
            start, end, date_from, date_to = end.replace(hour=0, minute=0, second=0), start, date_to, date_from
        if start or end:
            return Period("custom", f"{date_from or '…'} s/d {date_to or '…'}", start, end, date_from, date_to)

    return Period("30d", "30 Hari Terakhir", _to_utc(sod - timedelta(days=29)), None)
