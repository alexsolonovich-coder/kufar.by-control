import unittest

from kufar_watch.config import Config
from kufar_watch.match import evaluate


def ad(subject: str, body: str, model: str = "iPhone 15 Plus") -> dict:
    return {
        "subject": subject,
        "body": body,
        "price_byn": "120000",
        "ad_parameters": [
            {"p": "phones_model", "vl": model},
            {"p": "region", "vl": "Минск"},
            {"p": "area", "vl": "Центральный"},
            {"p": "phablet_phones_memory", "vl": "128 ГБ"},
            {"p": "condition", "vl": "Б/у"},
        ],
    }


class MatchTests(unittest.TestCase):
    def test_matches_ideal_phone_above_battery_threshold(self) -> None:
        config = Config(battery_min_percent=90, require_battery=True)
        decision = evaluate(
            ad("iPhone 15 Plus", "Идеальное состояние, без царапин. АКБ 94%"),
            config,
        )
        self.assertTrue(decision.matched)

    def test_rejects_battery_below_threshold(self) -> None:
        config = Config(battery_min_percent=90)
        decision = evaluate(
            ad("iPhone 15 Plus", "Идеальное состояние. АКБ 87%"),
            config,
        )
        self.assertFalse(decision.matched)
        self.assertTrue(any("ниже" in reason for reason in decision.reasons))

    def test_rejects_missing_battery_when_required(self) -> None:
        config = Config(battery_min_percent=90, require_battery=True)
        decision = evaluate(ad("iPhone 15 Plus", "Телефон в идеальном состоянии."), config)
        self.assertFalse(decision.matched)

    def test_rejects_too_many_cycles(self) -> None:
        config = Config(battery_min_percent=80, cycles_max=500, require_battery=True)
        decision = evaluate(
            ad("iPhone 15 Plus", "Идеальное состояние. АКБ 88%. Циклов 822."),
            config,
        )
        self.assertFalse(decision.matched)

    def test_rejects_wrong_model_text(self) -> None:
        config = Config(battery_min_percent=80)
        decision = evaluate(
            ad("iPhone 15", "Продам iPhone 15. Состояние идеальное. АКБ 90%"),
            config,
        )
        self.assertFalse(decision.matched)


if __name__ == "__main__":
    unittest.main()
