import json
from dataclasses import dataclass, asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.json"


@dataclass
class FarmConfig:
    username: str = ""
    password: str = ""
    cookie_file: str = ""

    time_control: str = "blitz"
    game_type: str = "rated"

    stockfish_path: str = "stockfish"
    analysis_depth: int = 12
    analysis_time: float = 0.15

    target_elo: int = 1320
    blunder_rate: float = 0.05
    inaccuracy_rate: float = 0.10
    slight_suboptimal_rate: float = 0.15

    min_move_time_ms: int = 1200
    max_move_time_ms: int = 15000
    base_move_time_ms: int = 3500
    move_time_stddev_ms: int = 2000

    max_daily_games: int = 20
    cooldown_between_games_s: int = 45
    elo_gain_per_game_target: float = 8.0

    headless: bool = False
    user_data_dir: str = "./browser_profile"

    resignation_eval_cp: int = -800
    resignation_min_moves: int = 20

    draw_accept_eval_cp: int = -300
    draw_decline_eval_cp: int = 200

    @classmethod
    def load(cls) -> "FarmConfig":
        if CONFIG_PATH.exists():
            data = json.loads(CONFIG_PATH.read_text())
            cfg = cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
        else:
            cfg = cls()
        if cfg.cookie_file and not Path(cfg.cookie_file).is_absolute():
            cfg.cookie_file = str((ROOT / cfg.cookie_file).resolve())
        if cfg.user_data_dir and not Path(cfg.user_data_dir).is_absolute():
            cfg.user_data_dir = str((ROOT / cfg.user_data_dir).resolve())
        if cfg.stockfish_path and not Path(cfg.stockfish_path).is_absolute() and not Path(cfg.stockfish_path).name == cfg.stockfish_path:
            cand = ROOT / cfg.stockfish_path
            if cand.exists():
                cfg.stockfish_path = str(cand.resolve())
        return cfg

    def save(self):
        CONFIG_PATH.write_text(json.dumps(asdict(self), indent=2))
