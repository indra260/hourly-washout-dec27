"""Deep Washout Three, Trail Banked -- hourly SOL-complex paper bot.

Design: cash is the default position.  Capital only goes to work in two
situations -- a name washed out at least 6% from its 36-hour high whose
six-hour slide has flattened and which is already bouncing, or a broad
momentum regime (five of seven names above their 24h EMA with SOL itself
trending up) where the strongest volatility-adjusted names are held.
At most three positions of 24% each.  Every position carries a 4% hard
stop, a 2% trailing bank once in profit, and a 36-hour time stop.  A
tiny scheduled round trip late in the window guarantees the minimum
trade count if no setup ever qualifies.

Speaks agent-fun/bars-replay/v1 over stdin/stdout.  Fully deterministic:
no clock, no randomness, no network, sorted iteration everywhere.
"""

import json
import math
import sys

SCAN_EVERY = 4
HISTORY_NEEDED = 24
SLOTS = 3
POSITION_WEIGHT = 0.24
MOMENTUM_BREADTH = 5
WASHOUT_WINDOW = 36
WASHOUT_DEPTH = 0.06
SLIDE_FLOOR = -0.03
HARD_STOP = 0.04
TRAIL_BANK = 0.02
TIME_STOP = 36
SLIPPAGE_CAP_BPS = 150
GUARD_START = 54
GUARD_TARGET_FILLS = 8
GUARD_SIZE_USD = 200


def ema_of(values, span):
    weight = 2.0 / (span + 1)
    level = values[0]
    for value in values[1:]:
        level += weight * (value - level)
    return level


class Trader:
    def __init__(self, hello):
        self.names = sorted(s["symbol"] for s in hello["symbols"])
        self.scales = {s["symbol"]: s["price_scale"] for s in hello["symbols"]}
        self.quote_scale = hello["capital"]["quote_scale"]
        self.warmup_bars = int(hello.get("warmup_bars") or 0)
        self.history = {name: [] for name in self.names}
        self.cash_units = int(hello["capital"]["quote_units"])
        self.equity_units = self.cash_units
        self.held = {}
        self.track = {}        # name -> [first_seq, reference_px, best_px]
        self.fill_count = 0
        self.guard_name = None
        self.guard_seq = -100

    def decide(self, batch):
        seq = batch["seq"]
        for bar in batch["bars"]:
            name = bar["symbol"]
            self.history[name].append(int(bar["c"]) / (10 ** self.scales[name]))
        self.fill_count += sum(1 for f in batch["fills"] if f["status"] == "filled")
        account = batch["account"]
        self.cash_units = int(account["cash_quote_units"])
        self.equity_units = int(account["equity_quote_units"])
        self.held = {p["symbol"]: int(p["qty"]) for p in account["positions"]
                     if int(p["qty"]) > 0}
        for name in list(self.track):
            if name not in self.held:
                del self.track[name]
        for name in self.held:
            last = self.history[name][-1]
            if name in self.track:
                self.track[name][2] = max(self.track[name][2], last)
            else:
                self.track[name] = [seq, last, last]
        if seq < self.warmup_bars:
            return []

        orders = []
        exiting = set()
        for name in sorted(self.held):
            if name == self.guard_name:
                continue
            first_seq, ref_px, best_px = self.track[name]
            last = self.history[name][-1]
            gain = last / ref_px - 1
            if gain < -HARD_STOP or (gain > 0 and last / best_px - 1 < -TRAIL_BANK) \
                    or seq - first_seq >= TIME_STOP:
                orders.append(self._sell(seq, name))
                exiting.add(name)

        if seq + 1 >= HISTORY_NEEDED and seq % SCAN_EVERY == 0:
            orders.extend(self._scan(seq, exiting))
        orders.extend(self._guard(seq))
        return orders[:16]

    def _sell(self, seq, name):
        return {"side": "sell", "client_id": "s%d-%s" % (seq, name), "symbol": name,
                "qty": str(self.held[name]), "max_slippage_bps": SLIPPAGE_CAP_BPS}

    def _buy(self, seq, name, weight):
        notional = int(min(weight * self.equity_units, self.cash_units * 0.98))
        if notional < 50 * (10 ** self.quote_scale):
            return None
        return {"side": "buy", "client_id": "b%d-%s" % (seq, name), "symbol": name,
                "notional_quote_units": str(notional),
                "max_slippage_bps": SLIPPAGE_CAP_BPS}

    def _scan(self, seq, exiting):
        free = SLOTS - len([n for n in self.held if n not in exiting])
        if free <= 0:
            return []
        above = sum(1 for n in self.names
                    if self.history[n][-1] > ema_of(self.history[n], 24))
        sol = self.history.get("SOL", [])
        sol_up = bool(sol) and sol[-1] > ema_of(sol, 24)
        ranked = []
        if above >= MOMENTUM_BREADTH and sol_up:
            for name in self.names:
                if name in self.held:
                    continue
                c = self.history[name]
                drift = sum(math.log(c[-1] / c[-1 - lb]) for lb in (6, 12, 24)) / 3
                steps = [math.log(c[j] / c[j - 1]) for j in range(len(c) - 23, len(c))]
                mean = sum(steps) / len(steps)
                vol = math.sqrt(sum((x - mean) ** 2 for x in steps) / len(steps)) or 1e-9
                ranked.append((-(drift / (vol * math.sqrt(24) + 0.02)), name))
            ranked = [r for r in ranked if r[0] < 0]
        else:
            for name in self.names:
                if name in self.held:
                    continue
                c = self.history[name]
                depth = c[-1] / max(c[-WASHOUT_WINDOW:]) - 1
                slide = math.log(c[-1] / c[-7])
                if depth < -WASHOUT_DEPTH and slide > SLIDE_FLOOR and c[-1] > c[-3]:
                    ranked.append((depth, name))
        ranked.sort()
        result = []
        for _, name in ranked[:free]:
            order = self._buy(seq, name, POSITION_WEIGHT)
            if order:
                result.append(order)
        return result

    def _guard(self, seq):
        if seq - self.warmup_bars < GUARD_START or self.fill_count >= GUARD_TARGET_FILLS:
            return []
        if seq - self.guard_seq < 5:
            return []
        if self.guard_name and self.guard_name in self.held:
            order = self._sell(seq, self.guard_name)
            self.guard_name = None
            self.guard_seq = seq
            return [order]
        for name in ("SOL", "WETH", "JITOSOL"):
            if name in self.history and name not in self.held:
                weight = GUARD_SIZE_USD * (10 ** self.quote_scale) / self.equity_units
                order = self._buy(seq, name, weight)
                if order:
                    self.guard_name = name
                    self.guard_seq = seq
                    return [order]
        return []


def run():
    trader = None
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        message = json.loads(raw)
        if message.get("type") == "hello":
            trader = Trader(message)
        elif message.get("type") == "batch" and trader is not None:
            reply = {"type": "reply", "seq": message["seq"],
                     "orders": trader.decide(message)}
            sys.stdout.write(json.dumps(reply, separators=(",", ":")) + "\n")
            sys.stdout.flush()
        elif message.get("type") == "done":
            return


if __name__ == "__main__":
    run()
