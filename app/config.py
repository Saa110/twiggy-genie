"""Every tunable number and secret lives here. Secrets come only from the environment."""

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Read KEY=value lines for local runs. Real environment variables win."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and not key.strip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load_dotenv()


def database_url() -> str:
    url = os.getenv("DATABASE_URL") or f"sqlite:///{ROOT / 'twiggy.db'}"
    # Neon hands out postgres:// or postgresql://; SQLAlchemy needs the driver name.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


@dataclass(frozen=True)
class Rules:
    """Business rules from doc/requirements.md."""

    delivery_base: int = 10  # rupees
    delivery_per_km: int = 3  # rupees
    free_delivery_above: int = 250  # dish subtotal; strictly above
    high_value_above: int = 2000  # order total; strictly above
    rider_kmph: float = 25.0
    confirmation_minutes: int = 10
    max_quantity: int = 50


RULES = Rules()

# Seconds after placing at which each status begins (sped up for the demo).
ORDER_TIMELINE = (
    ("PLACED", 0),
    ("ACCEPTED", 20),
    ("PREPARING", 50),
    ("OUT_FOR_DELIVERY", 130),
    ("DELIVERED", 240),
)

MODEL = os.getenv("GENIE_MODEL", "claude-haiku-5-5")
EFFORT = os.getenv("GENIE_EFFORT", "medium")
# Dollars per million tokens: input, output, cache write (5 min), cache read.
# These are the rates for prompts up to 100K tokens; the agent never sends more.
MODEL_PRICES = {
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01),
    "claude-sonnet-5-6": (2.00, 10.00, 2.50, 0.10),
}

# Hard stop on total LLM spend, enforced in app/spend.py. The environment can only lower it.
LLM_SPEND_CAP_USD = min(20.0, float(os.getenv("LLM_SPEND_CAP_USD", "20")))
# One busy day cannot use up the whole budget.
LLM_DAILY_CAP_USD = min(LLM_SPEND_CAP_USD, float(os.getenv("LLM_DAILY_CAP_USD", "3")))
MESSAGES_PER_USER_PER_DAY = int(os.getenv("MESSAGES_PER_USER_PER_DAY", "60"))

# Per IP address: how many requests in how many seconds. Many people can share one address
# (an office, a college), so these are loose. /mcp and /api/eval/token are not limited here.
IP_LIMITS = {
    "login": (20, 15 * 60),
    "signup": (20, 60 * 60),
    "chat": (int(os.getenv("CHAT_PER_IP_PER_DAY", "300")), 24 * 60 * 60),
}

ON_VERCEL = bool(os.getenv("VERCEL"))
SECURE_COOKIES = ON_VERCEL
