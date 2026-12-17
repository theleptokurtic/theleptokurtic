"""Extraction: heuristic first (always on), then optional verified LLM refinement."""

from leptokurtic.extract import heuristic, llm
from leptokurtic.schema import Extraction, RawPaper


def extract(p: RawPaper) -> Extraction:
    return llm.refine(p, heuristic.extract(p))


__all__ = ["extract", "heuristic", "llm"]
