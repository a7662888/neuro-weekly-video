"""Select a successful scheduled Friday preview, without falling back to stale runs."""
import json
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

TAIPEI = timezone(timedelta(hours=8))


def select(runs, now):
    local = now.astimezone(TAIPEI)
    friday = local.date() - timedelta(days=(local.weekday() - 4) % 7)
    window_start = datetime.combine(friday, time(18), TAIPEI)
    candidates = []
    for run in runs:
        started = datetime.fromisoformat(run["createdAt"].replace("Z", "+00:00"))
        when = started.astimezone(TAIPEI)
        rid = int(run["databaseId"])
        # GitHub schedules can start many hours late, so accept this week's
        # Friday-evening preview for up to 72 hours after it actually starts,
        # while still refusing previews from earlier weeks.
        if rid > 0 and window_start <= when <= local \
                and (local - when) <= timedelta(hours=72):
            candidates.append((started, rid))
    if not candidates:
        raise ValueError("No successful scheduled Friday preview from this week; not using older plans")
    return max(candidates)[1]


if __name__ == "__main__":
    try:
        print(select(json.loads(Path(sys.argv[1]).read_text()), datetime.now(TAIPEI)))
    except (OSError, ValueError, KeyError, IndexError) as exc:
        raise SystemExit(str(exc)) from exc
