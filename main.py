import random
import re
import sys
import time
from pathlib import Path

import chess

from browser import ChessBrowser
from config import FarmConfig
from engine import HumanizedEngine, target_accuracy_range
from progression import (
    EloTracker,
    GameRecord,
    ConfigNudger,
    calibrate_settings,
    calibrate_from_accuracy,
)

BANNER = """\x1b[38;5;214m██▓   ▓██   ██▓ ▄████▄   ▄▄▄       ███▄    █   ██████  ▒█████    █████▒▄▄▄█████▓ █     █░
▓██▒    ▒██  ██▒▒██▀ ▀█  ▒████▄     ██ ▀█   █ ▒██    ▒ ▒██▒  ██▒▓██   ▒ ▓  ██▒ ▓▒▓█░ █ ░█░
▒██░     ▒██ ██░▒▓█    ▄ ▒██  ▀█▄  ▓██  ▀█ ██▒░ ▓██▄   ▒██░  ██▒▒████ ░ ▒ ▓██░ ▒░▒█░ █ ░█
▒██░     ░ ▐██▓░▒▓▓▄ ▄██▒░██▄▄▄▄██ ▓██▒  ▐▌██▒  ▒   ██▒▒██   ██░░▓█▒  ░ ░ ▓██▓ ░ ░█░ █ ░█
░██████▒ ░ ██▒▓░▒ ▓███▀ ░ ▓█   ▓██▒▒██░   ▓██░▒██████▒▒░ ████▓▒░░▒█░      ▒██▒ ░ ░░██▒██▓
░ ▒░▓  ░  ██▒▒▒ ░ ░▒ ▒  ░ ▒▒   ▓▒█░░ ▒░   ▒ ▒ ▒ ▒▓▒ ▒ ░░ ▒░▒░▒░  ▒ ░      ▒ ░░   ░ ▓░▒ ▒
░ ░ ▒  ░▓██ ░▒░   ░  ▒     ▒   ▒▒ ░░ ░░   ░ ▒░░ ░▒  ░ ░  ░ ▒ ▒░  ░          ░      ▒ ░ ░
  ░ ░   ▒ ▒ ░░  ░          ░   ▒      ░   ░ ░ ░  ░  ░  ░ ░ ░ ▒   ░ ░      ░        ░   ░
    ░  ░░ ░     ░ ░            ░  ░         ░       ░      ░ ░                       ░
        ░ ░     ░\x1b[0m
\x1b[38;5;244m                         ChessFarmer  ·  Lyc4nLD\x1b[0m
"""


def log(msg: str):
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def extract_moves_from_pgn(pgn: str) -> list[str]:
    if not pgn:
        return []
    body_lines = []
    for line in pgn.split("\n"):
        line = line.strip()
        if not line or line.startswith("["):
            continue
        body_lines.append(line)
    body = " ".join(body_lines)
    body = re.sub(r"\{[^}]*\}", "", body)
    body = re.sub(r"\d+\.+", "", body)
    body = re.sub(r"(1-0|0-1|1/2-1/2|\*)", "", body)
    tokens = body.split()
    moves = []
    for t in tokens:
        t = t.strip()
        if not t:
            continue
        if re.match(r"^(O-O(-O)?|[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](=[QRBN])?#?|e\.p\.)", t):
            moves.append(t)
    return moves


def calibrate(browser: ChessBrowser, engine: HumanizedEngine, config: FarmConfig):
    log("scoring recent games...")
    games = browser.fetch_recent_games(months_back=2)
    our_games = [
        g for g in games
        if g.get("white", {}).get("username", "").lower() == config.username.lower()
        or g.get("black", {}).get("username", "").lower() == config.username.lower()
    ]

    if not our_games:
        log("no games found, keeping config defaults")
        return

    sample = our_games[-15:]
    acpls = []
    accuracies = []
    for g in sample:
        try:
            moves = g.get("moves", [])
            if not moves and g.get("pgn"):
                moves = extract_moves_from_pgn(g["pgn"])
            if not moves:
                continue
            white_user = g.get("white", {}).get("username", "").lower()
            our_color = "w" if white_user == config.username.lower() else "b"
            acpl = engine.calculate_acpl(moves, our_color)
            acpls.append(acpl)
            acc = engine.compute_game_accuracy(moves, our_color)
            accuracies.append(acc)
        except Exception:
            continue

    if acpls:
        avg_acpl = sum(acpls) / len(acpls)
        log(f"avg ACPL from {len(acpls)} games: {avg_acpl:.1f}")
        calibrate_settings(avg_acpl, config)

    if accuracies:
        avg_acc = sum(accuracies) / len(accuracies)
        log(f"avg accuracy from {len(accuracies)} games: {avg_acc:.1f}%")
        calibrate_from_accuracy(avg_acc, config)

    log(f"calibrated: target_elo={config.target_elo}, "
        f"blunder={config.blunder_rate:.3f}, inacc={config.inaccuracy_rate:.3f}")
    lo, hi = target_accuracy_range(config.target_elo)
    log(f"target accuracy band: {lo:.0f}-{hi:.0f}%")


