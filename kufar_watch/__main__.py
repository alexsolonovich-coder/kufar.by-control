from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from kufar_watch.chat import (
    conversation_for_ad,
    conversation_messages,
    list_conversations,
    load_token,
    message_is_mine,
    message_text,
    send_text,
)
from kufar_watch.client import KufarError, fetch_item, search_ads
from kufar_watch.config import Config, apply_overrides, load_config
from kufar_watch.match import Decision, evaluate, param_value
from kufar_watch.state import load_seen, save_seen
from kufar_watch.talk import confirm_code, no_bargain, opening_message, plan_reply

ROOT = Path(__file__).resolve().parent.parent


def add_filter_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", default=str(ROOT / "config.toml"))
    parser.add_argument("--battery-min", type=int, help="Минимальная ёмкость батареи, %")
    parser.add_argument("--battery-max", type=int, help="Максимальная ёмкость батареи, %")
    parser.add_argument("--cycles-max", type=int, help="Максимальное число циклов")
    parser.add_argument("--require-cycles", action="store_true", help="Пропускать объявления без циклов")
    parser.add_argument("--near-ideal", action="store_true", help="Принимать состояние близкое к идеальному")
    parser.add_argument("--region", type=int, help="Регион Kufar, 0 — вся Беларусь")
    parser.add_argument("--price-max", type=int, help="Максимальная цена, BYN")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Отслеживание новых объявлений iPhone 15 Plus на Kufar."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("scan", help="Показать текущие объявления и решение по каждому")
    watch = sub.add_parser("watch", help="Следить за новыми объявлениями")
    once = sub.add_parser("once", help="Проверить новые объявления один раз")
    chat = sub.add_parser("chat", help="Подготовить вопросы продавцам и торг до целевой цены")
    chat.add_argument("--send", action="store_true", help="Отправить подготовленные сообщения")
    chat.add_argument("--confirm", help="Код подтверждения из предпросмотра")
    for command in (scan, watch, once, chat):
        add_filter_flags(command)
    return parser


def config_from_args(args: argparse.Namespace) -> Config:
    config = load_config(Path(args.config))
    return apply_overrides(
        config,
        battery_min_percent=args.battery_min,
        battery_max_percent=args.battery_max,
        cycles_max=args.cycles_max,
        require_cycles=True if args.require_cycles else None,
        accept_near_ideal=True if args.near_ideal else None,
        region=args.region,
        price_max_byn=args.price_max,
    )


def load_listings(config: Config) -> list[dict[str, Any]]:
    ads = search_ads(
        category=config.category,
        brand=config.brand,
        model=config.model,
        condition=config.condition,
        region=config.region,
        price_min_byn=config.price_min_byn,
        price_max_byn=config.price_max_byn,
        page_size=config.page_size,
    )
    detailed: list[dict[str, Any]] = []
    for ad in ads:
        item = fetch_item(int(ad["ad_id"]))
        detailed.append(item)
        time.sleep(config.request_pause_seconds)
    return detailed


def format_price(price: float | None) -> str:
    if price is None:
        return "договорная"
    if price.is_integer():
        return f"{int(price)} р."
    return f"{price:.2f} р."


def print_decision(ad: dict[str, Any], decision: Decision, show_match: bool = True) -> None:
    parsed = decision.parsed
    battery = f"{parsed.battery_percent}%" if parsed.battery_percent is not None else "не указана"
    cycles = str(parsed.cycles) if parsed.cycles is not None else "не указаны"
    if show_match:
        mark = "ПОДХОДИТ" if decision.matched else "нет"
    else:
        mark = "идеал"
    print(f"[{mark}] {ad.get('ad_link')}")
    print(f"  {ad.get('subject')}")
    print(
        f"  {format_price(decision.price_byn)} · {decision.location} · {decision.memory} · "
        f"батарея {battery} · циклы {cycles} · состояние: {parsed.condition}"
    )
    if parsed.battery_replaced:
        print("  батарея менялась")
    if decision.reasons:
        print("  " + "; ".join(decision.reasons))


def listing_text(ad: dict[str, Any]) -> str:
    return f"{ad.get('subject') or ''}\n{ad.get('body') or ''}\n{param_value(ad, 'auction')}"


def draft_for(ad: dict[str, Any], decision: Decision, config: Config) -> str:
    closed = no_bargain(listing_text(ad)) or "без торга" in param_value(ad, "auction").lower()
    return opening_message(decision.price_byn, config.target_price_byn, closed)


def print_draft(ad: dict[str, Any], decision: Decision, config: Config) -> str:
    text = draft_for(ad, decision, config)
    print("  Черновик продавцу:")
    print(f"  {text}")
    return text


def scan(config: Config) -> int:
    listings = load_listings(config)
    matched = 0
    print(f"Сейчас на Kufar: {len(listings)} объявления iPhone 15 Plus")
    if not config.battery_threshold_set:
        print("Порог батареи не задан. Показаны кандидаты с идеальным состоянием и тем, что удалось прочитать про батарею.")
    for ad in listings:
        decision = evaluate(ad, config)
        if config.battery_threshold_set:
            if decision.matched or decision.parsed.condition in {"ideal", "near"}:
                print_decision(ad, decision)
            if decision.matched:
                print_draft(ad, decision, config)
                matched += 1
        elif decision.parsed.condition == "ideal":
            print_decision(ad, decision, show_match=False)
            matched += 1
    if config.battery_threshold_set:
        print(f"Подходит под фильтр: {matched}")
    else:
        print(f"С идеальным состоянием: {matched}")
    return 0


