# Watchlist due-diligence report

Generated: 2026-12-07T02:05:06Z

| Token | Score | Verdict | Price | Liquidity | 24h volume | Mint |
|---|---:|---|---:|---:|---:|---|
| USD Coin (USDC) | 45/100 | elevated structural risk | $1.0009 | $301.46M | $547.31M | `EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v` |
| Jupiter (JUP) | 80/100 | lower structural risk | $0.213859 | $3.07M | $6.37M | `JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN` |
| Bonk (Bonk) | 90/100 | lower structural risk | $1.90649e-06 | $1.31M | $614,842 | `DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263` |

## Alerts

No material changes versus the previous saved scan (or no previous scan exists).

---

# Bonk (Bonk) — LongTail Scout memo

- Generated: 2026-12-07T02:05:01Z
- Mint: `DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263` (Solana)
- Price: $1.90649e-06 · FDV: $167.76M · Market cap: $167.76M · 24h volume: $614,842
- Liquidity: $1.31M (token total_reserve_in_usd) · Liquidity/FDV: 0.78%
- Top pools by 24h volume:
  - Bonk / SOL (orca): reserve $187,133, 24h vol $215,354, 24h +7.62%, 220.1d old
  - Bonk / USDC (meteora): reserve $185,871, 24h vol $201,673, 24h +8.25%, 220.0d old
  - Bonk / USDC (zerofi): reserve $61,274, 24h vol $162,876, 24h +7.42%, 173.3d old
  - Bonk / SOL (meteora): reserve $30,986, 24h vol $7,283, 24h +7.73%, 993.0d old
  - Bonk / SOL (orca): reserve $48,513, 24h vol $6,242, 24h +7.31%, 1250.5d old
- Shown-pool flow (24h): 7,808 buys / 9,086 sells · 3,106 pool-level unique traders
- CoinGecko market: rank #160, mcap $167.67M, 1h +0.61%, 24h +7.37%, 7d -8.46%
- Mint authority: revoked · Freeze authority: revoked · Supply: 87994262552984.52245
- **Structural score: 90/100 — lower structural risk** (higher = fewer structural red flags, not a safety guarantee)
- Deductions:
  - −10 Liquidity is under 1% of FDV: Liquidity/FDV is 0.78%.
- Next checks:
  - Simulate the intended exit size against the deepest pool before trusting the quoted price.

Sources: CoinGecko Analyst API (pro-api.coingecko.com) /onchain/networks/solana/tokens/DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263; CoinGecko Analyst API (pro-api.coingecko.com) /onchain/networks/solana/tokens/DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263/pools; CoinGecko Analyst API (pro-api.coingecko.com) /coins/markets; Solana JSON-RPC getAccountInfo/getTokenSupply via api.mainnet-beta.solana.com.
Data by CoinGecko. Solana account data read via JSON-RPC.

---

# USD Coin (USDC) — LongTail Scout memo

- Generated: 2026-12-07T02:05:04Z
- Mint: `EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v` (Solana)
- Price: $1.0009 · FDV: $8.19B · Market cap: $68.94B · 24h volume: $547.31M
- Liquidity: $301.46M (token total_reserve_in_usd) · Liquidity/FDV: 3.68%
- Top pools by 24h volume:
  - SOL / USDC (orca): reserve $14.33M, 24h vol $60.65M, 24h +0.03%, 220.1d old
  - ACR / USDC (raydium-clmm): reserve $2.75B, 24h vol $3.14M, 24h +0.08%, 0.8d old
  - MONERO / USDC (raydium-clmm): reserve $812.80M, 24h vol $2.37M, 24h +0.35%, 0.1d old
  - STELLAR / USDC (raydium-clmm): reserve $1.21B, 24h vol $2.12M, 24h -0.50%, 0.0d old
  - MONERO / USDC (raydium-clmm): reserve $802.24M, 24h vol $1.95M, 24h -0.19%, 0.3d old
