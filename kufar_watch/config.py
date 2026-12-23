from __future__ import annotations

import tomllib
from dataclasses import dataclass, replace
from pathlib import Path


@dataclass(frozen=True)
class Config:
    category: int = 17010
    brand: int = 5
    model: int = 6086
    condition: str = "used"
    region: int = 0
    price_min_byn: int = 0
    price_max_byn: int = 0
    page_size: int = 50
    require_ideal: bool = True
    accept_near_ideal: bool = False
    battery_min_percent: int = 0
    battery_max_percent: int = 100
    cycles_max: int = 0
    require_battery: bool = True
    require_cycles: bool = False
    reject_replaced_battery: bool = False
    reject_repaired: bool = True
    interval_seconds: int = 300
    request_pause_seconds: float = 0.25
    state_path: str = "data/seen.json"
    target_price_byn: int = 1100
    max_price_asks: int = 2
    talk_state_path: str = "data/talks.json"

    @property
    def battery_threshold_set(self) -> bool:
        return self.battery_min_percent > 0


def load_config(path: Path) -> Config:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    search = raw.get("search", {})
    filters = raw.get("filters", {})
    watch = raw.get("watch", {})
    talk = raw.get("talk", {})
    return Config(
        category=int(search.get("category", 17010)),
        brand=int(search.get("brand", 5)),
        model=int(search.get("model", 6086)),
        condition=str(search.get("condition", "used")),
        region=int(search.get("region", 0)),
        price_min_byn=int(search.get("price_min_byn", 0)),
        price_max_byn=int(search.get("price_max_byn", 0)),
        page_size=int(search.get("page_size", 50)),
        require_ideal=bool(filters.get("require_ideal", True)),
        accept_near_ideal=bool(filters.get("accept_near_ideal", False)),
        battery_min_percent=int(filters.get("battery_min_percent", 0)),
        battery_max_percent=int(filters.get("battery_max_percent", 100)),
        cycles_max=int(filters.get("cycles_max", 0)),
        require_battery=bool(filters.get("require_battery", True)),
        require_cycles=bool(filters.get("require_cycles", False)),
        reject_replaced_battery=bool(filters.get("reject_replaced_battery", False)),
        reject_repaired=bool(filters.get("reject_repaired", True)),
        interval_seconds=int(watch.get("interval_seconds", 300)),
        request_pause_seconds=float(watch.get("request_pause_seconds", 0.25)),
        state_path=str(watch.get("state_path", "data/seen.json")),
        target_price_byn=int(talk.get("target_price_byn", 1100)),
        max_price_asks=int(talk.get("max_price_asks", 2)),
        talk_state_path=str(talk.get("state_path", "data/talks.json")),
    )


def apply_overrides(config: Config, **overrides: object) -> Config:
    clean = {key: value for key, value in overrides.items() if value is not None}
    return replace(config, **clean)
