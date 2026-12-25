"""Per-IP request limits.

Counts live in the database because every serverless instance has its own memory.
"""

import ipaddress
import time
from collections.abc import Callable
from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError

from . import config
from .db import transaction
from .errors import TwiggyError
from .models import RateCount, now
from .security import sha256


def client_ip(request: Request) -> str:
    """Vercel sets x-forwarded-for itself. Anywhere else a caller could fake it, so ignore it."""
    ip = request.client.host if request.client else "unknown"
    if config.ON_VERCEL:
        ip = request.headers.get("x-forwarded-for", ip).split(",")[0].strip()
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if address.version == 6:  # one home or phone usually owns a whole /64
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return ip


def count_request(scope: str, ip: str) -> None:
    """Count one request; raise once this window is full."""
    limit, seconds = config.IP_LIMITS[scope]
    window = int(time.time()) // seconds
    ends = (window + 1) * seconds
    expires = datetime.fromtimestamp(ends, UTC)
    key = sha256(f"{scope}|{ip}|{window}")
    with transaction() as db:
        if not db.get(RateCount, key):
            db.execute(delete(RateCount).where(RateCount.expires_at < now()))
            try:
                with db.begin_nested():
                    db.add(RateCount(key=key, count=0, expires_at=expires))
            except IntegrityError:
                pass  # another request created the row first
        # One conditional UPDATE, so parallel requests cannot slip past the limit together.
        allowed = db.execute(
            update(RateCount)
            .where(RateCount.key == key, RateCount.count < limit)
            .values(count=RateCount.count + 1)
        ).rowcount
    if not allowed:
        minutes = max(1, round((ends - time.time()) / 60))
        wait = f"{minutes} min" if minutes < 90 else f"{round(minutes / 60)} hours"
        raise TwiggyError(
            "RATE_LIMITED", f"Too many requests from your network. Try again in {wait}.", 429
        )


def limit_ip(scope: str) -> Callable[[Request], None]:
    """Route dependency. Runs, and commits, before the route opens its own transaction."""

    def check(request: Request) -> None:
        count_request(scope, client_ip(request))

    return check
