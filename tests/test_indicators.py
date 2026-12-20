import unittest

from engine.indicators.technical import (
    atr,
    bollinger,
    ema,
    macd,
    obv,
    relative_strength,
    rsi,
    sma,
    support_resistance,
)


class IndicatorTests(unittest.TestCase):
    def test_sma(self):
        values = [float(value) for value in range(1, 11)]
        series = sma(values, 3)
        self.assertIsNone(series[1])
        self.assertAlmostEqual(series[-1], 9.0)

    def test_ema_reduces_to_data(self):
        series = ema([1.0, 2.0, 3.0, 4.0], 2)
        self.assertIsNone(series[0])
        self.assertAlmostEqual(series[1], 1.5)
        self.assertGreater(series[-1], series[-2])

    def test_rsi_extremes(self):
        rising = [float(value) for value in range(1, 40)]
        falling = list(reversed(rising))
        self.assertAlmostEqual(rsi(rising, 14), 100.0)
        self.assertAlmostEqual(rsi(falling, 14), 0.0)

    def test_macd_keys(self):
        values = [100 + index * 0.5 for index in range(60)]
        result = macd(values)
        self.assertEqual(set(result), {"macd", "signal", "histogram"})
        self.assertIsNotNone(result["macd"])

    def test_atr_constant_range(self):
        highs = [10.0] * 20
        lows = [8.0] * 20
        closes = [9.0] * 20
        value = atr(highs, lows, closes, 14)
        self.assertAlmostEqual(value, 2.0, places=4)

    def test_bollinger_middle(self):
        values = [10.0] * 20
        result = bollinger(values)
        self.assertAlmostEqual(result["middle"], 10.0)
        self.assertAlmostEqual(result["upper"], 10.0)
        self.assertAlmostEqual(result["lower"], 10.0)

    def test_obv(self):
        closes = [10.0, 11.0, 10.0]
        volumes = [100.0, 200.0, 300.0]
        series = obv(closes, volumes)
        self.assertEqual(series, [0.0, 200.0, -100.0])

    def test_relative_strength(self):
        asset = [100.0] * 20 + [110.0]
        benchmark = [100.0] * 20 + [105.0]
        value = relative_strength(asset, benchmark, lookback=20)
        self.assertAlmostEqual(value, 5.0, places=4)

    def test_support_resistance(self):
        highs = [10, 11, 12, 11, 10, 9, 8, 9, 10, 9, 8, 7, 8, 9, 10]
        lows = [8, 9, 10, 9, 8, 7, 6, 7, 8, 7, 6, 5, 6, 7, 8]
        closes = [9, 10, 11, 10, 9, 8, 7, 8, 9, 8, 7, 6, 7, 8, 9]
        levels = support_resistance(highs, lows, closes, lookback=15, window=1)
        self.assertIn("support", levels)
        self.assertIn("resistance", levels)


if __name__ == "__main__":
    unittest.main()