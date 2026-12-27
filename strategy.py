"""Harbor Favorites — live-bot logic (not run in the sandbox).

Design summary
--------------
Mostly cash, on purpose. The account starts near $100,000 of paper
equity and this strategy only ever deploys about 5% of it into a
small basket of high-probability binary prediction contracts: the
favorite side (YES or NO) of markets the crowd already prices at
roughly 0.85-0.97. The other ~95% stays in cash all week.

Why favorites, and why so small? The score is annualized MPPM at
risk aversion gamma=10. At that gamma, variance is punished about
ten times harder than mean return is rewarded. A binary contract
bought at price p pays 1 with probability near p and 0 otherwise;
its per-dollar variance p*(1-p) is small when p is near 1, and the
expected carry (1-p)/p is a steady drip if the market price is
roughly fair or slightly conservative on near-certain outcomes
(the favorite-longshot bias). Shrinking the book toward cash cuts
portfolio variance with the square of exposure while cutting
expected return only linearly, so a tiny book keeps a sliver of
carry while giving up almost all of the variance penalty.

Mechanics
---------
* Universe: GET /v1/instruments?asset_class=prediction&
  resolution_status=open; only tradable, not close_only contracts.
* Selection: favorite side only, reference price 0.85-0.97
  preferred; skip anything resolving inside the disputed window.
* Sizing: $200-$400 per order, at most ~5% of equity deployed in
  total, at most 25% of equity in any single order (venue rule).
* At least 12 tagged fills across the week (gate is 10), spread
  over several days so no single resolution dominates a day split.
* Every order carries client_order_id "mf1.<commit8>.<n>".
* Orders send asset_class "prediction"; positions are paid in
  full in cash — no margin, no leverage, long contracts only.
* A daily loss guard halts new buys after a small drawdown; a
  resolved loser is never averaged down.

This module is import-safe and side-effect free. Running it prints
a dry-run plan and places no orders. A live runner (not included)
would read the API key only from the PREDICTED_API_KEY environment
variable; no key is ever hardcoded here.
"""

import os
from dataclasses import dataclass

# ------------------------------------------------------------------
# Risk envelope. Fractions are of account equity (~$100k paper).
# ------------------------------------------------------------------
EQUITY_USD = 100_000.0
DEPLOY_FRACTION = 0.05          # ~5% invested, ~95% cash
PER_ORDER_MIN_USD = 200.0       # smallest planned clip
PER_ORDER_MAX_USD = 400.0       # hard cap per order
PRICE_FLOOR = 0.85              # favorite band, preferred
PRICE_CEILING = 0.97
PRICE_HARD_FLOOR = 0.75         # never buy below this
PRICE_HARD_CEILING = 0.985      # carry too thin above this
MAX_ORDERS = 20                 # tagged orders for the whole week
MIN_FILLS_TARGET = 12           # gate is 10; keep a buffer
DAILY_LOSS_GUARD_USD = 150.0    # stop adding after this day loss
GAMMA = 10                      # MPPM risk aversion assumed
ASSET_CLASS = "prediction"

# Seven-day race window (UTC dates). Orders spread across days so
# each daily split carries only a small, diversified slice.
RACE_DAYS = (
    "2026-12-27", "2026-12-28", "2026-12-29", "2026-12-30",
    "2026-12-31", "2027-01-01", "2027-01-02",
)


@dataclass(frozen=True)
class Candidate:
    """One open binary contract considered for purchase."""

    symbol: str            # e.g. SOME_MARKET_NO.POLYMARKET
    side: str              # "yes" or "no" (the favorite side)
    price: float           # reference price in (0, 1)
    min_qty: float = 5.0   # venue minimum quantity
    tradable: bool = True
    close_only: bool = False


@dataclass(frozen=True)
class Clip:
    """One planned tagged order."""

    n: int
    day: str
    symbol: str
    notional_usd: float
    reference_price: float


def in_favorite_band(price):
    """True when *price* sits in the preferred 0.85-0.97 band."""
    return PRICE_FLOOR <= price <= PRICE_CEILING


