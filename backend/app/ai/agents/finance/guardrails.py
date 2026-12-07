"""
Finance Guardrails
------------------
Two checks keep Salma honest about numbers:

1. `verify_extracted_inputs`: every number the LLM pulled out of the founder's
   text must actually appear in that text (handles 45k, 1.2M, 45,000, Arabic
   digits, and the Arabic words for thousand / million). Unsupported values are
   dropped, so the engine asks for them instead of using an invented figure.

2. `unsupported_numbers`: every number in the LLM's explanation must match a
   number the engine computed or the founder supplied. If not, the agent falls
   back to a deterministic summary.
"""

import re
from typing import Any, Iterable, List, Set, Tuple

from app.ai.agents.finance.schemas import FinancialInputs


_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")

# Number suffixes understood everywhere on the team (Salma, Youssef): k / M / bn and the
# English and Arabic words for thousand and million. Keys are lowercase.
NUMBER_MULTIPLIERS = {
    "k": 1e3, "thousand": 1e3, "ألف": 1e3, "الف": 1e3, "آلاف": 1e3, "الاف": 1e3,
    "m": 1e6, "mn": 1e6, "million": 1e6, "مليون": 1e6,
    "bn": 1e9, "billion": 1e9, "مليار": 1e9,
}

# Regex fragment for an amount: captures (number, optional suffix). Reusable inside larger patterns.
AMOUNT_PATTERN = (
    r"(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)"
    r"\s*(k|m|mn|bn|thousand|million|billion|ألف|الف|آلاف|الاف|مليون|مليار)?(?![a-zA-Z])"
)
# Same, without a sign: for labelled amounts such as "burn: 9,500" (used by Youssef's extractor).
UNSIGNED_AMOUNT_PATTERN = AMOUNT_PATTERN.replace("(-?\\d", "(\\d")
_NUMBER = re.compile(r"(?<![\w.])" + AMOUNT_PATTERN, re.IGNORECASE)

# Always-allowed small integers (list numbering, "3 scenarios", "2 hires" ...).
_SMALL_INTS = set(float(i) for i in range(0, 13))


def normalize_digits(text: str) -> str:
    """Arabic-Indic digits and separators -> ASCII, so one regex handles both."""
    return (text or "").translate(_ARABIC_DIGITS)


def parse_amount(raw: str, suffix: str = "") -> float:
    """'45,000' -> 45000.0; ('1.2', 'M') -> 1200000.0; ('٢٠', 'ألف') -> 20000.0."""
    value = float(normalize_digits(raw).replace(",", ""))
    return value * NUMBER_MULTIPLIERS.get((suffix or "").strip().lower(), 1.0)


def extract_numbers(text: str) -> List[float]:
    """All numbers in `text`, with k/M/bn/thousand/million (English or Arabic) applied."""
    if not text:
        return []
    values: List[float] = []
    for raw, suffix in _NUMBER.findall(normalize_digits(text)):
        try:
            values.append(parse_amount(raw, suffix))
        except ValueError:
            continue
    return values


def _walk_numbers(obj: Any) -> Iterable[float]:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        yield float(obj)
    elif isinstance(obj, dict):
        for value in obj.values():
            yield from _walk_numbers(value)
    elif isinstance(obj, (list, tuple, set)):
        for value in obj:
            yield from _walk_numbers(value)
    elif isinstance(obj, str):
        yield from extract_numbers(obj)


def collect_numbers(*objects: Any) -> Set[float]:
    """Every number inside nested dicts / lists / strings / pydantic dumps."""
    found: Set[float] = set()
    for obj in objects:
        if hasattr(obj, "model_dump"):
            obj = obj.model_dump()
        found.update(_walk_numbers(obj))
    return found


def _matches(value: float, allowed: Set[float], tolerance: float, allow_whole_rounding: bool = False) -> bool:
    if value in allowed or abs(value) in _SMALL_INTS:
        return True
    for candidate in allowed:
        # "about 13 months" for 13.3 is an honest rounding of an engine value.
        if allow_whole_rounding and float(value).is_integer() and abs(abs(value) - abs(candidate)) < 0.5:
            return True
        # Relative tolerance covers rounding (12,345.67 -> 12,346 or 12.3k);
        # the 0.051 floor covers values rounded to one decimal place.
        if abs(value - candidate) <= max(tolerance * abs(candidate), 0.051):
            return True
        if abs(abs(value) - abs(candidate)) <= max(tolerance * abs(candidate), 0.051):
            return True  # "burn of 1,500" vs a stored net burn of -1500
    return False


def unsupported_numbers(text: str, allowed: Set[float], tolerance: float = 0.01) -> List[float]:
    """Numbers in `text` that match nothing in `allowed`."""
    return [n for n in extract_numbers(text) if not _matches(n, allowed, tolerance, allow_whole_rounding=True)]


_SKIP_FIELDS = {"currency", "data_status"}


def verify_extracted_inputs(
    inputs: FinancialInputs,
    source_text: str,
    tolerance: float = 0.005,
) -> Tuple[FinancialInputs, List[str]]:
    """
    Drops any extracted value that cannot be found in the source text.
    Returns the cleaned inputs and the names of dropped fields.
    """
    source_numbers = set(extract_numbers(source_text))
    data = inputs.model_dump()
    dropped: List[str] = []

    for field, value in list(data.items()):
        if field in _SKIP_FIELDS or value is None:
            continue
        if isinstance(value, list):
            kept = []
            for event in value:
                numbers = [v for v in event.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
                if all(_matches(float(n), source_numbers, tolerance) for n in numbers):
                    kept.append(event)
                else:
                    dropped.append(f"{field}[month {event.get('month')}]")
            data[field] = kept
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            if not _matches(float(value), source_numbers, tolerance):
                as_percent = float(value) * 100
                if "pct" in field and 0 < abs(value) < 1 and _matches(as_percent, source_numbers, tolerance):
                    data[field] = round(as_percent, 6)  # model wrote 8% as 0.08; the founder said 8
                    continue
                dropped.append(field)
                data[field] = None

    return FinancialInputs.model_validate(data), dropped
