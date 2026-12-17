from pathlib import Path

import pytest

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def fix() -> Path:
    return FIX


@pytest.fixture
def seed_papers(fix):
    from leptokurtic.discover.arxiv import parse_feed

    papers, total = parse_feed((fix / "arxiv_seed_2026-12-16.xml").read_bytes())
    return {p.source_id.split("v")[0]: p for p in papers}
