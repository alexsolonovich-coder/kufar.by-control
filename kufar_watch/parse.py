from __future__ import annotations

import re
from dataclasses import dataclass


def normalize(text: str) -> str:
    lowered = text.lower().replace("ё", "е")
    return re.sub(r"\s+", " ", lowered).strip()


IDEAL_PATTERNS = [
    r"идеальн\w*\s+состоян",
    r"состоян\w*.{0,24}идеал",
    r"\bидеальный\b",
    r"\bидеален\b",
    r"в\s+идеале\b",
    r"как\s+нов",
    r"состояни\w*\s+нового",
    r"состояни\w*\s+буквальн\w*\s+нового",
    r"10\s*/\s*10",
]

NEAR_PATTERNS = [
    r"близк\w*\s+к\s+идеал",
    r"почти\s+как\s+нов",
    r"9\s*/\s*10",
]

DAMAGE_PATTERNS = [
    r"царапин",
    r"скол",
    r"трещин",
    r"коцк",
    r"потертост",
    r"вмятин",
    r"разбит",
    r"след\w*\s+(использован|эксплуатац)",
    r"грейд",
    r"нюанс",
    r"дефект",
    r"замен\w*\s+экран",
    r"экран\w*\s+замен",
    r"стоит\s+новый\s+.{0,20}дисплей",
    r"дисплей\w*\s+замен",
]

REPAIR_PATTERNS = [
    r"ремонт",
    r"вскрывал",
    r"вскрыт",
    r"восстановлен",
    r"\bref\b",
]

BATTERY_PATTERNS = [
    r"(?:акб|аккумулятор\w*|батаре[яи]|аккум|battery)\s*[-:]?\s*(\d{2,3})\s*%?",
    r"(\d{2,3})\s*%\s*(?:акб|аккумулятор\w*|батаре[яи]|аккум)",
    r"состояни[ея]\s+аккумулятор\w*\s*[-:]?\s*(\d{2,3})",
    r"заряд\s+батареи\s+(\d{2,3})",
    r"процент\s+зарядки\s+(\d{2,3})",
    r"батарея\s*[-:]\s*(\d{2,3})",
]

CYCLE_PATTERNS = [
    r"(\d{2,4})\s*цикл",
    r"цикл\w*\s*[-:]?\s*(\d{2,4})",
    r"кол-?во\s+циклов\s*[-:]?\s*(\d{2,4})",
]

REPLACED_BATTERY_PATTERNS = [
    r"(?:акб|аккумулятор\w*|батаре[яи]|аккум).{0,24}мен[яе]",
    r"мен[яе].{0,24}(?:акб|аккумулятор\w*|батаре[яи]|аккум)",
    r"нов(?:ая|ый)\s+(?:акб|аккумулятор|батаре)",
]


@dataclass(frozen=True)
class ParsedListing:
    condition: str
    battery_percent: int | None
    battery_values: tuple[int, ...]
    cycles: int | None
    battery_replaced: bool
    mentions_target_model: bool
    mentions_other_iphone: bool


def _has_any(text: str, patterns: list[str]) -> bool:
    return any(re.search(pattern, text) for pattern in patterns)


NEGATION_BEFORE = re.compile(r"\b(не|без|нет|нету|ни|никаких)\b")
NEGATION_AFTER = re.compile(r"\b(нет|нету|не было|не был\w*|отсутств\w*)\b")


def _clause_before(text: str, start: int) -> str:
    before = text[max(0, start - 36) : start]
    return re.split(r"[.!?]", before)[-1]


def _clause_after(text: str, end: int) -> str:
    after = text[end : end + 28]
    return re.split(r"[.!?]", after)[0]


def _negated(text: str, start: int, end: int) -> bool:
    before = _clause_before(text, start)
    after = _clause_after(text, end)
    return bool(NEGATION_BEFORE.search(before) or NEGATION_AFTER.search(after))


def _has_unnegated(text: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            if not _negated(text, match.start(), match.end()):
                return True
    return False


def classify_condition(text: str) -> str:
    normalized = normalize(text)
    if _has_unnegated(normalized, DAMAGE_PATTERNS) or _has_unnegated(normalized, REPAIR_PATTERNS):
        return "rejected"
    if _has_any(normalized, NEAR_PATTERNS) and not _has_any(normalized, [r"(?<!близкое к )(?<!близко к )идеал"]):
        return "near"
    if _has_any(normalized, IDEAL_PATTERNS):
        # «близкое к идеальному» contains «идеал», so near wins when that is the only ideal claim.
        if _has_any(normalized, NEAR_PATTERNS) and not _has_any(
            normalized,
            [r"идеальн\w*\s+состоян", r"\bидеальный\b", r"\bидеален\b", r"как\s+нов", r"состояни\w*\s+нового", r"10\s*/\s*10"],
        ):
            return "near"
        return "ideal"
    if _has_any(normalized, NEAR_PATTERNS):
        return "near"
    return "unknown"


def parse_battery(text: str) -> tuple[int | None, tuple[int, ...]]:
    normalized = normalize(text)
    found: list[int] = []
    for pattern in BATTERY_PATTERNS:
        for match in re.finditer(pattern, normalized):
            value = int(match.group(1))
            if 50 <= value <= 100:
                found.append(value)
    unique = tuple(sorted(set(found)))
    if not unique:
        return None, ()
    # Если продавец указал несколько разных значений, берём меньшее.
    return min(unique), unique


def parse_cycles(text: str) -> int | None:
    normalized = normalize(text)
    found: list[int] = []
    for pattern in CYCLE_PATTERNS:
        for match in re.finditer(pattern, normalized):
            value = int(match.group(1))
            if 1 <= value <= 5000:
                found.append(value)
    if not found:
        return None
    return max(found)


def battery_replaced(text: str) -> bool:
    normalized = normalize(text)
    return _has_any(normalized, REPLACED_BATTERY_PATTERNS)


def model_mentions(text: str) -> tuple[bool, bool]:
    normalized = normalize(text)
    target = bool(
        re.search(r"iphone\s*15\s*(?:plus|плюс|\+)", normalized)
        or re.search(r"\b15\s*(?:plus|плюс|\+)", normalized)
        or re.search(r"айфон\s*15\s*(?:plus|плюс|\+)", normalized)
    )
    other = bool(
        re.search(r"iphone\s*(?:1[1-46-9]|[6-9]|x|se)\b", normalized)
        or re.search(r"iphone\s*15\s*(?:pro)?\b(?!\s*(?:plus|плюс|\+))", normalized)
        or re.search(r"айфон\s*15\b(?!\s*(?:plus|плюс|\+))", normalized)
    )
    # «iphone 15 plus» also matches the bare «iphone 15» lookahead failure? 
    # The negative lookahead is checked at the position after «iphone 15», before optional spaces and plus.
    return target, other and not target


def parse_listing(subject: str, body: str) -> ParsedListing:
    text = f"{subject}\n{body}"
    battery, values = parse_battery(text)
    target, other = model_mentions(text)
    return ParsedListing(
        condition=classify_condition(text),
        battery_percent=battery,
        battery_values=values,
        cycles=parse_cycles(text),
        battery_replaced=battery_replaced(text),
        mentions_target_model=target,
        mentions_other_iphone=other,
    )
