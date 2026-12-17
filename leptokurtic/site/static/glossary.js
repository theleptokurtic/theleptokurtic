// Interactive glossary: instant name search (ranked), optional definition search, keyboard navigation,
// random term, copy-link buttons, per-letter filter and formula rendering. No dependencies.
(function () {
  "use strict";
  var $ = function (s) { return document.querySelector(s); };
  var input = $("#gq"), list = $("#gl-results"), deep = $("#gdeep");
  var terms = null, texts = null, active = -1, shown = [];
  var CAT = { strategy: "Strategy", risk: "Risk", stats: "Statistics", factor: "Factors", market: "Markets", tech: "Tech & execution", general: "General" };
  var norm = function (s) { return String(s || "").toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f]/g, ""); };
  var esc = function (s) { return String(s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); };

  function load() {
    if (terms) return Promise.resolve(terms);
    return fetch("terms.json").then(function (r) { return r.json(); }).then(function (d) {
      terms = d.map(function (t) { t.n = norm(t.t); t.w = t.n.split(/[^a-z0-9]+/); return t; });
      return terms;
    });
  }
  function loadTexts() {
    if (texts) return Promise.resolve(texts);
    return fetch("text.json").then(function (r) { return r.json(); }).then(function (d) { texts = d; return d; });
  }
  // rank: exact name > name starts with > a word starts with > name contains > definition contains
  function score(t, q, words) {
    if (t.n === q) return 100;
    if (t.n.indexOf(q) === 0) return 80 - Math.min(t.n.length, 40) / 4;
    if (words.every(function (w) { return t.w.some(function (x) { return x.indexOf(w) === 0; }); })) return 60;
    if (t.n.indexOf(q) >= 0) return 40;
    if (texts && deep && deep.checked) {
      var body = texts[t.s] || "";
      if (words.every(function (w) { return body.indexOf(w) >= 0; })) return 10;
    }
    return 0;
  }
  function highlight(name, q) {
    var i = norm(name).indexOf(q);
    if (i < 0 || !q) return esc(name);
    return esc(name.slice(0, i)) + "<mark>" + esc(name.slice(i, i + q.length)) + "</mark>" + esc(name.slice(i + q.length));
  }
  function render() {
    var q = norm(input.value).trim();
    if (!q) { list.hidden = true; input.setAttribute("aria-expanded", "false"); return; }
    var words = q.split(/\s+/);
    shown = terms.map(function (t) { return [score(t, q, words), t]; }).filter(function (x) { return x[0] > 0; })
      .sort(function (a, b) { return b[0] - a[0] || a[1].t.localeCompare(b[1].t); }).slice(0, 12).map(function (x) { return x[1]; });
    active = shown.length ? 0 : -1;
    list.innerHTML = shown.length ? shown.map(function (t, i) {
      return '<li role="option" id="opt' + i + '" aria-selected="' + (i === active) + '"><a href="' + esc(t.f) + "#" + esc(t.s) + '"><b>' +
        highlight(t.t, q) + (t.c ? ' <em class="gl-tag cat-' + esc(t.c) + '">' + esc(CAT[t.c] || t.c) + "</em>" : "") + '</b><span>' + esc(t.p) + "</span></a></li>";
    }).join("") : '<li class="gl-none">No term matches. ' + (deep && !deep.checked ? "Tick <i>definitions too</i> to search inside definitions." : "Try a shorter word.") + "</li>";
    list.hidden = false; input.setAttribute("aria-expanded", "true");
    input.setAttribute("aria-activedescendant", active >= 0 ? "opt" + active : "");
  }
  function move(d) {
    if (!shown.length) return;
    active = (active + d + shown.length) % shown.length;
    list.querySelectorAll("li").forEach(function (li, i) { li.setAttribute("aria-selected", String(i === active)); });
    input.setAttribute("aria-activedescendant", "opt" + active);
    var el = document.getElementById("opt" + active); if (el) el.scrollIntoView({ block: "nearest" });
  }
  if (input) {
    input.addEventListener("focus", load, { once: true });
    input.addEventListener("input", function () { load().then(render); });
    input.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") { e.preventDefault(); move(1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); move(-1); }
      else if (e.key === "Enter" && active >= 0 && shown[active]) { e.preventDefault(); location.href = shown[active].f + "#" + shown[active].s; }
      else if (e.key === "Escape") { input.value = ""; render(); }
    });
    document.addEventListener("click", function (e) { if (!e.target.closest(".gl-search")) { list.hidden = true; input.setAttribute("aria-expanded", "false"); } });
    if (deep) deep.addEventListener("change", function () { (deep.checked ? loadTexts() : Promise.resolve()).then(function () { load().then(render); }); });
    // "/" focuses search, like most docs sites
    document.addEventListener("keydown", function (e) {
      if (e.key === "/" && document.activeElement !== input && !/input|textarea|select/i.test(document.activeElement.tagName)) { e.preventDefault(); input.focus(); }
    });
    var q0 = new URLSearchParams(location.search).get("q");
    if (q0) { input.value = q0; load().then(render); }
  }
  var rnd = $("#grand");
  if (rnd) rnd.addEventListener("click", function () {
    load().then(function (t) { var x = t[Math.floor(Math.random() * t.length)]; location.href = x.f + "#" + x.s; });
  });
  // copy a deep link to a term
  document.querySelectorAll(".gl-copy").forEach(function (b) {
    b.addEventListener("click", function () {
      var url = new URL(b.getAttribute("data-link"), location.href).href;
      var done = function () { var o = b.textContent; b.textContent = "✓ Link copied"; setTimeout(function () { b.textContent = o; }, 1600); };
      if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(url).then(done); else { prompt("Copy this link", url); }
    });
  });
  // open the card a link points to, and keep it in view
  function openTarget() {
    var id = decodeURIComponent(location.hash.slice(1));
    var el = id && document.getElementById(id);
    if (el && el.tagName === "DETAILS") { el.open = true; el.hidden = false; setTimeout(function () { el.scrollIntoView({ block: "start" }); }, 0); }
  }
  window.addEventListener("hashchange", openTarget);
  openTarget();
  document.querySelectorAll(".gl-toc a").forEach(function (a) { a.addEventListener("click", function () { setTimeout(openTarget, 0); }); });
  // expand / collapse all
  var ex = $("#gexpand");
  if (ex) ex.addEventListener("click", function () {
    var open = ex.getAttribute("aria-pressed") !== "true";
    document.querySelectorAll("details.gl-entry").forEach(function (d) { if (!d.hidden) d.open = open; });
    ex.setAttribute("aria-pressed", String(open)); ex.textContent = open ? "Collapse all" : "Expand all";
  });
  // filter by text and category on letter / topic pages
  var f = $("#gfilter"), cat = "";
  function applyFilter() {
    var q = f ? norm(f.value).trim() : "";
    document.querySelectorAll(".gl-entry").forEach(function (a) {
      var hit = (!q || a.getAttribute("data-term").indexOf(q) >= 0) && (!cat || a.getAttribute("data-cat") === cat);
      a.hidden = !hit;
      var toc = document.querySelector('.gl-toc a[href="#' + a.id + '"]'); if (toc) toc.parentNode.hidden = !hit;
    });
  }
  if (f) f.addEventListener("input", applyFilter);
  document.querySelectorAll(".gl-cat").forEach(function (b) {
    b.addEventListener("click", function () {
      cat = b.getAttribute("data-cat");
      document.querySelectorAll(".gl-cat").forEach(function (x) { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", String(x === b)); });
      applyFilter();
    });
  });
  // formulas (KaTeX loads only on pages that contain math)
  window.addEventListener("load", function () {
    if (window.renderMathInElement) document.querySelectorAll(".gl-def .math").forEach(function (el) {
      window.renderMathInElement(el, { delimiters: [{ left: "$$", right: "$$", display: true }, { left: "\\(", right: "\\)", display: false }, { left: "\\[", right: "\\]", display: true }], throwOnError: false });
    });
  });
})();
