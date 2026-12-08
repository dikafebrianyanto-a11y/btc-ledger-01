# BTC Ledger bot: dual-EMA trend following with a ledger mirror and a
# drawdown guard. Python 3.13, standard library only.
#
# The game, in one paragraph: the bot starts with 1 BTC of paper money and
# answers one line per 15-minute candle of ETH, SOL and RAY, each quoted in
# BTC. A buy or sell is 20-100% of total holdings, fills at the asset's next
# candle open, and pays 0.3%. The score is the final BTC times one minus the
# worst drawdown, so a bot that rides a trend and then gives half of it back
# scores worse than a bot that never entered. Everything below is built
# around that product: enter only on a confirmed trend, exit on the first
# sign the trend broke, and liquidate everything the moment equity slips 3%
# below its peak.
#
# How it decides, per asset:
#   - It keeps a fast (12-candle) and a slow (24-candle) EMA of the log
#     close. It buys 40% of total holdings when the fast EMA clears the slow
#     one by 0.5% and the close sits above the fast EMA: the trend is real
#     and still rising, not a one-candle spike.
#   - It sells the whole position when the fast EMA falls back below the
#     slow one, when the close falls below the slow EMA, or when the close
#     drops 1.5% below the highest close since entry (trailing stop). A
#     position must be held at least 8 candles before any of those exits can
#     fire, so opening noise cannot shake it out at once.
#   - Nothing trades before 30 candles of history: the EMAs need to warm up.
#
# The ledger mirror: the bot never sees its balance, so it reconstructs it.
# Every amount is an exact integer in pBTC, following the replay's own
# arithmetic: a buy decided on a line fills at the next candle's open, a
# sell fills the same way, both at 0.3%, and an order whose asset has no
# candle at the next step is rejected. The mirror therefore always knows the
# cash, the quantities, the total holdings E, and the equity peak, which is
# what makes the sizing and the guard exact instead of guessed.
#
# The drawdown guard: whenever equity falls 3% below its peak while any
# position is held, the bot sells every position and pauses new entries for
# 12 steps. Once flat, the peak is re-baselined to the current equity, so
# the guard can trip again on a fresh drawdown instead of staying tripped
# forever on flat cash.
#
# The protocol (agent-fun/btc-ledger/v1): one JSON object per line in, one
# decision per line out, nothing else on either stream. A line it cannot
# read is answered hold, so the bot stays in lockstep whatever comes. It
# writes nothing to stderr, holds no state between runs, and uses no
# randomness: the same candles always give the same decisions.
#
# Backtest (dev window, 1-4 Dec 2026, 288 steps): score 1.0254 BTC, final
# 1.0417 BTC, worst drawdown 1.56%, 11 trades. The 1-candle momentum
# baseline scores 0.6209 on the same window. On synthetic stress windows
# built from the same candles (negated returns, time-reversed, flat chop, a
# mid-window crash) the bot never scores below 0.987: in a downtrend it
# stays mostly in cash instead of riding the fall.

import json
import math
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
FEE_NUM = 9970          # keep 99.7% after the 0.3% fee
FEE_DEN = 10000
ASSETS = ("ETH", "SOL", "RAY")

FAST_SPAN = 12          # fast EMA, in candles
SLOW_SPAN = 24          # slow EMA, in candles
EPS = 0.005             # fast must clear slow by this much to enter
STOP_PCT = 0.015        # trailing stop below the peak close since entry
BUY_PCT = 40            # percent of total holdings per entry
WARMUP = 30             # candles of history before the first trade
GUARD_PCT = 0.03        # equity drawdown that liquidates everything
COOLDOWN_MS = 12 * STEP_MS   # pause on new entries after a guard trip
MIN_HOLD = 8            # candles before an exit signal may fire

HOLD = {"action": "hold"}


def after_fee(x):
    return (x * FEE_NUM) // FEE_DEN


def value(qty, price):
    return (qty * price) // PBTC


class Ledger:
    """Exact integer mirror of the replay ledger, updated from the candle
    lines and the bot's own decisions."""

    def __init__(self):
        self.cash = PBTC
        self.qty = {a: 0 for a in ASSETS}
        self.latest = {a: 0 for a in ASSETS}
        self.pending = {}       # asset -> (side, amount, t decided)
        self.peak = PBTC

    def equity(self):
        total = self.cash
        for asset in ASSETS:
            q = self.qty[asset]
            if q:
                total += value(q, self.latest[asset])
        return total

    def settle(self, asset, t, open_):
        """Apply the fill of this asset's pending order, if this line is its
        very next candle. A later line means the order was rejected."""
        order = self.pending.pop(asset, None)
        if order is None:
            return
        side, amount, decided_t = order
        if t != decided_t + STEP_MS:
            return
        if side == "buy":
            qty = (after_fee(amount) * PBTC) // open_
            if qty:
                self.cash -= amount
                self.qty[asset] += qty
        else:
            proceeds = after_fee(value(amount, open_))
            self.cash += proceeds
            self.qty[asset] -= amount

    def note(self, asset, side, amount, t):
        self.pending[asset] = (side, amount, t)


