from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from kufar_watch.config import Config
from kufar_watch.parse import ParsedListing, parse_listing


@dataclass(frozen=True)
class Decision:
    matched: bool
    reasons: tuple[str, ...]
    parsed: ParsedListing
    price_byn: float | None
    location: str
    memory: str
    model: str
    kufar_condition: str


def param_value(ad: dict[str, Any], name: str) -> str:
    for item in ad.get("ad_parameters") or []:
        if item.get("p") == name:
            return str(item.get("vl") or "")
    return ""


def price_byn(ad: dict[str, Any]) -> float | None:
    raw = ad.get("price_byn")
    if raw in (None, "", "0", 0):
        return None
    return int(raw) / 100


def evaluate(ad: dict[str, Any], config: Config) -> Decision:
    subject = str(ad.get("subject") or "")
    body = str(ad.get("body") or "")
    parsed = parse_listing(subject, body)
    reasons: list[str] = []

    model = param_value(ad, "phones_model")
    if model and model != "iPhone 15 Plus":
        reasons.append(f"модель в карточке: {model}")
    if parsed.mentions_other_iphone and not parsed.mentions_target_model:
        reasons.append("в тексте другая модель iPhone")
    if not parsed.mentions_target_model and "15 plus" not in subject.lower() and "15 plus" not in body.lower():
        # Карточка Kufar уже отфильтрована по модели, но текст может ей противоречить.
        if parsed.mentions_other_iphone:
            reasons.append("в тексте нет iPhone 15 Plus")

    if config.require_ideal:
        if parsed.condition == "ideal":
            pass
        elif parsed.condition == "near" and config.accept_near_ideal:
            pass
        elif parsed.condition == "rejected":
            reasons.append("есть следы использования, ремонт или замена")
        elif parsed.condition == "near":
            reasons.append("состояние близко к идеальному, но не идеальное")
        else:
            reasons.append("идеальное состояние не указано")
    elif config.reject_repaired and parsed.condition == "rejected":
        reasons.append("есть следы использования, ремонт или замена")

    if config.require_battery and parsed.battery_percent is None:
        reasons.append("ёмкость батареи не указана")
    if parsed.battery_percent is not None and config.battery_min_percent:
        if parsed.battery_percent < config.battery_min_percent:
            reasons.append(
                f"батарея {parsed.battery_percent}% ниже {config.battery_min_percent}%"
            )
        if parsed.battery_percent > config.battery_max_percent:
            reasons.append(
                f"батарея {parsed.battery_percent}% выше {config.battery_max_percent}%"
            )
    if config.require_cycles and parsed.cycles is None:
        reasons.append("число циклов не указано")
    if parsed.cycles is not None and config.cycles_max and parsed.cycles > config.cycles_max:
        reasons.append(f"циклов {parsed.cycles}, лимит {config.cycles_max}")
    if config.reject_replaced_battery and parsed.battery_replaced:
        reasons.append("батарея менялась")

    price = price_byn(ad)
    if price is not None:
        if config.price_min_byn and price < config.price_min_byn:
            reasons.append("цена ниже заданной")
        if config.price_max_byn and price > config.price_max_byn:
            reasons.append("цена выше заданной")

    location_parts = [param_value(ad, "region"), param_value(ad, "area")]
    location = ", ".join(part for part in location_parts if part)
    return Decision(
        matched=not reasons,
        reasons=tuple(reasons),
        parsed=parsed,
        price_byn=price,
        location=location,
        memory=param_value(ad, "phablet_phones_memory"),
        model=model or "iPhone 15 Plus",
        kufar_condition=param_value(ad, "condition"),
    )
