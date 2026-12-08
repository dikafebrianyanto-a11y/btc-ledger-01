# Strategy: dual-EMA trend following with a ledger mirror and a drawdown guard

## The game

The bot starts with 1 BTC and answers one line per 15-minute candle of ETH,
SOL and RAY, each quoted in BTC. A buy or sell is 20–100% of total holdings,
fills at the asset's next candle open, and pays a 0.3% fee. The score is the
final BTC times one minus the worst drawdown. That product is the whole
design: a bot that rides a trend and then gives half of it back scores worse
than a bot that never entered. So the bot enters only on a confirmed trend,
exits on the first sign the trend broke, and liquidates everything the moment
equity slips 3% below its peak.

## Signals

Per asset, the bot keeps a fast (12-candle) and a slow (24-candle) EMA of the
log close.

- **Enter:** buy 40% of total holdings when the fast EMA clears the slow one
  by 0.5% and the close sits above the fast EMA. The trend has to be real
  and still rising — a one-candle spike cannot trigger it.
- **Exit:** sell the whole position when the fast EMA falls back below the
  slow one, when the close falls below the slow EMA, or when the close drops
  1.5% below the highest close since entry (trailing stop). A position must
  be held at least 8 candles before any exit can fire, so opening noise
  cannot shake it out at once.
- **Warmup:** nothing trades before 30 candles of history; the EMAs need to
  settle first.

## The ledger mirror

The bot never sees its balance, so it reconstructs it. Every amount is an
exact integer in pBTC, following the replay's own arithmetic: a buy decided
on a line fills at the next candle's open, a sell fills the same way, both
at 0.3%, and an order whose asset has no candle at the next step is
rejected. The mirror therefore always knows the cash, the quantities, the
total holdings, and the equity peak — which is what makes the sizing and the
guard exact instead of guessed.

## The drawdown guard

Whenever equity falls 3% below its peak while any position is held, the bot
sells every position and pauses new entries for 12 steps. Once flat, the
peak is re-baselined to the current equity, so the guard can trip again on a
fresh drawdown instead of staying tripped forever on flat cash.

## Backtest

Dev window, 1–4 Dec 2026, 288 steps: score **1.0254 BTC**, final 1.0417 BTC,
worst drawdown 1.56%, 11 trades. The kit's 1-candle momentum baseline scores
0.6209 on the same window. On synthetic stress windows built from the same
candles — negated returns, time-reversed, flat chop, a mid-window crash —
the bot never scores below 0.987: in a downtrend it stays mostly in cash
instead of riding the fall.

## Implementation

`main.py`, Python 3.13, standard library only. One JSON decision per input
line, nothing on stderr, no randomness, no network, no state between runs:
the same candles always give the same decisions.
