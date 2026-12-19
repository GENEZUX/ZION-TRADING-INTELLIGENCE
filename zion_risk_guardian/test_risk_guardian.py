import unittest
from risk_guardian import evaluate_order


class RiskGuardianTests(unittest.TestCase):
    def valid(self, **changes):
        params = dict(
            side="BUY",
            amount_usd="5",
            available_usd="50",
            daily_loss_usd="0",
            exposure_usd="10",
            quote_age_seconds="2",
            order_id="demo-1",
            known_order_ids=set(),
            market_enabled=True
        )
        params.update(changes)
        return evaluate_order(**params)

    def test_valid_preliminary(self):
        self.assertTrue(self.valid()["allowed"])

    def test_market_disabled(self):
        self.assertEqual(self.valid(market_enabled=False)["reason"], "MARKET_DISABLED")

    def test_emergency_stop(self):
        self.assertEqual(self.valid(emergency_stop=True)["reason"], "EMERGENCY_STOP")

    def test_duplicate(self):
        self.assertEqual(self.valid(known_order_ids={"demo-1"})["reason"], "DUPLICATE_ORDER")

    def test_missing_history(self):
        self.assertFalse(self.valid(known_order_ids=None)["allowed"])

    def test_missing_id(self):
        self.assertFalse(self.valid(order_id="")["allowed"])

    def test_invalid_side(self):
        self.assertFalse(self.valid(side="HOLD")["allowed"])

    def test_zero_amount(self):
        self.assertFalse(self.valid(amount_usd=0)["allowed"])

    def test_negative_amount(self):
        self.assertFalse(self.valid(amount_usd=-1)["allowed"])

    def test_nonfinite(self):
        self.assertFalse(self.valid(amount_usd="NaN")["allowed"])

    def test_bool_amount(self):
        self.assertFalse(self.valid(amount_usd=True)["allowed"])

    def test_order_limit(self):
        self.assertEqual(self.valid(amount_usd="11")["reason"], "ORDER_LIMIT")

    def test_balance(self):
        self.assertEqual(self.valid(available_usd="4")["reason"], "INSUFFICIENT_BALANCE")

    def test_loss(self):
        self.assertEqual(self.valid(daily_loss_usd="20")["reason"], "DAILY_LOSS_LIMIT")

    def test_exposure(self):
        self.assertEqual(self.valid(exposure_usd="98")["reason"], "EXPOSURE_LIMIT")

    def test_stale(self):
        self.assertEqual(self.valid(quote_age_seconds="31")["reason"], "STALE_QUOTE")

    def test_negative_quote_age(self):
        self.assertFalse(self.valid(quote_age_seconds=-1)["allowed"])

    def test_negative_balance(self):
        self.assertFalse(self.valid(available_usd=-1)["allowed"])

    def test_missing_quote_age(self):
        self.assertFalse(self.valid(quote_age_seconds=None)["allowed"])
