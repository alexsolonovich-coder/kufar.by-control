import unittest

from kufar_watch.talk import confirm_code, opening_message, plan_reply, seller_prices


class TalkTests(unittest.TestCase):
    def test_opening_asks_questions_and_offers_target_price(self) -> None:
        text = opening_message(1280, 1100, bargain_closed=False)
        self.assertIn("процент батареи", text)
        self.assertIn("циклов", text)
        self.assertIn("1100", text)
        self.assertIn("ремонте", text)

    def test_opening_skips_discount_when_price_already_fits(self) -> None:
        text = opening_message(1100, 1100, bargain_closed=False)
        self.assertNotIn("1100", text)
        self.assertIn("посмотреть", text)

    def test_opening_still_asks_when_listing_says_no_bargain(self) -> None:
        text = opening_message(1200, 1100, bargain_closed=True)
        self.assertIn("без торга", text)
        self.assertIn("1100", text)

    def test_reply_with_lower_price_is_accepted(self) -> None:
        plan = plan_reply("Могу отдать за 1050", target_price_byn=1100, price_asks=1, max_price_asks=2)
        self.assertEqual(plan.action, "price_ok")
        self.assertEqual(plan.offered_price, 1050)

    def test_reply_above_target_gets_second_ask(self) -> None:
        plan = plan_reply("Цена 1200, торг небольшой", target_price_byn=1100, price_asks=1, max_price_asks=2)
        self.assertEqual(plan.action, "ask_again")
        self.assertIn("1100", plan.text or "")

    def test_second_refusal_stops(self) -> None:
        plan = plan_reply("Нет, без торга", target_price_byn=1100, price_asks=2, max_price_asks=2)
        self.assertEqual(plan.action, "stop")
        self.assertIsNone(plan.text)

    def test_battery_percent_is_not_read_as_price(self) -> None:
        self.assertEqual(seller_prices("Батарея 87%, циклов 400"), [])

    def test_confirm_code_changes_with_text(self) -> None:
        first = confirm_code([("1", "привет")])
        second = confirm_code([("1", "привет!")])
        self.assertEqual(len(first), 12)
        self.assertNotEqual(first, second)


if __name__ == "__main__":
    unittest.main()
