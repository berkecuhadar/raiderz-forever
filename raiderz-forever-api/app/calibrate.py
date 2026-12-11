"""Calibrate score targets from the database.

    python -m app.calibrate            # print what would change
    python -m app.calibrate --apply    # store it; the server re-scores on next start,
                                       # or call POST /api/forever/admin/rescore

See app/calibration.py for how the numbers are derived.
"""

import argparse
import asyncio
import json

from dotenv import load_dotenv

load_dotenv()

from app import score_service as ss  # noqa: E402
from app.calibration import (  # noqa: E402
    MIN_SAMPLES,
    PERCENTILE,
    PRIOR_STRENGTH,
    compute_calibration,
    load_rows,
    save_calibration,
)
from app.db import close_db_client, ensure_schema, get_db_client  # noqa: E402


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--percentile", type=float, default=PERCENTILE)
    parser.add_argument("--min-level", type=int, default=60)
    parser.add_argument("--min-samples", type=int, default=MIN_SAMPLES)
    parser.add_argument("--prior-strength", type=int, default=PRIOR_STRENGTH)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    db = get_db_client()
    await ensure_schema(db)
    calibration = compute_calibration(
        await load_rows(db, args.min_level),
        min_level=args.min_level,
        pct=args.percentile,
        k=args.prior_strength,
        min_samples=args.min_samples,
    )
    print(json.dumps(calibration, indent=2, ensure_ascii=False))
    if args.apply:
        await save_calibration(db, calibration)
        ss.set_calibration(calibration)
        print("\nSaved. Restart the API (or POST /api/forever/admin/rescore) to re-score.")
    await close_db_client()


if __name__ == "__main__":
    asyncio.run(main())
