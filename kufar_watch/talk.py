from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from kufar_watch.parse import normalize


PRICE_RE = re.compile(
    r"(?<!\d)(\d{3,4})(?:[.,]\d{1,2})?\s*(?:р\.?|руб|byn|бел)?",
    re.IGNORECASE,
)
REFUSAL_RE = re.compile(
    r"без\s+торга|торг\s+не|не\s+готов\w*\s+сни|цена\s+окончательн|цена\s+крайн|не\s+интересует",
)


@dataclass(frozen=True)
class ReplyPlan:
    action: str
    text: str | None
    offered_price: int | None
    note: str


def no_bargain(text: str) -> bool:
    return bool(re.search(r"без\s+торга|торг\s+не\s+уместен|цена\s+крайн", normalize(text)))


def opening_message(price_byn: float | None, target_price_byn: int, bargain_closed: bool) -> str:
    questions = (
        "Здравствуйте. Интересует iPhone 15 Plus. "
        "Какой сейчас процент батареи и сколько циклов зарядки? "
        "Телефон не вскрывался и не был в ремонте? "
        "Face ID и True Tone работают, от iCloud отвязан?"
    )
    if price_byn is not None and price_byn <= target_price_byn:
        return questions + " Когда можно посмотреть телефон?"
    if bargain_closed:
        return (
            questions
            + f" Вижу, что в объявлении без торга. Если состояние подтвердится, готовы рассмотреть {target_price_byn} р.?"
        )
    return questions + f" Если всё подтвердится, готовы отдать за {target_price_byn} р. или дешевле?"


def seller_prices(text: str) -> list[int]:
    found: list[int] = []
    for match in PRICE_RE.finditer(normalize(text)):
        value = int(match.group(1))
        if 700 <= value <= 2500:
            found.append(value)
    return found


def plan_reply(
    reply: str,
    *,
    target_price_byn: int,
    price_asks: int,
    max_price_asks: int,
) -> ReplyPlan:
    prices = seller_prices(reply)
    offered = min(prices) if prices else None
    if offered is not None and offered <= target_price_byn:
        return ReplyPlan(
            action="price_ok",
            text=(
                f"Хорошо, {offered} р. подходит. "
                "Подтвердите, пожалуйста, процент батареи, циклы и что телефон не ремонтировался. "
                "Когда можно посмотреть?"
            ),
            offered_price=offered,
            note=f"продавец назвал {offered} р.",
        )
    if price_asks >= max_price_asks:
        note = "продавец не согласился на целевую цену"
        if offered is not None:
            note = f"продавец держит {offered} р."
        return ReplyPlan(action="stop", text=None, offered_price=offered, note=note)
    if REFUSAL_RE.search(normalize(reply)) or offered is not None:
        return ReplyPlan(
            action="ask_again",
            text=f"Понял вас. Могу забрать быстро. Получится {target_price_byn} р.?",
            offered_price=offered,
            note="нужна ещё одна попытка торга",
        )
    return ReplyPlan(
        action="ask_again",
        text=(
            "Спасибо. Уточните, пожалуйста, процент батареи, циклы и был ли ремонт. "
            f"И готовы ли отдать за {target_price_byn} р.?"
        ),
        offered_price=None,
        note="в ответе нет цены",
    )


def confirm_code(items: list[tuple[str, str]]) -> str:
    payload = "\n".join(f"{key}\n{text}" for key, text in items)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