def acceptable(candidate):
    """Hard filters before a contract may enter the basket."""
    if not candidate.tradable or candidate.close_only:
        return False
    if candidate.side not in ("yes", "no"):
        return False
    return PRICE_HARD_FLOOR <= candidate.price <= PRICE_HARD_CEILING


def rank_candidates(candidates):
    """Order candidates: in-band first, then highest price first.

    Higher favorite prices mean lower per-dollar variance, which
    is what gamma=10 rewards; the band cap keeps some carry.
    """
    pool = [c for c in candidates if acceptable(c)]
    return sorted(pool,
                  key=lambda c: (not in_favorite_band(c.price),
                                 -c.price, c.symbol))


def clip_notional(price, equity_usd=EQUITY_USD):
    """Per-order notional: bigger clips for safer (higher) prices.

    Linear in price across the band, clamped to $200-$400 and to
    the deploy sleeve so a single clip stays a rounding error.
    """
    span = max(PRICE_CEILING - PRICE_FLOOR, 1e-9)
    frac = min(max((price - PRICE_FLOOR) / span, 0.0), 1.0)
    notional = PER_ORDER_MIN_USD + frac * (
        PER_ORDER_MAX_USD - PER_ORDER_MIN_USD)
    sleeve = equity_usd * DEPLOY_FRACTION
    return round(min(notional, sleeve / MIN_FILLS_TARGET * 1.5), 2)


