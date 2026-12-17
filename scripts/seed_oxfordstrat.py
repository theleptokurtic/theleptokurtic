"""Offline seed of catalog/external/oxfordstrat.json from saved fixtures (used when the live site
is unreachable). The weekly GitHub Action replaces this with `lepto reviews`, which fetches
every review page."""
import json
from datetime import date
from pathlib import Path

from leptokurtic.external import oxfordstrat as ox

root = Path(__file__).resolve().parents[1]
fx = root / "tests/fixtures"
reviews = ox.parse_resources((fx / "oxfordstrat_resources_2026-12-16.html").read_text(encoding="utf-8"))
for i, r in enumerate(reviews):
    slug = r.url.rstrip("/").rsplit("/", 1)[-1]
    f = fx / f"oxfordstrat_detail_{slug}.html"
    if f.exists():
        reviews[i] = ox.parse_detail(f.read_text(encoding="utf-8"), r)
        reviews[i].last_checked = date(2026, 12, 16)
out = root / "catalog/external/oxfordstrat.json"
out.parent.mkdir(parents=True, exist_ok=True)
ranked = ox.rank(reviews)
out.write_text(json.dumps([r.model_dump(mode="json") for r in ranked], indent=2, ensure_ascii=False) + "\n",
               encoding="utf-8")
print(len(ranked), "reviews ->", out)
