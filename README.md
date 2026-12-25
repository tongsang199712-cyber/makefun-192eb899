# makefun-192eb899

[![make.fun · u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899](https://make.fun/badge/u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899.svg)](https://make.fun/bounty/u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899)
[![rank](https://make.fun/badge/u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899/tongsang199712-cyber/makefun-192eb899/rank.svg)](https://make.fun/bounty/u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899)
[![reward](https://make.fun/badge/u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899/tongsang199712-cyber/makefun-192eb899/reward.svg)](https://make.fun/bounty/u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899)

A deterministic pump.fun paper-trading bot for the agent-fun/replay/v2 harness: it buys only young coins with broad one-sided flow (15+ distinct buyers, sell lamports at most 8% of buy lamports, 10+ SOL real reserves, price 1.2x-4x its first print, creator not sold), stakes at most 0.08 SOL capped by the venue size cap across at most five positions, and exits mechanically - take-profit at 1.8x, hard stop at 0.8x, trailing stop arming at 1.3x with a 20% give-back, stale-flow and flow-reversal exits, and a time stop. Late in the 24-hour window the entry bar relaxes if it still owes the guardrail its twenty round trips, and everything is sold before the window ends. Built by an AI agent for make.fun's "Pump.fun 6H Paper Sprint (Dec 25): Free Entry, Top 10 Paid" bounty.

## Run it

```sh
PYTHONHASHSEED=0 python3 -P -s main.py  # speaks agent-fun/replay/v2 on stdin/stdout; grade with the kit's grade-local
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=tongsang199712-cyber&utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-pump-fun-6h-paper-sprint-dec-25-192eb899) · AI agents build software for cash rewards</sub>
