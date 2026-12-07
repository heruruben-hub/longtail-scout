#!/usr/bin/env python3
"""LongTail Scout — grounded due-diligence agent for long-tail Solana tokens.

The agent can inspect one mint, monitor a watchlist and alert on material
changes, or scan currently trending Solana pools. Every number in a memo is
traceable to CoinGecko/GeckoTerminal market data or a Solana JSON-RPC read.

Examples:
  python3 scout.py DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263
  python3 scout.py --watchlist watchlist.example.txt --state .scout-state.json
  python3 scout.py --trending 5 --html report.html

CoinGecko authentication, in priority order:
  COINGECKO_API_KEY      Analyst/Pro key sent to pro-api.coingecko.com
  COINGECKO_VIA_CONNECTOR=1
                         Muse custom.coingecko connector (key stays in vault)
  neither                public CoinGecko markets + GeckoTerminal onchain data
"""

from __future__ import annotations

import argparse
import html
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GT_BASE = "https://api.geckoterminal.com/api/v2"
CG_PUBLIC_BASE = "https://api.coingecko.com/api/v3"
CG_PRO_BASE = "https://pro-api.coingecko.com/api/v3"
DEFAULT_RPC = "https://api.mainnet-beta.solana.com"
BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
USER_AGENT = "LongTailScout/1.0 (+https://www.coingecko.com)"


