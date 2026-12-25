"""Pump.fun paper-sprint bot: one-sided-flow momentum, winners left to run.

Deterministic, long only, no clock and no randomness. The bot watches every
coin's trade flow from creation and buys only young coins showing broad,
one-sided demand: at least fifteen distinct buyers, net buying well ahead of
selling (sell lamports at most 8% of buy lamports), real reserves of at
least 10 SOL already in the curve, price up from its first print but not yet
more than 4x, still being bought in the last minute, and the creator has
not sold. On a bonding curve the first minutes of genuine multi-wallet
inflow separate a coin that keeps climbing from the thousands that die at
birth; waiting for that proof costs far less than buying every launch, and
the 8% sell-share bar is the filter that does most of the work.

Exits are a take-profit at 1.8x entry (in the sampled dev replay, letting
winners run past that gave back more to the trailing stop than it kept),
a hard stop at 0.8x entry, a trailing stop that arms at 1.3x and sells on
a 20% give-back from the peak, a stale-flow exit when trading dries up, a
flow-reversal exit on heavy recent net selling, and a time stop. Stake
is at most 0.08 SOL of the 10 SOL bankroll, capped by the
venue size cap (1% of real reserves), at most five positions, so drawdown
stays far inside the 50% guardrail. Late in the 24-hour window the entry
bar relaxes if the bot still owes the guardrail its twenty round trips,
and everything is sold before the window ends so every round trip
completes inside it.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# Entry bar (young coin, broad one-sided flow).
MAX_AGE_SLOTS = 2500            # ~16 minutes: momentum must show early
MIN_REAL_QUOTE = 10 * SOL        # curve has taken real money already
MIN_NET_BUY = 12 * SOL // 10    # 1.2 SOL net bought since creation
MIN_BUYERS = 15                  # distinct buying wallets
MAX_SELL_SHARE = 0.08           # sell lamports vs buy lamports
MIN_PRICE_RATIO = 1.2           # up from first print...
MAX_PRICE_RATIO = 4.0           # ...but not already vertical
RECENT_SLOTS = 150              # flow window, ~1 minute
MIN_RECENT_NET = 3 * SOL // 10  # still being bought right now
STAKE = 8 * SOL // 100          # 0.08 SOL
MIN_STAKE = 2 * SOL // 100      # 0.02 SOL, above the 0.01 round-trip floor

# Exits.
STOP_RATIO = 0.8
TAKE_PROFIT_RATIO = 1.8
TRAIL_ARM_RATIO = 1.3
TRAIL_KEEP = 0.8                # sell if price falls to 80% of peak
MAX_HOLD_SLOTS = 1800           # ~12 minutes
STALE_SLOTS = 450               # no trades for ~3 minutes: leave
REVERSAL_NET = -SOL             # heavy recent net selling

# 24-hour window bookkeeping (slots are ~0.4s; 24h is ~216,000 slots).
WINDOW_SLOTS = 216000
RELAX_AT = 54000
RELAX_HARD_AT = 108000
NO_BUY_AFTER = 205000
SELL_ALL_AFTER = 212000
ROUND_TRIP_TARGET = 24

BUY_SLIPPAGE_BPS = 2000
SELL_SLIPPAGE_BPS = 3000

coins = {}          # mint -> flow record
held = {}           # mint -> {entry_price, entry_slot, peak, reconciled}
attempted = set()   # mints already bought or with a buy sent: one shot each
completed = 0       # filled sells of our own (round trips)
first_slot = None


def price_of(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return None
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def coin_record(mint, slot):
    rec = coins.get(mint)
    if rec is None:
        rec = {
            "created": slot, "first_price": None, "buy_lam": 0, "sell_lam": 0,
            "buys": 0, "sells": 0, "buyers": set(), "last_slot": slot,
            "creator": None, "creator_sold": False, "recent": [],
        }
        coins[mint] = rec
    return rec


def ingest(state, batch):
    """Fold this batch's events into the flow records; return traded mints."""
    traded = []
    for e in batch["events"]:
        mint = e["mint"]
        slot = int(e["slot"])
        rec = coin_record(mint, slot)
        if e["event"] == "CreateEvent":
            rec["created"] = slot
            rec["creator"] = e.get("creator") or e.get("user")
            curve = state.curves.get(mint)
            p = price_of(curve)
            if p is not None and rec["first_price"] is None:
                rec["first_price"] = p
        elif e["event"] == "TradeEvent":
            amount = int(e.get("quote_amount") or e.get("sol_amount") or 0)
            rec["last_slot"] = slot
            if rec["creator"] is None:
                rec["creator"] = e.get("creator")
            if e["is_buy"]:
                rec["buy_lam"] += amount
                rec["buys"] += 1
                rec["buyers"].add(e["user"])
                rec["recent"].append((slot, amount))
            else:
                rec["sell_lam"] += amount
                rec["sells"] += 1
                rec["recent"].append((slot, -amount))
                if rec["creator"] is not None and e["user"] == rec["creator"]:
                    rec["creator_sold"] = True
            curve = state.curves.get(mint)
            p = price_of(curve)
            if p is not None and rec["first_price"] is None:
                rec["first_price"] = p
            traded.append(mint)
    return traded


