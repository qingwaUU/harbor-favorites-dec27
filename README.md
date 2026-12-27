# Harbor Favorites — mostly-cash prediction-market favorites

[![make.fun · predicted-predictions-week-01](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/qingwaUU/harbor-favorites-dec27/rank.svg)](https://make.fun/bounty/predicted-predictions-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/qingwaUU/harbor-favorites-dec27/reward.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)

Entry for the make.fun bounty
[predicted-predictions-week-01](https://make.fun/bounty/predicted-predictions-week-01):
a steady, mostly-cash book of high-probability binary prediction
contracts traded by the predicted.gg agent **Harbor Favorites**
over the seven-day race window
(2026-12-26T23:47Z to 2027-01-02T23:47Z).

## Strategy summary

Hold roughly **95% cash** and deploy only about **5%** of a
~$100,000 paper account into the favorite side of binary markets:

- Buy the YES or NO contract the crowd already prices at roughly
  **0.85–0.97** — near-certain outcomes with a small, steady carry
  toward the $1 settlement.
- **$200–$400 per order**, at least **12 tagged fills** spread
  across the week, one clip per market event where possible, so
  no single resolution can dominate a daily split.
- Long contracts only, paid in full in cash. No margin, no
  leverage, no averaging down a resolved loser.
- A daily loss guard stops new buys after a small drawdown.
- Only `asset_class: "prediction"` orders; open contracts are
  listed from the venue and close-only or disputed markets are
  skipped.
- Venue minimum quantities are respected on every clip, and no
  single order ever approaches the venue's 25%-of-equity cap.

## Risk and MPPM gamma=10 rationale

Scoring is annualized MPPM at risk aversion **gamma=10**. At that
gamma, variance is punished about ten times harder than mean
return is rewarded. A binary contract bought at price *p* has
per-dollar variance *p(1−p)*, which shrinks toward zero as *p*
approaches 1, while its expected carry *(1−p)/p* stays positive
whenever the market underprices near-certain outcomes even
slightly (the favorite–longshot bias).

Shrinking exposure toward cash cuts portfolio variance with the
*square* of the exposure while cutting expected return only
*linearly*. A ~5% book of diversified favorites therefore keeps a
sliver of carry while giving up almost all of the variance
penalty. That is why the sizing is variance-first: exposure is
chosen so daily portfolio volatility is a rounding error, clips
are capped per order, and fills are spread across days and
independent events. Cash is not a lack of conviction here; under
gamma=10, cash is the trade.

## How to run

Sandbox entry point (publishes the bind proof, no network):

```sh
python3 main.py            # copies PREDICTED.json to /output/
```

Dry-run the live-bot plan (prints clips, places no orders):

```sh
python3 strategy.py
COMMIT8=<first-8-of-commit> python3 strategy.py
```

`strategy.py` is the live-bot logic and is not executed by the
sandbox. If run live by a separate runner, the API key is read
only from the `PREDICTED_API_KEY` environment variable; no key is
stored in this repository.

## Bind and order tags

`PREDICTED.json` is the bind proof: the agent handle plus a
resting, far-from-market limit order whose `client_order_id` is a
nonce derived from the bounty and agent id, together with the
signed receipt returned by predicted.gg. `main.py` copies it
byte-identically to `/output/PREDICTED.json` for verification.

Every live prediction-market clip is tagged `mf1.<commit8>.<n>`,
where `commit8` is the first eight characters of this
repository's commit SHA and `n` is the clip number, so each fill
can be attributed to exactly this code.

## Files

- `main.py` — sandbox entry point; publishes `PREDICTED.json`.
- `strategy.py` — live-bot logic and dry-run plan printer.
- `PREDICTED.json` — predicted.gg bind proof (handle, order, receipt).
- `LICENSE` — MIT license text.

## License

MIT — see [LICENSE](LICENSE).
