// Client-side search and filters over catalog.json. No dependencies.
(function () {
  "use strict";
  const L = window.LEPTO || { families: {}, methods: {}, assets: {} };
  const $ = (id) => document.getElementById(id);
  const els = { q: $("q"), fam: $("f-family"), asset: $("f-asset"), grade: $("f-grade"), sort: $("f-sort"),
                hide: $("f-hide-review"), out: $("results"), count: $("count") };
  const GRADE_RANK = { A: 5, B: 4, C: 3, D: 2, E: 1 };
  const STAGE = { discovered: "Discovered", carded: "Carded", scored: "Scored", replicated: "Replicated",
                  verdict: "Verdict", monitored: "Monitored" };
  let papers = [];

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  // audit F11: only http(s) links; a javascript: or data: URL in the catalog becomes a dead link
  const safeUrl = (u) => (/^https?:\/\//i.test(String(u || "")) ? u : "#");
  const norm = (s) => String(s || "").toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f]/g, "");

  function haystack(p) {
    return norm([p.title, p.authors.join(" "), p.venue, p.summary,
      p.families.map((f) => L.families[f] || f).join(" "), p.methods.map((m) => L.methods[m] || m).join(" "),
      p.assets.join(" ")].join(" "));
  }

  function badge(p) {
    if (p.coverage < 0.5) {   // under half the checklist found: no letter (see Methodology)
      const found = Math.round(p.coverage * 6);
      const label = `Not enough information to grade yet: the text we could read shows ${found} of the 6 things we check (provisional score ${Math.round(p.score)} out of 100)`;
      return `<div class="grade grade-ni" role="img" aria-label="${esc(label)}" title="${esc(label)}"><span class="g" aria-hidden="true">?</span><span class="n" aria-hidden="true">${found}/6 facts</span></div>`;
    }
    return `<div class="grade grade-${esc(p.grade)}" role="img" aria-label="Credibility grade ${esc(p.grade)}, ${Math.round(p.score)} out of 100"><span class="g" aria-hidden="true">${esc(p.grade)}</span><span class="n" aria-hidden="true">${Math.round(p.score)}</span></div>`;
  }

  function render() {
    const terms = norm(els.q.value).split(/\s+/).filter(Boolean);
    const fam = els.fam.value, asset = els.asset.value, g = els.grade.value;
    let rows = papers.filter((p) =>
      (!fam || p.families.includes(fam)) &&
      (!asset || p.assets.includes(asset)) &&
      (!g || (g === "NI" ? p.coverage < 0.5 : p.coverage >= 0.5 && GRADE_RANK[p.grade] >= GRADE_RANK[g])) &&
      (!els.hide.checked || p.decision !== "review") &&
      terms.every((t) => p._h.includes(t)));
    const s = els.sort.value;
    rows.sort((a, b) => s === "year" ? (b.year || "").localeCompare(a.year || "") || b.score - a.score
      : s === "title" ? a.title.localeCompare(b.title) : b.score - a.score || (b.year || "").localeCompare(a.year || ""));
    els.count.textContent = rows.length;
    if (!rows.length) { els.out.innerHTML = '<li class="empty">No papers match. Try fewer filters.</li>'; return; }
    els.out.innerHTML = rows.map((p) => `
      <li class="result">
        <div>
          <h3><a href="paper/${esc(p.id)}.html">${esc(p.title)}</a></h3>
          <p class="r-meta">${esc(p.authors.slice(0, 4).join(", "))}${p.authors.length > 4 ? " et al." : ""}${p.year ? " · " + esc(p.year) : ""} · ${esc(p.venue)}</p>
          ${p.summary ? `<p class="r-sum">${esc(p.summary)}</p>` : ""}
          <p class="r-chips">${p.families.slice(0, 3).map((f, i) => `<span class="chip h-${esc(p.hues[i] || "slate")}">${esc(L.families[f] || f)}</span>`).join("")}${p.assets.map((a) => `<span class="chip chip-a">${esc(L.assets[a] || a)}</span>`).join("")}${p.methods.filter((m) => ["deep_learning", "reinforcement_learning", "llm"].includes(m)).map((m) => `<span class="chip chip-m">${esc(L.methods[m] || m)}</span>`).join("")}<span class="chip chip-stage">${esc(STAGE[p.stage] || p.stage)}</span>${p.verified ? `<span class="vbadge vbadge-${esc(p.verified.split("-")[0])}">✔ ${esc(p.verified.replace("-", " "))}</span>` : ""}${p.fulltext ? '<span class="vbadge vbadge-full">📄 full text</span>' : ""}${p.decision === "review" ? '<span class="chip chip-stage">scope check</span>' : ""}</p>
          <p class="r-actions"><a href="paper/${esc(p.id)}.html">Details</a><a href="notebooks/${esc(p.id)}.ipynb" download>⬇ Python notebook</a><a href="${esc(safeUrl(p.url))}" rel="noopener">Paper</a></p>
        </div>
        ${badge(p)}
      </li>`).join("");
  }

  const params = new URLSearchParams(location.search);
  if (params.get("q")) els.q.value = params.get("q");
  [els.q, els.fam, els.asset, els.grade, els.sort, els.hide].forEach((e) => e.addEventListener("input", render));

  fetch("catalog.json").then((r) => r.json()).then((d) => {
    papers = d.papers.map((p) => ({ ...p, _h: haystack(p) }));
    render();
  }).catch(() => { els.out.innerHTML = '<li class="empty">Could not load catalog.json.</li>'; });
})();