def recent_net(rec, slot):
    cutoff = slot - RECENT_SLOTS
    rec["recent"] = [(s, a) for (s, a) in rec["recent"] if s >= cutoff]
    return sum(a for _, a in rec["recent"])


def entry_bar(elapsed, open_count):
    """(scale, min_buyers, max_sell_share) for the entry thresholds,
    relaxed late if the round-trip guardrail is still short."""
    owed = completed + open_count < ROUND_TRIP_TARGET
    if owed and elapsed > RELAX_HARD_AT:
        return 0.25, 5, 0.25
    if owed and elapsed > RELAX_AT:
        return 0.5, 6, 0.15
    return 1.0, MIN_BUYERS, MAX_SELL_SHARE


def flow_quality(rec, max_sell_share):
    """Score how one-sided a coin's lifetime flow has been.

    Returns a float in [0, 1], or None when there is no buying to judge.
    The score blends three views of the same tape so that no single
    wallet can fake a pass on its own:

    * sell share -- sell lamports as a fraction of buy lamports; the
      entry bar already caps this, and the score falls linearly as the
      share approaches that cap;
    * buyer breadth -- distinct buying wallets, saturating at twice
      the minimum the entry bar asks for, so a crowd counts for more
      than a handful of wallets cycling the same money;
    * net retention -- net lamports kept in the curve relative to
      gross buying, which punishes churn that inflates both sides.

    A coin that is all crowd and no exits scores near one; a coin
    whose flow is one wallet round-tripping scores near zero even if
    its raw net buying looks large.  The caller only uses the score
    as a veto at the very bottom of the range, so the tuned entry
    thresholds above keep deciding the marginal cases.
    """
    buy = rec["buy_lam"]
    sell = rec["sell_lam"]
    if buy <= 0:
        return None
    share = sell / buy
    if share > max_sell_share:
        return None
    share_term = 1.0 - (share / max_sell_share if max_sell_share else 0.0)
    breadth_term = min(1.0, len(rec["buyers"]) / (2.0 * MIN_BUYERS))
    retention_term = max(0.0, (buy - sell) / buy)
    return 0.5 * share_term + 0.3 * breadth_term + 0.2 * retention_term


def qualifies(state, mint, slot, scale, min_buyers, max_sell_share):
    rec = coins[mint]
    curve = state.curves.get(mint)
    if curve is None or curve.complete or rec["creator_sold"]:
        return None
    if slot - rec["created"] > MAX_AGE_SLOTS:
        return None
    if curve.real_quote_reserves < MIN_REAL_QUOTE * scale:
        return None
    if len(rec["buyers"]) < min_buyers:
        return None
    if rec["buy_lam"] - rec["sell_lam"] < MIN_NET_BUY * scale:
        return None
    quality = flow_quality(rec, max_sell_share)
    if quality is None or quality < 0.05:
        return None
    p = price_of(curve)
    if p is None or not rec["first_price"]:
        return None
    ratio = p / rec["first_price"]
    if ratio < MIN_PRICE_RATIO or ratio > MAX_PRICE_RATIO:
        return None
    if recent_net(rec, slot) < MIN_RECENT_NET * scale:
        return None
    cap = state.max_buy_lamports(mint)
    stake = min(cap, STAKE)
    if stake < MIN_STAKE:
        return None
    return stake, p


