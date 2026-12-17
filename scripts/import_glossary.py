"""Import the Quant Hedge Fund Glossary (.docx) into catalog/glossary/.

Usage:  python scripts/import_glossary.py "path/to/Quant_Hedge_Fund_Glossary.docx"
Needs:  pandoc on PATH, and `pip install beautifulsoup4 python-docx`.

Output (committed to the repo, so site builds need neither pandoc nor the .docx):
  catalog/glossary/glossary.json   one record per term: term, slug, letter, html, text, see
  catalog/glossary/media/*         images referenced by entries

Parsing rules
  * A new entry starts with a paragraph whose first element is bold and ends with ':'
    ("**Term:** definition"). Everything until the next such paragraph (indented quotes,
    lists, tables, images, formulas) belongs to that entry.
  * "see **Other Term**" references become links when Other Term exists.
  * Symbol-font private-use characters (Word's Symbol font) are mapped to real Greek letters.
  * HTML is sanitised to a small allow-list; no styles, scripts or external links survive.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag

HANGING_INDENT_EMU = 228600   # 0.25": the document's style for a new term (inner labels are indented further)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "catalog" / "glossary"
ALLOWED = {"p", "strong", "em", "b", "i", "u", "ul", "ol", "li", "table", "thead", "tbody", "tr", "th", "td",
           "img", "span", "sub", "sup", "br", "blockquote", "a", "code", "figure", "figcaption"}
# Word "Symbol" font maps Greek letters into the private-use area U+F020-U+F0FF
SYMBOL_FONT = {"\uf061": "α", "\uf062": "β", "\uf063": "χ", "\uf064": "δ", "\uf065": "ε", "\uf066": "φ",
               "\uf067": "γ", "\uf068": "η", "\uf069": "ι", "\uf06b": "κ", "\uf06c": "λ", "\uf06d": "μ",
               "\uf06e": "ν", "\uf06f": "ο", "\uf070": "π", "\uf071": "θ", "\uf072": "ρ", "\uf073": "σ",
               "\uf074": "τ", "\uf075": "υ", "\uf077": "ω", "\uf078": "ξ", "\uf079": "ψ", "\uf07a": "ζ",
               "\uf044": "Δ", "\uf053": "Σ", "\uf057": "Ω", "\uf046": "Φ", "\uf047": "Γ", "\uf06a": "φ",
               "\uf0b4": "×", "\uf0b1": "±", "\uf0a3": "≤", "\uf0b3": "≥", "\uf0b9": "≠", "\uf0bb": "≈",
               "\uf0ae": "→", "\uf0d6": "√", "\uf0e5": "∑", "\uf0a5": "∞", "\uf0b7": "•"}
GREEK_TO_LATIN = {"α": "A", "β": "B", "γ": "G", "δ": "D", "ε": "E", "ζ": "Z", "η": "E", "θ": "T", "κ": "K",
                  "λ": "L", "μ": "M", "ν": "N", "ξ": "X", "π": "P", "ρ": "R", "σ": "S", "τ": "T", "φ": "P",
                  "χ": "C", "ψ": "P", "ω": "O", "Δ": "D", "Σ": "S", "Ω": "O", "Μ": "M", "Ρ": "R"}


def fix_symbols(s: str) -> str:
    return "".join(SYMBOL_FONT.get(ch, ch) for ch in s)


def slugify(s: str) -> str:
    t = unicodedata.normalize("NFKD", fix_symbols(s)).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t or "term"


def sort_key(term: str) -> str:
    """Alphabetical key: ignore leading quotes, punctuation and a leading '(…)' qualifier."""
    t = re.sub(r"^\W*\([^)]*\)\s*", "", term)
    t = re.sub(r"^[^\w]+", "", t, flags=re.U)
    return unicodedata.normalize("NFKD", t).casefold()


def letter_of(term: str) -> str:
    k = sort_key(term)
    if not k:
        return "#"
    ch = k[0]
    if ch.isdigit():
        return "0-9"
    ch = GREEK_TO_LATIN.get(term.strip(" \"'(")[:1], ch)
    ch = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode().upper()
    return ch if "A" <= ch <= "Z" else "#"


def _norm(s: str) -> str:
    return " ".join(fix_symbols(s).replace("\u00a0", " ").split()).rstrip(":").strip().casefold()


def term_starts_from_docx(docx_path: str) -> list[str]:
    """Ordered list of real term names, decided by paragraph indentation in the .docx.

    New terms use a 0.25" hanging indent; bold labels inside a definition ("Drivers:",
    "Weak Form:") are indented further. Two unindented one-line "Term: see X" entries are
    also terms. The trailing "References:" block is handled separately.
    """
    import docx  # python-docx

    out = []
    for p in docx.Document(docx_path).paragraphs:
        t = p.text.strip()
        r0 = p.runs[0] if p.runs else None
        if not (r0 is not None and r0.bold and ":" in t[:200]):
            continue
        indent = p.paragraph_format.left_indent
        if indent == HANGING_INDENT_EMU or (indent is None and re.search(r":\s*see\s", t, re.I)):
            name = _norm(t.split(":")[0])
            # sentence-like bold leads ("Widely tracked indicators include:") are labels, not terms
            if len(name.split()) > 9 or re.search(r"\b(include|includes|following|categorized into .*)$", name) \
                    or name.startswith(("the theory", "during these", "key aspects")):
                continue
            out.append(name)
    return out


def _key(s: str) -> str:
    return re.sub(r"\W+", "", _norm(s))


def leading_bold(node: Tag) -> list[Tag]:
    """Consecutive <strong> elements at the start of a paragraph (Word often splits one bold run)."""
    out = []
    for c in node.children:
        if isinstance(c, NavigableString):
            if c.strip():
                break
            continue
        if c.name == "strong":
            out.append(c)
            if ":" in c.get_text():
                break
            continue
        break
    return out


def is_entry_start(node: Tag) -> bool:
    if node.name != "p":
        return False
    strongs = leading_bold(node)
    if not strongs:
        return False
    lead = " ".join(st.get_text() for st in strongs)
    nxt = strongs[-1].next_sibling
    return ":" in lead or (isinstance(nxt, NavigableString) and nxt.lstrip().startswith(":"))


def pop_term(node: Tag) -> str:
    """Remove the bold term (and its colon) from the paragraph; return the term text."""
    strongs = leading_bold(node)
    lead = " ".join(st.get_text().strip() for st in strongs)
    term, _, rest = lead.partition(":")
    for st in strongs:
        st.extract()
    first = next((c for c in node.children if isinstance(c, NavigableString)), None)
    if rest.strip():
        r = rest.strip()
        opener = r.endswith(("(", "[", "\"", "“"))
        nxt = next((c for c in node.children if isinstance(c, NavigableString)), None)
        if opener and nxt is not None:
            nxt.replace_with(nxt.lstrip())            # "( also known" -> "(also known"
        node.insert(0, NavigableString(r if opener else r + " "))
    elif isinstance(first, NavigableString) and first.lstrip().startswith(":"):
        first.replace_with(first.lstrip()[1:].lstrip())
    return fix_symbols(" ".join(term.split())).strip()


def sanitise(tag: Tag, media_map: dict[str, str]) -> None:
    for el in list(tag.find_all(True)):
        if el.name not in ALLOWED:
            el.unwrap()
            continue
        keep = {}
        if el.name == "img":
            src = el.get("src", "")
            name = Path(src).name
            if name in media_map:
                keep = {"src": media_map[name], "alt": el.get("alt") or "Glossary illustration", "loading": "lazy"}
            else:
                el.decompose()
                continue
        if el.name == "span" and "math" in (el.get("class") or []):
            keep = {"class": " ".join(el.get("class"))}
        if el.name in ("td", "th") and el.get("colspan"):
            keep["colspan"] = el["colspan"]
        el.attrs = keep


def parse(html: str, media_dir: Path, term_order: list[str] | None = None) -> tuple[list[dict], str]:
    """Split pandoc HTML into entries. With `term_order` (from the .docx), only paragraphs whose
    bold lead matches the next expected term start a new entry; everything else is body text."""
    soup = BeautifulSoup(html, "html.parser")
    media_map = {p.name: f"media/{p.name}" for p in media_dir.glob("*")} if media_dir.exists() else {}
    nodes = [c for c in (soup.body or soup).children if isinstance(c, Tag)]
    entries: list[dict] = []
    cur: dict | None = None
    from collections import Counter
    expected = Counter(_key(t) for t in term_order) if term_order is not None else None
    ptr = 0
    refs: list[Tag] = []
    in_refs = False
    for node in nodes:
        if in_refs:
            refs.append(node)
            continue
        if node.name == "p" and _norm(node.get_text()).startswith("references") and len(node.get_text()) < 20:
            in_refs = True
            continue
        candidate = is_entry_start(node)
        if candidate and expected is not None:
            k = _key(" ".join(st.get_text() for st in leading_bold(node)).split(":")[0])
            hit = k if expected.get(k, 0) > 0 else next((e for e in expected if expected[e] > 0 and e and k.startswith(e)), None)
            if hit:
                expected[hit] -= 1
                ptr += 1
            else:
                candidate = False
        if candidate:
            term = pop_term(node)
            if cur is not None and _norm(term) == _norm(cur["term"]):   # same term defined twice in a row
                cur["nodes"].append(node)
                continue
            cur = {"term": term, "nodes": [node]}
            entries.append(cur)
        elif cur is not None:
            cur["nodes"].append(node)
    out, seen = [], {}
    for e in entries:
        wrapper = BeautifulSoup("<div></div>", "html.parser").div
        for n in e["nodes"]:
            wrapper.append(n)
        sanitise(wrapper, media_map)
        for s in wrapper.find_all(string=True):
            if any(ch in SYMBOL_FONT for ch in s):
                s.replace_with(fix_symbols(s))
        slug = slugify(e["term"])
        if slug in seen:
            seen[slug] += 1
            slug = f"{slug}-{seen[slug]}"
        else:
            seen[slug] = 1
        text = " ".join(wrapper.get_text(" ").split())
        text = re.sub(r"([(\[“]) ", r"\1", text)                 # "( also" -> "(also"
        text = re.sub(r" ([)\],.;:!?”])", r"\1", text)          # "risk )" -> "risk)"
        if not e["term"] or not text and not wrapper.find("img"):
            continue
        out.append({"term": e["term"], "slug": slug, "letter": letter_of(e["term"]), "sort": sort_key(e["term"]),
                    "html": wrapper.decode_contents().strip(), "text": text})
    # resolve "see X" cross references into links
    by_name = {}
    for e in out:
        by_name.setdefault(e["term"].casefold(), e)
        by_name.setdefault(sort_key(e["term"]), e)
    for e in out:
        frag = BeautifulSoup(e["html"], "html.parser")
        see = []
        for st in frag.find_all("strong"):
            target = by_name.get(st.get_text().strip().rstrip(".,;:").casefold())
            prev = st.find_previous(string=True)
            if target and target is not e and prev and re.search(r"\b(see|also|compare|cf\.?)\s*$", prev, re.I):
                a = frag.new_tag("a", href=f"{target['letter'].lower().replace('#', 'symbols')}.html#{target['slug']}")
                a["class"] = "xref"
                a.string = st.get_text().strip()
                st.replace_with(a)
                see.append(target["slug"])
        e["html"], e["see"] = str(frag), see
    out.sort(key=lambda e: (e["letter"] if e["letter"] not in ("#", "0-9") else "~" + e["letter"], e["sort"]))
    ref_div = BeautifulSoup("<div></div>", "html.parser").div
    for n in refs:
        ref_div.append(n)
    sanitise(ref_div, media_map)
    if term_order is not None and ptr != len(term_order):
        print(f"warning: matched {ptr} of {len(term_order)} terms from the .docx", file=sys.stderr)
    return out, ref_div.decode_contents().strip()


def main(docx_path: str) -> None:
    if not shutil.which("pandoc"):
        sys.exit("pandoc is required: https://pandoc.org/installing.html")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pandoc", docx_path, "-t", "html5", "--extract-media", tmp, "-o", f"{tmp}/g.html"],
                       check=True, capture_output=True)
        entries, references = parse(Path(f"{tmp}/g.html").read_text(encoding="utf-8"), Path(tmp) / "media",
                                    term_starts_from_docx(docx_path))
        if OUT.exists():
            shutil.rmtree(OUT)
        (OUT / "media").mkdir(parents=True)
        for img in (Path(tmp) / "media").glob("*"):
            shutil.copy(img, OUT / "media" / img.name)
    meta = {"title": "Discretionary/Quant Hedge Fund Glossary", "revision": "2", "author": "James Cotterman",
            "date": "2026-10-31", "source_file": Path(docx_path).name, "count": len(entries)}
    (OUT / "glossary.json").write_text(json.dumps({"meta": meta, "entries": entries, "references_html": references}, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    print(f"{len(entries)} terms -> {OUT / 'glossary.json'}")


if __name__ == "__main__":
    main(sys.argv[1])
