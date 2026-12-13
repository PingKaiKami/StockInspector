import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from stockinspector.excel import LATEST_NAME, write_excel
from stockinspector.quotes import normalize_code, parse_message, split_codes

# 證交所 MIS API 實際回傳格式（節錄）
TSMC = {
    "c": "2330", "n": "台積電", "ex": "tse", "d": "20261211", "t": "13:30:00",
    "z": "2010.0000", "y": "2110.0000", "o": "2010.0000", "h": "2035.0000", "l": "2000.0000",
    "v": "32658", "a": "2015.0000_2020.0000_", "b": "2010.0000_2005.0000_",
    "trade": {"t": "13:30:00", "v": 3296, "z": "2010.0000"},
}
NO_TRADE_TICK = {**TSMC, "z": "-", "trade": {"z": "2005.0000"}}
OTHER_MARKET = {"tv": "-", "s": "-", "c": "", "z": "-"}


class ParseTests(unittest.TestCase):
    def test_parse_full_quote(self):
        q = parse_message(TSMC)
        self.assertEqual((q.code, q.name, q.market, q.date), ("2330", "台積電", "上市", "2026-12-11"))
        self.assertEqual((q.price, q.prev_close, q.change), (2010.0, 2110.0, -100.0))
        self.assertEqual(q.change_pct, -4.74)
        self.assertEqual((q.bid, q.ask, q.volume, q.time), (2010.0, 2015.0, 32658, "13:30:00"))

    def test_fallback_price_when_no_trade_in_tick(self):
        self.assertEqual(parse_message(NO_TRADE_TICK).price, 2005.0)

    def test_other_market_placeholder_is_skipped(self):
        self.assertIsNone(parse_message(OTHER_MARKET))

    def test_normalize_code(self):
        self.assertEqual(normalize_code(" 2330.tw "), "2330")
        self.assertEqual(normalize_code("6488.TWO"), "6488")
        self.assertEqual(normalize_code("00679b"), "00679B")
        self.assertIsNone(normalize_code("台積電"))

    def test_split_codes(self):
        valid, invalid = split_codes("2330, 0050、2330\nabc 6488.TWO")
        self.assertEqual(valid, ["2330", "0050", "6488"])
        self.assertEqual(invalid, ["abc"])


class ExcelTests(unittest.TestCase):
    def test_write_excel(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, warnings = write_excel([parse_message(TSMC)], Path(tmp))
            self.assertEqual(path.name, "watchlist_2026-12-11.xlsx")
            self.assertEqual(warnings, [])
            ws = load_workbook(Path(tmp) / LATEST_NAME).active
            self.assertEqual(ws["B2"].value, "台積電")
            self.assertEqual(ws["E2"].value, 2010.0)


if __name__ == "__main__":
    unittest.main()
