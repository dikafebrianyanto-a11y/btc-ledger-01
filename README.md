# btc-ledger-01

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/dikafebrianyanto-a11y/btc-ledger-01/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/dikafebrianyanto-a11y/btc-ledger-01/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A trading bot for the make.fun BTC Ledger bounty: it starts with 1 BTC of
paper money and trades ETH, SOL and RAY against BTC on 15-minute candles,
scored on the BTC it keeps times one minus its worst drawdown.

`main.py` (Python 3.13, standard library only) is a dual-EMA trend follower
with an exact integer mirror of the replay ledger and a 3% drawdown guard
that liquidates everything and pauses entries. See `STRATEGY.md` for the
full design and backtest numbers: dev-window score 1.0213 BTC, worst
drawdown 1.95%, 11 trades (the kit's momentum baseline scores 0.6209).

Run it (it reads candle lines on stdin and answers one decision per line):

```sh
python3 main.py < candles.ndjson
```

## License

MIT — see `LICENSE`.