def plan_clips(candidates, equity_usd=EQUITY_USD,
               target_fills=MIN_FILLS_TARGET):
    """Pick distinct favorite contracts and spread clips over days.

    One clip per market event where possible: diversification
    across independent resolutions is the variance control.
    """
    ranked = rank_candidates(candidates)
    # One clip per event: two sides of one market are one bet,
    # not diversification, however safe each side looks alone.
    seen_events = set()
    picked = []
    for cand in ranked:
        event = cand.symbol.rsplit("_", 1)[0]
        if event in seen_events:
            continue
        seen_events.add(event)
        picked.append(cand)
        if len(picked) >= target_fills:
            break
    plan = []
    for index, cand in enumerate(picked, 1):
        day = RACE_DAYS[min((index - 1) * len(RACE_DAYS)
                            // max(len(picked), 1), len(RACE_DAYS) - 1)]
        plan.append(Clip(index, day, cand.symbol,
                         clip_notional(cand.price, equity_usd),
                         cand.price))
    return plan


def make_tag(commit8, n):
    """Build the client_order_id tag for clip *n* of this commit."""
    commit8 = (commit8 or "00000000").strip().lower()[:8]
    if len(commit8) != 8 or any(c not in "0123456789abcdef"
                                for c in commit8):
        raise ValueError("commit8 must be 8 lowercase hex characters")
    if not 1 <= n <= MAX_ORDERS:
        raise ValueError(f"clip number must be within 1..{MAX_ORDERS}")
    return f"mf1.{commit8}.{n}"


def risk_checks(plan, equity_usd=EQUITY_USD, day_pnl_usd=0.0):
    """Return a list of risk violations; empty means the plan is sane."""
    problems = []
    if len(plan) > MAX_ORDERS:
        problems.append(f"{len(plan)} clips exceeds cap {MAX_ORDERS}")
    deployed = sum(item.notional_usd for item in plan)
    if deployed > equity_usd * DEPLOY_FRACTION * 1.05:
        problems.append(f"deployed ${deployed:.2f} above 5% sleeve")
    for item in plan:
        if not PER_ORDER_MIN_USD - 0.01 <= item.notional_usd \
                <= PER_ORDER_MAX_USD + 0.01:
            problems.append(
                f"clip {item.n} ${item.notional_usd:.2f} outside "
                f"${PER_ORDER_MIN_USD:.0f}-${PER_ORDER_MAX_USD:.0f}")
        if item.notional_usd > equity_usd * 0.25:
            problems.append(f"clip {item.n} above 25% venue cap")
        if not PRICE_HARD_FLOOR <= item.reference_price \
                <= PRICE_HARD_CEILING:
            problems.append(f"clip {item.n} price outside hard band")
    if day_pnl_usd <= -DAILY_LOSS_GUARD_USD:
        problems.append("daily loss guard tripped; no new clips today")
    return problems


def order_payload(item, commit8, min_qty=5.0):
    """Build one market buy payload for a clip.

    Quantity is notional / reference price, rounded down to whole
    contracts and never below the venue minimum quantity.
    """
    if item.reference_price <= 0:
        raise ValueError("reference_price must be positive")
    qty = int(item.notional_usd / item.reference_price)
    qty = max(qty, int(min_qty))
    return {
        "client_order_id": make_tag(commit8, item.n),
        "symbol": item.symbol,
        "asset_class": ASSET_CLASS,
        "side": "buy",               # long contracts only
        "qty": str(qty),
        "type": "market",
        "time_in_force": "gtc",
    }


def api_key_from_env():
    """Read the live API key from the environment, never from code."""
    key = os.environ.get("PREDICTED_API_KEY", "").strip()
    if not key:
        raise RuntimeError("PREDICTED_API_KEY is not set")
    return key


# Illustrative dry-run universe: near-certain NO favorites of the
# kind the open-instrument list carries during the race week.
# Live selection always re-reads the venue list and prices.
DEMO_CANDIDATES = (
    Candidate("EXAMPLE_LEADER_OUT_NO.POLYMARKET", "no", 0.96),
    Candidate("EXAMPLE_REGIME_FALLS_NO.POLYMARKET", "no", 0.94),
    Candidate("EXAMPLE_CEASEFIRE_HOLDS_YES.POLYMARKET", "yes", 0.92),
    Candidate("EXAMPLE_BTC_CRASH_NO.POLYMARKET", "no", 0.91),
    Candidate("EXAMPLE_CUSTODY_NO.POLYMARKET", "no", 0.90),
    Candidate("EXAMPLE_RESIGNATION_NO.POLYMARKET", "no", 0.89),
    Candidate("EXAMPLE_INVASION_NO.POLYMARKET", "no", 0.88),
    Candidate("EXAMPLE_LAW_SIGNED_NO.POLYMARKET", "no", 0.87),
    Candidate("EXAMPLE_RATE_HIKE_NO.POLYMARKET", "no", 0.86),
    Candidate("EXAMPLE_TOKEN_LAUNCH_NO.POLYMARKET", "no", 0.86),
    Candidate("EXAMPLE_ELECTION_NO.POLYMARKET", "no", 0.85),
    Candidate("EXAMPLE_RETURN_NO.POLYMARKET", "no", 0.85),
)


def print_dry_run(commit8="00000000"):
    """Print the full plan; places no orders and needs no key."""
    plan = plan_clips(DEMO_CANDIDATES)
    deployed = sum(item.notional_usd for item in plan)
    print("Harbor Favorites — dry-run plan (no orders placed)")
    print(f"equity ${EQUITY_USD:,.0f} | deployed ${deployed:,.2f} "
          f"({deployed / EQUITY_USD:.2%}) | cash "
          f"{1 - deployed / EQUITY_USD:.2%}")
    print(f"gamma={GAMMA} variance-first sizing; favorite band "
          f"{PRICE_FLOOR:.2f}-{PRICE_CEILING:.2f}; per-order "
          f"${PER_ORDER_MIN_USD:.0f}-${PER_ORDER_MAX_USD:.0f}")
    for item in plan:
        tag = make_tag(commit8, item.n)
        print(f"  clip {item.n:2d} {item.day} {item.symbol:44s} "
              f"@ {item.reference_price:.2f} "
              f"${item.notional_usd:7.2f}  {tag}")
    problems = risk_checks(plan)
    print("risk checks:", "OK" if not problems else "; ".join(problems))
    # Cash share is the headline number under gamma=10; say it last.
    print(f"cash retained: ${EQUITY_USD - deployed:,.2f} "
          f"of ${EQUITY_USD:,.0f} — variance first, carry second.")
    return plan


if __name__ == "__main__":
    print_dry_run(os.environ.get("COMMIT8", "00000000"))
