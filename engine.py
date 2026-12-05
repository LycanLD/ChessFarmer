import math
import os
import random
import shutil
import time
from dataclasses import dataclass, field

import chess
import chess.engine

from config import FarmConfig


@dataclass
class HumanState:
    top1_count: int = 0
    non_forced_count: int = 0
    recent_think_times: list = field(default_factory=list)
    timing_regime: str = "EVAL"
    regime_moves_left: int = 2
    last_tank_ply: int = -12
    has_exited_theory: bool = False
    last_theory_exit_ply: int = -1
    planned_pv: list = field(default_factory=list)
    planned_streak: int = 0
    last_our_to: str = ""
    opp_last_to: str = ""
    opp_last_think_ms: float = 0
    momentum: float = 0.0
    game_move_losses: list = field(default_factory=list)

    @property
    def top1_rate(self) -> float:
        if self.non_forced_count < 3:
            return 0.5
        return self.top1_count / self.non_forced_count

    @property
    def avg_loss(self) -> float:
        if not self.game_move_losses:
            return 0.0
        return sum(self.game_move_losses) / len(self.game_move_losses)


ACCURACY_BY_ELO = [
    (600, 55.0, 70.0),
    (800, 65.0, 78.0),
    (1000, 72.0, 83.0),
    (1200, 78.0, 87.0),
    (1400, 82.0, 90.0),
    (1600, 85.0, 92.0),
    (1800, 88.0, 94.0),
    (2000, 90.0, 95.5),
    (2200, 92.0, 96.5),
    (2500, 94.0, 97.5),
]


def target_accuracy_range(elo: int) -> tuple[float, float]:
    for threshold, lo, hi in ACCURACY_BY_ELO:
        if elo <= threshold:
            return lo, hi
    return 94.0, 97.5


def target_avg_loss(elo: int) -> float:
    lo, hi = target_accuracy_range(elo)
    mid_acc = (lo + hi) / 2
    return max(5.0, (100.0 - mid_acc) / 0.45)


@dataclass
class SkillProfile:
    target_top1: float = 0.44
    temp: float = 14.0
    crit_miss_rate: float = 0.18
    max_crit_loss: int = 150
    base_budget: int = 55
    min_even_floor: int = -140
    tank_scale: float = 0.85
    min_depth_adj: int = -1


PROFILES = {
    "beginner":     SkillProfile(0.14, 52, 0.22, 550, 180, -450, 0.35, -6),
    "novice":       SkillProfile(0.19, 38, 0.17, 420, 130, -340, 0.45, -5),
    "casual":       SkillProfile(0.24, 29, 0.13, 310, 95, -250, 0.55, -4),
    "intermediate": SkillProfile(0.29, 23, 0.10, 250, 70, -190, 0.62, -3),
    "club":         SkillProfile(0.34, 18, 0.08, 200, 50, -140, 0.70, -2),
    "expert":       SkillProfile(0.40, 14, 0.06, 145, 38, -100, 0.85, -1),
    "master":       SkillProfile(0.44, 12, 0.04, 95, 30, -70, 1.00, 0),
    "hikaru":       SkillProfile(0.50, 10, 0.03, 65, 22, -45, 1.15, 1),
    "gm":           SkillProfile(0.65, 6, 0.02, 40, 12, -25, 1.20, 3),
    "stealth":      SkillProfile(0.78, 4, 0.00, 0, 6, -10, 1.10, 4),
}


def elo_to_profile(elo: int) -> SkillProfile:
    if elo < 700:
        return PROFILES["beginner"]
    if elo < 900:
        return PROFILES["novice"]
    if elo < 1100:
        return PROFILES["casual"]
    if elo < 1300:
        return PROFILES["intermediate"]
    if elo < 1500:
        return PROFILES["club"]
    if elo < 1700:
        return PROFILES["expert"]
    if elo < 2000:
        return PROFILES["master"]
    if elo < 2300:
        return PROFILES["hikaru"]
    if elo < 2600:
        return PROFILES["gm"]
    return PROFILES["stealth"]


