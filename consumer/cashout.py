"""Pattern 3: Detect test-then-cash-out fraud."""

import time

from card_testing import TINY_AMOUNT

CASHOUT_AMOUNT = 500.00
CASHOUT_CATEGORIES = {"electronics", "gift_card"}
PROBE_WINDOW_MS = 15 * 60 * 1000
HOLD_SECONDS = 5

pending_cashouts = {}

dirty_cards = set()

def is_cashout(swipe):
    """Check whether a swipe qualifies as a cash-out."""
    return (
        swipe["amount"] >= CASHOUT_AMOUNT
        and swipe.get("category") in CASHOUT_CATEGORIES
    )

def find_probes(r, card_id, cashout_ms):
    """Find tiny purchases preceding a cash-out."""
    key = f"tiny:{card_id}"

    probes = r.zrangebyscore(
        key,
        cashout_ms - PROBE_WINDOW_MS,
        f"({cashout_ms}",
        withscores=True
    )

    return probes

def store_cashouts(r, swipes):
    """Store potential cash-outs and track new probes."""

    for s in swipes:
        card_id = s["card_id"]

        if s["amount"] < TINY_AMOUNT:
            dirty_cards.add(card_id)

        if not is_cashout(s):
            continue

        txn_id = s["txn_id"]

        pending_cashouts[txn_id] = {
            "card_id": card_id,
            "txn_id": txn_id,
            "ms": s["ms"],
            "ready_at": time.monotonic() + HOLD_SECONDS,
            "checked": False
        }

def evaluate_cashouts(r, force=False):
    """Evaluate new or updated cash-out candidates."""
    suspects = []
    now = time.monotonic()

    for txn_id, s in list(pending_cashouts.items()):

        if not force:
            if now < s["ready_at"]:
                continue

            if s["checked"] and s["card_id"] not in dirty_cards:
                continue

        probes = find_probes(
            r,
            s["card_id"],
            s["ms"]
        )

        s["checked"] = True

        if 1 <= len(probes) <= 2:
            suspects.append({
                "card_id": s["card_id"],
                "txn_ids": [txn_id],
                "ms": s["ms"]
            })

            del pending_cashouts[txn_id]

        elif len(probes) >= 3 or force:
            del pending_cashouts[txn_id]

    dirty_cards.clear()

    return suspects