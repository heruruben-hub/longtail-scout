import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import scout


BONK = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
NOW = datetime(2026, 12, 7, tzinfo=timezone.utc)


def pool(name="TOKEN / SOL", reserve="200000", volume="50000", buys=60, sells=40, traders=80):
    return {
        "id": "solana_Pool111111111111111111111111111111111111",
        "attributes": {
            "address": "Pool111111111111111111111111111111111111",
            "name": name,
            "reserve_in_usd": reserve,
            "volume_usd": {"h1": "1000", "h6": "10000", "h24": volume},
            "price_change_percentage": {"h1": "1", "h6": "2", "h24": "3"},
            "transactions": {"h24": {"buys": buys, "sells": sells, "unique_traders": traders}},
            "pool_created_at": "2026-01-01T00:00:00Z",
        },
        "relationships": {
            "base_token": {"data": {"id": f"solana_{BONK}"}},
            "quote_token": {"data": {"id": "solana_So11111111111111111111111111111111111111112"}},
            "dex": {"data": {"id": "orca"}},
        },
    }


def token(**overrides):
    data = {
        "name": "Example",
        "symbol": "EX",
        "decimals": 6,
        "price_usd": "0.10",
        "fdv_usd": "1000000",
        "market_cap_usd": "900000",
        "total_reserve_in_usd": "200000",
        "volume_usd": {"h24": "50000"},
        "coingecko_coin_id": "example",
    }
    data.update(overrides)
    return data


class ScoutTests(unittest.TestCase):
    def test_validate_mint(self):
        self.assertEqual(scout.validate_mint(BONK), BONK)
        with self.assertRaises(scout.ScoutError):
            scout.validate_mint("not-a-mint")
        with self.assertRaises(scout.ScoutError):
            scout.validate_mint("1111111111111111111111111111111")

    def test_clean_token_scores_high(self):
        result = scout.build_result(
            BONK,
            token(total_reserve_in_usd="300000"),
            [pool(reserve="150000")],
            {"market_cap": 900000, "rank": 100},
            {"mint_authority": None, "freeze_authority": None, "supply_ui": "10000000"},
            sources=["fixture"],
            now=NOW,
        )
        self.assertEqual(result["risk_score"], 100)
        self.assertEqual(result["deductions"], [])

    def test_structural_flags_are_transparent(self):
        result = scout.build_result(
            BONK,
            token(
                fdv_usd="10000000",
                market_cap_usd=None,
                total_reserve_in_usd="5000",
                volume_usd={"h24": "500"},
                coingecko_coin_id=None,
            ),
            [pool(reserve="5000", volume="500", buys=10, sells=90, traders=5)],
            None,
            {"mint_authority": USDC, "freeze_authority": USDC, "supply_ui": "1000"},
            sources=["fixture"],
            now=NOW,
        )
        codes = {item["code"] for item in result["deductions"]}
        self.assertTrue(
            {"mint_authority_live", "freeze_authority_live", "thin_liquidity", "no_coingecko_listing"} <= codes
        )
        self.assertLess(result["risk_score"], 20)
        self.assertIn("higher = fewer structural red flags", scout.memo(result))

    def test_reserve_anomaly_is_flagged_not_used_for_concentration(self):
        result = scout.build_result(
            USDC,
            token(total_reserve_in_usd="300000000", fdv_usd="8000000000", market_cap_usd="68000000000"),
            [pool(reserve="2700000000", volume="3000000")],
            {"market_cap": 68000000000, "rank": 4},
            {"mint_authority": USDC, "freeze_authority": USDC, "supply_ui": "8000000000"},
            sources=["fixture"],
            now=NOW,
        )
        self.assertTrue(result["reserve_anomaly"])
        self.assertIsNone(result["largest_pool_share"])
        self.assertIn("reserve_anomaly", {item["code"] for item in result["deductions"]})

    def test_alerts_compare_snapshots(self):
        previous = {
            "generated_at": "2026-12-06T00:00:00Z",
            "price_usd": 1.0,
            "liquidity_usd": 100000,
            "volume_h24_usd": 50000,
            "risk_score": 90,
            "mint_authority": None,
            "freeze_authority": None,
        }
        current = {
            "mint": BONK,
            "symbol": "BONK",
            "generated_at": "2026-12-07T00:00:00Z",
            "price_usd": 0.7,
            "liquidity_usd": 60000,
            "volume_h24_usd": 10000,
            "risk_score": 70,
            "mint_authority": USDC,
            "freeze_authority": None,
        }
        codes = {alert["code"] for alert in scout.compare_snapshot(previous, current)}
        self.assertEqual(
            codes,
            {"mint_authority_became_live", "score_drop", "liquidity_drop", "price_move", "volume_collapse"},
        )

    def test_watchlist_parsing_dedupes_and_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "watchlist.txt"
            path.write_text(f"# comment\n{BONK} Bonk\n{USDC}, USD Coin\n{BONK} duplicate\n", encoding="utf-8")
            entries = scout.parse_watchlist(path)
        self.assertEqual([entry["mint"] for entry in entries], [BONK, USDC])
        self.assertEqual(entries[1]["label"], "USD Coin")

    def test_html_escapes_token_data(self):
        result = scout.build_result(
            BONK,
            token(name="<script>alert(1)</script>", symbol="<EX>"),
            [pool()],
            {"market_cap": 900000},
            {"mint_authority": None, "freeze_authority": None, "supply_ui": "1"},
            sources=["fixture"],
            now=NOW,
        )
        report = scout.html_report(
            {"generated_at": "2026-12-07T00:00:00Z", "results": [result], "alerts": [], "errors": []},
            "Report",
        )
        self.assertNotIn("<script>alert(1)</script>", report)
        self.assertIn("&lt;script&gt;", report)
        self.assertIn("Data by", report)

    def test_env_loader_does_not_override_existing_value(self):
        old = os.environ.get("LONGTAIL_TEST_VALUE")
        os.environ["LONGTAIL_TEST_VALUE"] = "real"
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / ".env"
                path.write_text("LONGTAIL_TEST_VALUE=file\nLONGTAIL_TEST_NEW=loaded\n", encoding="utf-8")
                scout.load_env_file(path)
            self.assertEqual(os.environ["LONGTAIL_TEST_VALUE"], "real")
            self.assertEqual(os.environ["LONGTAIL_TEST_NEW"], "loaded")
        finally:
            if old is None:
                os.environ.pop("LONGTAIL_TEST_VALUE", None)
            else:
                os.environ["LONGTAIL_TEST_VALUE"] = old
            os.environ.pop("LONGTAIL_TEST_NEW", None)


if __name__ == "__main__":
    unittest.main()
