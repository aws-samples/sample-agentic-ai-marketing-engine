# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Generate the synthetic historical campaign dataset (deterministic, no LLM).

Two tables (campaigns.csv / campaign_channels.csv), trimmed to the columns the
agents actually reason over. Seeded RNG so every regeneration is identical --
runs stay reproducible.

The category/affinity tables and per-campaign math live in
marketing_engine/custom_topic.py (shared with Nova 2 Lite custom-topic synthesis)
so preset history and synthesized custom-topic history behave identically.

Usage: python scripts/generate_data.py  (writes into data/)
"""

from __future__ import annotations

import csv
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from marketing_engine.custom_topic import (  # noqa: E402
    AGE_GROUPS,
    CATEGORIES,
    CHANNEL_AGE_AFFINITY,
    CHANNELS,
    OBJECTIVES,
    REGIONS,
    build_campaign_rows,
)

SEED = 350
OUT = Path(__file__).resolve().parent.parent / "data"


def main() -> None:
    rng = random.Random(SEED)
    OUT.mkdir(parents=True, exist_ok=True)

    campaigns, channel_rows = [], []
    for i in range(1, 1001):
        # RNG draw order is a compatibility contract: keep it exactly as shipped
        # so regeneration reproduces the committed CSVs byte-for-byte.
        category = rng.choice(list(CATEGORIES))
        objective = rng.choice(OBJECTIVES)
        age = rng.choice(AGE_GROUPS)
        region = rng.choice(REGIONS)
        budget = rng.choice([10, 25, 50, 75, 100, 150, 250, 500]) * 1000
        duration = rng.choice([14, 28, 56, 84])
        picked = rng.sample(CHANNELS, rng.randint(2, 5))
        campaign, rows = build_campaign_rows(
            rng, f"CMP-{i:04d}", category, CATEGORIES[category],
            picked=picked, age=age, region=region, objective=objective,
            budget=budget, duration=duration,
            affinity=lambda ch, age: CHANNEL_AGE_AFFINITY[ch][age],
        )
        campaigns.append(campaign)
        channel_rows.extend(rows)

    with open(OUT / "campaigns.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(campaigns[0]))
        w.writeheader(); w.writerows(campaigns)
    with open(OUT / "campaign_channels.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(channel_rows[0]))
        w.writeheader(); w.writerows(channel_rows)
    print(f"wrote {len(campaigns)} campaigns, {len(channel_rows)} channel rows -> {OUT}")


if __name__ == "__main__":
    main()
