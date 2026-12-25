"""Crowd-confirmed pump.fun paper bot (agent-fun/replay/v2).

Two entry lanes on a clean, crowd-confirmed tape, plus small pacing probes
that front-load the >=20-coin round-trip guardrail inside a 6-hour final
window. Deterministic: no clock, no randomness, no environment reads; all
decisions follow batch/event order only. Paper money only.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- sizing -------------------------------------------------------------
MAIN_STAKE = int(0.20 * SOL)      # target main buy; the 1%-of-reserve cap binds below 25 SOL reserve
MAIN_MIN_BUY = int(0.05 * SOL)    # below this the trade cannot matter; skip
PROBE_STAKE = int(0.012 * SOL)    # guardrail round trip (>= 0.01 SOL) with headroom
MAX_EXPOSURE = int(1.25 * SOL)    # open cost + pending buys, all lanes
BUY_SLIPPAGE_BPS = 1500
SELL_SLIPPAGE_BPS = 3000          # exits must fill even into a dump

# --- guardrail pacing ---------------------------------------------------
# Final window is 6 hours; dev kit is 24. Pace by elapsed tape time so the
# 20-coin bar is cleared early in either window, then probes stop.
PACE_TARGET_COINS = 28
PACE_BASE = 4.0                   # coins wanted immediately
PACE_PER_HOUR = 5.0               # +5/hour -> 24 by hour 4, 28 by hour 4.8

# --- lane A: clean crowd, young coin ------------------------------------
A_MAX_AGE_SEC = 1800
A_MIN_TRADES = 10
A_MIN_BUYERS = 15                 # distinct non-creator buyers, lifetime
A_MAX_SELL_SHARE = 0.03           # sell volume / buy volume, lifetime
A_MIN_RESERVE = 8.0               # SOL real reserve (cap then allows >= 0.05)
A_MAX_RESERVE = 45.0
A_MAX_BIRTH_RATIO = 4.0           # price vs birth price (< +300%)
A_MIN_FLOW5 = 1.0                 # net SOL inflow, last 5 minutes

# --- lane B: confirmed momentum, mature coin ----------------------------
B_MIN_AGE_SEC = 180
B_MIN_RESERVE = 10.0
B_MAX_RESERVE = 80.0
B_MIN_RISE30 = 1.08               # price vs ~30-min-ago base
B_MAX_RISE30 = 1.80
B_NEAR_HIGH = 0.97                # within 3% of the 10-minute high
B_MIN_FLOW10 = 2.0                # net SOL inflow, last 10 minutes
B_MIN_BUYERS10 = 6
B_MAX_SELL_SHARE10 = 0.35

# --- probe lane ----------------------------------------------------------
P_MAX_AGE_SEC = 3600
P_MIN_BUYERS = 6
P_MAX_SELL_SHARE = 0.10
P_MIN_RESERVE = 2.0
P_MAX_BIRTH_RATIO = 5.0

# --- exits ----------------------------------------------------------------
TP_RATIO = 1.35                   # main take-profit
TRAIL_ARM = 1.15                  # trailing stop arms here
TRAIL_DROP = 0.08                 # ...and exits 12% below the peak
SL_RATIO = 0.92                   # main stop-loss
FADE_FLOW5 = -0.30                # net outflow (SOL/5min) = crowd leaving
TIME_STOP_SEC = 1800              # 45 min without +5% -> leave
HARD_TIME_SEC = 3 * 3600
PROBE_TP = 1.08
PROBE_SL = 0.94
PROBE_TIME_SEC = 720
RUG_SELL_SHARE = 0.08             # one sell > 8% of reserve while held -> out
DD_HALT = 0.25                    # stop new main entries at 25% equity drawdown
EVAL_COOLDOWN_SEC = 20


class Tape:
    __slots__ = ("creator", "born_ts", "birth_price", "buyers", "buy_vol",
                 "sell_vol", "creator_sold", "trades", "flow", "snaps",
                 "last_eval_ts", "complete")

    def __init__(self, creator, ts, price):
        self.creator = creator
        self.born_ts = ts
        self.birth_price = price
        self.buyers = set()
        self.buy_vol = 0.0
        self.sell_vol = 0.0
        self.creator_sold = False
        self.trades = 0
        self.flow = deque()       # (ts, signed_sol, user, is_buy), last 30 min
        self.snaps = deque()      # (ts, price), thinned to ~10 s, last 35 min
        self.last_eval_ts = -10**9
        self.complete = False


tapes = {}
positions_meta = {}               # mint -> dict(kind, entry_price, peak, born_order_ts)
pending = {}                      # client_id -> dict(mint, side, kind, stake)
entered_main = set()
bought_coins = set()              # buy filled >= 0.01 SOL (guardrail leg 1)
sold_coins = set()
selling = set()
first_ts = None
last_ts = 0
order_seq = 0
peak_equity = float(10 * SOL)


def price_of(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def tape_for(mint, creator, ts, price):
    t = tapes.get(mint)
    if t is None:
        t = Tape(creator, ts, price)
        tapes[mint] = t
    return t


def ingest(state, batch):
    """Fold this batch's events/fills into tape + bookkeeping. Returns mints traded, in order."""
    global first_ts, last_ts
    traded = []
    seen = set()
    for e in batch["events"]:
        ts = int(e.get("timestamp") or 0)
        if ts > 0:
            if first_ts is None:
                first_ts = ts
            if ts > last_ts:
                last_ts = ts
        mint = e["mint"]
        curve = state.curves.get(mint)
        price = price_of(curve)
        if e["event"] == "CreateEvent":
            tape_for(mint, e.get("creator"), ts, price)
            continue
        if e["event"] == "CompleteEvent":
            t = tapes.get(mint)
            if t is not None:
                t.complete = True
            continue
        # TradeEvent
        t = tape_for(mint, e.get("creator"), ts, price)
        if t.creator is None:
            t.creator = e.get("creator")
        sol = int(e["quote_amount"]) / SOL
        is_buy = bool(e["is_buy"])
        user = e["user"]
        t.trades += 1
        if is_buy:
            t.buy_vol += sol
            if user != t.creator:
                t.buyers.add(user)
        else:
            t.sell_vol += sol
            if user == t.creator:
                t.creator_sold = True
        t.flow.append((ts, sol if is_buy else -sol, user, is_buy))
        while t.flow and t.flow[0][0] < ts - 1800:
            t.flow.popleft()
        if price > 0 and (not t.snaps or ts - t.snaps[-1][0] >= 10):
            t.snaps.append((ts, price))
        while t.snaps and t.snaps[0][0] < ts - 2100:
            t.snaps.popleft()
        if mint not in seen:
            seen.add(mint)
            traded.append(mint)
    for f in batch["fills"]:
        meta = pending.pop(f["client_id"], None)
        mint = f["mint"]
        if f["side"] == "sell":
            selling.discard(mint)
            if f["status"] == "filled":
                sold_coins.add(mint)
                positions_meta.pop(mint, None)
            continue
        # buy fill
        if f["status"] == "filled":
            if int(f["quote_lamports"]) >= SOL // 100:
                bought_coins.add(mint)
            tok = int(f["token_amount"])
            if tok > 0:
                entry = int(f["quote_lamports"]) / tok
                kind = meta["kind"] if meta else "main"
                positions_meta[mint] = {"kind": kind, "entry_price": entry,
                                        "peak": entry, "since_ts": last_ts}
        elif meta and meta["kind"] == "main":
            entered_main.discard(mint)   # rejected/failed: may retry later
    return traded


