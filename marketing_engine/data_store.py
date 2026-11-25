# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""In-memory historical data store: loads the CSVs once, answers the stats questions
the agents ground their prompts in. Pure Python, synchronous, no database."""

from __future__ import annotations

import csv
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


class DataStore:
    def __init__(self, data_dir: Path = DATA_DIR):
        with open(data_dir / "campaigns.csv", newline="") as f:
            self.campaigns = list(csv.DictReader(f))
        with open(data_dir / "campaign_channels.csv", newline="") as f:
            self.channels = list(csv.DictReader(f))
        self._by_campaign = defaultdict(list)
        for row in self.channels:
            self._by_campaign[row["campaign_id"]].append(row)

    # ---- aggregates the agents are grounded in -----------------------------------

    def category_stats(self, category: str) -> dict:
        rows = [c for c in self.campaigns if c["product_category"] == category]
        if not rows:
            rows = self.campaigns  # unknown category: fall back to global stats
        n = len(rows)
        return {
            "campaigns": n,
            "avg_roas": round(sum(float(r["roas"]) for r in rows) / n, 2),
            "avg_ctr": round(sum(float(r["ctr"]) for r in rows) / n, 4),
            "avg_budget": round(sum(float(r["total_budget"]) for r in rows) / n, 0),
        }

    def segment_performance(self, category: str) -> list[dict]:
        """ROAS/CTR by audience age group within a category, best first."""
        buckets: dict[str, list] = defaultdict(list)
        for c in self.campaigns:
            if c["product_category"] == category:
                buckets[c["audience_age_group"]].append(c)
        out = []
        for age, rows in buckets.items():
            out.append({
                "age_group": age,
                "campaigns": len(rows),
                "avg_roas": round(sum(float(r["roas"]) for r in rows) / len(rows), 2),
                "avg_ctr": round(sum(float(r["ctr"]) for r in rows) / len(rows), 4),
            })
        return sorted(out, key=lambda s: -s["avg_roas"])

    def channel_performance(self, category: str, age_group: str | None = None) -> list[dict]:
        """Per-channel historical performance for a category (optionally an age group)."""
        wanted = {
            c["campaign_id"]
            for c in self.campaigns
            if c["product_category"] == category
            and (age_group is None or c["audience_age_group"] == age_group)
        }
        buckets: dict[str, list] = defaultdict(list)
        for row in self.channels:
            if row["campaign_id"] in wanted:
                buckets[row["channel"]].append(row)
        out = []
        for ch, rows in buckets.items():
            out.append({
                "channel": ch,
                "observations": len(rows),
                "avg_roas": round(sum(float(r["roas"]) for r in rows) / len(rows), 2),
                "avg_ctr": round(sum(float(r["ctr"]) for r in rows) / len(rows), 4),
                "avg_quality": round(sum(float(r["quality_score"]) for r in rows) / len(rows), 1),
            })
        return sorted(out, key=lambda s: -s["avg_roas"])


@lru_cache(maxsize=1)
def store() -> DataStore:
    return DataStore()
