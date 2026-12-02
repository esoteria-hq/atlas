"""Make the run's user an invited guest whose free week started `--days-ago` days ago, as the
builder's `atlas guest-week` would, so Atlas's day 2 (or day 6) ask comes at its next pass; with
`--said`, print what the builder would read back as the user's feedback instead
(`guest_feedback.said`). Run with the run's `ATLAS_HOME` (in the Linux container, through
`infra/verify-linux/verify exec`)."""

import argparse
import time
from contextlib import closing

from atlas.store import guest_feedback
from atlas.store.db import connect


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days-ago", type=float, default=2.0)
    parser.add_argument("--said", action="store_true")
    args = parser.parse_args()
    with closing(connect()) as database:
        if args.said:
            for each in guest_feedback.said(database):
                print(f"{each.kind}: {each.words}")
            print(f"asks: {sorted(guest_feedback.asks(database))}")
            return
        started = time.time() - args.days_ago * 86_400
        guest_feedback.set_week(database, started_at=started, paid_at=None)
        database.commit()
        print(f"guest week started {args.days_ago} days ago")


if __name__ == "__main__":
    main()
