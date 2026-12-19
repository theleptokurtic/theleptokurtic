"""On-disk catalog: one JSON file per card, plus a rejection log so papers are never re-triaged.

catalog/
  cards/<id>.json          accepted + review cards (the published catalog)
  rejected.jsonl           one line per rejected paper: key, title, reasons, date
  external/oxfordstrat.json  practitioner reviews
Files are diff-friendly (sorted keys, indent 2) so every weekly update is a readable commit.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from leptokurtic import extract as extract_mod
from leptokurtic.schema import Decision, RawPaper, StrategyCard, slugify
from leptokurtic.score import score
from leptokurtic.triage import triage


class Catalog:
    def __init__(self, root: str | Path = "catalog"):
        self.root = Path(root)
        self.cards_dir = self.root / "cards"
        self.cards_dir.mkdir(parents=True, exist_ok=True)
        self.rejected_path = self.root / "rejected.jsonl"
        self._cards: dict[str, StrategyCard] = {}
        self._rejected: set[str] = set()
        self._load()

    # ------------------------------------------------------------------ io
    def _load(self) -> None:
        for f in sorted(self.cards_dir.glob("*.json")):
            c = StrategyCard.model_validate_json(f.read_text(encoding="utf-8"))
            self._cards[c.key] = c
        if self.rejected_path.exists():
            for line in self.rejected_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self._rejected.add(json.loads(line)["key"])

    def save_card(self, c: StrategyCard) -> None:
        """Write one card. Abstracts are stored only when their licence allows republishing (arXiv, CC0):
        the repository is public, so publisher abstracts from OpenAlex stay in memory for triage only."""
        d = c.model_dump(mode="json")
        if c.paper.abstract_license != "CC0":
            d["paper"]["abstract"] = ""
        path = self.cards_dir / f"{c.id}.json"
        path.write_text(json.dumps(d, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    def log_rejection(self, p: RawPaper, reasons: list[str]) -> None:
        rec = {"key": p.key, "title": p.title, "source": p.source.value, "source_id": p.source_id,
               "reasons": reasons, "date": date.today().isoformat()}
        with self.rejected_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self._rejected.add(p.key)

    # ------------------------------------------------------------------ api
    @property
    def cards(self) -> list[StrategyCard]:
        return sorted(self._cards.values(), key=lambda c: (-c.score.total, c.paper.title))

    def known(self, key: str) -> bool:
        return key in self._cards or key in self._rejected

    def _unique_id(self, p: RawPaper) -> str:
        base = slugify(p.title)
        ids = {c.id for c in self._cards.values()}
        if base not in ids:
            return base
        suffix = (p.published.year if p.published else p.source_id)
        return f"{base}-{suffix}"

    def ingest(self, p: RawPaper, today: date | None = None) -> tuple[str, StrategyCard | None]:
        """Run triage -> extract -> score for one paper. Returns (outcome, card)."""
        today = today or date.today()
        if p.key in self._rejected:
            return "skipped_rejected", None
        existing = self._cards.get(p.key)
        t = triage(p)
        if t.decision == Decision.REJECT:
            if existing is None:
                self.log_rejection(p, t.reasons)
            return "rejected", None
        x = extract_mod.extract(p)
        s = score(p, x, t)
        card = StrategyCard(
            id=existing.id if existing else self._unique_id(p),
            key=p.key, paper=p, triage=t, extraction=x, score=s,
            first_seen=existing.first_seen if existing else today,
            last_updated=today,
            replication=existing.replication if existing else None,
            fulltext=existing.fulltext if existing else None,
            verification=existing.verification if existing else None,
        )
        if existing and existing.fulltext:            # keep the richer full-text extraction
            card.extraction, card.score = existing.extraction, score(p, existing.extraction, t)
        self._cards[p.key] = card
        self.save_card(card)
        return ("updated" if existing else "added"), card

    def rescore_all(self) -> int:
        """Recompute scores after a rubric change, without re-downloading anything."""
        n = 0
        for c in list(self._cards.values()):
            if c.paper.abstract:                 # without the abstract, keep the triage made when it was read
                c.triage = triage(c.paper)
            c.score = score(c.paper, c.extraction, c.triage)
            self.save_card(c)
            n += 1
        return n

    def retriage_all(self) -> dict[str, int]:
        """Re-apply the scope rules to every card that still has its text. Cards that are now out of scope
        are removed from the catalog and logged in rejected.jsonl with the new reason."""
        counts = {"kept": 0, "removed": 0, "unchanged_no_text": 0}
        for key, c in list(self._cards.items()):
            if not c.paper.abstract:
                counts["unchanged_no_text"] += 1
                continue
            t = triage(c.paper)
            if t.decision == Decision.REJECT:
                (self.cards_dir / f"{c.id}.json").unlink(missing_ok=True)
                del self._cards[key]
                self.log_rejection(c.paper, ["re-triaged: " + r for r in t.reasons])
                counts["removed"] += 1
                continue
            c.triage, c.score = t, score(c.paper, c.extraction, t)
            self.save_card(c)
            counts["kept"] += 1
        return counts
