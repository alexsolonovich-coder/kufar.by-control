import unittest

from kufar_watch.parse import classify_condition, model_mentions, parse_battery, parse_cycles, parse_listing


class ParseTests(unittest.TestCase):
    def test_ideal_without_battery(self) -> None:
        text = "Телефон в идеальном состоянии, всегда был в чехле. В ремонте никогда не был."
        self.assertEqual(classify_condition(text), "ideal")
        self.assertEqual(parse_battery(text), (None, ()))

    def test_ideal_with_battery(self) -> None:
        parsed = parse_listing(
            "iPhone 15 PLUS идеальный",
            "акб 87%, идеальное состояние. никогда не вскрывался ничего не менялось",
        )
        self.assertEqual(parsed.condition, "ideal")
        self.assertEqual(parsed.battery_percent, 87)

    def test_like_new_and_battery_charge_wording(self) -> None:
        parsed = parse_listing(
            "IPHONE 15 Plus. 92% батарея",
            "Состояние нового, ни одной царапинки. Заряд батареи 92%.",
        )
        self.assertEqual(parsed.condition, "ideal")
        self.assertEqual(parsed.battery_percent, 92)

    def test_battery_without_percent_sign(self) -> None:
        self.assertEqual(parse_battery("батарея-85. заряд держит хорошо")[0], 85)
        self.assertEqual(parse_battery("процент зарядки 85%")[0], 85)
        self.assertEqual(parse_battery("АКБ 94 оригинал")[0], 94)
        self.assertEqual(parse_battery("100%АКБ с гарантией")[0], 100)

    def test_cycles(self) -> None:
        self.assertEqual(parse_cycles("Состояние аккумулятора - 83%. Кол-во циклов - 822."), 822)

    def test_scratches_reject_even_if_seller_says_ideal(self) -> None:
        text = "Отличное состояние (две микро-микро царапины на экране - их так и не видно, в остальном - идеален). АКБ 87%"
        self.assertEqual(classify_condition(text), "rejected")

    def test_display_replacement_is_not_ideal(self) -> None:
        text = "Состояние хорошее, минимальные следы использования. АКБ 91%. Стоит новый оригинальный дисплей"
        self.assertEqual(classify_condition(text), "rejected")

    def test_near_ideal(self) -> None:
        self.assertEqual(classify_condition("Состояние близкое к идеальному. НОВАЯ АКБ 100%"), "near")
        self.assertEqual(classify_condition("Состояние почти как новый, аккумулятор 86%"), "near")

    def test_negated_defects_stay_ideal(self) -> None:
        samples = [
            "Состояние идеальное. Проблем и нюансов нету. Аккумулятор 87%",
            "в идеальном состоянии. Ни одной царапины и скола. Не был в ремонте. Акб 85 %.",
            "Телефон в идеальном состоянии, без сколов и царапин. батарея-85.",
        ]
        for text in samples:
            self.assertEqual(classify_condition(text), "ideal", text)

    def test_functions_working_ideally_is_not_cosmetic_ideal(self) -> None:
        text = "Телефон в отличном состоянии, без сколов и царапин. Face ID и все функции работают идеально. Аккумулятор 87%"
        self.assertNotEqual(classify_condition(text), "ideal")

    def test_screen_replacement_rejects_like_new_claim(self) -> None:
        text = "состояние буквального нового телефона, без каких либо царапин. Была замена экрана на новый"
        self.assertEqual(classify_condition(text), "rejected")

    def test_replaced_battery_flag(self) -> None:
        parsed = parse_listing("IPhone 15 plus", "Состояние отличное. Аккум 100%(менялся).")
        self.assertTrue(parsed.battery_replaced)
        self.assertEqual(parsed.battery_percent, 100)
        self.assertNotEqual(parsed.condition, "ideal")

    def test_other_model_in_text(self) -> None:
        target, other = model_mentions("Продам iPhone 15 в красивом цвете")
        self.assertFalse(target)
        self.assertTrue(other)
        target, other = model_mentions("iPhone 15 Plus 128gb")
        self.assertTrue(target)
        self.assertFalse(other)


if __name__ == "__main__":
    unittest.main()