def flow_stats(t, now, window):
    """(net_sol, buy_sol, sell_sol, distinct_buyers) over the last `window` seconds."""
    net = buy = sell = 0.0
    buyers = set()
    cutoff = now - window
    for ts, signed, user, is_buy in t.flow:
        if ts < cutoff:
            continue
        net += signed
        if is_buy:
            buy += signed
            if user != t.creator:
                buyers.add(user)
        else:
            sell -= signed
    return net, buy, sell, len(buyers)


def price_ago(t, now, ago):
    """Latest snapshot at or before now-ago; None if the tape is younger."""
    target = now - ago
    found = None
    for ts, p in t.snaps:
        if ts > target:
            break
        found = p
    return found


def high_since(t, now, window):
    cutoff = now - window
    hi = 0.0
    for ts, p in t.snaps:
        if ts >= cutoff and p > hi:
            hi = p
    return hi


def next_id():
    global order_seq
    order_seq += 1
    return f"o{order_seq}"


def on_batch(state, batch):
    global peak_equity
    traded = ingest(state, batch)
    now = last_ts
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    orders = []

    # --- exits -----------------------------------------------------------
    rug_now = set()
    for e in batch["events"]:
        if e["event"] == "TradeEvent" and not e["is_buy"] and e["mint"] in state.positions:
            t = tapes.get(e["mint"])
            curve = state.curves.get(e["mint"])
            reserve = curve.real_quote_reserves / SOL if curve else 0.0
            sol = int(e["quote_amount"]) / SOL
            if (t is not None and e["user"] == t.creator) or (reserve > 0 and sol > RUG_SELL_SHARE * reserve):
                rug_now.add(e["mint"])

    equity = float(state.cash)
    for mint, hold in state.positions.items():
        meta = positions_meta.get(mint)
        price = price_of(state.curves.get(mint))
        if meta and meta["entry_price"] > 0 and price > 0:
            equity += hold.cost_lamports * price / meta["entry_price"]
        else:
            equity += hold.cost_lamports
    if equity > peak_equity:
        peak_equity = equity
    dd_halt = peak_equity > 0 and equity < peak_equity * (1.0 - DD_HALT)

    for mint in sorted(state.positions):
        if mint in selling or len(orders) >= caps["max_orders_per_batch"]:
            continue
        hold = state.positions[mint]
        meta = positions_meta.get(mint)
        price = price_of(state.curves.get(mint))
        if meta is None or meta["entry_price"] <= 0 or price <= 0:
            continue
        ratio = price / meta["entry_price"]
        if price > meta["peak"]:
            meta["peak"] = price
        age = now - meta["since_ts"]
        t = tapes.get(mint)
        leave = mint in rug_now
        if meta["kind"] == "probe":
            leave = leave or ratio >= PROBE_TP or ratio <= PROBE_SL or age >= PROBE_TIME_SEC
        else:
            leave = leave or ratio >= TP_RATIO or ratio <= SL_RATIO or age >= HARD_TIME_SEC
            if meta["peak"] >= meta["entry_price"] * TRAIL_ARM and price <= meta["peak"] * (1.0 - TRAIL_DROP):
                leave = True
            if age >= TIME_STOP_SEC and ratio < 1.05:
                leave = True
            if t is not None and ratio < 1.05 and flow_stats(t, now, 300)[0] < FADE_FLOW5:
                leave = True
        if leave:
            cid = next_id()
            orders.append({"side": "sell", "client_id": cid, "mint": mint,
                           "token_amount": hold.token_amount,
                           "max_slippage_bps": SELL_SLIPPAGE_BPS})
            pending[cid] = {"mint": mint, "side": "sell", "kind": meta["kind"], "stake": 0}
            selling.add(mint)

    # --- entries -----------------------------------------------------------
    committed = state.committed_position_count()
    exposure = sum(h.cost_lamports for h in state.positions.values())
    exposure += sum(p["stake"] for p in pending.values() if p["side"] == "buy")
    free = state.free_cash_lamports()
    held_or_pending = set(state.positions) | {p["mint"] for p in pending.values() if p["side"] == "buy"}

    elapsed_h = max(0.0, (now - first_ts) / 3600.0) if first_ts else 0.0
    pace_want = min(PACE_TARGET_COINS, PACE_BASE + PACE_PER_HOUR * elapsed_h)
    pace_have = len(bought_coins | held_or_pending)
    need_probe = pace_have < pace_want

    candidates = []   # (score, mint, kind, stake)
    for mint in traded:
        if mint in held_or_pending:
            continue
        t = tapes.get(mint)
        curve = state.curves.get(mint)
        if t is None or curve is None or t.complete or curve.complete:
            continue
        if now - t.last_eval_ts < EVAL_COOLDOWN_SEC:
            continue
        t.last_eval_ts = now
        reserve = curve.real_quote_reserves / SOL
        price = price_of(curve)
        if price <= 0 or t.creator_sold:
            continue
        age = now - t.born_ts
        birth_ratio = price / t.birth_price if t.birth_price > 0 else 99.0
        sell_share = t.sell_vol / t.buy_vol if t.buy_vol > 0 else 1.0

        kind = None
        score = 0.0
        if mint not in entered_main and not dd_halt:
            if (age <= A_MAX_AGE_SEC and t.trades >= A_MIN_TRADES
                    and len(t.buyers) >= A_MIN_BUYERS
                    and sell_share <= A_MAX_SELL_SHARE
                    and A_MIN_RESERVE <= reserve <= A_MAX_RESERVE
                    and birth_ratio <= A_MAX_BIRTH_RATIO):
                flow5 = flow_stats(t, now, 300)[0]
                if flow5 >= A_MIN_FLOW5:
                    kind, score = "main", 100.0 + len(t.buyers) + flow5
            if kind is None and age >= B_MIN_AGE_SEC and B_MIN_RESERVE <= reserve <= B_MAX_RESERVE:
                base = price_ago(t, now, 1800)
                hi10 = high_since(t, now, 600)
                if base and hi10 > 0:
                    rise = price / base
                    if B_MIN_RISE30 <= rise <= B_MAX_RISE30 and price >= B_NEAR_HIGH * hi10:
                        net10, buy10, sell10, buyers10 = flow_stats(t, now, 600)
                        share10 = sell10 / buy10 if buy10 > 0 else 1.0
                        if (net10 >= B_MIN_FLOW10 and buyers10 >= B_MIN_BUYERS10
                                and share10 <= B_MAX_SELL_SHARE10):
                            kind, score = "main", 50.0 + buyers10 + net10
        if kind is None and need_probe and mint not in bought_coins:
            if (age <= P_MAX_AGE_SEC and len(t.buyers) >= P_MIN_BUYERS
                    and sell_share <= P_MAX_SELL_SHARE
                    and reserve >= P_MIN_RESERVE
                    and birth_ratio <= P_MAX_BIRTH_RATIO
                    and flow_stats(t, now, 300)[0] > 0):
                kind, score = "probe", float(len(t.buyers))
        if kind is not None:
            cap = state.max_buy_lamports(mint)
            stake = min(MAIN_STAKE if kind == "main" else PROBE_STAKE, cap)
            floor = MAIN_MIN_BUY if kind == "main" else PROBE_STAKE
            if stake >= floor:
                candidates.append((score, mint, kind, stake))

    candidates.sort(key=lambda c: (-c[0], c[1]))
    for score, mint, kind, stake in candidates:
        if len(orders) >= caps["max_orders_per_batch"]:
            break
        slot_cap = caps["max_open_positions"] if kind == "main" else caps["max_open_positions"] - 2
        if committed >= slot_cap:
            continue
        if exposure + stake > MAX_EXPOSURE or free < stake + tx:
            continue
        cid = next_id()
        orders.append({"side": "buy", "client_id": cid, "mint": mint,
                       "quote_lamports": stake, "max_slippage_bps": BUY_SLIPPAGE_BPS})
        pending[cid] = {"mint": mint, "side": "buy", "kind": kind, "stake": stake}
        if kind == "main":
            entered_main.add(mint)
        committed += 1
        exposure += stake
        free -= stake + tx
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
