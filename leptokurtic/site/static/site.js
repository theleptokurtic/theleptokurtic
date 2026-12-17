// Copy-to-clipboard for code boxes + light syntax colouring. No dependencies.
(function () {
  "use strict";
  // expose the header height so sticky bars and anchor jumps sit just below it
  var mh = document.querySelector(".masthead");
  var setMh = function () { if (mh) document.documentElement.style.setProperty("--mh", mh.offsetHeight + "px"); };
  setMh(); window.addEventListener("resize", setMh);
  document.querySelectorAll("[data-copy]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var el = document.querySelector(btn.getAttribute("data-copy"));
      if (!el) return;
      var text = el.innerText;
      var done = function () {
        var old = btn.textContent;
        btn.textContent = "✓ Copied"; btn.classList.add("copied");
        setTimeout(function () { btn.textContent = old; btn.classList.remove("copied"); }, 1800);
      };
      if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done);
      else { var r = document.createRange(); r.selectNodeContents(el); var s = getSelection(); s.removeAllRanges(); s.addRange(r);
             try { document.execCommand("copy"); done(); } catch (e) {} s.removeAllRanges(); }
    });
  });
  // syntax colouring: comments, strings, keywords, numbers (escape-safe: works on text nodes only)
  var KW = /\b(class|def|return|import|from|as|if|elif|else|for|in|while|not|and|or|None|True|False|self|lambda|with|try|except|raise)\b/g;
  document.querySelectorAll("pre.code code").forEach(function (code) {
    var src = code.textContent, out = "", i = 0;
    var esc = function (s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); };
    var plain = function (s) { return esc(s).replace(KW, '<span class="kw">$1</span>').replace(/\b(\d+(?:\.\d+)?)\b/g, '<span class="num">$1</span>'); };
    var re = /("""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|#[^\n]*)/g, m;
    while ((m = re.exec(src))) {
      out += plain(src.slice(i, m.index));
      out += '<span class="' + (m[0][0] === "#" ? "com" : "str") + '">' + esc(m[0]) + "</span>";
      i = m.index + m[0].length;
    }
    code.innerHTML = out + plain(src.slice(i));
  });
})();
