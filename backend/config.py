from datetime import datetime
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("SAIG28_DATA_DIR", ROOT / "data")).absolute()
SEED = ROOT / "data" / "seed"
ORDER26 = ROOT.parent / "order-26-event-planner"
VENUES = ORDER26 / "deliverables" / "venues"
PORT = 8728
LAN_ENABLED = os.getenv("SAIG28_LAN") == "1"
WATERMARK = "仅供项目内部施工验收使用 · 严禁外传"
SERVICE = "saig28-site-checkin"
VERSION = "1.0.0"
MAX_BYTES = 15 * 1024 * 1024
STATUS = {"pending": "缺项·未打卡", "missing": "缺项", "passed": "已完成",
          "mismatch": "与效果图不符", "rectifying": "待整改"}


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def database():
    return DATA / "runtime" / "sitecheckin.db"
