"""Pattern 2: Detect card testing using a sliding time window."""

TINY_AMOUNT = 2.00
MIN_SWIPES = 5
WINDOW_MS = 10 * 60 * 1000
HISTORY_MS = 12 * 60 * 60 * 1000
KEY_TTL = 30 * 60
SUPPRESS_MS = 10 * 60 * 1000

def find_windows(history):
    """Find windows containing at least five tiny swipes."""
    windows = []
    left = 0

    for right in range(len(history)):
        # Remove swipes outside the 10-minute window
        while history[right][1] - history[left][1] > WINDOW_MS:
            left += 1

        # Check whether enough swipes remain
        if right - left + 1 >= MIN_SWIPES:
            windows.append(history[left:right + 1])

    return windows

def detect_card_testing(r, swipes):
    """Store tiny swipes and identify qualifying windows."""
    tiny_swipes = [
        s for s in swipes if s["amount"] < TINY_AMOUNT
    ]

    if not tiny_swipes:
        return []

    affected_cards = set()

    # Store tiny swipes in Redis
    pipe = r.pipeline(transaction=False)

    for s in tiny_swipes:
        card_id = s["card_id"]
        key = f"tiny:{card_id}"

        pipe.zadd(key, {s["txn_id"]: s["ms"]})
        pipe.expire(key, KEY_TTL)

        affected_cards.add(card_id)

    pipe.execute()

    # Retrieve each affected card's transaction history
    suspects = []

    for card_id in affected_cards:
        key = f"tiny:{card_id}"

        history = r.zrange(key, 0, -1, withscores=True)

        if not history:
            continue

        # Trim history relative to the newest event time
        newest_ms = history[-1][1]
        cutoff = newest_ms - HISTORY_MS

        r.zremrangebyscore(key, "-inf", f"({cutoff}")

        history = [
            (txn_id, int(ms))
            for txn_id, ms in history
            if ms >= cutoff
        ]

        for window in find_windows(history):
            suspects.append({
                "card_id": card_id,
                "txn_ids": [txn_id for txn_id, ms in window],
                "ms": window[MIN_SWIPES - 1][1]
            })

    return suspects

def suppress_duplicates(r, suspects):
    """Return only card-testing incidents not already reported."""
    accepted = []

    suspects.sort(key=lambda s: s["ms"])

    for s in suspects:
        key = f"testing_alerts:{s['card_id']}"

        count = r.zcount(
            key,
            s["ms"] - SUPPRESS_MS,
            s["ms"] + SUPPRESS_MS
        )

        if count > 0:
            continue

        r.zadd(key, {s["txn_ids"][4]: s["ms"]})
        r.expire(key, KEY_TTL)

        accepted.append(s)

    return accepted