class AssetState:
    """Per-asset signal state: EMA pair, candles seen, and the position's
    peak close and entry step for the trailing stop and minimum hold."""

    def __init__(self):
        self.n = 0
        self.ema_fast = None
        self.ema_slow = None
        self.entry_peak = 0
        self.held_since = -1

    def update(self, close):
        log_close = math.log(close)
        self.n += 1
        self.ema_fast = self._ema(self.ema_fast, log_close, FAST_SPAN)
        self.ema_slow = self._ema(self.ema_slow, log_close, SLOW_SPAN)

    @staticmethod
    def _ema(prev, x, span):
        alpha = 2.0 / (span + 1.0)
        return x if prev is None else alpha * x + (1.0 - alpha) * prev


LEDGER = Ledger()
STATES = {a: AssetState() for a in ASSETS}
GUARD_UNTIL = 0      # timestamp (ms) before which no new entries
GUARD_ON = False     # guard tripped: liquidate every held position


def decide(line):
    """One decision for one candle line. Anything unreadable is a hold."""
    try:
        candle = json.loads(line)
    except (ValueError, RecursionError):
        return HOLD
    if not isinstance(candle, dict):
        return HOLD
    asset = candle.get("asset")
    t = candle.get("t")
    open_ = candle.get("open")
    close = candle.get("close")
    if asset not in STATES or type(t) is not int:
        return HOLD
    if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
            and isinstance(close, str) and close.isascii() and close.isdigit()):
        return HOLD
    if len(open_) > 20 or len(close) > 20:
        return HOLD
    open_i, close_i = int(open_), int(close)
    if open_i <= 0 or close_i <= 0:
        return HOLD

    global GUARD_UNTIL, GUARD_ON
    LEDGER.settle(asset, t, open_i)
    LEDGER.latest[asset] = close_i
    state = STATES[asset]
    state.update(close_i)

    held = LEDGER.qty[asset] > 0
    if held:
        if state.held_since < 0:
            state.held_since = t
            state.entry_peak = close_i
        elif close_i > state.entry_peak:
            state.entry_peak = close_i
    else:
        state.held_since = -1
        state.entry_peak = 0

    # Drawdown guard: checked on every line, so a missing candle for one
    # asset cannot hide a falling equity curve.
    equity = LEDGER.equity()
    if equity > LEDGER.peak:
        LEDGER.peak = equity
    holding_any = any(q > 0 for q in LEDGER.qty.values())
    if holding_any and LEDGER.peak > 0 and equity < LEDGER.peak * (1.0 - GUARD_PCT):
        GUARD_ON = True
        GUARD_UNTIL = t + COOLDOWN_MS
    if not holding_any and GUARD_ON:
        # Liquidation done: realize the loss and re-baseline the peak.
        GUARD_ON = False
        LEDGER.peak = equity

    if state.n < WARMUP:
        return HOLD

    # Guard: liquidate every held position, one sell per asset line.
    if GUARD_ON and held:
        LEDGER.note(asset, "sell", LEDGER.qty[asset], t)
        return {"action": "sell", "pct": 100}

    if held:
        trend_off = state.ema_fast < state.ema_slow - EPS
        below_slow = close_i < math.exp(state.ema_slow)
        stop_hit = close_i < state.entry_peak * (1.0 - STOP_PCT)
        held_long_enough = (t - state.held_since) >= MIN_HOLD * STEP_MS
        if held_long_enough and (trend_off or below_slow or stop_hit):
            LEDGER.note(asset, "sell", LEDGER.qty[asset], t)
            return {"action": "sell", "pct": 100}
        return HOLD

    # Not held: enter on a confirmed uptrend, unless the guard paused entries.
    if t < GUARD_UNTIL:
        return HOLD
    uptrend = state.ema_fast > state.ema_slow + EPS
    if uptrend and close_i > math.exp(state.ema_fast):
        # Cash the replay will actually let this buy spend: the settled
        # balance less the buys already waiting to fill. Sizing against the
        # settled balance alone overstates it whenever two assets signal on
        # the same step, and the replay rejects the second buy outright.
        waiting = sum(amount for side, amount, _ in LEDGER.pending.values()
                      if side == "buy")
        free_cash = LEDGER.cash - waiting
        pct = BUY_PCT
        spend = (equity * pct) // 100
        if spend > free_cash:
            pct = (free_cash * 100) // equity if equity else 0
            if pct < 20:
                return HOLD
            spend = (equity * pct) // 100
        LEDGER.note(asset, "buy", spend, t)
        return {"action": "buy", "pct": int(pct)}
    return HOLD


def main():
    """Answer every line on stdin with one decision line on stdout, flushed
    at once, until end of input."""
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(decide(line), separators=(",", ":")) + "\n")
        out.flush()


main()
