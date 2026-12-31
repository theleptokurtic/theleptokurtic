// Strategy screener: filters, sorting and CSV over screener.json. No tracking, no external requests.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const PAGE = 100;
  const GRADE_ORDER = { A: 6, B: 5, C: 4, D: 3, E: 2, NI: 1 };
  const VERDICT_ORDER = { APPROVE: 3, CONDITIONAL: 2, REJECT: 1 };
  let rows = [], view = [], shown = PAGE, sortKey = "g", sortDir = -1, type = "";
  const labels = {};
  for (const id of ["f-fam", "f-a"]) {
    for (const o of $(id).options) if (o.value) labels[o.value] = o.textContent;
  }

  const gradeRank = (g) => (g && g[0] === "R" ? 0.5 + (GRADE_ORDER[g.slice(1)] || 0) / 10 : GRADE_ORDER[g] || 0);
  const sortVal = (r, k) => {
    if (k === "g") return gradeRank(r.g) * 1000 + (r.s ?? 0);
    if (k === "v") return VERDICT_ORDER[r.v] || 0;
    if (k === "t") return (r.t || "").toLowerCase();
    if (k === "y") return Number(r.y) || 0;
    const v = r[k];
    return v === null || v === undefined || v === "" ? null : Number(v);
  };

  function apply() {
    const q = $("f-q").value.trim().toLowerCase();
    const fam = $("f-fam").value, a = $("f-a").value, g = $("f-g").value, k = $("f-k").value;
    const minYr = parseFloat($("f-yr").value);
    const need = { sh: $("f-sh").checked, oos: $("f-oos").checked, tc: $("f-tc").checked, code: $("f-code").checked, v: $("f-v").checked };
    view = rows.filter((r) => {
      if (q && !(r.t || "").toLowerCase().includes(q)) return false;
      if (type && !(r.ty || []).includes(type)) return false;
      if (fam && !(r.fam || []).includes(fam)) return false;
      if (a && !(r.a || []).includes(a)) return false;
      if (k && r.k !== k) return false;
      if (g === "AB" ? !(r.g === "A" || r.g === "B") : g === "R" ? r.k !== "r" : g && r.g !== g) return false;
      if (!Number.isNaN(minYr) && !((r.yr ?? 0) >= minYr)) return false;
      if (need.sh && r.sh == null) return false;
      if (need.oos && !r.oos) return false;
      if (need.tc && !r.tc) return false;
      if (need.code && !r.code) return false;
      if (need.v && !r.v) return false;
      return true;
    });
    view.sort((x, y) => {
      const a1 = sortVal(x, sortKey), b1 = sortVal(y, sortKey);
      if (a1 === null && b1 === null) return 0;
      if (a1 === null) return 1;            // blanks always last, whatever the direction
      if (b1 === null) return -1;
      return (a1 < b1 ? -1 : a1 > b1 ? 1 : 0) * sortDir;
    });
    shown = PAGE;
    render();
  }

  function cell(r) {
    const href = r.k === "p" ? `paper/${encodeURIComponent(r.id)}.html` : `review/${encodeURIComponent(r.id)}.html`;
    const fam = (r.fam || []).slice(0, 2).map((f) => `<span class="chip">${esc(labels[f] || f)}</span>`).join("");
    const mk = (r.a || []).map((x) => esc(labels[x] || x)).join(", ");
    const gcls = r.g && r.g[0] === "R" ? "gR" : `g${r.g}`;
    const gtxt = r.g === "NI" ? "?" : r.k === "r" ? r.g.slice(1) : r.g;
    const gtitle = r.k === "r" ? "Practitioner review rating" : r.g === "NI" ? "Not enough information to grade" : `Grade ${r.g}, ${r.s}/100`;
    const per = r.yr ? `${Math.round(r.yr)} y${r.y0 && r.y1 ? ` <span class="muted">(${esc(r.y0)}–${esc(r.y1)})</span>` : ""}` : "";
    const ck = [r.oos && "OOS", r.wf && "WF", r.tc && "Costs", r.mt && "MT", r.code && "Code"].filter(Boolean)
      .map((c) => `<span class="scr-ck">${c}</span>`).join("");
    const v = r.v ? `<span class="scr-v ${esc(r.v)}">${esc(r.v)}</span>${r.osr != null ? `<br><span class="muted">OOS Sharpe ${Number(r.osr).toFixed(2)}</span>` : ""}` : "";
    return `<tr>
      <td class="t"><a href="${href}">${esc(r.t)}</a>${r.k === "r" ? `<span class="src">Practitioner review · ${esc(r.src || "")}</span>` : ""}</td>
      <td class="num">${esc(r.y)}</td><td>${fam}</td><td>${mk}</td>
      <td><span class="scr-g ${esc(gcls)}" title="${esc(gtitle)}">${esc(gtxt)}</span></td>
      <td class="num">${r.sh != null ? Number(r.sh).toFixed(2) : ""}</td>
      <td class="num">${r.ts != null ? Number(r.ts).toFixed(1) : ""}</td>
      <td class="num">${per}</td><td>${ck}</td><td>${v}</td></tr>`;
  }

  function render() {
    const nP = view.filter((r) => r.k === "p").length;
    $("scr-count").textContent = `${view.length} of ${rows.length} strategies (${nP} papers, ${view.length - nP} practitioner reviews)`;
    $("scr-body").innerHTML = view.length ? view.slice(0, shown).map(cell).join("")
      : '<tr><td colspan="10" class="empty">No strategies match. Try fewer filters.</td></tr>';
    $("scr-more").hidden = shown >= view.length;
    for (const th of document.querySelectorAll("#scr-table th[data-k]")) {
      if (th.hasAttribute("aria-sort")) th.setAttribute("aria-sort", th.dataset.k === sortKey ? (sortDir > 0 ? "ascending" : "descending") : "none");
    }
  }

  function csv() {
    const head = ["kind", "title", "year", "families", "markets", "grade", "score", "paper_sharpe", "t_stat",
      "test_years", "start", "end", "out_of_sample", "walk_forward", "costs", "multiple_testing", "code", "our_verdict", "our_oos_sharpe", "url"];
    const q = (s) => `"${String(s ?? "").replace(/"/g, '""')}"`;
    const base = location.href.replace(/screener\.html.*$/, "");
    const lines = [head.join(",")].concat(view.map((r) => [r.k === "p" ? "paper" : "practitioner review", r.t, r.y,
      (r.fam || []).join(" "), (r.a || []).join(" "), r.g, r.s, r.sh, r.ts, r.yr, r.y0, r.y1, r.oos, r.wf, r.tc, r.mt, r.code,
      r.v, r.osr, base + (r.k === "p" ? "paper/" : "review/") + r.id + ".html"].map(q).join(",")));
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "theleptokurtic-screener.csv";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  for (const id of ["f-q", "f-yr"]) $(id).addEventListener("input", apply);
  for (const id of ["f-fam", "f-a", "f-g", "f-k", "f-sh", "f-oos", "f-tc", "f-code", "f-v"]) $(id).addEventListener("change", apply);
  // The two overarching types. The choice is kept in the address (?type=mr) so a view can be shared.
  const cards = [...document.querySelectorAll(".type-card")];
  function setType(t, keep) {
    type = cards.some((c) => c.dataset.type === t) ? t : "";
    for (const c of cards) c.setAttribute("aria-pressed", String(c.dataset.type === type));
    if (keep) history.replaceState(null, "", type ? `?type=${type}` : location.pathname);
  }
  for (const c of cards) c.addEventListener("click", () => { setType(c.dataset.type, true); apply(); });
  setType(new URLSearchParams(location.search).get("type") || "", false);
  $("f-reset").addEventListener("click", () => { $("scr-form").reset(); setType("", true); apply(); });
  $("f-csv").addEventListener("click", csv);
  $("scr-more").addEventListener("click", () => { shown += PAGE; render(); });
  for (const th of document.querySelectorAll("#scr-table th[aria-sort] button")) {
    th.addEventListener("click", () => {
      const k = th.parentElement.dataset.k;
      sortDir = k === sortKey ? -sortDir : (k === "t" ? 1 : -1);
      sortKey = k;
      apply();
    });
  }

  fetch("screener.json").then((r) => r.json()).then((d) => { rows = d.rows || []; apply(); })
    .catch(() => { $("scr-body").innerHTML = '<tr><td colspan="10" class="empty">Could not load screener.json.</td></tr>'; });
})();
