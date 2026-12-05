import json
import random
import re
import time
from pathlib import Path
from typing import Optional

import chess
import requests
from playwright.sync_api import Page, sync_playwright, BrowserContext

from config import FarmConfig

CHESS_COM = "https://www.chess.com"
API = "https://api.chess.com"


class ChessBrowser:
    def __init__(self, config: FarmConfig):
        self.config = config
        self._pw = None
        self._browser = None
        self._context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self._cookies_ready = False

    def start(self):
        self._pw = sync_playwright().start()
        self._context = self._pw.chromium.launch_persistent_context(
            user_data_dir=self.config.user_data_dir,
            headless=self.config.headless,
            viewport={"width": 1440, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            locale="en-US",
            timezone_id="America/New_York",
            args=["--disable-blink-features=AutomationControlled"],
        )
        self.page = self._context.pages[0] if self._context.pages else self._context.new_page()
        self._inject_stealth()

    def _inject_stealth(self):
        self.page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            window.chrome = {runtime: {}};
            Object.defineProperty(navigator, 'languages', {get: () => ['en-US', 'en']});
            Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
        """)

    def stop(self):
        try:
            if self._context:
                self._context.close()
            if self._pw:
                self._pw.stop()
        except Exception:
            pass

    def get_cookies(self) -> list[dict]:
        if not self._context:
            return []
        return self._context.cookies()

    def api_session(self) -> requests.Session:
        s = requests.Session()
        cookie_file = getattr(self.config, "cookie_file", "")
        if cookie_file and Path(cookie_file).exists():
            try:
                raw = json.loads(Path(cookie_file).read_text())
                access = next((c["value"] for c in raw if c["name"] == "ACCESS_TOKEN"), None)
                if access:
                    s.headers["Authorization"] = f"Bearer {access}"
            except Exception:
                pass

        for c in self.get_cookies():
            domain = c.get("domain", ".chess.com")
            if domain and not domain.startswith("."):
                if domain.startswith("www."):
                    domain = "." + domain[4:]
                else:
                    domain = "." + domain
            s.cookies.set(
                c["name"],
                c["value"],
                domain=domain,
                path=c.get("path", "/"),
            )
        s.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json",
        })
        return s

    def _extract_username_from_page(self) -> str:
        try:
            for sel in [
                'a[href*="/member/"]',
                '[data-testid*="username"]',
                '.header-user-menu',
                'img.avatar',
            ]:
                el = self.page.locator(sel).first
                if el.count() > 0:
                    href = el.get_attribute("href") or ""
                    if "/member/" in href:
                        return href.split("/member/")[-1].split("?")[0]
                    alt = el.get_attribute("alt") or ""
                    if alt and alt != "Avatar":
                        return alt
            links = self.page.locator('a[href^="/member/"]').all()
            for link in links:
                href = link.get_attribute("href") or ""
                if "/member/" in href:
                    return href.split("/member/")[-1].split("?")[0]
        except Exception:
            pass
        return ""

    def login(self) -> bool:
        cookie_file = getattr(self.config, "cookie_file", "")
        if cookie_file and Path(cookie_file).exists():
            return self._login_with_cookies(cookie_file)

        try:
            self.page.goto(f"{CHESS_COM}/login", wait_until="domcontentloaded", timeout=30000)
        except Exception:
            self.page.goto(f"{CHESS_COM}/login", wait_until="load", timeout=30000)
        time.sleep(random.uniform(1.5, 3.0))

        email_sel = 'input#login-email, input[name="email"], input[type="email"]'
        pass_sel = 'input#login-password, input[name="password"], input[type="password"]'

        self.page.wait_for_selector(email_sel, timeout=15000)
        self._human_type(email_sel, self.config.username)
        time.sleep(random.uniform(0.3, 0.8))
        self._human_type(pass_sel, self.config.password)
        time.sleep(random.uniform(0.5, 1.2))

        submit = 'button[type="submit"], button:has-text("Sign In"), button:has-text("Log In")'
        self.page.locator(submit).first.click()
        time.sleep(random.uniform(3.0, 5.0))

        url = self.page.url
        if "/login" in url or "/signin" in url:
            return False

        self._cookies_ready = True
        return True

    def _login_with_cookies(self, cookie_path: str) -> bool:
        try:
            raw = json.loads(Path(cookie_path).read_text())
        except Exception as e:
            print(f"failed to read cookie file: {e}")
            return False

        playwright_cookies = []
        for c in raw:
            pc = {
                "name": c["name"],
                "value": c["value"],
                "domain": c.get("domain", ".chess.com"),
                "path": c.get("path", "/"),
                "secure": c.get("secure", False),
                "httpOnly": c.get("httpOnly", False),
            }
            if c.get("sameSite"):
                ss = c["sameSite"].lower()
                if ss == "strict":
                    pc["sameSite"] = "Strict"
                elif ss == "lax":
                    pc["sameSite"] = "Lax"
                elif ss == "none":
                    pc["sameSite"] = "None"
            if c.get("expirationDate"):
                pc["expires"] = c["expirationDate"]
            playwright_cookies.append(pc)

        try:
            self._context.add_cookies(playwright_cookies)
        except Exception as e:
            print(f"failed to add cookies: {e}")
            return False

        try:
            self.page.goto(f"{CHESS_COM}/home", wait_until="domcontentloaded", timeout=30000)
        except Exception:
            try:
                self.page.goto(f"{CHESS_COM}/home", wait_until="load", timeout=30000)
            except Exception as e:
                print(f"goto failed: {e}")
        time.sleep(random.uniform(2.5, 4.0))

        try:
            s = self.api_session()
            if not self.config.username:
                self.config.username = self._extract_username_from_page()

            if self.config.username:
                r = s.get(f"{API}/pub/player/{self.config.username}", timeout=10)
                if r.status_code == 200:
                    data = r.json()
                    self.config.username = data.get("username", self.config.username)
                    self._cookies_ready = True
                    print(f"cookie login ok as: {self.config.username}")
                    return True
                else:
                    print(f"player API returned {r.status_code}")
            else:
                print("could not determine username")
        except Exception as e:
            print(f"API check failed: {e}")

        url = self.page.url
        if "/login" not in url and "/signin" not in url:
            if not self.config.username:
                self.config.username = self._extract_username_from_page()
            self._cookies_ready = True
            print(f"cookie login ok (page), username: {self.config.username or 'unknown'}")
            return True

        return False

    def _human_type(self, selector: str, text: str):
        el = self.page.locator(selector).first
        el.click()
        time.sleep(random.uniform(0.1, 0.3))
        for ch in text:
            el.type(ch, delay=random.randint(40, 120))

    def get_current_rating(self) -> Optional[int]:
        if not self._cookies_ready or not self.config.username:
            return None
        try:
            s = self.api_session()
            r = s.get(f"{API}/pub/player/{self.config.username}/stats", timeout=10)
            if r.status_code != 200:
                return None
            data = r.json()
            tc = self.config.time_control
            key_map = {
                "blitz": "chess_blitz",
                "rapid": "chess_rapid",
                "bullet": "chess_bullet",
                "daily": "chess_daily",
                "classical": "chess_rapid",
            }
            api_key = key_map.get(tc, "chess_blitz")
            stats = data.get(api_key, {})
            last = stats.get("last", {})
            return last.get("rating")
        except Exception:
            return None

    def fetch_recent_games(self, months_back: int = 2) -> list[dict]:
        if not self._cookies_ready:
            return []
        s = self.api_session()
        games = []
        now = time.gmtime()
        for i in range(months_back):
            m = now.tm_mon - i
            y = now.tm_year
            while m < 1:
                m += 12
                y -= 1
            try:
                r = s.get(
                    f"{API}/pub/player/{self.config.username}/games/{y}/{m:02d}",
                    timeout=15,
                )
                if r.status_code == 200:
                    games.extend(r.json().get("games", []))
            except Exception:
                continue
        return games

    def join_game(self) -> Optional[str]:
        tc = self.config.time_control
        url_map = {
            "blitz": f"{CHESS_COM}/play/online",
            "rapid": f"{CHESS_COM}/play/online",
            "bullet": f"{CHESS_COM}/play/online",
            "daily": f"{CHESS_COM}/play/daily",
        }
        target = url_map.get(tc, f"{CHESS_COM}/play/online")

        try:
            self.page.goto(target, wait_until="domcontentloaded", timeout=30000)
        except Exception:
            self.page.goto(target, wait_until="load", timeout=30000)
        time.sleep(random.uniform(2.5, 4.0))

        self._close_overlays()

        existing = self._check_existing_game()
        if existing:
            return existing

        play_selectors = [
            'button:has-text("Start Game")',
            'button:has-text("Play Now")',
            '[data-test="play-button"]',
            'button:has-text("Find")',
            'button:has-text("Play")',
            '.play-button',
            'button[class*="play"]',
        ]
        clicked = False
        for sel in play_selectors:
            btn = self.page.locator(sel).first
            try:
                if btn.count() > 0 and btn.is_visible():
                    btn.click()
                    clicked = True
                    break
            except Exception:
                continue

        if not clicked:
            try:
                play_btn = self.page.get_by_role("button", name="Play").first
                if play_btn.count() > 0 and play_btn.is_visible():
                    play_btn.click()
                    clicked = True
            except Exception:
                pass

        if not clicked:
            return None

        game_id = self._wait_for_game_start(timeout=90)
        return game_id

    def _close_overlays(self):
        close_selectors = [
            'button[aria-label="Close"]',
            '.close-button',
            '[data-test="close"]',
            'button:has-text("×")',
            'button:has-text("X")',
        ]
        for sel in close_selectors:
            try:
                btn = self.page.locator(sel).first
                if btn.count() > 0 and btn.is_visible():
                    btn.click()
                    time.sleep(0.5)
            except Exception:
                continue
        try:
            self.page.keyboard.press("Escape")
            time.sleep(0.3)
        except Exception:
            pass

    def _check_existing_game(self) -> Optional[str]:
        url = self.page.url
        m = re.search(r"/game/(?:live/)?(\d+)", url)
        if m:
            return m.group(1)
        try:
            moves = self._read_move_list()
            if moves and len(moves) > 0:
                return "active"
        except Exception:
            pass
        return None

    def _wait_for_game_start(self, timeout: int = 90) -> Optional[str]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            url = self.page.url
            m = re.search(r"/game/live/(\d+)", url)
            if m:
                return m.group(1)
            if re.search(r"/game/(\d+)", url):
                m2 = re.search(r"/game/(\d+)", url)
                return m2.group(1)
            board_visible = self.page.locator(
                '[class*="board"], [data-test*="board"], .board-board'
            ).first
            if board_visible.count() > 0 and board_visible.is_visible():
                m3 = re.search(r"/(\d+)", url)
                if m3:
                    return m3.group(1)
                return "live"
            time.sleep(random.uniform(0.8, 1.5))
        return None

    def get_board_fen(self) -> Optional[str]:
        moves = self._read_move_list()
        if moves is None:
            return None
        board = chess.Board()
        for san in moves:
            try:
                move = board.parse_san(san)
                board.push(move)
            except ValueError:
                break
        return board.fen()

    def _read_move_list(self) -> Optional[list[str]]:
        selectors = [
            '[data-test="move-list"]',
            '.move-list',
            '[class*="move-list"]',
        ]
        for sel in selectors:
            try:
                container = self.page.locator(sel).first
                if container.count() == 0:
                    continue
                moves = self._extract_moves_from_nodes(container)
                if moves:
                    return moves
                text = container.inner_text(timeout=3000)
                moves = self._parse_move_text(text)
                if moves:
                    return moves
            except Exception:
                continue
        return None

    def _extract_moves_from_nodes(self, container) -> list[str]:
        try:
            nodes = container.locator(".node.white-move, .node.black-move").all()
            moves = []
            for node in nodes:
                try:
                    figurine = node.locator("[data-figurine]").first
                    piece_letter = ""
                    if figurine.count() > 0:
                        piece_letter = figurine.get_attribute("data-figurine") or ""
                    span = node.locator(".node-highlight-content").first
                    if span.count() == 0:
                        span = node
                    raw = span.inner_text(timeout=1000).strip()
                    raw = raw.replace(piece_letter, "", 1) if piece_letter and raw.startswith(piece_letter) else raw
                    raw = re.sub(r"[!?]+$", "", raw).strip()
                    raw = re.sub(r"[+#]$", "", raw).strip()
                    if not raw:
                        continue
                    if piece_letter and not raw.startswith(piece_letter):
                        if piece_letter in "KQRBN" and not raw[0] in "KQRBN":
                            san = piece_letter + raw
                        else:
                            san = raw
                    else:
                        san = raw
                    san = san.replace(" ", "")
                    if san:
                        moves.append(san)
                except Exception:
                    continue
            return moves
        except Exception:
            return []

    @staticmethod
    def _parse_move_text(text: str) -> list[str]:
        if not text:
            return []
        san_pattern = re.compile(
            r"^(O-O(-O)?|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]|[a-h]x?[a-h]?[1-8](=[QRBN])?|"
            r"e\.p\.|#|\+|\?|!)+$"
        )
        move_pattern = re.compile(
            r"(O-O-O|O-O|0-0-0|0-0|"
            r"[KQRBN][a-h]?[1-8]?x[a-h][1-8]|[KQRBN][a-h]?[1-8][a-h][1-8]|"
            r"[a-h]x[a-h][1-8]|[a-h][1-8](?:=[QRBN])?|"
            r"e4|e5|d4|d5|c4|c5|f4|f5|g4|g5|h4|h5|a4|a5|b4|b5|"
            r"Nf3|Nc3|Nf6|Nc6|Ne2|Ne7|Nd2|Nd7|Ng1|Ng8|Nb1|Nb8|Na3|Na6|Nh3|Nh6|"
            r"Bc4|Bc5|Bb5|Bb4|Be2|Be7|Bd3|Bd6|Bf1|Bf8|Ba4|Ba5|Bh4|Bh5|Bg4|Bg5|"
            r"Qd2|Qd1|Qe2|Qe1|Qf3|Qf6|Qc2|Qc7|Qb3|Qb6|"
            r"Ra1|Rb1|Re1|Rf1|Rh1|Rg1|Rc1|Ra8|Rb8|Re8|Rf8|Rh8|Rg8|Rc8|"
            r"Ke1|Ke2|Kd1|Kd2|Kf1|Kf2|Kg1|Kg2|Kc1|Kc2|"
            r"Kxe|Kx|Qx|Rx|Bx|Nx|"
            r"O-O|0-0)"
        )
        tokens = re.split(r"[\s\n]+", text)
        moves = []
        for tok in tokens:
            tok = tok.strip()
            if not tok:
                continue
            if re.match(r"^\d+\.+$", tok) or re.match(r"^\d+\.$", tok):
                continue
            if re.match(r"^\d+:\d+(\.\d+)?s?$", tok):
                continue
            if re.match(r"^\d+(\.\d+)?s$", tok):
                continue
            if tok in ("1-0", "0-1", "1/2-1/2", "*"):
                continue
            if re.match(r"^\d+$", tok):
                continue
            clean = re.sub(r"[!?]+$", "", tok)
            clean = re.sub(r"[+#]$", "", clean)
            if not clean:
                continue
            if san_pattern.match(clean) or move_pattern.match(clean):
                moves.append(clean)
            elif re.match(r"^[KQRBNa-hO0]", clean) and len(clean) >= 2:
                moves.append(clean)
        return moves

    def get_board_fen_from_pieces(self) -> Optional[str]:
        try:
            result = self.page.evaluate('''() => {
                const board = document.querySelector('wc-chess-board, chess-board');
                if (!board) return null;
                const pieces = board.querySelectorAll('.piece');
                const out = [];
                pieces.forEach(p => {
                    const cls = p.className || '';
                    const m = cls.match(/piece\\s+([wb])([kqrbnp])\\s+square-(\\d)(\\d)/);
                    if (m) {
                        out.push({
                            color: m[1],
                            type: m[2],
                            file: parseInt(m[3]),
                            rank: parseInt(m[4])
                        });
                    }
                });
                return out;
            }''')
            if not result:
                return None

            moves = self._read_move_list()
            if moves:
                replay = chess.Board()
                ok = True
                for san in moves:
                    try:
                        replay.push(replay.parse_san(san))
                    except Exception:
                        ok = False
                        break
                if ok and len(replay.move_stack) == len(moves):
                    return replay.fen()

            board = chess.Board("8/8/8/8/8/8/8/8 w - - 0 1")
            piece_map = {"k": chess.KING, "q": chess.QUEEN, "r": chess.ROOK,
                         "b": chess.BISHOP, "n": chess.KNIGHT, "p": chess.PAWN}
            for p in result:
                sq = chess.square(p["file"] - 1, p["rank"] - 1)
                pt = piece_map.get(p["type"])
                if pt:
                    color = chess.WHITE if p["color"] == "w" else chess.BLACK
                    board.set_piece_at(sq, chess.Piece(pt, color))
            return board.fen()
        except Exception:
            return None

    def get_turn(self) -> str:
        fen = self.get_board_fen() or self.get_board_fen_from_pieces()
        if not fen:
            return "w"
        return fen.split()[1]

    def is_my_turn(self) -> bool:
        my_color = self.get_my_color()
        turn = self.get_turn()
        if my_color == "w":
            return turn == "w"
        elif my_color == "b":
            return turn == "b"
        return turn == "w"

    def get_my_color(self) -> Optional[str]:
        orient = self._detect_orientation()
        if orient == "b":
            return "b"
        if orient == "w":
            return "w"

        try:
            bottom = self.page.locator(
                '[class*="board-player"][class*="bottom"] [class*="username"], '
                '[class*="player-bottom"] [class*="username"], '
                '[data-test*="player-bottom"] [class*="username"]'
            ).first
            if bottom.count() > 0:
                text = bottom.inner_text().strip().lower()
                if text == self.config.username.lower():
                    flipped = self._dom_flip_only()
                    if flipped is True:
                        return "b"
                    if flipped is False:
                        return "w"
            top = self.page.locator(
                '[class*="board-player"][class*="top"] [class*="username"], '
                '[class*="player-top"] [class*="username"]'
            ).first
            if top.count() > 0:
                text = top.inner_text().strip().lower()
                if text == self.config.username.lower():
                    flipped = self._dom_flip_only()
                    if flipped is True:
                        return "w"
                    if flipped is False:
                        return "b"
        except Exception:
            pass

        return None

    def make_move(self, from_sq: str, to_sq: str, promotion: str = "q") -> bool:
        try:
            self._is_board_flipped()

            if not self._click_square(from_sq):
                return False
            time.sleep(random.uniform(0.15, 0.4))
            if not self._click_square(to_sq):
                return False
            time.sleep(random.uniform(0.2, 0.5))

            if promotion != "q":
                promo_sel = f'[class*="{promotion}"], [data-promotion="{promotion}"]'
                promo = self.page.locator(promo_sel).first
                if promo.count() > 0:
                    self._js_click_element(promo)
                    time.sleep(random.uniform(0.2, 0.4))
            else:
                promo_q = self.page.locator(
                    '[class*="promotion"], [data-test*="promotion"]'
                )
                if promo_q.count() > 0:
                    queen = promo_q.locator('[class*="q"], [data-promotion="q"]').first
                    if queen.count() > 0:
                        self._js_click_element(queen)
                        time.sleep(random.uniform(0.2, 0.4))

            return True
        except Exception:
            return False

    def _detect_orientation(self) -> Optional[str]:
        try:
            return self.page.evaluate('''() => {
                const board = document.querySelector('wc-chess-board, chess-board');
                if (!board) return null;
                if (board.classList.contains('flipped')) return 'b';
                if (board.classList.contains('orientation-black')) return 'b';
                if (board.classList.contains('orientation-white')) return 'w';
                const cgWrap = board.closest('.cg-wrap');
                if (cgWrap) {
                    if (cgWrap.classList.contains('orientation-black')) return 'b';
                    if (cgWrap.classList.contains('orientation-white')) return 'w';
                    if (cgWrap.classList.contains('flipped')) return 'b';
                }
                const wrap = board.closest('[class*="orientation-black"]');
                if (wrap) return 'b';
                const wrapW = board.closest('[class*="orientation-white"]');
                if (wrapW) return 'w';
                const flipEl = board.closest('[class*="flipped"]');
                if (flipEl) return 'b';
                return null;
            }''')
        except Exception:
            return None

    def _dom_flip_only(self) -> Optional[bool]:
        orient = self._detect_orientation()
        if orient == "b":
            return True
        if orient == "w":
            return False
        return None

    def _click_square(self, sq: str) -> bool:
        try:
            board = self.page.locator("wc-chess-board, chess-board, .board-board").first
            if board.count() == 0:
                return False
            rect = board.bounding_box()
            if not rect:
                return False

            file_idx = ord(sq[0]) - ord("a")
            rank_idx = int(sq[1]) - 1

            my_color = self.get_my_color()
            if my_color is not None:
                flipped = my_color == "b"
            else:
                orient = self._detect_orientation()
                flipped = orient == "b"

            if flipped:
                col = 7 - file_idx
                row = rank_idx
            else:
                col = file_idx
                row = 7 - rank_idx

            sq_w = rect["width"] / 8
            sq_h = rect["height"] / 8
            cx = rect["x"] + col * sq_w + sq_w / 2
            cy = rect["y"] + row * sq_h + sq_h / 2

            return self._js_click(cx, cy)
        except Exception:
            return False

    def _js_click(self, cx: float, cy: float) -> bool:
        try:
            ok = self.page.evaluate('''(xy) => {
                const [x, y] = xy;
                const el = document.elementFromPoint(x, y);
                if (!el) return false;
                const opts = {
                    bubbles: true, cancelable: true, view: window,
                    clientX: x, clientY: y, button: 0, buttons: 1,
                    pointerId: 1, pointerType: 'mouse', isPrimary: true,
                    width: 1, height: 1, pressure: 0.5
                };
                const fire = (type, Ctor) => {
                    try { el.dispatchEvent(new Ctor(type, opts)); } catch (e) {}
                };
                fire('pointerover', PointerEvent);
                fire('mouseover', MouseEvent);
                fire('pointermove', PointerEvent);
                fire('mousemove', MouseEvent);
                fire('pointerdown', PointerEvent);
                fire('mousedown', MouseEvent);
                fire('pointerup', PointerEvent);
                fire('mouseup', MouseEvent);
                fire('click', MouseEvent);
                return true;
            }''', [cx, cy])
            return bool(ok)
        except Exception:
            return False

    def _js_click_element(self, locator) -> bool:
        try:
            if locator.count() == 0:
                return False
            box = locator.first.bounding_box()
            if not box:
                return False
            cx = box["x"] + box["width"] / 2
            cy = box["y"] + box["height"] / 2
            return self._js_click(cx, cy)
        except Exception:
            return False

    def _is_board_flipped(self) -> bool:
        my_color = self.get_my_color()
        if my_color is not None:
            return my_color == "b"
        flipped = self._dom_flip_only()
        if flipped is not None:
            return flipped
        return False

    def wait_for_opponent_move(self, prev_fen: str, timeout: int = 60) -> Optional[str]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            fen = self.get_board_fen() or self.get_board_fen_from_pieces()
            if fen and fen != prev_fen:
                return fen
            time.sleep(random.uniform(0.5, 1.0))
        return None

    def check_game_over(self, my_color: str = None) -> Optional[dict]:
        if my_color is None:
            my_color = self.get_my_color() or "w"

        try:
            result_el = self.page.locator('.game-result, [class*="result-row"]').first
            if result_el.count() > 0 and result_el.is_visible():
                text = result_el.inner_text().strip()
                if text in ("1-0", "1/2-1/2", "0-1"):
                    if text == "1/2-1/2":
                        return {"result": "draw", "text": text}
                    white_won = text == "1-0"
                    if my_color == "w":
                        return {"result": "win" if white_won else "loss", "text": text}
                    else:
                        return {"result": "loss" if white_won else "win", "text": text}
        except Exception:
            pass

        try:
            body = self.page.locator("body").inner_text().lower()
            if "you won" in body or "you win" in body:
                return {"result": "win", "text": "you won"}
            if "you lost" in body or "you lose" in body:
                return {"result": "loss", "text": "you lost"}
            if "you resigned" in body:
                return {"result": "loss", "text": "you resigned"}
            if "opponent resigned" in body or "your opponent resigned" in body:
                return {"result": "win", "text": "opponent resigned"}
            if "white won" in body or "white is victorious" in body:
                return {"result": "win" if my_color == "w" else "loss", "text": "white won"}
            if "black won" in body or "black is victorious" in body:
                return {"result": "win" if my_color == "b" else "loss", "text": "black won"}
            if "won by checkmate" in body or "by checkmate" in body:
                if "white" in body and "checkmate" in body:
                    return {"result": "win" if my_color == "w" else "loss", "text": "checkmate"}
                if "black" in body and "checkmate" in body:
                    return {"result": "win" if my_color == "b" else "loss", "text": "checkmate"}
            if "draw" in body and any(
                x in body for x in ["agreement", "repetition", "stalemate", "insufficient", "50-move"]
            ):
                return {"result": "draw", "text": "draw"}
        except Exception:
            pass

        return None

    def handle_draw_offer(self) -> Optional[bool]:
        try:
            accept = self.page.locator(
                'button:has-text("Accept"), [data-test*="accept-draw"]'
            ).first
            decline = self.page.locator(
                'button:has-text("Decline"), [data-test*="decline"]'
            ).first
            if accept.count() > 0 and accept.is_visible():
                return "offer_present"
            if decline.count() > 0 and decline.is_visible():
                return "offer_present"
        except Exception:
            pass
        return None

    def accept_draw(self):
        try:
            btn = self.page.locator('button:has-text("Accept")').first
            if btn.count() > 0:
                self._js_click_element(btn)
        except Exception:
            pass

    def decline_draw(self):
        try:
            btn = self.page.locator('button:has-text("Decline")').first
            if btn.count() > 0:
                self._js_click_element(btn)
        except Exception:
            pass

    def resign(self):
        try:
            resign_btn = self.page.locator(
                '[data-test*="resign"], button:has-text("Resign")'
            ).first
            if resign_btn.count() > 0:
                self._js_click_element(resign_btn)
                time.sleep(random.uniform(0.5, 1.0))
                confirm = self.page.locator(
                    'button:has-text("Yes"), button:has-text("Confirm")'
                ).first
                if confirm.count() > 0 and confirm.is_visible():
                    self._js_click_element(confirm)
        except Exception:
            pass

    def get_rating_after_game(self) -> Optional[int]:
        time.sleep(random.uniform(2.0, 4.0))
        return self.get_current_rating()