def play_one_game(browser: ChessBrowser, engine: HumanizedEngine,
                  config: FarmConfig, tracker: EloTracker) -> dict:
    rating_before = browser.get_current_rating() or config.target_elo
    log(f"rating before: {rating_before}")

    game_id = browser.join_game()
    if not game_id:
        log("failed to join game")
        return {"result": None, "rating_before": rating_before, "rating_after": rating_before}

    log(f"game started: {game_id}")
    time.sleep(random.uniform(2.0, 4.0))

    engine.reset_game_state()
    my_color = browser.get_my_color() or "w"
    log(f"playing as {'white' if my_color == 'w' else 'black'}")

    result = None
    moves_played = 0
    max_moves = 200

    while moves_played < max_moves:
        over = browser.check_game_over(my_color)
        if over:
            result = over["result"]
            break

        draw_state = browser.handle_draw_offer()
        if draw_state == "offer_present":
            fen = browser.get_board_fen()
            if fen:
                board = chess.Board(fen)
                if engine.handle_draw_offer(board):
                    browser.accept_draw()
                    result = "draw"
                    break
                else:
                    browser.decline_draw()

        if not browser.is_my_turn():
            fen = browser.get_board_fen() or browser.get_board_fen_from_pieces()
            if fen:
                browser.wait_for_opponent_move(fen, timeout=30)
            else:
                time.sleep(random.uniform(1.0, 2.0))
            continue

        fen = browser.get_board_fen() or browser.get_board_fen_from_pieces()
        if not fen:
            time.sleep(random.uniform(0.5, 1.0))
            continue

        board = chess.Board(fen)

        if board.is_game_over():
            if board.is_checkmate():
                result = "loss" if board.turn == chess.WHITE else "win"
                if my_color == "b":
                    result = "win" if result == "loss" else "loss"
            else:
                result = "draw"
            break

        if engine.should_resign(board):
            log("resigning (eval below threshold)")
            browser.resign()
            result = "loss"
            break

        move, think_ms = engine.pick_move(board)
        sleep_s = think_ms / 1000.0
        sleep_s = max(0.3, min(sleep_s, config.max_move_time_ms / 1000.0))
        time.sleep(sleep_s)

        from_sq = chess.square_name(move.from_square)
        to_sq = chess.square_name(move.to_square)
        promotion = "q"
        if move.promotion:
            promotion = chess.piece_symbol(move.promotion)

        san = board.san(move)
        fen_before = fen

        ok = browser.make_move(from_sq, to_sq, promotion)
        if not ok:
            log(f"move click failed: {from_sq}->{to_sq}, retrying")
            time.sleep(random.uniform(0.5, 1.0))
            browser.make_move(from_sq, to_sq, promotion)

        applied = False
        for _ in range(8):
            time.sleep(random.uniform(0.25, 0.5))
            new_fen = browser.get_board_fen() or browser.get_board_fen_from_pieces()
            if new_fen and new_fen != fen_before:
                applied = True
                break
        if not applied:
            log(f"move not applied: {san} ({from_sq}->{to_sq}), re-clicking")
            browser.make_move(from_sq, to_sq, promotion)
            time.sleep(random.uniform(0.4, 0.8))
            new_fen = browser.get_board_fen() or browser.get_board_fen_from_pieces()
            if new_fen and new_fen != fen_before:
                applied = True
        if not applied:
            log(f"still not applied: {san}, board unchanged")
        else:
            log(f"played: {san} ({think_ms}ms)")

        moves_played += 1

        if moves_played % 5 == 0:
            over = browser.check_game_over(my_color)
            if over:
                result = over["result"]
                break

    if result is None:
        over = browser.check_game_over(my_color)
        if over:
            result = over["result"]
        else:
            log("game ended without clear result, defaulting to draw")
            result = "draw"

    rating_after = browser.get_rating_after_game() or rating_before
    log(f"game over: {result} | rating: {rating_before} -> {rating_after}")

    acpl = 0.0
    accuracy = 0.0
    moves_san = browser._read_move_list()
    if moves_san:
        try:
            acpl = engine.calculate_acpl(moves_san, my_color)
            accuracy = engine.compute_game_accuracy(moves_san, my_color)
            log(f"our ACPL: {acpl:.1f} | accuracy: {accuracy:.1f}% ({len(moves_san)} plies)")
        except Exception as e:
            log(f"accuracy calc failed: {e}")

    return {
        "result": result,
        "rating_before": rating_before,
        "rating_after": rating_after,
        "game_id": game_id,
        "color": my_color,
        "acpl": acpl,
        "accuracy": accuracy,
    }