def check_new(config: Config, *, seed_if_empty: bool) -> int:
    if not config.battery_threshold_set:
        print("Задайте минимальную ёмкость батареи: --battery-min 90 или battery_min_percent в config.toml")
        return 2
    state_path = ROOT / config.state_path
    seen = load_seen(state_path)
    listings = load_listings(config)
    current_ids = {int(ad["ad_id"]) for ad in listings}
    if seed_if_empty and not seen:
        save_seen(state_path, current_ids)
        print(f"Базовая линия сохранена: {len(current_ids)} текущих объявлений. Дальше будут только новые.")
        matched_now = [ad for ad in listings if evaluate(ad, config).matched]
        print(f"Из них уже подходят под фильтр: {len(matched_now)}")
        for ad in matched_now:
            decision = evaluate(ad, config)
            print_decision(ad, decision)
            print_draft(ad, decision, config)
        return 0

    fresh = [ad for ad in listings if int(ad["ad_id"]) not in seen]
    matched = 0
    stamp = datetime.now(timezone.utc).strftime("%H:%M UTC")
    if not fresh:
        print(f"{stamp}: новых объявлений нет")
    for ad in fresh:
        decision = evaluate(ad, config)
        if decision.matched:
            matched += 1
            print("Новое объявление подходит:")
            print_decision(ad, decision)
            print_draft(ad, decision, config)
        seen.add(int(ad["ad_id"]))
    save_seen(state_path, seen | current_ids)
    if fresh and not matched:
        print(f"{stamp}: новых объявлений {len(fresh)}, под фильтр не подошло ни одно")
    return 0


def _latest_seller_reply(messages: list[dict[str, Any]]) -> str | None:
    for message in reversed(messages):
        if not message_is_mine(message):
            text = message_text(message)
            if text:
                return text
    return None


def chat(config: Config, *, send: bool, confirm: str | None) -> int:
    listings = load_listings(config)
    outgoing: list[tuple[str, str, dict[str, Any], str | None]] = []
    print(f"Цель торга: {config.target_price_byn} р. или ниже")
    token = load_token()
    conversations = list_conversations(token) if token else []
    for ad in listings:
        decision = evaluate(ad, config)
        if not decision.matched:
            continue
        ad_id = int(ad["ad_id"])
        print_decision(ad, decision)
        conversation = conversation_for_ad(conversations, ad_id) if token else None
        conversation_id = None
        text = draft_for(ad, decision, config)
        if conversation:
            conversation_id = str(conversation.get("conversation_id") or conversation.get("id") or "")
            messages = conversation_messages(token, conversation_id) if token and conversation_id else []
            reply = _latest_seller_reply(messages)
            if reply:
                price_asks = sum(1 for message in messages if message_is_mine(message)) or 1
                plan = plan_reply(
                    reply,
                    target_price_byn=config.target_price_byn,
                    price_asks=price_asks,
                    max_price_asks=config.max_price_asks,
                )
                print(f"  Ответ продавца: {reply}")
                print(f"  {plan.note}")
                if plan.action == "stop" or not plan.text:
                    continue
                text = plan.text
            elif messages:
                print("  Первое сообщение уже отправлено, ответа пока нет.")
                continue
        print("  Сообщение:")
        print(f"  {text}")
        outgoing.append((str(ad_id), text, ad, conversation_id or None))

    if not outgoing:
        print("Нет сообщений к отправке.")
        return 0
    code = confirm_code([(ad_id, text) for ad_id, text, _ad, _conversation in outgoing])
    if not send:
        print("Сообщения не отправлены. Для отправки нужен KUFAR_TOKEN и команда:")
        print(f"  python3 -m kufar_watch chat --send --confirm {code}")
        return 0
    if not token:
        print("Нет KUFAR_TOKEN. Сообщения не отправлены.")
        return 2
    if confirm != code:
        print("Отправка не выполнена. Проверьте тексты и повторите с кодом:")
        print(f"  --confirm {code}")
        return 2
    for ad_id, text, _ad, conversation_id in outgoing:
        if conversation_id:
            send_text(token, text, conversation_id=conversation_id)
        else:
            send_text(token, text, ad_id=int(ad_id))
        print(f"Отправлено продавцу объявления {ad_id}")
        time.sleep(config.request_pause_seconds)
    return 0


def watch(config: Config) -> int:
    print(f"Проверка каждые {config.interval_seconds} с. Остановка: Ctrl+C")
    check_new(config, seed_if_empty=True)
    while True:
        time.sleep(config.interval_seconds)
        try:
            check_new(config, seed_if_empty=False)
        except KufarError as exc:
            print(f"Проверка не удалась: {exc}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = config_from_args(args)
    try:
        if args.command == "scan":
            return scan(config)
        if args.command == "once":
            return check_new(config, seed_if_empty=True)
        if args.command == "watch":
            return watch(config)
        if args.command == "chat":
            return chat(config, send=args.send, confirm=args.confirm)
    except KufarError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nОстановлено")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
