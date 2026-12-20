"""Typed records that flow through the pipeline.

RawPaper     -- what a discovery source returns (metadata + abstract), source-faithful.
TriageResult -- in/out of scope decision with human-readable reasons.
Extraction   -- structured facts pulled from the text, each with provenance.
Score        -- deterministic credibility score with a per-component breakdown.
StrategyCard -- the published catalog entry (one JSON file per paper).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from enum import Enum

from pydantic import BaseModel, Field


class Source(str, Enum):
    ARXIV = "arxiv"
    OPENALEX = "openalex"
    MANUAL = "manual"


class AssetClass(str, Enum):
    EQUITIES = "equities"
    ETFS = "etfs"
    FUTURES = "futures"
    OPTIONS = "options"          # recognised so it can be routed to "deferred", not published in v0.1
    FX = "fx"
    CRYPTO = "crypto"
    FIXED_INCOME = "fixed_income"


class Region(str, Enum):
    US = "us"
    US_AND_INTL = "us_and_intl"
    NON_US = "non_us"
    UNKNOWN = "unknown"


class Decision(str, Enum):
    ACCEPT = "accept"
    REVIEW = "review"      # relevant but scope is ambiguous; published with a flag
    REJECT = "reject"


class RawPaper(BaseModel):
    """Source-faithful metadata. Nothing here is model-generated."""

    source: Source
    source_id: str                         # arXiv id ("2103.02016v3") or OpenAlex work id ("W2972940529")
    title: str
    abstract: str = ""
    authors: list[str] = Field(default_factory=list)
    published: date | None = None
    doi: str | None = None
    url: str | None = None
    pdf_url: str | None = None
    venue: str | None = None               # journal name, or None for preprints
    venue_type: str | None = None          # "journal", "repository", "conference", ...
    venue_lists: list[str] = Field(default_factory=list)   # e.g. ["abdc-a", "fnege-3"] from OpenAlex
    journal_ref: str | None = None         # arXiv journal_ref (signals later peer review)
    categories: list[str] = Field(default_factory=list)    # arXiv categories
    comment: str | None = None             # arXiv comment (often holds code links)
    cited_by: int | None = None
    abstract_license: str | None = None    # "CC0" for arXiv metadata; None = do not republish verbatim

    @property
    def key(self) -> str:
        """Stable dedup key: DOI if known, else arXiv id without version, else normalized title."""
        if self.doi:
            return "doi:" + normalize_doi(self.doi)
        if self.source == Source.ARXIV:
            return "arxiv:" + re.sub(r"v\d+$", "", self.source_id)
        return "title:" + normalize_title(self.title)


class TriageResult(BaseModel):
    decision: Decision
    relevance: float = Field(ge=0, le=1)
    asset_classes: list[AssetClass] = Field(default_factory=list)
    region: Region = Region.UNKNOWN
    reasons: list[str] = Field(default_factory=list)


class Evidence(BaseModel):
    """A value plus the exact snippet it came from, so every number on the site is checkable."""

    value: bool | int | float | str | None = None
    snippet: str | None = None
    method: str = "heuristic"              # "heuristic" | "llm" | "manual"


class Extraction(BaseModel):
    families: list[str] = Field(default_factory=list)       # e.g. ["momentum", "trend"]
    methods: list[str] = Field(default_factory=list)        # e.g. ["deep_learning"]
    instruments: list[str] = Field(default_factory=list)    # e.g. ["S&P 500 constituents", "VIX futures"]
    sharpe: Evidence = Field(default_factory=Evidence)
    t_stat: Evidence = Field(default_factory=Evidence)
    sample_start: Evidence = Field(default_factory=Evidence)
    sample_end: Evidence = Field(default_factory=Evidence)
    sample_years: Evidence = Field(default_factory=Evidence)
    out_of_sample: Evidence = Field(default_factory=Evidence)
    walk_forward: Evidence = Field(default_factory=Evidence)
    multiple_testing: Evidence = Field(default_factory=Evidence)
    transaction_costs: Evidence = Field(default_factory=Evidence)
    capacity: Evidence = Field(default_factory=Evidence)
    code_url: Evidence = Field(default_factory=Evidence)
    data_public: Evidence = Field(default_factory=Evidence)
    simulation_only: Evidence = Field(default_factory=Evidence)
    factor_model: Evidence = Field(default_factory=Evidence)   # e.g. "Fama-French 5"; alpha reported after factors
    summary: str | None = None             # our own words; only set by the LLM step or a human
    text_basis: str = "abstract"           # "abstract" | "full_text"


class ScoreComponent(BaseModel):
    name: str
    points: float
    max_points: float
    reason: str


class Score(BaseModel):
    total: float = Field(ge=0, le=100)
    grade: str
    coverage: float = Field(ge=0, le=1, description="Share of scored facts that were found in the text")
    components: list[ScoreComponent]
    penalties: list[ScoreComponent] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    rubric_version: str


class StrategyCard(BaseModel):
    id: str                                 # url-safe slug, stable across runs
    key: str                                # dedup key (doi:/arxiv:/title:)
    paper: RawPaper
    triage: TriageResult
    extraction: Extraction
    score: Score
    first_seen: date
    last_updated: date
    replication: dict | None = None         # v0.2: validation-harness verdict lands here
    fulltext: dict | None = None            # set when facts were re-extracted from a full text (never stored)
    verification: dict | None = None        # author/reader-verified facts, code search and OA-check bookkeeping
    aliases: list[str] = Field(default_factory=list)   # other dedup keys of the same paper (preprint vs journal)

    def public_dict(self) -> dict:
        """JSON for the website. Abstracts are only republished when their license allows it."""
        d = self.model_dump(mode="json")
        if self.paper.abstract_license != "CC0":
            d["paper"]["abstract"] = ""
        return d


# ---------------------------------------------------------------------------- helpers

def normalize_doi(doi: str) -> str:
    doi = doi.strip().lower()
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", doi)


def normalize_title(title: str) -> str:
    t = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def slugify(text: str, max_len: int = 70) -> str:
    s = normalize_title(text).replace(" ", "-")
    return s[:max_len].rstrip("-") or "paper"
