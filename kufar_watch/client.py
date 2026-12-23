from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

SEARCH_URL = "https://api.kufar.by/search-api/v2/search/rendered-paginated"
ITEM_URL = "https://api.kufar.by/search-api/v2/item/{ad_id}/rendered"
USER_AGENT = "Mozilla/5.0 (compatible; kufar-personal-watch/1.0)"


class KufarError(RuntimeError):
    pass


def _get_json(url: str, retries: int = 3) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Origin": "https://www.kufar.by",
            "Referer": "https://www.kufar.by/",
        },
    )
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = response.read().decode("utf-8")
            data = json.loads(payload)
            if not isinstance(data, dict):
                raise KufarError(f"Неожиданный ответ Kufar: {url}")
            return data
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = exc
            time.sleep(1.5 * (attempt + 1))
    raise KufarError(f"Kufar не ответил: {url}: {last_error}")


def search_ads(
    *,
    category: int,
    brand: int,
    model: int,
    condition: str,
    region: int,
    price_min_byn: int,
    price_max_byn: int,
    page_size: int,
) -> list[dict[str, Any]]:
    params: dict[str, str] = {
        "cat": str(category),
        "pb": str(brand),
        "phm": str(model),
        "sort": "lst.d",
        "size": str(page_size),
        "lang": "ru",
    }
    if condition == "used":
        params["cnd"] = "1"
    elif condition == "new":
        params["cnd"] = "2"
    elif condition != "any":
        raise KufarError("condition должен быть used, new или any")
    if region:
        params["rgn"] = str(region)
    if price_min_byn or price_max_byn:
        low = price_min_byn * 100
        high = (price_max_byn or 9_999_999) * 100
        params["prc"] = f"r:{low},{high}"
        params["cur"] = "BYR"

    ads: list[dict[str, Any]] = []
    cursor: str | None = None
    seen_cursors: set[str] = set()
    while True:
        page_params = dict(params)
        if cursor:
            page_params["cursor"] = cursor
        data = _get_json(SEARCH_URL + "?" + urllib.parse.urlencode(page_params))
        batch = data.get("ads") or []
        if not isinstance(batch, list):
            raise KufarError("В ответе поиска нет списка объявлений")
        ads.extend(batch)
        cursor = _next_cursor(data)
        if not cursor or cursor in seen_cursors or not batch:
            break
        seen_cursors.add(cursor)
    return ads


def fetch_item(ad_id: int) -> dict[str, Any]:
    data = _get_json(ITEM_URL.format(ad_id=ad_id) + "?lang=ru")
    result = data.get("result")
    if not isinstance(result, dict):
        raise KufarError(f"Объявление {ad_id} не открылось")
    return result


def _next_cursor(data: dict[str, Any]) -> str | None:
    pagination = data.get("pagination") or {}
    pages = pagination.get("pages") or []
    for page in pages:
        if page.get("label") == "next" and page.get("token"):
            return str(page["token"])
    return None