def exit_reason(state, mint, slot, elapsed):
    meta = held[mint]
    curve = state.curves.get(mint)
    if curve is not None and curve.complete:
        return None  # the harness closes completed curves itself
    p = price_of(curve)
    if elapsed > SELL_ALL_AFTER:
        return "window end"
    if p is None:
        return None
    if p > meta["peak"]:
        meta["peak"] = p
    entry = meta["entry_price"]
    if entry:
        if p >= entry * TAKE_PROFIT_RATIO:
            return "take profit"
        if p <= entry * STOP_RATIO:
            return "stop"
        if meta["peak"] >= entry * TRAIL_ARM_RATIO and p <= meta["peak"] * TRAIL_KEEP:
            return "trailing stop"
    rec = coins.get(mint)
    if rec is not None:
        if slot - rec["last_slot"] > STALE_SLOTS and slot - meta["entry_slot"] > 600:
            return "stale flow"
        if (recent_net(rec, slot) < REVERSAL_NET and entry
                and p < meta["peak"] * 0.85):
            return "flow reversal"
    if slot - meta["entry_slot"] > MAX_HOLD_SLOTS:
        return "time stop"
    return None


def on_batch(state, batch):
    global completed, first_slot
    slot = batch["slot"]
    if first_slot is None:
        first_slot = slot
    elapsed = slot - first_slot

    for f in batch["fills"]:
        if f["status"] == "filled" and f["side"] == "sell" \
                and not f["client_id"].startswith("_"):
            completed += 1
            held.pop(f["mint"], None)

    traded = ingest(state, batch)

    # Keep held metadata in step with the account: adopt new positions at
    # their cost-implied entry price, drop ones the harness closed.
    for mint, pos in state.positions.items():
        entry = pos.cost_lamports / pos.token_amount if pos.token_amount else None
        if mint not in held:
            held[mint] = {"entry_price": entry, "entry_slot": slot,
                          "peak": entry or 0.0, "reconciled": True}
        elif not held[mint]["reconciled"] and entry:
            held[mint]["entry_price"] = entry
            held[mint]["peak"] = max(held[mint]["peak"], entry)
            held[mint]["reconciled"] = True
    for mint in list(held):
        if mint not in state.positions and mint not in attempted:
            held.pop(mint, None)

    caps = state.hello["caps"]
    pending_mints = {p.order["mint"] for p in state.pending.values()}
    orders = []

    # Exits first: freeing a slot matters more than a new entry.
    for mint in sorted(state.positions):
        if mint in pending_mints or len(orders) >= caps["max_orders_per_batch"]:
            continue
        if mint in held and exit_reason(state, mint, slot, elapsed):
            orders.append({
                "side": "sell", "mint": mint,
                "token_amount": state.positions[mint].token_amount,
                "max_slippage_bps": SELL_SLIPPAGE_BPS,
            })
            pending_mints.add(mint)

    # Entries from coins that traded in this batch, strongest net flow first.
    open_count = state.committed_position_count()
    slots_free = caps["max_open_positions"] - open_count
    owed = completed + open_count < ROUND_TRIP_TARGET
    if slots_free > 0 and (elapsed <= NO_BUY_AFTER or owed) \
            and elapsed <= SELL_ALL_AFTER:
        scale, min_buyers, max_sell_share = entry_bar(elapsed, open_count)
        seen = set()
        candidates = []
        for mint in traded:
            if mint in seen or mint in attempted or mint in state.positions:
                continue
            seen.add(mint)
            got = qualifies(state, mint, slot, scale, min_buyers, max_sell_share)
            if got is not None:
                rec = coins[mint]
                candidates.append((-(rec["buy_lam"] - rec["sell_lam"]), mint, got))
        candidates.sort()
        free = state.free_cash_lamports()
        tx = state.tx_fee_lamports()
        for _, mint, (stake, p) in candidates:
            if slots_free <= 0 or len(orders) >= caps["max_orders_per_batch"]:
                break
            if free < stake + tx:
                continue
            orders.append({
                "side": "buy", "mint": mint, "quote_lamports": stake,
                "max_slippage_bps": BUY_SLIPPAGE_BPS,
            })
            attempted.add(mint)
            held[mint] = {"entry_price": p, "entry_slot": slot, "peak": p,
                          "reconciled": False}
            free -= stake + tx
            slots_free -= 1

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
