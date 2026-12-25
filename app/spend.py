"""Hard cap on LLM spend.

Before each model call the worst-case cost is reserved with one conditional UPDATE, so
parallel requests can never pass the cap together. After the call the reservation is
replaced by the real cost. If a call dies half way its reservation stays, which errs on
the side of spending less.
"""

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from . import config
from .db import transaction
from .errors import TwiggyError
from .models import LLMSpend, now

TOTAL_ROW = 1


def _today() -> int:
    return int(now().strftime("%Y%m%d"))


def cost_usd(model: str, usage) -> float:
    """Unknown models raise KeyError on purpose: no price means no cap."""
    price_in, price_out, price_write, price_read = config.MODEL_PRICES[model]
    return (
        usage.input_tokens * price_in
        + usage.output_tokens * price_out
        + (usage.cache_creation_input_tokens or 0) * price_write
        + (usage.cache_read_input_tokens or 0) * price_read
    ) / 1_000_000


def worst_case_usd(model: str, prompt_chars: int, max_tokens: int) -> float:
    _, price_out, price_write, _ = config.MODEL_PRICES[model]
    return (prompt_chars / 2 * price_write + max_tokens * price_out) / 1_000_000


def _add(db, row_id: int, amount: float, cap: float | None = None) -> bool:
    if not db.get(LLMSpend, row_id):
        try:
            with db.begin_nested():
                db.add(LLMSpend(id=row_id, usd=0.0))
        except IntegrityError:
            pass  # another request created the row first
    query = update(LLMSpend).where(LLMSpend.id == row_id)
    if cap is not None:
        query = query.where(LLMSpend.usd + amount <= cap)
    return db.execute(query.values(usd=LLMSpend.usd + amount)).rowcount == 1


def reserve(amount: float) -> int:
    """Return the day the money was reserved on, to pass to settle()."""
    day = _today()
    with transaction() as db:
        for row, cap in ((TOTAL_ROW, config.LLM_SPEND_CAP_USD), (day, config.LLM_DAILY_CAP_USD)):
            if not _add(db, row, amount, cap):
                raise TwiggyError(
                    "SPEND_CAP_REACHED",
                    "Genie has reached its spending limit. The MCP server still works.",
                    503,
                )
    return day


def settle(day: int, reserved: float, actual: float) -> None:
    with transaction() as db:
        for row in (TOTAL_ROW, day):
            _add(db, row, actual - reserved)
