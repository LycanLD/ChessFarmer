import time
from dataclasses import dataclass

from config import FarmConfig
from engine import target_accuracy_range


@dataclass
class GameRecord:
    timestamp: float
    rating_before: int
    rating_after: int
    result: str
    color: str
    acpl: float = 0.0
    accuracy: float = 0.0
    game_id: str = ""


class EloTracker:
    def __init__(self):
        self.history: list[GameRecord] = []
        self.daily_count = 0
        self._day_start = time.time()

    def record(self, rec: GameRecord):
        self.history.append(rec)
        now = time.time()
        if now - self._day_start > 86400:
            self.daily_count = 0
            self._day_start = now
        self.daily_count += 1

    @property
    def current_elo(self) -> int:
        return self.history[-1].rating_after if self.history else 0

    def recent_results(self, n: int = 10) -> list[str]:
        return [g.result for g in self.history[-n:]]

    def win_rate(self, n: int = 10) -> float:
        results = self.recent_results(n)
        if not results:
            return 0.5
        return results.count("win") / len(results)

    def avg_accuracy(self, n: int = 10) -> float:
        recent = [g for g in self.history[-n:] if g.accuracy > 0]
        if not recent:
            return 0.0
        return sum(g.accuracy for g in recent) / len(recent)

    def avg_elo_gain(self, n: int = 10) -> float:
        recent = self.history[-n:]
        if len(recent) < 2:
            return 0.0
        total_gain = recent[-1].rating_after - recent[0].rating_before
        return total_gain / len(recent)

    def win_streak(self) -> int:
        streak = 0
        for g in reversed(self.history):
            if g.result == "win":
                streak += 1
            else:
                break
        return streak

    def loss_streak(self) -> int:
        streak = 0
        for g in reversed(self.history):
            if g.result == "loss":
                streak += 1
            else:
                break
        return streak

    def accuracy_trend(self, n: int = 8) -> float:
        recent = [g for g in self.history[-n:] if g.accuracy > 0]
        if len(recent) < 3:
            return 0.0
        first_half = recent[: len(recent) // 2]
        second_half = recent[len(recent) // 2:]
        avg1 = sum(g.accuracy for g in first_half) / len(first_half)
        avg2 = sum(g.accuracy for g in second_half) / len(second_half)
        return avg2 - avg1


class ConfigNudger:
    def __init__(self, config: FarmConfig, tracker: EloTracker):
        self.config = config
        self.tracker = tracker

    def nudge_after_game(self, last_acpl: float = 0.0, last_accuracy: float = 0.0):
        c = self.config
        t = self.tracker

        if last_accuracy > 0:
            target_lo, target_hi = target_accuracy_range(c.target_elo)
            target_mid = (target_lo + target_hi) / 2

            if last_accuracy > target_hi + 4:
                c.blunder_rate = min(0.18, c.blunder_rate + 0.012)
                c.inaccuracy_rate = min(0.25, c.inaccuracy_rate + 0.015)
                c.slight_suboptimal_rate = min(0.25, c.slight_suboptimal_rate + 0.01)
            elif last_accuracy < target_lo - 6:
                c.blunder_rate = max(0.0, c.blunder_rate - 0.01)
                c.inaccuracy_rate = max(0.02, c.inaccuracy_rate - 0.012)
                c.slight_suboptimal_rate = max(0.05, c.slight_suboptimal_rate - 0.01)

        if t.win_streak() >= 4:
            c.blunder_rate = min(0.18, c.blunder_rate + 0.01)
            c.inaccuracy_rate = min(0.25, c.inaccuracy_rate + 0.015)
            c.target_elo = max(1320, c.target_elo - 20)
        elif t.loss_streak() >= 3:
            c.blunder_rate = max(0.0, c.blunder_rate - 0.008)
            c.inaccuracy_rate = max(0.03, c.inaccuracy_rate - 0.012)
            c.target_elo = min(3190, c.target_elo + 20)

        wr = t.win_rate(8)
        if wr > 0.85 and len(t.history) >= 6:
            c.blunder_rate = min(0.18, c.blunder_rate + 0.008)
            c.target_elo = max(1320, c.target_elo - 12)
        elif wr < 0.25 and len(t.history) >= 6:
            c.blunder_rate = max(0.0, c.blunder_rate - 0.008)
            c.target_elo = min(3190, c.target_elo + 12)

        acc_trend = t.accuracy_trend()
        if acc_trend > 5.0 and c.target_elo < 2400:
            c.blunder_rate = min(0.18, c.blunder_rate + 0.005)
            c.target_elo = max(1320, c.target_elo - 8)

        if last_acpl > 0:
            if last_acpl < 15 and c.target_elo < 2400:
                c.target_elo = min(3190, c.target_elo + 8)
            elif last_acpl > 80 and c.target_elo > 1330:
                c.target_elo = max(1320, c.target_elo - 8)

        c.blunder_rate = max(0.0, min(0.20, c.blunder_rate))
        c.inaccuracy_rate = max(0.02, min(0.30, c.inaccuracy_rate))
        c.slight_suboptimal_rate = max(0.05, min(0.25, c.slight_suboptimal_rate))
        c.target_elo = max(1320, min(3190, c.target_elo))


def acpl_to_elo(acpl: float) -> int:
    if acpl < 5:
        return 2200
    if acpl < 15:
        return 1900
    if acpl < 30:
        return 1600
    if acpl < 50:
        return 1400
    if acpl < 80:
        return 1320
    return 1320


def calibrate_settings(acpl: float, config: FarmConfig):
    estimated = acpl_to_elo(acpl)
    config.target_elo = int(config.target_elo * 0.4 + estimated * 0.6)
    config.target_elo = max(1320, min(3190, config.target_elo))

    if acpl < 20:
        config.blunder_rate = max(0.01, config.blunder_rate * 0.5)
        config.inaccuracy_rate = max(0.03, config.inaccuracy_rate * 0.6)
    elif acpl < 60:
        config.blunder_rate = min(0.10, config.blunder_rate)
        config.inaccuracy_rate = min(0.15, config.inaccuracy_rate)
    elif acpl < 120:
        config.blunder_rate = min(0.15, config.blunder_rate + 0.02)
        config.inaccuracy_rate = min(0.22, config.inaccuracy_rate + 0.03)
    else:
        config.blunder_rate = min(0.18, config.blunder_rate + 0.04)
        config.inaccuracy_rate = min(0.28, config.inaccuracy_rate + 0.05)


def calibrate_from_accuracy(avg_accuracy: float, config: FarmConfig):
    if avg_accuracy <= 0:
        return
    if avg_accuracy < 60:
        est = 700
    elif avg_accuracy < 70:
        est = 900
    elif avg_accuracy < 78:
        est = 1100
    elif avg_accuracy < 84:
        est = 1300
    elif avg_accuracy < 88:
        est = 1500
    elif avg_accuracy < 91:
        est = 1700
    elif avg_accuracy < 94:
        est = 2000
    elif avg_accuracy < 96:
        est = 2300
    else:
        est = 2600

    config.target_elo = int(config.target_elo * 0.35 + est * 0.65)
    config.target_elo = max(1320, min(3190, config.target_elo))

    target_lo, target_hi = target_accuracy_range(config.target_elo)
    target_mid = (target_lo + target_hi) / 2
    diff = avg_accuracy - target_mid

    if diff > 4:
        config.blunder_rate = min(0.18, config.blunder_rate + 0.02)
        config.inaccuracy_rate = min(0.25, config.inaccuracy_rate + 0.02)
    elif diff < -4:
        config.blunder_rate = max(0.0, config.blunder_rate - 0.015)
        config.inaccuracy_rate = max(0.03, config.inaccuracy_rate - 0.015)