- Shown-pool flow (24h): 42,585 buys / 42,511 sells · 8,070 pool-level unique traders
- CoinGecko market: rank #4, mcap $68.84B, 1h -0.00%, 24h +0.01%, 7d +0.00%
- Mint authority: BJE5MMbqXjVwjAF7oxwPYXnTXDyspzZyt4vwenNw5ruG · Freeze authority: 7dGbd2QZcCKcTndnHcTL8q7SMVXAkp688NTQYwrRCrar · Supply: 8183997402.008156
- **Structural score: 45/100 — elevated structural risk** (higher = fewer structural red flags, not a safety guarantee)
- Deductions:
  - −30 Mint authority is still live: Solana RPC reports mintAuthority BJE5MMbqXjVwjAF7oxwPYXnTXDyspzZyt4vwenNw5ruG; supply can be inflated.
  - −20 Freeze authority is still live: Solana RPC reports freezeAuthority 7dGbd2QZcCKcTndnHcTL8q7SMVXAkp688NTQYwrRCrar; holder accounts can be frozen.
  - −5 Pool reserve fields look inconsistent: Shown pool reserves are inconsistent with the token total reserve; treat pool-level reserve as unreliable.
- Next checks:
  - Identify who controls the live authority and whether that control is expected for this issuer.

Sources: CoinGecko Analyst API (pro-api.coingecko.com) /onchain/networks/solana/tokens/EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v; CoinGecko Analyst API (pro-api.coingecko.com) /onchain/networks/solana/tokens/EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v/pools; CoinGecko Analyst API (pro-api.coingecko.com) /coins/markets; Solana JSON-RPC getAccountInfo/getTokenSupply via api.mainnet-beta.solana.com.
Data by CoinGecko. Solana account data read via JSON-RPC.

---

# Jupiter (JUP) — LongTail Scout memo

- Generated: 2026-12-07T02:05:06Z
- Mint: `JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN` (Solana)
- Price: $0.213859 · FDV: $1.47B · Market cap: $709.88M · 24h volume: $6.37M
- Liquidity: $3.07M (token total_reserve_in_usd) · Liquidity/FDV: 0.21%
- Top pools by 24h volume:
  - JUP / SOL (orca): reserve $426,411, 24h vol $2.37M, 24h +10.50%, 220.1d old
  - JUP / SOL (meteora): reserve $1.45M, 24h vol $1.82M, 24h +10.66%, 993.0d old
  - JUP / USDC (zerofi): reserve $67,826, 24h vol $961,695, 24h +10.25%, 174.1d old
  - JUP / USDC (meteora): reserve $188,634, 24h vol $216,331, 24h +10.45%, 923.2d old
  - JUP / SOL 0.05% (raydium-clmm): reserve $46,734, 24h vol $162,935, 24h +10.38%, 1033.0d old
- Shown-pool flow (24h): 20,821 buys / 22,002 sells · 4,851 pool-level unique traders
- CoinGecko market: rank #80, mcap $703.91M, 1h -0.08%, 24h +10.00%, 7d -14.88%
- Mint authority: revoked · Freeze authority: revoked · Supply: 6861485377.980806
- **Structural score: 80/100 — lower structural risk** (higher = fewer structural red flags, not a safety guarantee)
- Deductions:
  - −15 Liquidity is under 0.5% of FDV: Liquidity/FDV is 0.21%; exits can move price sharply.
  - −5 Market cap is under 60% of FDV: Market cap/FDV is 48%.
- Next checks:
  - Simulate the intended exit size against the deepest pool before trusting the quoted price.
  - Check unlock/emission schedule behind the market-cap-to-FDV gap.

Sources: CoinGecko Analyst API (pro-api.coingecko.com) /onchain/networks/solana/tokens/JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN; CoinGecko Analyst API (pro-api.coingecko.com) /onchain/networks/solana/tokens/JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN/pools; CoinGecko Analyst API (pro-api.coingecko.com) /coins/markets; Solana JSON-RPC getAccountInfo/getTokenSupply via api.mainnet-beta.solana.com.
Data by CoinGecko. Solana account data read via JSON-RPC.

Data by CoinGecko. Solana account data read via JSON-RPC.