def main():
    print(BANNER)
    config = FarmConfig.load()

    has_cookie = config.cookie_file and Path(config.cookie_file).exists()
    if not has_cookie and (not config.username or not config.password):
        log("missing credentials in config.json")
        sys.exit(1)

    auth = "cookie" if has_cookie else "password"
    log(f"ChessFarmer v1.0  ({auth} auth)")
    log(f"tc={config.time_control}  target={config.target_elo}  "
        f"blunder={config.blunder_rate:.3f}")

    engine = HumanizedEngine(config)
    browser = ChessBrowser(config)
    nudgeger = None

    try:
        browser.start()
        log("browser started")

        if not browser.login():
            log("login failed")
            sys.exit(1)
        log(f"logged in as {config.username}")

        calibrate(browser, engine, config)
        engine.reconfigure()

        tracker = EloTracker()
        nudgeger = ConfigNudger(config, tracker)

        while tracker.daily_count < config.max_daily_games:
            log(f"--- game {tracker.daily_count + 1}/{config.max_daily_games} ---")
            lo, hi = target_accuracy_range(config.target_elo)
            log(f"settings: elo={config.target_elo} "
                f"blunder={config.blunder_rate:.3f} "
                f"inacc={config.inaccuracy_rate:.3f} "
                f"target_acc={lo:.0f}-{hi:.0f}%")

            outcome = play_one_game(browser, engine, config, tracker)

            if outcome["result"] is None:
                log("game failed, cooling down")
                time.sleep(config.cooldown_between_games_s)
                continue

            rec = GameRecord(
                timestamp=time.time(),
                rating_before=outcome["rating_before"],
                rating_after=outcome["rating_after"],
                result=outcome["result"],
                color=outcome.get("color", "w"),
                acpl=outcome.get("acpl", 0.0),
                accuracy=outcome.get("accuracy", 0.0),
                game_id=outcome.get("game_id", ""),
            )
            tracker.record(rec)

            nudgeger.nudge_after_game(
                last_acpl=rec.acpl, last_accuracy=rec.accuracy
            )
            engine.reconfigure()

            avg_acc = tracker.avg_accuracy(5)
            log(f"after nudge: elo={config.target_elo} "
                f"blunder={config.blunder_rate:.3f} "
                f"inacc={config.inaccuracy_rate:.3f} "
                f"avg_acc={avg_acc:.1f}%")
            config.save()

            cooldown = config.cooldown_between_games_s + random.randint(0, 30)
            log(f"cooldown {cooldown}s")
            time.sleep(cooldown)

        log(f"session complete: {tracker.daily_count} games played")
        final_elo = tracker.current_elo
        avg_acc = tracker.avg_accuracy()
        log(f"final rating: {final_elo} | avg accuracy: {avg_acc:.1f}%")

    except KeyboardInterrupt:
        log("stopped")
    except Exception as e:
        log(f"error: {e}")
        raise
    finally:
        engine.close()
        browser.stop()
        config.save()
        log("bye")


if __name__ == "__main__":
    main()
