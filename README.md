# ChessFarmer

Automated chess.com account elo farmer. Plays rated games with human timing
and elo-accurate accuracy so the account doesn't look like a clanker. (lol)

```
 ██▓   ▓██   ██▓ ▄████▄   ▄▄▄       ███▄    █   ██████  ▒█████    █████▒▄▄▄█████▓ █     █░
▓██▒    ▒██  ██▒▒██▀ ▀█  ▒████▄     ██ ▀█   █ ▒██    ▒ ▒██▒  ██▒▓██   ▒ ▓  ██▒ ▓▒▓█░ █ ░█░
▒██░     ▒██ ██░▒▓█    ▄ ▒██  ▀█▄  ▓██  ▀█ ██▒░ ▓██▄   ▒██░  ██▒▒████ ░ ▒ ▓██░ ▒░▒█░ █ ░█ 
▒██░     ░ ▐██▓░▒▓▓▄ ▄██▒░██▄▄▄▄██ ▓██▒  ▐▌██▒  ▒   ██▒▒██   ██░░▓█▒  ░ ░ ▓██▓ ░ ░█░ █ ░█ 
░██████▒ ░ ██▒▓░▒ ▓███▀ ░ ▓█   ▓██▒▒██░   ▓██░▒██████▒▒░ ████▓▒░░▒█░      ▒██▒ ░ ░░██▒██▓ 
░ ▒░▓  ░  ██▒▒▒ ░ ░▒ ▒  ░ ▒▒   ▓▒█░░ ▒░   ▒ ▒ ▒ ▒▓▒ ▒ ░░ ▒░▒░▒░  ▒ ░      ▒ ░░   ░ ▓░▒ ▒  
░ ░ ▒  ░▓██ ░▒░   ░  ▒     ▒   ▒▒ ░░ ░░   ░ ▒░░ ░▒  ░ ░  ░ ▒ ▒░  ░          ░      ▒ ░ ░  
  ░ ░   ▒ ▒ ░░  ░          ░   ▒      ░   ░ ░ ░  ░  ░  ░ ░ ░ ▒   ░ ░      ░        ░   ░  
    ░  ░░ ░     ░ ░            ░  ░         ░       ░      ░ ░                       ░    
        ░ ░     ░                                                                         
                               ChessFarmer  -  Lyc4nLD
```

## Requirements

- Python 3.10+
- Stockfish bin (Windows, Linux, Mac)
- Chromium via Playwright

### Install

```bash
# clone repo
git clone https://github.com/LycanLD/ChessFarmer.git
cd ChessFarmer

# venv
python -m venv .venv
# linux/mac
source .venv/bin/activate
# windows
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
```

### Stockfish
Download from https://stockfishchess.org/download/ and either:
- put `stockfish` / `stockfish.exe` on your PATH, or
- set `stockfish_path` in `config.json` to the full path

Example configs:

```json
"stockfish_path": "stockfish"
```

```json
"stockfish_path": "C:\\Users\\you\\Downloads\\stockfish\\stockfish.exe"
```

```json
"stockfish_path": "/home/you/.local/bin/stockfish"
```

## Config

```bash
cp config.example.json config.json
```

Set at least these configs:

| key | notes |
|-----|-------|
| `username` | your chess.com username |
| `cookie_file` | path to cookie json (see below) — preferred over password |
| `stockfish_path` | see above |
| `time_control` | `rapid` / `blitz` / `bullet` — must be a pool you can play |
| `target_elo` | accuracy/behaviour target, not the real rating |

## Getting cookies (chess.com)
Cookie login is more reliable than password (2FA / captcha).

### Option A — browser extension (easiest)

1. Log into chess.com in Chrome or Firefox.
2. Install **Cookie-Editor** (or similar).
3. Open the extension on any chess.com page.
4. Export → **JSON**.
5. Save the file as `cookie.json` next to `config.json`.

The file should look like a list of objects:

```json
[
  {
    "name": "ACCESS_TOKEN",
    "value": "eyJ...",
    "domain": ".chess.com",
    "path": "/",
    "secure": true,
    "httpOnly": true,
    "sameSite": "lax",
    "expirationDate": 1800000000
  }
]
```

`ACCESS_TOKEN` is the important one (used for the API). Session cookies like
`MT3SESSID` help the browser context stay logged in too — export everything.

### Option B — Console (no extension)

1. Log into chess.com.
2. F12 → **Network** → refresh the page.
3. Click any request to `www.chess.com` or `api.chess.com`.
4. **Headers** → **Request Headers** → find `Cookie:`.
5. Copy the value after `Cookie: ` (the whole `a=b; c=d; ...` string).
6. Open `scripts/export_cookies.js`, paste that string into `cookieHeader`
   inside the backticks, paste the block into the Console, hit Enter.
7. JSON lands on your clipboard — save as `cookie.json`.

`document.cookie` alone will not work: `ACCESS_TOKEN` is httpOnly.

### Option C — DevTools by hand

1. Log into chess.com.
2. F12 → Application (Chrome) / Storage (Firefox) → Cookies → `https://www.chess.com`
3. Copy each cookie’s Name / Value / Domain / Path / Secure / HttpOnly / SameSite / Expires.
4. Build the same JSON array as above and save as `cookie.json`.

Do not commit `cookie.json` — it is in `.gitignore`.

Tiếng Việt: [README.vi.md](README.vi.md)

## Run

```bash
python main.py
```

A Chromium window opens, logs in, calibrates from recent games, then plays.
Settings get nudged after each game so accuracy stays in the human band for
the target Elo.

## Windows notes

- Paths in `config.json` use normal Windows paths (`C:\\...`).
- Relative paths (`cookie.json`, `./browser_profile`) resolve against the
  project folder no matter where you launch from.
- If Stockfish is not on PATH, set `stockfish_path` explicitly to the `.exe`.
- Run from the project root in cmd/PowerShell after activating the venv.

## Files

| file | what |
|------|------|
| `main.py` | entry point, game loop |
| `browser.py` | Playwright / chess.com DOM + API |
| `engine.py` | Stockfish + humanized move/timing selection |
| `progression.py` | rating tracker + config nudging |
| `config.py` / `config.json` | settings |
| `cookie.json` | your session (local only) |
| `scripts/export_cookies.js` | console helper for cookie export |

## Disclaimer

Using automation on chess.com violates their ToS. Risk of
account ban is on you. Use a throwaway account if you care.