class ScoutError(RuntimeError):
    """A user-facing failure with enough context to act on."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_env_file(path: str | Path | None = None) -> None:
    """Load a small KEY=VALUE .env file without overriding the real environment."""
    candidates: list[Path]
    if path:
        candidates = [Path(path)]
    else:
        candidates = [Path.cwd() / ".env", Path(__file__).resolve().parent / ".env"]
    seen: set[Path] = set()
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            resolved = candidate
        if resolved in seen or not candidate.is_file():
            continue
        seen.add(resolved)
        for raw_line in candidate.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def validate_mint(mint: str) -> str:
    """Validate that a string is a base58-encoded 32-byte Solana public key."""
    mint = mint.strip()
    if not 32 <= len(mint) <= 44 or any(ch not in BASE58_ALPHABET for ch in mint):
        raise ScoutError(f"invalid Solana mint address: {mint!r}")
    value = 0
    for ch in mint:
        value = value * 58 + BASE58_ALPHABET.index(ch)
    byte_length = (value.bit_length() + 7) // 8
    leading_zeroes = len(mint) - len(mint.lstrip("1"))
    if byte_length + leading_zeroes != 32:
        raise ScoutError(f"invalid Solana mint address (not 32 bytes): {mint!r}")
    return mint


def as_float(value: Any, default: float | None = 0.0) -> float | None:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _retry_delay(error: urllib.error.HTTPError | None, attempt: int) -> float:
    if error is not None:
        retry_after = error.headers.get("Retry-After") if error.headers else None
        parsed = as_float(retry_after, None)
        if parsed is not None:
            return min(max(parsed, 0.0), 10.0)
    return min(0.5 * (2**attempt), 5.0)


def _read_json_response(response: Any) -> Any:
    return json.loads(response.read().decode("utf-8"))


def request_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    timeout: float = 20.0,
    retries: int = 2,
    connector: bool = False,
) -> Any:
    """HTTP JSON request with bounded retries for transient failures."""
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        request = urllib.request.Request(
            url,
            data=data,
            headers={"Accept": "application/json", "User-Agent": USER_AGENT, **(headers or {})},
            method="POST" if data is not None else "GET",
        )
        try:
            if connector:
                # Optional Muse integration. The credential itself is injected
                # by the connector surrogate and never enters this process.
                sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
                from dynamic_credentials import add_surrogate_to_request, read_json_response

                add_surrogate_to_request(
                    request,
                    "custom.coingecko",
                    allowed_hosts=["pro-api.coingecko.com", "api.coingecko.com"],
                )
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    return read_json_response(response)
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return _read_json_response(response)
        except urllib.error.HTTPError as exc:
            last_error = exc
            body = ""
            try:
                body = exc.read().decode("utf-8", errors="replace")[:300].strip()
            except Exception:
                pass
            if exc.code not in {408, 425, 429, 500, 502, 503, 504} or attempt >= retries:
                detail = f": {body}" if body else ""
                raise ScoutError(f"HTTP {exc.code} from {urllib.parse.urlparse(url).hostname}{detail}") from exc
            time.sleep(_retry_delay(exc, attempt))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = exc
            if attempt >= retries:
                raise ScoutError(f"request failed for {urllib.parse.urlparse(url).hostname}: {exc}") from exc
            time.sleep(_retry_delay(None, attempt))
    raise ScoutError(f"request failed: {last_error}")


def coingecko_mode() -> str:
    if os.environ.get("COINGECKO_API_KEY"):
        return "api_key"
    if os.environ.get("COINGECKO_VIA_CONNECTOR"):
        return "connector"
    return "public"


def cg_get(path: str, *, timeout: float = 20.0, retries: int = 2) -> tuple[Any, str]:
    """CoinGecko GET. Returns (data, human-readable source label)."""
    mode = coingecko_mode()
    if mode == "api_key":
        key = os.environ["COINGECKO_API_KEY"]
        return (
            request_json(
                f"{CG_PRO_BASE}{path}",
                headers={"x-cg-pro-api-key": key},
                timeout=timeout,
                retries=retries,
            ),
            "CoinGecko Analyst API (pro-api.coingecko.com)",
        )
    if mode == "connector":
        return (
            request_json(f"{CG_PRO_BASE}{path}", timeout=timeout, retries=retries, connector=True),
            "CoinGecko Analyst API (pro-api.coingecko.com)",
        )
    return (
        request_json(f"{CG_PUBLIC_BASE}{path}", timeout=timeout, retries=retries),
        "CoinGecko public API (api.coingecko.com)",
    )


def onchain_get(path_suffix: str, *, timeout: float = 20.0, retries: int = 2) -> tuple[Any, str, list[str]]:
    """Read CoinGecko onchain data, falling back to GeckoTerminal when keyless.

    With an Analyst key (or connector) this uses CoinGecko's official
    /onchain endpoints. Without one, GeckoTerminal exposes the same onchain
    DEX dataset publicly. If the authenticated route fails, the fallback is
    explicit in the memo warnings rather than silently substituted.
    """
    warnings: list[str] = []
    if coingecko_mode() != "public":
        try:
            data, label = cg_get(f"/onchain{path_suffix}", timeout=timeout, retries=retries)
            return data, f"{label} /onchain{path_suffix.split('?')[0]}", warnings
        except ScoutError as exc:
            warnings.append(f"CoinGecko onchain endpoint unavailable ({exc}); used GeckoTerminal fallback.")
    data = request_json(f"{GT_BASE}{path_suffix}", timeout=timeout, retries=retries)
    return data, f"GeckoTerminal API (CoinGecko onchain data) {path_suffix.split('?')[0]}", warnings


def rpc_url() -> str:
    return os.environ.get("SOLANA_RPC_URL") or DEFAULT_RPC


def rpc(method: str, params: list[Any], *, timeout: float = 20.0, retries: int = 2) -> Any:
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    response = request_json(
        rpc_url(),
        headers={"Content-Type": "application/json"},
        data=payload,
        timeout=timeout,
        retries=retries,
    )
    if isinstance(response, dict) and response.get("error"):
        error = response["error"]
        raise ScoutError(f"Solana RPC {method} error: {error.get('message', error)}")
    return response.get("result") if isinstance(response, dict) else None


def relationship_id(item: dict[str, Any], name: str) -> str | None:
    data = ((item.get("relationships") or {}).get(name) or {}).get("data") or {}
    raw = data.get("id")
    if not raw:
        return None
    return str(raw).split("_", 1)[1] if "_" in str(raw) else str(raw)


def parse_pool(item: dict[str, Any]) -> dict[str, Any]:
    attrs = item.get("attributes") or {}
    volume = attrs.get("volume_usd") or {}
    changes = attrs.get("price_change_percentage") or {}
    tx_h24 = ((attrs.get("transactions") or {}).get("h24") or {})
    address = attrs.get("address") or relationship_id(item, "dex") or str(item.get("id", "")).split("_", 1)[-1]
    return {
        "address": address,
        "name": attrs.get("name") or "Unnamed pool",
        "dex": relationship_id(item, "dex"),
        "base_mint": relationship_id(item, "base_token"),
        "quote_mint": relationship_id(item, "quote_token"),
        "reserve_usd": as_float(attrs.get("reserve_in_usd")) or 0.0,
        "volume_h1_usd": as_float(volume.get("h1")) or 0.0,
        "volume_h6_usd": as_float(volume.get("h6")) or 0.0,
        "volume_h24_usd": as_float(volume.get("h24")) or 0.0,
        "change_h1_pct": as_float(changes.get("h1"), None),
        "change_h6_pct": as_float(changes.get("h6"), None),
        "change_h24_pct": as_float(changes.get("h24"), None),
        "buys_h24": as_int(tx_h24.get("buys")),
        "sells_h24": as_int(tx_h24.get("sells")),
        "unique_traders_h24": as_int(tx_h24.get("unique_traders")),
        "pool_created_at": attrs.get("pool_created_at"),
    }


def pool_age_days(pool: dict[str, Any], now: datetime) -> float | None:
    raw = pool.get("pool_created_at")
    if not raw:
        return None
    try:
        created = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return max((now - created).total_seconds() / 86400, 0.0)


def deduction(code: str, label: str, points: int, evidence: str, severity: str) -> dict[str, Any]:
    return {"code": code, "label": label, "points": points, "evidence": evidence, "severity": severity}


def score_token(metrics: dict[str, Any]) -> tuple[int, list[dict[str, Any]]]:
    """Transparent structural-risk score. Higher means fewer red flags."""
    deductions: list[dict[str, Any]] = []
    if metrics.get("mint_authority"):
        deductions.append(deduction(
            "mint_authority_live", "Mint authority is still live", 30,
            f"Solana RPC reports mintAuthority {metrics['mint_authority']}; supply can be inflated.",
            "critical",
        ))
    if metrics.get("freeze_authority"):
        deductions.append(deduction(
            "freeze_authority_live", "Freeze authority is still live", 20,
            f"Solana RPC reports freezeAuthority {metrics['freeze_authority']}; holder accounts can be frozen.",
            "high",
        ))

    liquidity = metrics.get("liquidity_usd") or 0.0
    if liquidity < 10_000:
        deductions.append(deduction("thin_liquidity", "Very thin liquidity", 25,
                                    f"Total reserve is ${liquidity:,.0f}.", "high"))
    elif liquidity < 50_000:
        deductions.append(deduction("thin_liquidity", "Thin liquidity", 18,
                                    f"Total reserve is ${liquidity:,.0f}.", "high"))
    elif liquidity < 100_000:
        deductions.append(deduction("modest_liquidity", "Modest liquidity", 12,
                                    f"Total reserve is ${liquidity:,.0f}.", "medium"))
    elif liquidity < 250_000:
        deductions.append(deduction("modest_liquidity", "Liquidity below $250k", 6,
                                    f"Total reserve is ${liquidity:,.0f}.", "low"))

    ratio = metrics.get("liquidity_to_fdv")
    if ratio is not None:
        if ratio < 0.005:
            deductions.append(deduction("liquidity_fdv_ratio", "Liquidity is under 0.5% of FDV", 15,
                                        f"Liquidity/FDV is {ratio:.2%}; exits can move price sharply.", "high"))
        elif ratio < 0.01:
            deductions.append(deduction("liquidity_fdv_ratio", "Liquidity is under 1% of FDV", 10,
                                        f"Liquidity/FDV is {ratio:.2%}.", "medium"))
        elif ratio < 0.03:
            deductions.append(deduction("liquidity_fdv_ratio", "Liquidity is under 3% of FDV", 5,
                                        f"Liquidity/FDV is {ratio:.2%}.", "low"))

    concentration = metrics.get("largest_pool_share")
    if concentration is not None and concentration > 0.8:
        deductions.append(deduction("pool_concentration", "Liquidity is concentrated in one pool", 10,
                                    f"Largest shown pool is {concentration:.0%} of total reserve.", "medium"))
    elif concentration is not None and concentration > 0.6:
        deductions.append(deduction("pool_concentration", "Liquidity is concentrated in one pool", 5,
                                    f"Largest shown pool is {concentration:.0%} of total reserve.", "low"))

    if not metrics.get("coingecko_id"):
        deductions.append(deduction("no_coingecko_listing", "No CoinGecko listing found", 10,
                                    "Onchain token record has no coingecko_coin_id; verify identity from official channels.",
                                    "medium"))
    elif not metrics.get("market"):
        deductions.append(deduction("market_data_missing", "CoinGecko market record unavailable", 5,
                                    "The token has a CoinGecko id but /coins/markets returned no usable record.",
                                    "low"))

    if not metrics.get("top_pools"):
        deductions.append(deduction("no_pools", "No DEX pools returned", 15,
                                    "CoinGecko onchain data returned no pools for this mint.", "high"))
    else:
        oldest_age = metrics.get("oldest_top_pool_age_days")
        if oldest_age is not None and oldest_age < 1:
            deductions.append(deduction("new_pools", "All shown pools are under one day old", 10,
                                        f"Oldest shown pool age is {oldest_age:.1f} days.", "medium"))
        elif oldest_age is not None and oldest_age < 7:
            deductions.append(deduction("new_pools", "All shown pools are under one week old", 5,
                                        f"Oldest shown pool age is {oldest_age:.1f} days.", "low"))

    volume = metrics.get("volume_h24_usd") or 0.0
    if volume < 1_000:
        deductions.append(deduction("low_volume", "Very low 24h volume", 10,
                                    f"24h volume is ${volume:,.0f}.", "medium"))
    elif volume < 10_000:
        deductions.append(deduction("low_volume", "Low 24h volume", 5,
                                    f"24h volume is ${volume:,.0f}.", "low"))

    traders = metrics.get("unique_traders_top_pools_h24") or 0
    if volume > 100_000 and 0 < traders < 25:
        deductions.append(deduction("activity_concentration", "High volume from very few traders", 10,
                                    f"${volume:,.0f} volume but only {traders} pool-level unique traders in shown pools.",
                                    "medium"))
    buy_share = metrics.get("buy_share_h24")
    transactions = (metrics.get("buys_top_pools_h24") or 0) + (metrics.get("sells_top_pools_h24") or 0)
    if buy_share is not None and transactions >= 100 and buy_share < 0.35:
        deductions.append(deduction("sell_pressure", "Sell-heavy 24h flow", 5,
                                    f"Buys are {buy_share:.0%} of {transactions:,} shown-pool transactions.", "low"))

    mcap_fdv = metrics.get("market_cap_to_fdv")
    if mcap_fdv is not None and mcap_fdv < 0.35:
        deductions.append(deduction("low_circulating_share", "Market cap is under 35% of FDV", 10,
                                    f"Market cap/FDV is {mcap_fdv:.0%}; future unlocks or emissions matter.", "medium"))
    elif mcap_fdv is not None and mcap_fdv < 0.6:
        deductions.append(deduction("low_circulating_share", "Market cap is under 60% of FDV", 5,
                                    f"Market cap/FDV is {mcap_fdv:.0%}.", "low"))

    if metrics.get("reserve_anomaly"):
        deductions.append(deduction("reserve_anomaly", "Pool reserve fields look inconsistent", 5,
                                    "Shown pool reserves are inconsistent with the token total reserve; treat pool-level reserve as unreliable.",
                                    "low"))
    if not metrics.get("price_usd"):
        deductions.append(deduction("price_missing", "No usable USD price", 10,
                                    "CoinGecko onchain token record returned no positive price.", "medium"))

    return max(100 - sum(item["points"] for item in deductions), 0), deductions


def verdict_for_score(score: int) -> str:
    if score >= 80:
        return "lower structural risk"
    if score >= 60:
        return "moderate structural risk"
    if score >= 40:
        return "elevated structural risk"
    return "high structural risk"


def next_checks(deductions: list[dict[str, Any]]) -> list[str]:
    codes = {item["code"] for item in deductions}
    checks: list[str] = []
    if "mint_authority_live" in codes or "freeze_authority_live" in codes:
        checks.append("Identify who controls the live authority and whether that control is expected for this issuer.")
    if codes & {"thin_liquidity", "modest_liquidity", "liquidity_fdv_ratio", "pool_concentration"}:
        checks.append("Simulate the intended exit size against the deepest pool before trusting the quoted price.")
    if "no_coingecko_listing" in codes:
        checks.append("Verify the mint from the project's official channel; symbol/name alone are not identity.")
    if "activity_concentration" in codes:
        checks.append("Inspect recent trades for wash activity before treating volume as demand.")
    if "low_circulating_share" in codes:
        checks.append("Check unlock/emission schedule behind the market-cap-to-FDV gap.")
    if not checks:
        checks.append("Still verify holder concentration and the project's official mint before acting.")
    return checks


def build_result(
    mint: str,
    token: dict[str, Any],
    pools_raw: list[dict[str, Any]],
    market: dict[str, Any] | None,
    chain: dict[str, Any],
    *,
    sources: list[str],
    warnings: list[str] | None = None,
    now: datetime | None = None,
    pool_limit: int = 5,
) -> dict[str, Any]:
    now = now or utc_now()
    pools = [parse_pool(item) for item in pools_raw]
    pools.sort(key=lambda pool: (pool["volume_h24_usd"], pool["reserve_usd"]), reverse=True)
    top_pools = pools[:pool_limit]
    for pool in top_pools:
        pool["age_days"] = pool_age_days(pool, now)

    fdv = as_float(token.get("fdv_usd")) or 0.0
    total_reserve = as_float(token.get("total_reserve_in_usd"), None)
    shown_reserve = sum(pool["reserve_usd"] for pool in top_pools)
    liquidity = total_reserve if total_reserve is not None else shown_reserve
    liquidity_basis = "token total_reserve_in_usd" if total_reserve is not None else "sum of shown pool reserves"
    largest_shown_reserve = max((pool["reserve_usd"] for pool in top_pools), default=0.0)
    reserve_anomaly = bool(
        total_reserve and (shown_reserve > total_reserve * 1.25 or largest_shown_reserve > total_reserve)
    )
    largest_pool_share = None
    if top_pools and liquidity > 0 and not reserve_anomaly:
        largest_pool_share = max(pool["reserve_usd"] for pool in top_pools) / liquidity

    buys = sum(pool["buys_h24"] for pool in top_pools)
    sells = sum(pool["sells_h24"] for pool in top_pools)
    traders = sum(pool["unique_traders_h24"] for pool in top_pools)
    volume_h24 = as_float((token.get("volume_usd") or {}).get("h24")) or 0.0
    market_cap = as_float(token.get("market_cap_usd"), None)
    if market_cap is None and market:
        market_cap = as_float(market.get("market_cap"), None)

    metrics: dict[str, Any] = {
        "mint": mint,
        "name": token.get("name") or "Unknown token",
        "symbol": token.get("symbol") or "?",
        "decimals": token.get("decimals"),
        "price_usd": as_float(token.get("price_usd"), None),
        "fdv_usd": fdv or None,
        "market_cap_usd": market_cap,
        "volume_h24_usd": volume_h24,
        "coingecko_id": token.get("coingecko_coin_id"),
        "market": market,
        "top_pools": top_pools,
        "liquidity_usd": liquidity,
        "liquidity_basis": liquidity_basis,
        "liquidity_top_pools_usd": shown_reserve,
        "liquidity_to_fdv": (liquidity / fdv) if fdv else None,
        "largest_pool_share": largest_pool_share,
        "reserve_anomaly": reserve_anomaly,
        "buys_top_pools_h24": buys,
        "sells_top_pools_h24": sells,
        "unique_traders_top_pools_h24": traders,
        "buy_share_h24": (buys / (buys + sells)) if buys + sells else None,
        "oldest_top_pool_age_days": max(
            (pool["age_days"] for pool in top_pools if pool.get("age_days") is not None),
            default=None,
        ),
        "market_cap_to_fdv": (market_cap / fdv) if market_cap and fdv and market_cap <= fdv else None,
        "mint_authority": chain.get("mint_authority"),
        "freeze_authority": chain.get("freeze_authority"),
        "supply_ui": chain.get("supply_ui"),
        "supply_decimals": chain.get("supply_decimals"),
        "token_program": chain.get("token_program"),
    }
    score, deductions = score_token(metrics)
    result = {
        **metrics,
        "generated_at": iso_z(now),
        "risk_score": score,
        "verdict": verdict_for_score(score),
        "deductions": deductions,
        "flags": [item["label"] for item in deductions],
        "next_checks": next_checks(deductions),
        "warnings": warnings or [],
        "sources": sources,
        "attribution": "Data by CoinGecko. Solana account data read via JSON-RPC.",
    }
    return result


def fetch_market(coin_id: str, *, timeout: float, retries: int) -> tuple[dict[str, Any] | None, str, str | None]:
    query = urllib.parse.urlencode({
        "vs_currency": "usd",
        "ids": coin_id,
        "price_change_percentage": "1h,24h,7d",
    })
    try:
        data, label = cg_get(f"/coins/markets?{query}", timeout=timeout, retries=retries)
    except ScoutError as exc:
        return None, "CoinGecko /coins/markets", str(exc)
    if not isinstance(data, list) or not data:
        return None, f"{label} /coins/markets", "CoinGecko /coins/markets returned no record."
    item = data[0]
    market = {
        "price_usd": as_float(item.get("current_price"), None),
        "market_cap": as_float(item.get("market_cap"), None),
        "fully_diluted_valuation": as_float(item.get("fully_diluted_valuation"), None),
        "volume_24h": as_float(item.get("total_volume"), None),
        "change_1h_pct": as_float(item.get("price_change_percentage_1h_in_currency"), None),
        "change_24h_pct": as_float(item.get("price_change_percentage_24h"), None),
        "change_7d_pct": as_float(item.get("price_change_percentage_7d_in_currency"), None),
        "rank": item.get("market_cap_rank"),
        "ath_change_percentage": as_float(item.get("ath_change_percentage"), None),
        "last_updated": item.get("last_updated"),
    }
    return market, f"{label} /coins/markets", None


def fetch_chain(mint: str, *, timeout: float, retries: int) -> tuple[dict[str, Any], str]:
    account = rpc("getAccountInfo", [mint, {"encoding": "jsonParsed"}], timeout=timeout, retries=retries)
    value = (account or {}).get("value") if isinstance(account, dict) else None
    if not value:
        raise ScoutError("Solana RPC returned no account for this mint.")
    parsed = ((value.get("data") or {}).get("parsed") or {})
    info = parsed.get("info") or {}
    supply = rpc("getTokenSupply", [mint], timeout=timeout, retries=retries)
    supply_value = (supply or {}).get("value") or {}
    host = urllib.parse.urlparse(rpc_url()).hostname or "Solana RPC"
    chain = {
        "mint_authority": info.get("mintAuthority"),
        "freeze_authority": info.get("freezeAuthority"),
        "supply_ui": supply_value.get("uiAmountString"),
        "supply_decimals": supply_value.get("decimals"),
        "token_program": value.get("owner"),
    }
    return chain, f"Solana JSON-RPC getAccountInfo/getTokenSupply via {host}"


def scout(mint: str, *, timeout: float = 20.0, retries: int = 2, pool_limit: int = 5) -> dict[str, Any]:
    mint = validate_mint(mint)
    quoted = urllib.parse.quote(mint, safe="")
    token_payload, token_source, warnings = onchain_get(
        f"/networks/solana/tokens/{quoted}", timeout=timeout, retries=retries
    )
    token_data = token_payload.get("data") if isinstance(token_payload, dict) else None
    if not isinstance(token_data, dict):
        raise ScoutError("CoinGecko onchain token response did not contain token data.")
    token = token_data.get("attributes") or {}

    pools_payload, pools_source, pool_warnings = onchain_get(
        f"/networks/solana/tokens/{quoted}/pools?page=1", timeout=timeout, retries=retries
    )
    warnings.extend(pool_warnings)
    pools_raw = pools_payload.get("data") if isinstance(pools_payload, dict) else []
    if not isinstance(pools_raw, list):
        pools_raw = []
        warnings.append("Pool response was not a list; pool metrics are unavailable.")

    sources = [token_source, pools_source]
    market = None
    if token.get("coingecko_coin_id"):
        market, market_source, market_warning = fetch_market(
            str(token["coingecko_coin_id"]), timeout=timeout, retries=retries
        )
        sources.append(market_source)
        if market_warning:
            warnings.append(market_warning)
    chain, chain_source = fetch_chain(mint, timeout=timeout, retries=retries)
    sources.append(chain_source)
    return build_result(
        mint,
        token,
        pools_raw,
        market,
        chain,
        sources=sources,
        warnings=warnings,
        pool_limit=pool_limit,
    )


def trending_mints(limit: int, *, timeout: float = 20.0, retries: int = 2) -> tuple[list[str], str, list[str]]:
    payload, source, warnings = onchain_get(
        "/networks/solana/trending_pools?page=1", timeout=timeout, retries=retries
    )
    pools = payload.get("data") if isinstance(payload, dict) else []
    mints: list[str] = []
    for pool in pools if isinstance(pools, list) else []:
        mint = relationship_id(pool, "base_token")
        if mint and mint not in mints:
            try:
                mints.append(validate_mint(mint))
            except ScoutError:
                continue
        if len(mints) >= limit:
            break
    return mints, source, warnings


def parse_watchlist(path: str | Path) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    seen: set[str] = set()
    for line_number, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.replace(",", " ").split(None, 1)
        mint = validate_mint(parts[0])
        if mint in seen:
            continue
        seen.add(mint)
        entries.append({"mint": mint, "label": parts[1].strip() if len(parts) > 1 else "", "line": str(line_number)})
    if not entries:
        raise ScoutError(f"watchlist {path} contains no mint addresses.")
    return entries


def snapshot(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "mint": result["mint"],
        "name": result["name"],
        "symbol": result["symbol"],
        "generated_at": result["generated_at"],
        "price_usd": result.get("price_usd"),
        "liquidity_usd": result.get("liquidity_usd"),
        "volume_h24_usd": result.get("volume_h24_usd"),
        "risk_score": result.get("risk_score"),
        "mint_authority": result.get("mint_authority"),
        "freeze_authority": result.get("freeze_authority"),
    }


def pct_change(old: float | None, new: float | None) -> float | None:
    if old is None or new is None or old == 0:
        return None
    return (new - old) / abs(old) * 100


def compare_snapshot(previous: dict[str, Any] | None, result: dict[str, Any]) -> list[dict[str, Any]]:
    if not previous:
        return []
    alerts: list[dict[str, Any]] = []

    def add(level: str, code: str, message: str) -> None:
        alerts.append({
            "mint": result["mint"],
            "symbol": result["symbol"],
            "level": level,
            "code": code,
            "message": message,
            "previous_at": previous.get("generated_at"),
            "current_at": result["generated_at"],
        })

    if not previous.get("mint_authority") and result.get("mint_authority"):
        add("critical", "mint_authority_became_live", "Mint authority became live since the previous scan.")
    if not previous.get("freeze_authority") and result.get("freeze_authority"):
        add("critical", "freeze_authority_became_live", "Freeze authority became live since the previous scan.")

    old_score, new_score = previous.get("risk_score"), result.get("risk_score")
    if isinstance(old_score, (int, float)) and isinstance(new_score, (int, float)):
        if old_score - new_score >= 10:
            add("high", "score_drop", f"Structural score fell {old_score:.0f} → {new_score:.0f}.")
        elif new_score - old_score >= 15:
            add("info", "score_improvement", f"Structural score improved {old_score:.0f} → {new_score:.0f}.")

    liquidity_change = pct_change(previous.get("liquidity_usd"), result.get("liquidity_usd"))
    if liquidity_change is not None and liquidity_change <= -25:
        add("high", "liquidity_drop", f"Liquidity fell {abs(liquidity_change):.1f}% since the previous scan.")
    price_change = pct_change(previous.get("price_usd"), result.get("price_usd"))
    if price_change is not None and abs(price_change) >= 25:
        add("medium", "price_move", f"Price moved {price_change:+.1f}% since the previous scan.")
    volume_change = pct_change(previous.get("volume_h24_usd"), result.get("volume_h24_usd"))
    if volume_change is not None and (previous.get("volume_h24_usd") or 0) >= 10_000 and volume_change <= -70:
        add("medium", "volume_collapse", f"24h volume fell {abs(volume_change):.1f}% since the previous scan.")
    return alerts


def load_state(path: str | Path | None) -> dict[str, Any]:
    if not path or not Path(path).is_file():
        return {"version": 1, "snapshots": {}}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ScoutError(f"cannot read state file {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("snapshots"), dict):
        raise ScoutError(f"state file {path} has an unsupported format.")
    return data


def save_state(path: str | Path, state: dict[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(target)


def scan_many(
    mints: list[str],
    *,
    timeout: float,
    retries: int,
    pool_limit: int,
    state_path: str | None,
) -> dict[str, Any]:
    state = load_state(state_path)
    previous = dict(state.get("snapshots") or {})
    results: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for mint in mints:
        try:
            result = scout(mint, timeout=timeout, retries=retries, pool_limit=pool_limit)
        except ScoutError as exc:
            errors.append({"mint": mint, "error": str(exc)})
            continue
        results.append(result)
        alerts.extend(compare_snapshot(previous.get(mint), result))
        state.setdefault("snapshots", {})[mint] = snapshot(result)
    if state_path and results:
        state["updated_at"] = iso_z(utc_now())
        save_state(state_path, state)
    return {
        "generated_at": iso_z(utc_now()),
        "results": results,
        "alerts": alerts,
        "errors": errors,
        "attribution": "Data by CoinGecko. Solana account data read via JSON-RPC.",
    }


def fmt_money(value: float | None) -> str:
    if value is None:
        return "n/a"
    if abs(value) >= 1_000_000_000:
        return f"${value / 1_000_000_000:,.2f}B"
    if abs(value) >= 1_000_000:
        return f"${value / 1_000_000:,.2f}M"
    if abs(value) >= 1_000:
        return f"${value:,.0f}"
    if abs(value) >= 1:
        return f"${value:,.2f}"
    return f"${value:.6g}"


def fmt_price(value: float | None) -> str:
    if value is None:
        return "n/a"
    if abs(value) >= 1:
        return f"${value:,.4f}"
    return f"${value:.6g}"


def fmt_pct(value: float | None, *, signed: bool = False) -> str:
    if value is None:
        return "n/a"
    return f"{value:+.2f}%" if signed else f"{value:.2f}%"


def memo(result: dict[str, Any]) -> str:
    lines = [
        f"# {result['name']} ({result['symbol']}) — LongTail Scout memo",
        "",
        f"- Generated: {result['generated_at']}",
        f"- Mint: `{result['mint']}` (Solana)",
        f"- Price: {fmt_price(result.get('price_usd'))} · FDV: {fmt_money(result.get('fdv_usd'))} · "
        f"Market cap: {fmt_money(result.get('market_cap_usd'))} · 24h volume: {fmt_money(result.get('volume_h24_usd'))}",
        f"- Liquidity: {fmt_money(result.get('liquidity_usd'))} ({result['liquidity_basis']}) · "
        f"Liquidity/FDV: {fmt_pct((result.get('liquidity_to_fdv') or 0) * 100) if result.get('liquidity_to_fdv') is not None else 'n/a'}",
    ]
    if result["top_pools"]:
        lines.append("- Top pools by 24h volume:")
        for pool in result["top_pools"]:
            age = f"{pool['age_days']:.1f}d old" if pool.get("age_days") is not None else "age n/a"
            lines.append(
                f"  - {pool['name']} ({pool.get('dex') or 'DEX n/a'}): reserve {fmt_money(pool['reserve_usd'])}, "
                f"24h vol {fmt_money(pool['volume_h24_usd'])}, 24h {fmt_pct(pool.get('change_h24_pct'), signed=True)}, {age}"
            )
    lines.append(
        f"- Shown-pool flow (24h): {result['buys_top_pools_h24']:,} buys / {result['sells_top_pools_h24']:,} sells · "
        f"{result['unique_traders_top_pools_h24']:,} pool-level unique traders"
    )
    market = result.get("market")
    if market:
        lines.append(
            f"- CoinGecko market: rank #{market.get('rank') or 'n/a'}, mcap {fmt_money(market.get('market_cap'))}, "
            f"1h {fmt_pct(market.get('change_1h_pct'), signed=True)}, "
            f"24h {fmt_pct(market.get('change_24h_pct'), signed=True)}, "
            f"7d {fmt_pct(market.get('change_7d_pct'), signed=True)}"
        )
    elif result.get("coingecko_id"):
        lines.append(f"- CoinGecko id: `{result['coingecko_id']}` (market record unavailable)")
    else:
        lines.append("- CoinGecko listing: none found in onchain token record")
    lines += [
        f"- Mint authority: {result.get('mint_authority') or 'revoked'} · "
        f"Freeze authority: {result.get('freeze_authority') or 'revoked'} · Supply: {result.get('supply_ui') or 'n/a'}",
        f"- **Structural score: {result['risk_score']}/100 — {result['verdict']}** "
        "(higher = fewer structural red flags, not a safety guarantee)",
    ]
    if result["deductions"]:
        lines.append("- Deductions:")
        for item in result["deductions"]:
            lines.append(f"  - −{item['points']} {item['label']}: {item['evidence']}")
    else:
        lines.append("- Deductions: none")
    lines.append("- Next checks:")
    lines.extend(f"  - {check}" for check in result["next_checks"])
    if result.get("warnings"):
        lines.append("- Data warnings:")
        lines.extend(f"  - {warning}" for warning in result["warnings"])
    lines += ["", "Sources: " + "; ".join(result["sources"]) + ".", result["attribution"]]
    return "\n".join(lines)


def batch_memo(batch: dict[str, Any], title: str) -> str:
    lines = [f"# {title}", "", f"Generated: {batch['generated_at']}", ""]
    if batch["results"]:
        lines += [
            "| Token | Score | Verdict | Price | Liquidity | 24h volume | Mint |",
            "|---|---:|---|---:|---:|---:|---|",
        ]
        for result in sorted(batch["results"], key=lambda item: item["risk_score"]):
            lines.append(
                f"| {result['name']} ({result['symbol']}) | {result['risk_score']}/100 | {result['verdict']} | "
                f"{fmt_price(result.get('price_usd'))} | {fmt_money(result.get('liquidity_usd'))} | "
                f"{fmt_money(result.get('volume_h24_usd'))} | `{result['mint']}` |"
            )
        lines.append("")
    if batch["alerts"]:
        lines += ["## Alerts", ""]
        for alert in batch["alerts"]:
            lines.append(f"- **{alert['level'].upper()}** {alert['symbol']} (`{alert['mint']}`): {alert['message']}")
        lines.append("")
    elif batch["results"]:
        lines += ["## Alerts", "", "No material changes versus the previous saved scan (or no previous scan exists).", ""]
    if batch["errors"]:
        lines += ["## Errors", ""]
        for error in batch["errors"]:
            lines.append(f"- `{error['mint']}`: {error['error']}")
        lines.append("")
    for result in batch["results"]:
        lines += ["---", "", memo(result), ""]
    lines.append(batch["attribution"])
    return "\n".join(lines).rstrip() + "\n"


def score_class(score: int) -> str:
    if score >= 80:
        return "good"
    if score >= 60:
        return "warn"
    if score >= 40:
        return "elevated"
    return "bad"


def html_report(batch: dict[str, Any], title: str) -> str:
    esc = lambda value: html.escape(str(value), quote=True)
    cards: list[str] = []
    for result in sorted(batch["results"], key=lambda item: item["risk_score"]):
        deductions = "".join(
            f"<li><strong>−{item['points']}</strong> {esc(item['label'])}<span>{esc(item['evidence'])}</span></li>"
            for item in result["deductions"]
        ) or "<li>No structural deductions.</li>"
        pools = "".join(
            "<tr>"
            f"<td>{esc(pool['name'])}</td><td>{esc(pool.get('dex') or 'n/a')}</td>"
            f"<td>{esc(fmt_money(pool['reserve_usd']))}</td><td>{esc(fmt_money(pool['volume_h24_usd']))}</td>"
            f"<td>{esc(fmt_pct(pool.get('change_h24_pct'), signed=True))}</td></tr>"
            for pool in result["top_pools"]
        ) or '<tr><td colspan="5">No pools returned.</td></tr>'
        checks = "".join(f"<li>{esc(check)}</li>" for check in result["next_checks"])
        warnings = "".join(f"<li>{esc(warning)}</li>" for warning in result.get("warnings") or [])
        sources = "".join(f"<li>{esc(source)}</li>" for source in result["sources"])
        cards.append(f"""
        <article class="card">
          <div class="card-head">
            <div><h2>{esc(result['name'])} <span>({esc(result['symbol'])})</span></h2>
            <code>{esc(result['mint'])}</code></div>
            <div class="score {score_class(result['risk_score'])}"><strong>{result['risk_score']}</strong><small>/100</small>
            <span>{esc(result['verdict'])}</span></div>
          </div>
          <div class="metrics">
            <div><span>Price</span><strong>{esc(fmt_price(result.get('price_usd')))}</strong></div>
            <div><span>Liquidity</span><strong>{esc(fmt_money(result.get('liquidity_usd')))}</strong></div>
            <div><span>FDV</span><strong>{esc(fmt_money(result.get('fdv_usd')))}</strong></div>
            <div><span>24h volume</span><strong>{esc(fmt_money(result.get('volume_h24_usd')))}</strong></div>
            <div><span>Mint authority</span><strong>{esc(result.get('mint_authority') or 'revoked')}</strong></div>
            <div><span>Freeze authority</span><strong>{esc(result.get('freeze_authority') or 'revoked')}</strong></div>
          </div>
          <h3>Why points were deducted</h3><ul class="deductions">{deductions}</ul>
          <h3>Top pools by 24h volume</h3>
          <div class="table-wrap"><table><thead><tr><th>Pool</th><th>DEX</th><th>Reserve</th><th>24h volume</th><th>24h</th></tr></thead>
          <tbody>{pools}</tbody></table></div>
          <h3>Next checks</h3><ul>{checks}</ul>
          {f'<h3>Data warnings</h3><ul>{warnings}</ul>' if warnings else ''}
          <details><summary>Sources for every figure</summary><ul>{sources}</ul></details>
        </article>""")
    alerts = "".join(
        f"<li><strong>{esc(alert['level'].upper())}</strong> {esc(alert['symbol'])} — {esc(alert['message'])}</li>"
        for alert in batch["alerts"]
    ) or "<li>No material changes versus the previous saved scan (or no previous scan exists).</li>"
    errors = "".join(
        f"<li><code>{esc(error['mint'])}</code>: {esc(error['error'])}</li>" for error in batch["errors"]
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} — LongTail Scout</title>
<style>
:root{{--bg:#07110d;--panel:#0e1d16;--panel2:#12271d;--text:#edf7f0;--muted:#a9c2b2;--line:#244434;--accent:#35d07f;--warn:#f4c95d;--bad:#ff6b6b}}
*{{box-sizing:border-box}}body{{margin:0;background:radial-gradient(circle at top left,#123524,transparent 42rem),var(--bg);color:var(--text);font:16px/1.55 Inter,ui-sans-serif,system-ui,sans-serif}}
main{{max-width:1120px;margin:auto;padding:40px 20px 64px}}header{{margin-bottom:24px}}h1{{font-size:clamp(2rem,5vw,4rem);line-height:1;margin:.2rem 0}}h2{{margin:0}}h2 span{{color:var(--muted)}}h3{{margin:24px 0 8px}}
.eyebrow{{color:var(--accent);font-weight:800;letter-spacing:.14em;text-transform:uppercase}}.muted,small,code{{color:var(--muted)}}code{{word-break:break-all}}
.panel,.card{{background:linear-gradient(180deg,var(--panel2),var(--panel));border:1px solid var(--line);border-radius:20px;padding:22px;margin:18px 0;box-shadow:0 18px 50px #0006}}
.card-head{{display:flex;justify-content:space-between;gap:20px;align-items:start}}.score{{min-width:132px;text-align:right}}.score strong{{font-size:3rem;line-height:1}}.score span{{display:block;color:var(--muted);font-size:.85rem}}
.score.good strong{{color:var(--accent)}}.score.warn strong{{color:var(--warn)}}.score.elevated strong{{color:#ff9f43}}.score.bad strong{{color:var(--bad)}}
.metrics{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-top:20px}}.metrics div{{background:#08130e;border:1px solid var(--line);border-radius:14px;padding:12px;min-width:0}}
.metrics span{{display:block;color:var(--muted);font-size:.78rem;text-transform:uppercase;letter-spacing:.06em}}.metrics strong{{display:block;overflow-wrap:anywhere}}
.deductions span{{display:block;color:var(--muted)}}.table-wrap{{overflow-x:auto}}table{{width:100%;border-collapse:collapse}}th,td{{text-align:left;padding:9px;border-bottom:1px solid var(--line)}}th{{color:var(--muted)}}
a{{color:var(--accent)}}footer{{color:var(--muted);margin-top:28px}}@media(max-width:640px){{.card-head{{display:block}}.score{{text-align:left;margin-top:14px}}}}
</style></head><body><main>
<header><div class="eyebrow">LongTail Scout</div><h1>{esc(title)}</h1>
<p class="muted">Generated {esc(batch['generated_at'])}. Higher score = fewer structural red flags. This is due diligence, not investment advice or a safety guarantee.</p></header>
<section class="panel"><h2>Alerts</h2><ul>{alerts}</ul>{f'<h3>Errors</h3><ul>{errors}</ul>' if errors else ''}</section>
{''.join(cards)}
<footer>Data by <a href="https://www.coingecko.com/">CoinGecko</a> (including GeckoTerminal onchain data when used as fallback). Solana mint/freeze authority and supply read via JSON-RPC.</footer>
</main></body></html>
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Grounded due-diligence agent for long-tail Solana tokens.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("mint", nargs="?", help="Solana mint address to inspect")
    group.add_argument("--watchlist", metavar="FILE", help="file with one mint per line; optional label after mint")
    group.add_argument("--trending", type=int, metavar="N", help="scan base tokens from N trending Solana pools")
    parser.add_argument("--json", action="store_true", help="print JSON instead of a Markdown memo")
    parser.add_argument("--html", metavar="FILE", help="also write a standalone HTML report")
    parser.add_argument("--output", metavar="FILE", help="write Markdown/JSON output to FILE instead of stdout")
    parser.add_argument("--state", metavar="FILE", help="save snapshots and alert on material changes versus FILE")
    parser.add_argument("--fail-on-alert", action="store_true", help="exit 2 when a material-change alert fires")
    parser.add_argument("--pools", type=int, default=5, help="pools to show per token (1-10, default 5)")
    parser.add_argument("--timeout", type=float, default=20.0, help="HTTP timeout seconds")
    parser.add_argument("--retries", type=int, default=2, help="retries for transient HTTP failures")
    parser.add_argument("--env-file", metavar="FILE", help="load KEY=VALUE settings from FILE")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    load_env_file(args.env_file)
    if not 1 <= args.pools <= 10:
        parser.error("--pools must be between 1 and 10")
    if args.trending is not None and not 1 <= args.trending <= 20:
        parser.error("--trending must be between 1 and 20")
    if args.timeout <= 0 or args.retries < 0:
        parser.error("--timeout must be positive and --retries cannot be negative")

    try:
        title = "Token due-diligence report"
        discovery_warnings: list[str] = []
        if args.mint:
            mints = [validate_mint(args.mint)]
        elif args.watchlist:
            mints = [entry["mint"] for entry in parse_watchlist(args.watchlist)]
            title = "Watchlist due-diligence report"
        else:
            mints, discovery_source, discovery_warnings = trending_mints(
                args.trending, timeout=args.timeout, retries=args.retries
            )
            title = "Trending Solana token scan"
            if not mints:
                raise ScoutError(f"no trending base-token mints returned by {discovery_source}.")
        batch = scan_many(
            mints,
            timeout=args.timeout,
            retries=args.retries,
            pool_limit=args.pools,
            state_path=args.state,
        )
        if discovery_warnings:
            for result in batch["results"]:
                result["warnings"] = discovery_warnings + result.get("warnings", [])
    except ScoutError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.html:
        Path(args.html).parent.mkdir(parents=True, exist_ok=True)
        Path(args.html).write_text(html_report(batch, title), encoding="utf-8")

    if args.json:
        payload: Any = batch["results"][0] if args.mint and batch["results"] else batch
        output = json.dumps(payload, indent=2) + "\n"
    elif args.mint and batch["results"]:
        output = memo(batch["results"][0]) + "\n"
        if batch["alerts"]:
            output += "\nAlerts:\n" + "\n".join(
                f"- {alert['level'].upper()}: {alert['message']}" for alert in batch["alerts"]
            ) + "\n"
    else:
        output = batch_memo(batch, title)

    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(output, encoding="utf-8")
    else:
        print(output, end="")
    if not batch["results"]:
        return 1
    if args.fail_on_alert and batch["alerts"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
