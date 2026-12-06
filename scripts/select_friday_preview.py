"""Select a successful scheduled Friday preview, without falling back to stale runs."""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

TAIPEI = timezone(timedelta(hours=8))


def select(runs, now):
    local = now.astimezone(TAIPEI)
    friday = local.date() - timedelta(days=(local.weekday() - 4) % 7)
    end = friday + timedelta(days=1)
    candidates = []
    for run in runs:
        started = datetime.fromisoformat(run["createdAt"].replace("Z", "+00:00"))
        when = started.astimezone(TAIPEI)
        rid = int(run["databaseId"])
        # Permit Friday's evening run to start until Saturday 06:00 if delayed.
        if rid > 0 and ((when.date() == friday and when.hour >= 18)
                        or (when.date() == end and when.hour < 6)):
            candidates.append((started, rid))
    if not candidates:
        raise ValueError("No successful scheduled Friday preview from this week; not using older plans")
    return max(candidates)[1]


if __name__ == "__main__":
    try:
        print(select(json.loads(Path(sys.argv[1]).read_text()), datetime.now(TAIPEI)))
    except (OSError, ValueError, KeyError, IndexError) as exc:
        raise SystemExit(str(exc)) from exc
