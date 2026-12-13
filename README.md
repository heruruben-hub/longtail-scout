# LongTail Scout

LongTail Scout is a grounded due-diligence agent for long-tail Solana tokens.
Give it a mint address and it produces a risk memo in which every figure is
traceable to CoinGecko market/onchain data or a direct Solana JSON-RPC read.
It can also monitor a watchlist, alert on material changes, scan trending
Solana pools, and export a standalone HTML report.

Built from scratch during the CoinGecko × Superteam “Long Tail” hackathon
(from 1 Dec 2026), AI Agents track.

Demo video (1:56): https://github.com/heruruben-hub/longtail-scout/releases/download/demo-v1/longtail-scout-demo.mp4

![LongTail Scout demo](docs/assets/demo.gif)

## What the agent does

- **Single-token memo:** price, FDV, market cap, liquidity, top DEX pools,
  pool age, buy/sell flow, unique traders, mint/freeze authority, live supply,
  transparent score deductions, and next checks.
- **Watchlist monitor:** scans many mints, ranks them by structural score,
  saves snapshots, and alerts when authority becomes live, score falls by at
  least 10, liquidity falls by at least 25%, price moves by at least 25%, or
  24h volume collapses by at least 70%.
- **Trending scan:** reads trending Solana pools from CoinGecko onchain data,
  extracts their base-token mints, and runs the same due diligence on each.
- **Reports:** Markdown for humans, JSON for other agents/tools, and a
  standalone HTML report with no external assets.
- **Data-quality guardrails:** inconsistent pool-reserve fields are flagged
  instead of being silently treated as reliable liquidity.

The score is a **structural-risk score**: higher means fewer structural red
flags. It is not a price prediction, investment advice, or a safety guarantee.
For example, a regulated stablecoin can score lower because its issuer retains
mint/freeze authority; the memo states that evidence explicitly.

## Screenshots

### Single-token memo

![Single-token memo](docs/assets/memo.png)

### Watchlist monitor

![Watchlist monitor](docs/assets/watchlist.png)

### Trending Solana scan

![Trending Solana scan](docs/assets/trending.png)

Sample outputs generated from live data on 2026-12-07 are kept in
[`docs/assets/sample-memo.md`](docs/assets/sample-memo.md),
[`docs/assets/sample-watchlist.md`](docs/assets/sample-watchlist.md), and
[`docs/assets/sample-trending.md`](docs/assets/sample-trending.md). A generated
HTML snapshot is in [`docs/demo-report.html`](docs/demo-report.html). Values in
those snapshots will age; rerun the commands below for current data.

## Setup

Requirements: Python 3.10 or newer. The scout itself uses only the Python
standard library.

```bash
git clone https://github.com/heruruben-hub/longtail-scout.git
cd longtail-scout
cp .env.example .env
```

Edit `.env` if you have a CoinGecko Analyst/Pro key:

```dotenv
COINGECKO_API_KEY=your_key_here
SOLANA_RPC_URL=https://api.mainnet-beta.solana.com
```

Never commit a real API key. `.env` is already listed in `.gitignore`.
The key is optional: without it, LongTail Scout uses public CoinGecko market
data plus GeckoTerminal onchain data. With a key, it uses CoinGecko's official
authenticated onchain endpoints on `pro-api.coingecko.com`.

## Run it

Inspect one token:

```bash
python3 scout.py DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263
```

Get machine-readable JSON and an HTML report:

```bash
python3 scout.py DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263 \
  --json --html report.html
```

Monitor a watchlist and save state for change alerts:

```bash
python3 scout.py --watchlist watchlist.example.txt \
  --state .scout-state.json \
  --html report.html
```

Run the same command later to compare against the saved snapshot. Add
`--fail-on-alert` in cron/CI to exit with status 2 when an alert fires.

Scan the base tokens behind trending Solana pools:

```bash
python3 scout.py --trending 5 --html trending-report.html
```

Useful options:

```text
--pools N          pools shown per token (1-10, default 5)
--output FILE      write Markdown/JSON to a file instead of stdout
--timeout SECONDS  HTTP timeout
--retries N        retries for transient HTTP failures
--env-file FILE    load settings from a specific .env-style file
```

## How Coingecko API is used

CoinGecko data is the core market and onchain input:

- With an Analyst/Pro key, `GET /api/v3/onchain/networks/solana/tokens/{mint}`
  provides token identity, USD price, FDV, market cap, total reserve, 24h
  volume, and the linked CoinGecko coin id when one exists.
- `GET /api/v3/onchain/networks/solana/tokens/{mint}/pools` provides DEX pool
  reserves, volume windows, price changes, transaction counts, unique traders,
  pool creation time, and base/quote token relationships.
- `GET /api/v3/onchain/networks/solana/trending_pools` powers autonomous
  discovery in `--trending` mode.
- `GET /api/v3/coins/markets?vs_currency=usd&ids={coin_id}` adds CoinGecko
  rank, market cap, total volume, and 1h/24h/7d price changes for listed coins.
- Without a key, the onchain calls fall back to GeckoTerminal, CoinGecko's
  onchain DEX data product, while `/coins/markets` uses the public CoinGecko
  API. The memo's source list always states which route was used.
- If an authenticated onchain request fails and GeckoTerminal fallback is
  used, that substitution is printed as a data warning.

Data by CoinGecko.

## How Solana is used

LongTail Scout reads the token mint account directly from Solana mainnet via
JSON-RPC:

- `getAccountInfo` with `jsonParsed` encoding reads `mintAuthority` and
  `freezeAuthority` — the two structural controls that can inflate supply or
  freeze holder accounts — plus the token program owner.
- `getTokenSupply` reads live supply and decimals.
- The DEX pools analysed are Solana pools returned by CoinGecko onchain data.

The agent is read-only. It needs no wallet, holds no funds, signs nothing, and
sends no transactions.

## Structural score

The score starts at 100 and subtracts points only for stated evidence:

| Signal | Deduction |
|---|---:|
| Mint authority live | −30 |
| Freeze authority live | −20 |
| Liquidity under $10k / $50k / $100k / $250k | −25 / −18 / −12 / −6 |
| Liquidity under 0.5% / 1% / 3% of FDV | −15 / −10 / −5 |
| Largest pool over 80% / 60% of total reserve | −10 / −5 |
| No CoinGecko listing | −10 |
| All shown pools under 1 day / 7 days old | −10 / −5 |
| 24h volume under $1k / $10k | −10 / −5 |
| High volume from very few traders | −10 |
| Sell-heavy flow (buys under 35% of 100+ trades) | −5 |
| Market cap under 35% / 60% of FDV | −10 / −5 |
| Inconsistent pool-reserve fields | −5 |
| No usable USD price or no pools | −10 / −15 |

Every deduction in the memo includes the measured evidence behind it.

## Tests

```bash
python3 -m unittest -v
```

The unit tests cover mint validation, scoring, reserve-anomaly handling,
snapshot alerts, watchlist parsing, HTML escaping, and `.env` loading without
network access.

## Limitations

- Pool-level unique traders are summed across shown pools, so one trader active
  in several pools can be counted more than once; the memo labels this clearly.
- Holder concentration, LP lock/burn status, unlock schedules, and project
  legitimacy still require follow-up checks. The memo lists the relevant next
  checks instead of inventing answers.
- A live mint/freeze authority is a control risk, not automatic proof of a
  scam; some issuers retain authority by design.
- Market and pool data can change quickly. Each memo carries its generation
  timestamp and source endpoints.

## License

MIT. See [`LICENSE`](LICENSE).
