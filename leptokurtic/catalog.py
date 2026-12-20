"""On-disk catalog: one JSON file per card, plus a rejection log so papers are never re-triaged.

catalog/
  cards/<id>.json          accepted + review cards (the published catalog)
  rejected.jsonl           one line per rejected paper: key, title, reasons, date
  merged.json              {removed card id: kept card id} for duplicates merged into one card
  metrics/                 daily.csv (one row per day) and events-YYYY-MM.csv (one row per action on a paper)
  external/oxfordstrat.json  practitioner reviews
Files are diff-friendly (sorted keys, indent 2) so every weekly update is a readable commit.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from leptokurtic import extract as extract_mod
from leptokurtic import metrics
from leptokurtic.schema import Decision, RawPaper, StrategyCard, normalize_title, slugify
from leptokurtic.score import score
from leptokurtic.triage import NOT_FINANCE, finance_subject, title_scope, triage


class Catalog:
    def __init__(self, root: str | Path = "catalog"):
        self.root = Path(root)
        self.cards_dir = self.root / "cards"
        self.cards_dir.mkdir(parents=True, exist_ok=True)
        self.rejected_path = self.root / "rejected.jsonl"
        self.merged_path = self.root / "merged.json"
        self._cards: dict[str, StrategyCard] = {}
        self._rejected: set[str] = set()
        self._alias: dict[str, str] = {}          # alias key -> card key
        self._by_title: dict[str, str] = {}       # normalized title -> card key
        self._load()

    # ------------------------------------------------------------------ io
    def _load(self) -> None:
        for f in sorted(self.cards_dir.glob("*.json")):
            c = StrategyCard.model_validate_json(f.read_text(encoding="utf-8"))
            self._index(c)
        if self.rejected_path.exists():
            for line in self.rejected_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self._rejected.add(json.loads(line)["key"])

    def _index(self, c: StrategyCard) -> None:
        self._cards[c.key] = c
        for a in c.aliases:
            self._alias[a] = c.key
        self._by_title.setdefault(normalize_title(c.paper.title), c.key)

    def event(self, event: str, card: StrategyCard | None = None, **detail) -> None:
        """One row in this month's activity log (see leptokurtic.metrics)."""
        metrics.log_event(self.root, event, card, **detail)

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
        metrics.log_event(self.root, "rejected", None, key=p.key, title=p.title, source=p.source.value,
                          detail="; ".join(reasons))
        with self.rejected_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self._rejected.add(p.key)

    # ------------------------------------------------------------------ api
    @property
    def cards(self) -> list[StrategyCard]:
        return sorted(self._cards.values(), key=lambda c: (-c.score.total, c.paper.title))

    def known(self, key: str) -> bool:
        return key in self._cards or key in self._rejected or key in self._alias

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
        existing = self._cards.get(p.key) or self._cards.get(self._alias.get(p.key, ""))
        twin_key = self._by_title.get(normalize_title(p.title))
        if existing is None and twin_key and twin_key in self._cards:
            # Same paper seen before under another key (arXiv preprint vs journal DOI): merge, don't duplicate.
            twin = self._cards[twin_key]
            self._absorb(twin, p, p.key)
            self._alias[p.key] = twin.key            # remember the other key, so it is never re-ingested
            self.save_card(twin)
            self.event("duplicate_merged", twin, key=p.key, source=p.source.value,
                       detail=f"same title as {twin.id}; kept one card")
            return "duplicate", twin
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
        if existing:
            card.key, card.aliases = existing.key, existing.aliases
        self._index(card)
        self.save_card(card)
        if not existing:
            self.event("added", card, detail="; ".join(t.reasons))
        return ("updated" if existing else "added"), card

    @staticmethod
    def _absorb(keep: StrategyCard, other: RawPaper, other_key: str) -> None:
        """Copy what the other version adds (journal, DOI, PDF link, citations) into the kept card."""
        kp = keep.paper
        if other_key != keep.key and other_key not in keep.aliases:
            keep.aliases.append(other_key)
        if not kp.doi and other.doi:
            kp.doi = other.doi
        if other.venue and other.venue_type == "journal" and not kp.journal_ref:
            kp.journal_ref = other.venue + (f" ({other.published.year})" if other.published else "")
        if not kp.pdf_url and other.pdf_url:
            kp.pdf_url = other.pdf_url
        if other.cited_by and (kp.cited_by or 0) < other.cited_by:
            kp.cited_by = other.cited_by
        for v in other.venue_lists:
            if v not in kp.venue_lists:
                kp.venue_lists.append(v)

    def merge_duplicates(self, notebooks_dir: str | Path | None = "notebooks") -> list[tuple[str, str]]:
        """Merge cards that are the same paper (same normalized title). Keeps the card with the most work on it
        (verdict, full text, verification, coverage, stored abstract), records removed->kept ids in merged.json
        so old links redirect, and returns the (removed, kept) pairs."""
        groups: dict[str, list[StrategyCard]] = {}
        for c in self._cards.values():
            groups.setdefault(normalize_title(c.paper.title), []).append(c)
        merged = json.loads(self.merged_path.read_text(encoding="utf-8")) if self.merged_path.exists() else {}
        pairs = []
        for cards in groups.values():
            if len(cards) < 2:
                continue
            # Keep the card with work attached, else the one whose abstract we may store (arXiv, CC0: it can be
            # re-checked later), else the clean web address (no "-2026" suffix), else the oldest.
            cards.sort(key=lambda c: (c.replication is not None, c.fulltext is not None, c.verification is not None
                                      and bool(c.verification.get("status")), bool(c.paper.abstract),
                                      not re.search(r"-\d{4}$", c.id), -c.first_seen.toordinal()), reverse=True)
            keep, rest = cards[0], cards[1:]
            best = max(cards, key=lambda c: c.score.coverage)
            if best is not keep and best.score.coverage > keep.score.coverage and not keep.fulltext:
                # the other version's text yielded more facts: carry them over and rescore
                keep.extraction = best.extraction
                keep.score = score(keep.paper, keep.extraction, keep.triage)
            for other in rest:
                self._absorb(keep, other.paper, other.key)
                for a in other.aliases:
                    if a not in keep.aliases and a != keep.key:
                        keep.aliases.append(a)
                keep.first_seen = min(keep.first_seen, other.first_seen)
                (self.cards_dir / f"{other.id}.json").unlink(missing_ok=True)
                if notebooks_dir:
                    (Path(notebooks_dir) / f"{other.id}.ipynb").unlink(missing_ok=True)
                del self._cards[other.key]
                merged[other.id] = keep.id
                pairs.append((other.id, keep.id))
                self.event("duplicate_merged", keep, key=other.key, detail=f"{other.id} merged into {keep.id}")
            for a in keep.aliases:
                self._alias[a] = keep.key
            self.save_card(keep)
        # a kept card may itself have been merged earlier: resolve chains
        for k, v in list(merged.items()):
            while v in merged:
                v = merged[v]
            merged[k] = v
        if merged:
            self.merged_path.write_text(json.dumps(merged, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return pairs

    def rescore_all(self) -> int:
        """Recompute scores after a rubric change, without re-downloading anything."""
        n = 0
        for c in list(self._cards.values()):
            if c.paper.abstract:                 # without the abstract, keep the triage made when it was read
                c.triage = triage(c.paper)
            old = metrics.display_grade(c.score.grade, c.score.coverage)
            c.score = score(c.paper, c.extraction, c.triage)
            self.save_card(c)
            new = metrics.display_grade(c.score.grade, c.score.coverage)
            if new != old:
                self.event("grade_changed", c, detail=f"{old}→{new} after rescore")
            n += 1
        return n

    def retriage_all(self) -> dict[str, int]:
        """Re-apply the scope rules to every card that still has its text. Cards that are now out of scope
        are removed from the catalog and logged in rejected.jsonl with the new reason."""
        counts = {"kept": 0, "removed": 0, "unchanged_no_text": 0}
        for key, c in list(self._cards.items()):
            is_found = any(r.startswith("foundations") for r in c.triage.reasons)
            if not c.paper.abstract and not is_found and not finance_subject(c.paper):
                t = c.triage.model_copy(update={"decision": Decision.REJECT, "reasons": [NOT_FINANCE]})
            elif not c.paper.abstract:
                # abstract not stored (licence): apply the title-only rules to the triage made when it was read
                hit = title_scope(c.paper.title, c.triage.region, c.triage.decision)
                if hit is None or hit[0] == c.triage.decision:
                    counts["unchanged_no_text"] += 1
                    continue
                t = c.triage.model_copy(update={"decision": hit[0], "reasons": [hit[1]] + c.triage.reasons})
            else:
                t = triage(c.paper)
            if t.decision == Decision.REJECT:
                self.event("removed_out_of_scope", c, detail="; ".join(t.reasons))
                (self.cards_dir / f"{c.id}.json").unlink(missing_ok=True)
                del self._cards[key]
                self.log_rejection(c.paper, ["re-triaged: " + r for r in t.reasons])
                counts["removed"] += 1
                continue
            if t.decision != c.triage.decision:
                counts["moved_to_" + t.decision.value] = counts.get("moved_to_" + t.decision.value, 0) + 1
            c.triage, c.score = t, score(c.paper, c.extraction, t)
            self.save_card(c)
            counts["kept"] += 1
        return counts
