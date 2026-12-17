"""共用設定：看板清單、研究期間、路徑、去識別化。

所有門檻與設定集中在這裡，其他模組只 import，不要各自寫死。
"""
from __future__ import annotations

import hashlib
import os
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = Path(os.environ.get("PTT_CACHE_DIR", ROOT / "cache"))            # 擷取快取（只存解析後、已去識別化的欄位；不提交）
LOG_DIR = Path(os.environ.get("PTT_LOG_DIR", ROOT / "logs"))               # 每次執行的請求紀錄（不提交）
DATA_DIR = Path(os.environ.get("PTT_DATA_DIR", ROOT / "data"))
PROCESSED_DIR = DATA_DIR / "processed"
SALT_FILE = ROOT / ".salt"            # 去識別化用的秘密鹽值（不提交）

BASE_URL = os.environ.get("PTT_BASE_URL", "https://www.ptt.cc")  # 只有離線測試會覆寫
# 誠實標示用途；不冒充瀏覽器、不冒充 AI 代理。
USER_AGENT = (
    "Mozilla/5.0 (compatible; ptt-sports-volume/1.0; "
    "course research, non-commercial; metadata only)"
)

TZ_TAIPEI = timezone(timedelta(hours=8))

# 研究期間：2024-11-01 ~ 2026-11-30（25 個完整月份）。
# 起點往前多抓一個月，是為了涵蓋 2024 世界棒球 12 強（11/9–11/24）並讓 2026 年 11 月可以做跨年比較。
START_DATE = "2024-11-01"
END_DATE = "2026-11-30"

# 節流預設值：每次請求間隔 delay + U(0, jitter) 秒，單執行緒。
DEFAULT_DELAY = 1.0
DEFAULT_JITTER = 0.5
MAX_RETRIES = 5
TIMEOUT = 20

# 看板清單。aliases：PTT 看板名稱大小寫或拼法不確定時，依序嘗試。
# tier：主流 / 非主流（用於子問題：國際賽期間非主流看板是否短暫高峰）。
BOARDS = [
    {"board": "Baseball",     "aliases": [],              "zh": "棒球（中職）", "sport": "棒球",   "tier": "主流"},
    {"board": "MLB",          "aliases": [],              "zh": "美國職棒",     "sport": "棒球",   "tier": "主流"},
    {"board": "NBA",          "aliases": [],              "zh": "NBA",          "sport": "籃球",   "tier": "主流"},
    {"board": "basketballTW", "aliases": ["BasketballTW"], "zh": "台灣籃球",    "sport": "籃球",   "tier": "主流"},
    {"board": "Soccer",       "aliases": ["soccer"],      "zh": "足球",         "sport": "足球",   "tier": "主流"},
    {"board": "Badminton",    "aliases": ["badminton"],   "zh": "羽球",         "sport": "羽球",   "tier": "非主流"},
    {"board": "Tennis",       "aliases": ["tennis"],      "zh": "網球",         "sport": "網球",   "tier": "非主流"},
    {"board": "Volleyball",   "aliases": ["volleyball"],  "zh": "排球",         "sport": "排球",   "tier": "非主流"},
    {"board": "TableTennis",  "aliases": ["Tabletennis", "Table_Tennis"], "zh": "桌球", "sport": "桌球", "tier": "非主流"},
    {"board": "Golf",         "aliases": ["golf"],        "zh": "高爾夫",       "sport": "高爾夫", "tier": "非主流"},
    {"board": "NFL",          "aliases": [],              "zh": "美式足球",     "sport": "美式足球", "tier": "非主流"},
    {"board": "Olympics_ISG", "aliases": ["Olympics"],    "zh": "奧運",         "sport": "綜合",   "tier": "非主流"},
]


def board_meta(board: str) -> dict:
    for b in BOARDS:
        if b["board"].lower() == board.lower() or board in b["aliases"]:
            return b
    raise KeyError(board)


def to_ts(date_str: str, end_of_day: bool = False) -> int:
    d = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=TZ_TAIPEI)
    if end_of_day:
        d = d + timedelta(days=1) - timedelta(seconds=1)
    return int(d.timestamp())


def ts_to_local(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, TZ_TAIPEI)


def _salt() -> bytes:
    if not SALT_FILE.exists():
        SALT_FILE.write_text(secrets.token_hex(32))
    return bytes.fromhex(SALT_FILE.read_text().strip())


_SALT = None


def pseudonymize(user_id: str) -> str:
    """帳號 ID → 不可逆代號（HMAC-SHA256，鹽值只存本機）。空字串回傳空字串。"""
    global _SALT
    if not user_id or user_id == "-":
        return ""
    if _SALT is None:
        _SALT = _salt()
    return "u" + hmac.new(_SALT, user_id.encode("utf-8"), hashlib.sha256).hexdigest()[:12]