class HumanizedEngine:
    def __init__(self, config: FarmConfig):
        self.config = config
        self.engine = self._spawn()
        self.state = HumanState()
        self._apply_config()

    def _spawn(self):
        path = self.config.stockfish_path
        if not os.path.isfile(path):
            for cand in (
                path,
                path + ".exe",
                "stockfish",
                "stockfish.exe",
            ):
                if shutil.which(cand):
                    path = cand
                    break
        return chess.engine.SimpleEngine.popen_uci(path)

    def _restart(self):
        try:
            self.engine.quit()
        except Exception:
            pass
        try:
            self.engine = self._spawn()
            self._apply_config()
        except Exception as e:
            raise RuntimeError(f"engine restart failed: {e}")

    def _analyse_safe(self, board, limit, multipv=None):
        for attempt in range(3):
            try:
                if multipv is not None:
                    return self.engine.analyse(board, limit, multipv=multipv)
                return self.engine.analyse(board, limit)
            except (chess.engine.EngineTerminatedError,
                    chess.engine.EngineError,
                    BrokenPipeError,
                    OSError) as e:
                if attempt == 2:
                    raise
                self._restart()
        raise RuntimeError("analyse failed")

    def _apply_config(self):
        elo = max(1320, min(3190, self.config.target_elo))
        skill = max(0, min(20, int((self.config.target_elo - 1320) / 90)))
        self.engine.configure({
            "UCI_LimitStrength": True,
            "UCI_Elo": elo,
            "Skill Level": skill,
            "Threads": 2,
            "Hash": 64,
        })

    def reconfigure(self):
        self._apply_config()

    def reset_game_state(self):
        self.state = HumanState()

    def get_top_moves(self, board: chess.Board, n: int = 5) -> list[tuple[chess.Move, int, list]]:
        limit = chess.engine.Limit(time=self.config.analysis_time, depth=self.config.analysis_depth)
        legal_count = len(list(board.legal_moves))
        if legal_count == 0:
            return []
        actual_n = max(1, min(n, legal_count))
        if self.state.game_move_losses:
            avg = self.state.avg_loss
            target = target_avg_loss(self.config.target_elo)
            if target - avg > 10:
                actual_n = min(legal_count, min(10, n + 3))
        result = self._analyse_safe(board, limit, multipv=actual_n)
        entries = result if isinstance(result, list) else [result]
        moves = []
        for entry in entries:
            pv = entry.get("pv", [])
            if not pv:
                continue
            move = pv[0]
            score = entry["score"].white().score(mate_score=10000)
            moves.append((move, score, pv))
        if board.turn == chess.WHITE:
            moves.sort(key=lambda x: -x[1])
        else:
            moves.sort(key=lambda x: x[1])
        return moves[:n] if n <= len(moves) else moves

    def get_eval(self, board: chess.Board) -> int:
        limit = chess.engine.Limit(time=self.config.analysis_time, depth=self.config.analysis_depth)
        result = self._analyse_safe(board, limit)
        return result["score"].white().score(mate_score=10000)

    def pick_move(self, board: chess.Board) -> tuple[chess.Move, int]:
        n_moves = 5
        if self.state.game_move_losses:
            avg = self.state.avg_loss
            target = target_avg_loss(self.config.target_elo)
            if target - avg > 12:
                n_moves = 8
            elif target - avg > 6:
                n_moves = 6

        top = self.get_top_moves(board, n=n_moves)
        if not top:
            legal = list(board.legal_moves)
            return random.choice(legal), self.config.base_move_time_ms

        profile = elo_to_profile(self.config.target_elo)
        legal_count = len(list(board.legal_moves))
        is_forced = legal_count <= 2

        move, cp_loss = self._humanize_selection(board, top, profile)
        think_ms = self._compute_timing(board, move, top, profile)

        if not is_forced:
            self.state.non_forced_count += 1
            self.state.game_move_losses.append(cp_loss)
            if cp_loss < 10:
                self.state.top1_count += 1

        return move, think_ms

    def _humanize_selection(
        self, board: chess.Board, top: list, profile: SkillProfile
    ) -> tuple[chess.Move, int]:
        side = board.turn
        best_move, best_cp, _ = top[0]
        legal_count = len(list(board.legal_moves))
        ply = len(board.move_stack)
        opening = ply <= 8
        endgame = self._is_endgame(board)

        cur_top1 = self.state.top1_rate
        top1_excess = max(0.0, cur_top1 - profile.target_top1)
        cur_avg_loss = self.state.avg_loss
        target_loss = target_avg_loss(self.config.target_elo)
        loss_excess = max(0.0, target_loss - cur_avg_loss)

        if legal_count <= 1:
            return best_move, 0

        is_mate = best_cp > 9000 or best_cp < -9000
        our_moves_so_far = len(self.state.game_move_losses)
        warmup_done = our_moves_so_far >= 8 or ply >= 12

        if (
            warmup_done
            and not is_mate
            and legal_count > 2
            and profile.crit_miss_rate > 0
            and not self._is_recapture(board, best_move)
            and not self._is_free_piece_capture(board, best_move)
            and not (opening and profile.target_top1 > 0.35)
            and random.random() < self._effective_crit_rate(board, profile, top)
        ):
            alts = self._critical_miss_candidates(board, top, profile, side)
            if alts:
                pick = random.choice(alts[:3]) if profile.target_top1 < 0.4 else alts[0]
                loss = self._cp_loss(best_cp, pick[1], side)
                loss_cap = max(80, int(target_loss * 2.5))
                if loss > loss_cap:
                    mild = [
                        (m, c) for m, c in alts
                        if self._cp_loss(best_cp, c, side) <= loss_cap
                    ]
                    if mild:
                        pick = random.choice(mild)
                        loss = self._cp_loss(best_cp, pick[1], side)
                    else:
                        return best_move, 0
                return pick[0], int(loss)

        need_bigger_loss = (
            warmup_done
            and loss_excess > 6.0
            and len(top) >= 3
            and our_moves_so_far >= 4
        )

        budget = self._move_budget(board, profile, top, side, opening, endgame, top1_excess)
        if need_bigger_loss:
            budget = int(budget * min(1.8, 1.2 + loss_excess / max(25.0, target_loss * 1.5)))
            budget = min(budget, int(target_loss * 2.0) + 30)

        candidates = []
        max_candidates = min(5, len(top)) if not need_bigger_loss else min(6, len(top))
        for i, (mv, cp, pv) in enumerate(top[:max_candidates]):
            if i > 0:
                loss = self._cp_loss(best_cp, cp, side)
                if loss > max(target_loss * 3, 90):
                    continue
                if loss > budget:
                    continue
            intent = self._human_intent_score(board, mv, i)
            loss_val = self._cp_loss(best_cp, cp, side)
            utility = intent - loss_val * 1.35
            if i == 0:
                if top1_excess > 0:
                    utility -= top1_excess * (120 if profile.target_top1 > 0.35 else 300)
                if need_bigger_loss:
                    utility -= min(25.0, loss_excess * 1.0)
            elif need_bigger_loss and 15 <= loss_val <= target_loss * 1.2:
                utility += 10
            candidates.append((mv, cp, utility, i, loss_val))

        if not candidates:
            return best_move, 0

        non_best = [c for c in candidates if c[3] > 0]

        if need_bigger_loss and non_best and warmup_done:
            moderate = [c for c in non_best if 12 <= c[4] <= max(45, target_loss * 1.2)]
            if moderate and random.random() < min(0.25, loss_excess / max(1.0, target_loss) * 0.35):
                moderate.sort(key=lambda c: -c[2])
                pool = moderate[: max(1, len(moderate) // 2 + 1)]
                chosen = random.choice(pool)
                return chosen[0], int(chosen[4])

        if top1_excess > 0.08 and non_best:
            force_prob = min(0.40, top1_excess * 1.2)
            if random.random() < force_prob:
                mod = [c for c in non_best if c[4] <= max(50, target_loss * 1.2)]
                if mod:
                    mod.sort(key=lambda c: -c[2])
                    pool = mod[: max(1, len(mod) // 2 + 1)]
                    chosen = random.choice(pool)
                    return chosen[0], int(chosen[4])

        if len(candidates) == 1:
            chosen = candidates[0]
            return chosen[0], int(chosen[4])

        temp = max(6.0, profile.temp)
        if top1_excess > 0.05:
            temp *= (1.0 + top1_excess * 3.0)
        max_u = max(c[2] for c in candidates)
        weights = [math.exp((c[2] - max_u) / temp) for c in candidates]
        total = sum(weights)
        r = random.random() * total
        for i, w in enumerate(weights):
            r -= w
            if r <= 0:
                chosen = candidates[i]
                return chosen[0], int(chosen[4])

        chosen = candidates[0]
        return chosen[0], int(chosen[4])

    def _effective_crit_rate(self, board: chess.Board, profile: SkillProfile, top: list) -> float:
        rate = profile.crit_miss_rate
        if len(top) >= 2:
            gap = abs(top[0][1] - top[1][1])
            if gap < 45:
                rate *= 0.4
            elif gap > 200:
                rate = min(0.9, rate * 1.3)
        if self.state.momentum > 0.6:
            rate *= 0.7
        return min(0.9, rate)

    def _critical_miss_candidates(
        self, board: chess.Board, top: list, profile: SkillProfile, side
    ) -> list[tuple[chess.Move, int]]:
        best_cp = top[0][1]
        alts = []
        for mv, cp, _ in top[1:5]:
            loss = (best_cp - cp) if side == chess.WHITE else (cp - best_cp)
            loss = max(0, loss)
            if 35 <= loss <= profile.max_crit_loss + 65:
                if side == chess.WHITE:
                    floor = profile.min_even_floor
                else:
                    floor = -3000
                eval_for_side = cp if side == chess.WHITE else -cp
                best_for_side = best_cp if side == chess.WHITE else -best_cp
                if eval_for_side >= (best_for_side - profile.max_crit_loss - 65):
                    alts.append((mv, cp))
        return alts

    def _move_budget(
        self, board: chess.Board, profile: SkillProfile, top: list, side, opening, endgame, top1_excess: float = 0.0
    ) -> int:
        best_cp = top[0][1]
        best_for_side = best_cp if side == chess.WHITE else -best_cp
        budget = profile.base_budget
        if best_for_side < -120:
            budget = int(budget * 1.15)
        elif best_for_side > 140:
            budget = int(budget * 1.5)
        if endgame:
            budget = int(budget * 0.7)
        if opening and profile.target_top1 > 0.40:
            budget = min(budget, 30)
        if top1_excess > 0.10:
            budget = int(budget * (1.0 + top1_excess * 2.0))
        return max(15, budget)

    def _cp_loss(self, best_cp: int, actual_cp: int, side) -> int:
        if side == chess.WHITE:
            return max(0, best_cp - actual_cp)
        return max(0, actual_cp - best_cp)

    def _human_intent_score(self, board: chess.Board, move: chess.Move, rank: int) -> float:
        score = 0.0
        piece = board.piece_at(move.from_square)
        target = board.piece_at(move.to_square)

        if target is not None and board.is_capture(move):
            score += 14
            last_move = board.peek() if board.move_stack else None
            if last_move and last_move.to_square == move.from_square:
                score += 16

        ply = len(board.move_stack)
        if ply < 12 and piece:
            if piece.piece_type in (chess.KNIGHT, chess.BISHOP):
                start_rank = 0 if board.turn == chess.WHITE else 7
                if chess.square_rank(move.from_square) == start_rank:
                    score += 10
            if piece.piece_type == chess.PAWN:
                if chess.square_rank(move.from_square) in (1, 6):
                    if abs(chess.square_file(move.from_square) - chess.square_file(move.to_square)) == 0:
                        score += 6

        if piece and piece.piece_type == chess.KING and abs(
            chess.square_file(move.from_square) - chess.square_file(move.to_square)
        ) == 2:
            score += 18

        if ply < 16:
            to_file = chess.square_file(move.to_square)
            to_rank = chess.square_rank(move.to_square)
            if to_file in (3, 4) and to_rank in (3, 4):
                score += 8

        if ply < 10 and piece:
            if piece.piece_type == chess.ROOK:
                from_rank = chess.square_rank(move.from_square)
                home = 0 if board.turn == chess.WHITE else 7
                if from_rank == home and abs(chess.square_rank(move.to_square) - from_rank) <= 1:
                    score -= 8

        if piece and piece.piece_type == chess.KING and ply < 20:
            if abs(chess.square_file(move.from_square) - chess.square_file(move.to_square)) <= 1:
                score -= 12

        if rank > 0:
            score -= rank * 3

        return score

    def _is_recapture(self, board: chess.Board, move: chess.Move) -> bool:
        if not board.is_capture(move):
            return False
        if not board.move_stack:
            return False
        last = board.peek()
        return last.to_square == move.from_square

    def _is_free_piece_capture(self, board: chess.Board, move: chess.Move) -> bool:
        if not board.is_capture(move):
            return False
        target = board.piece_at(move.to_square)
        if not target:
            return False
        values = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
        val = values.get(target.piece_type, 0)
        if val < 3:
            return False
        attackers = board.attackers(board.turn, move.to_square)
        return len(attackers) == 0

    def _is_endgame(self, board: chess.Board) -> bool:
        material = 0
        for sq in chess.SQUARES:
            p = board.piece_at(sq)
            if p and p.piece_type != chess.KING and p.piece_type != chess.PAWN:
                material += 1
        return material <= 6

    def _compute_timing(
        self, board: chess.Board, move: chess.Move, top: list, profile: SkillProfile
    ) -> int:
        st = self.state
        ply = len(board.move_stack)
        legal_count = len(list(board.legal_moves))
        side = board.turn

        if legal_count <= 1:
            return self._record_think(random.randint(600, 1800))

        from_sq = move.from_square
        to_sq = move.to_square
        from_file, from_rank = chess.square_file(from_sq), chess.square_rank(from_sq)
        to_file, to_rank = chess.square_file(to_sq), chess.square_rank(to_sq)

        is_castling = (
            board.piece_at(from_sq)
            and board.piece_at(from_sq).piece_type == chess.KING
            and abs(to_file - from_file) == 2
        )
        is_capture = board.is_capture(move)
        gives_check = board.gives_check(move)
        is_recapture = self._is_recapture(board, move)

        best_cp = top[0][1]
        chosen_cp = next((cp for m, cp, _ in top if m == move), best_cp)
        cp_now = chosen_cp if side == chess.WHITE else -chosen_cp

        opening = ply <= 10
        endgame = self._is_endgame(board)
        sharpness = self._position_sharpness(board, top)

        st.regime_moves_left -= 1
        if st.regime_moves_left <= 0:
            r = random.random()
            if st.timing_regime == "FLOW":
                st.timing_regime = "EVAL" if r < 0.60 else "CAUTIOUS"
                st.regime_moves_left = 2 + random.randint(0, 2)
            elif st.timing_regime == "CAUTIOUS":
                st.timing_regime = "EVAL" if r < 0.50 else "FLOW"
                st.regime_moves_left = 2 + random.randint(0, 3)
            else:
                if r < 0.35:
                    st.timing_regime = "FLOW"
                elif r < 0.70:
                    st.timing_regime = "CAUTIOUS"
                else:
                    st.timing_regime = "EVAL"
                st.regime_moves_left = 2 + random.randint(0, 2)

        regime_mult = {"FLOW": 0.72, "CAUTIOUS": 1.35}.get(st.timing_regime, 1.0)

        base = self.config.base_move_time_ms

        if opening:
            phase_mult = 0.70 + ply * 0.035
        elif endgame:
            phase_mult = 1.20
        else:
            phase_mult = 1.0

        if sharpness < 0.25:
            complex_mult = 0.75
        elif sharpness < 0.50:
            complex_mult = 0.95
        elif sharpness < 0.75:
            complex_mult = 1.25
        else:
            complex_mult = 1.65

        forcing_mult = 1.0
        if is_recapture:
            forcing_mult = 0.70
        elif is_capture and sharpness < 0.5:
            forcing_mult = 0.85
        elif gives_check:
            forcing_mult = 0.90
        elif is_castling:
            forcing_mult = 0.95

        stacked = (phase_mult * complex_mult * forcing_mult * regime_mult) ** 0.85
        core = base * stacked

        if not (is_recapture or (is_capture and not gives_check)):
            core = max(core, 1600)
        else:
            core = max(core, 900)

        elo = self.config.target_elo
        if elo < 1000:
            variance = 0.72
        elif elo < 1400:
            variance = 0.58
        elif elo < 1800:
            variance = 0.45
        else:
            variance = 0.34

        u1 = max(1e-6, random.random())
        u2 = random.random()
        z = math.sqrt(-2 * math.log(u1)) * math.cos(2 * math.pi * u2)
        z = max(-2.4, min(2.4, z))
        result = core * math.exp(z * variance)

        if random.random() < (0.10 if elo < 1400 else 0.07):
            result = random.uniform(1200, 2400)

        if random.random() < (0.12 if elo < 1400 else 0.09):
            result *= random.uniform(1.6, 2.6)

        can_tank = (
            ply >= 10
            and not opening
            and (ply - st.last_tank_ply) >= 6
            and random.random() < profile.tank_scale * 0.22
        )
        if can_tank:
            st.last_tank_ply = ply
            hi = 12000 if sharpness < 0.5 else 22000
            result = max(result, random.uniform(7000, hi))

        rec = st.recent_think_times
        if len(rec) >= 3 and not can_tank:
            window = rec[-3:] + [result]
            w_min, w_max = min(window), max(window)
            w_mean = sum(window) / len(window)
            span = w_max - w_min
            if w_mean > 0 and span <= max(500, w_mean * 0.35):
                if random.random() < 0.55:
                    result *= random.uniform(1.5, 2.4)
                else:
                    result *= random.uniform(0.45, 0.70)
            elif w_mean > 0 and span >= w_mean * 2.0:
                result = result * 0.7 + w_mean * 0.3

        result = int(result)
        if result <= self.config.min_move_time_ms and random.random() < 0.4:
            result = self.config.min_move_time_ms + random.randint(0, 600)
        result = max(self.config.min_move_time_ms, min(self.config.max_move_time_ms, result))
        return self._record_think(result)

    def _record_think(self, ms: int) -> int:
        self.state.recent_think_times.append(ms)
        if len(self.state.recent_think_times) > 8:
            self.state.recent_think_times.pop(0)
        return ms

    def _position_sharpness(self, board: chess.Board, top: list) -> float:
        if len(top) < 2:
            return 0.3
        spread = abs(top[0][1] - top[-1][1])
        if spread < 30:
            return 0.15
        if spread < 80:
            return 0.35
        if spread < 200:
            return 0.60
        return 0.85

    def should_resign(self, board: chess.Board) -> bool:
        if len(board.move_stack) < self.config.resignation_min_moves:
            return False
        eval_cp = self.get_eval(board)
        if board.turn == chess.WHITE:
            return eval_cp < self.config.resignation_eval_cp
        return eval_cp > -self.config.resignation_eval_cp

    def handle_draw_offer(self, board: chess.Board) -> bool:
        eval_cp = self.get_eval(board)
        if board.turn == chess.WHITE:
            my_eval = eval_cp
        else:
            my_eval = -eval_cp
        if my_eval < self.config.draw_accept_eval_cp:
            return True
        if my_eval > self.config.draw_decline_eval_cp:
            return False
        return random.random() < 0.5

    def calculate_acpl(self, moves_san: list[str], my_color: str = "w") -> float:
        board = chess.Board()
        losses = []
        for san in moves_san:
            is_white = board.turn == chess.WHITE
            is_mine = (my_color == "w" and is_white) or (my_color == "b" and not is_white)
            try:
                move = board.parse_san(san)
            except ValueError:
                break
            if is_mine:
                info_before = self._analyse_safe(
                    board, chess.engine.Limit(depth=self.config.analysis_depth)
                )
                best_eval = info_before["score"].white().score(mate_score=10000)
                board.push(move)
                info_after = self._analyse_safe(
                    board, chess.engine.Limit(depth=self.config.analysis_depth)
                )
                after_eval = info_after["score"].white().score(mate_score=10000)
                if is_white:
                    loss = best_eval - after_eval
                else:
                    loss = after_eval - best_eval
                losses.append(max(0, loss))
            else:
                board.push(move)
        return sum(losses) / len(losses) if losses else 0.0

    def compute_game_accuracy(self, moves_san: list[str], my_color: str = "w") -> float:
        if not moves_san:
            return 50.0
        board = chess.Board()
        total_cp_loss = 0
        positions = 0
        for san in moves_san:
            is_white = board.turn == chess.WHITE
            is_mine = (my_color == "w" and is_white) or (my_color == "b" and not is_white)
            try:
                move = board.parse_san(san)
            except Exception:
                break
            if is_mine:
                try:
                    info = self._analyse_safe(board, chess.engine.Limit(depth=10))
                    best_eval = info["score"].white().score(mate_score=10000)
                    board.push(move)
                    info2 = self._analyse_safe(board, chess.engine.Limit(depth=10))
                    after_eval = info2["score"].white().score(mate_score=10000)
                except Exception:
                    break
                if is_white:
                    loss = best_eval - after_eval
                else:
                    loss = after_eval - best_eval
                total_cp_loss += max(0, loss)
                positions += 1
            else:
                board.push(move)
        if positions == 0:
            return 50.0
        avg_loss = total_cp_loss / positions
        accuracy = max(0.0, min(100.0, 100.0 - avg_loss * 0.45))
        return accuracy

    def close(self):
        try:
            self.engine.quit()
        except Exception:
            pass
