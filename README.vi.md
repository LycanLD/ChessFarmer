# ChessFarmer

Farm elo cho tài khoản chess.com. Chơi rated giống con ng và
accuracy theo elo cho nhìn không như ch3at. (lol)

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
- Stockfish (Windows, Linux, Mac)
- Chromium qua Playwright

### Cài đặt

```bashRequirements
# clone
git clone https://github.com/LycanLD/ChessFarmer.git
cd ChessFarmer

# venv
python -m venv .venv
# linux/mac
source .venv/bin/activate
# windows
.venv\Scripts\activate
pip install -r requirements.txt
playwright install cRequirementshromium
```

### Stockfish
Tải ở https://stockfishchess.org/download/ rồi chọn một trongg hai:
- bỏ `stockfish` / `stockfish.exe` vào PATH, hoặc
- set `stockfish_path` trong `config.json` vào path full
  
Ví dụ:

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

Ít nhất set mấy cái này:

| key              | ghi chú                                                                         |
| ---------------- | ------------------------------------------------------------------------------- |
| `username`       | username chess.com                                                              |
| `cookie_file`    | đường dẫn file cookie.json (xem dưới), dùng để đăng nhập session mà ko cần pass |
| `stockfish_path` | coi ở trên                                                                      |
| `time_control`   | `rapid` / `blitz` / `bullet`, pool bạn đang chơi                                |
| `target_elo`     | mục tiêu accuracy/elo, không phải elo thật                                      |

## Lấy cookie (chess.com)

Login bằng cookie ổn định hơn password (2FA / captcha). Và không cần pass và app cũng sẽ không biết password của bạn.

### Cách A: Extension (dễ nhất)

1. Đăng nhập chess.com trên Chrome hoặc Firefox.
2. Cài **Cookie-Editor** (hoặc extension giống vậy).
3. Mở extension trên trang chess.com bất kỳ.
4. Export → **JSON**.
5. Lưu file tên `cookie.json` cạnh `config.json`.

File phải giống mảng object:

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

`ACCESS_TOKEN` là cookie quan trọng nhất (dùng cho API). Cookie phiên như
`MT3SESSID` giúp browser giữ login — export hết luôn.

### Cách B: Console (ko cần extension)

1. Đăng nhập chess.com.
2. F12 → tab **Network** → refresh trang.
3. Click một request bất kỳ tới `www.chess.com` hoặc `api.chess.com`.
4. **Headers** → **Request Headers** → tìm dòng `Cookie:`.
5. Copy nguyên giá trị sau `Cookie: ` (chuỗi `a=b; c=d; ...`).
6. Mở file `scripts/export_cookies.js`, dán chuỗi vào `cookieHeader` trong
   backticks, paste khối đó vào Console rồi Enter.
7. JSON sẽ tự copy vào clipboard — lưu thành `cookie.json`.

Hoặc mở `scripts/export_cookies.js` và làm theo chú thích trong file.

### Cách C: DevTools tay

1. Đăng nhập chess.com.
2. F12 → Application (Chrome) / Storage (Firefox) → Cookies → `https://www.chess.com`
3. Copy từng cookie Name / Value / Domain / Path / Secure / HttpOnly / SameSite / Expires.
4. Gói thành mảng JSON như trên, lưu thành `cookie.json`.

Đừng commit `cookie.json` — đã nằm trong `.gitignore`.

## Chạy

```bash
python main.py
```

Cửa sổ Chromium bật lên, login, calibrate từ các game gần đây, rồi chơi.
Sau mỗi game config được chỉnh nhẹ để accuracy nằm trong dải người cho
target elo.

## Ghi chú Windows

- Path trong `config.json` dùng path Windows bình thường (`C:\\...`).
- Path tương đối (`cookie.json`, `./browser_profile`) tự resolve theo thư mục
  project dù bạn chạy từ đâu.
- Stockfish không có trong PATH thì set `stockfish_path` thẳng tới `.exe`.
- Chạy từ project root trong cmd/PowerShell sau khi activate venv.

## File

| file | chức năng |
|------|------|
| `main.py` | entry point, vòng lặp game |
| `browser.py` | Playwright / DOM chess.com + API |
| `engine.py` | Stockfish + chọn nước/timing kiểu người |
| `progression.py` | theo elo + nudging config |
| `config.py` / `config.json` | settings |
| `cookie.json` | session của bạn (local thôi) |
| `scripts/export_cookies.js` | helper export cookie qua console |

## Cảnh báo

Dùng automation/cheat/tool trên chess.com là vi phạm ToS. Ban acc tự chịu.
Muốn an toàn thì dùng acc phụ. :3 
