"""Step 4a: turn copied strings into Decimal, int and date. Nothing is corrected:
a string that does not match the strict pattern becomes None and the caller flags it."""
import re
from datetime import date, datetime
from decimal import Decimal

MONEY_RE = re.compile(r"^(\d{1,3}(,\d{3})+|\d+)\.\d{2}$")
RATE_RE = re.compile(r"^\d+\.\d+$")
UNITS_RE = re.compile(r"^(\d{1,3}(,\d{3})+|\d+)$")
NAMED_DATE_FORMATS = ["%d %B %Y", "%d-%b-%y", "%Y-%m-%d"]
NUMERIC_DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})$")


def money(raw: str | None) -> Decimal | None:
    if raw is None or not MONEY_RE.match(raw):
        return None
    return Decimal(raw.replace(",", ""))


def rate(raw: str | None) -> Decimal | None:
    if raw is None or not RATE_RE.match(raw):
        return None
    return Decimal(raw)


def units(raw: str | None) -> int | None:
    if raw is None or not UNITS_RE.match(raw):
        return None
    return int(raw.replace(",", ""))


def day_first_proven(raw_dates: list[str | None]) -> bool:
    """d/m order is only trusted if a date on the same invoice has a first part above 12."""
    for raw in raw_dates:
        match = NUMERIC_DATE_RE.match(raw or "")
        if match and int(match.group(1)) > 12:
            return True
    return False


def a_date(raw: str | None, day_first_ok: bool) -> tuple[date | None, str | None]:
    """Return (date, None) or (None, reason)."""
    if raw is None:
        return None, "missing"
    for fmt in NAMED_DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date(), None
        except ValueError:
            pass
    match = NUMERIC_DATE_RE.match(raw)
    if match:
        first, second, year = int(match.group(1)), int(match.group(2)), match.group(3)
        if first <= 12 and second <= 12 and not day_first_ok:
            return None, "day and month could be either way round"
        full_year = int(year) + 2000 if len(year) == 2 else int(year)
        try:
            return date(full_year, second, first), None
        except ValueError:
            return None, "not a real date"
    return None, "format not recognised"


def vat_rate_from_label(label: str | None) -> Decimal | None:
    match = re.search(r"(\d+(?:\.\d+)?)%", label or "")
    return Decimal(match.group(1)) / 100 if match else None
