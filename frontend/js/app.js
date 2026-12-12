/* ==========================================================================
   Semantic Plagiarism Checker: front-end logic (plain JavaScript, no libraries)

   How it fits together
     1. On load we ask the backend API (address in js/config.js) for /api/config (file types + default settings).
     2. The user picks two files and clicks "Compare documents".
     3. We POST the files and settings to /api/compare and get JSON back.
     4. render() paints the results; the animations are mostly CSS (see style.css).

   Security note: text that comes from the user's documents is only ever inserted with
   textContent / DOM nodes (never innerHTML), so a document cannot inject HTML or scripts.
   ========================================================================== */
"use strict";

(() => {
  // ---------------------------------------------------------------- helpers
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  // Address of the backend API, set in js/config.js (no trailing slash).
  const API = ((window.APP_CONFIG && window.APP_CONFIG.API_BASE) || "http://127.0.0.1:5000").replace(/\/+$/, "");
  const BACKEND_HELP = `Could not reach the backend at ${API}. Start it with "python server.py" in the backend folder, ` +
                       "then reload. If it runs elsewhere, change API_BASE in js/config.js.";

  /** Create an element safely. h("p", {class: "x"}, "text", childElement) */
  function h(tag, props = {}, ...kids) {
    const el = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (key === "class") el.className = value;
      else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
      else el.setAttribute(key, value);
    }
    for (const kid of kids.flat()) if (kid != null) el.append(kid);   // strings become text nodes (safe)
    return el;
  }

  const fmtSize = (bytes) =>
    bytes < 1024 ? `${bytes} B` : bytes < 1048576 ? `${(bytes / 1024).toFixed(0)} KB` : `${(bytes / 1048576).toFixed(1)} MB`;
  const extOf = (name) => (name.includes(".") ? name.split(".").pop().toLowerCase() : "");
  /** Run fn after the browser has painted once, so CSS transitions start from the old value. */
  const afterPaint = (fn) => requestAnimationFrame(() => requestAnimationFrame(fn));

  /** Animate a number from 0 to `target` (skipped when the user prefers reduced motion). */
  function countUp(el, target, { duration = 1200, decimals = 0, suffix = "" } = {}) {
    if (reduceMotion) { el.textContent = target.toFixed(decimals) + suffix; return; }
    const start = performance.now();
    const tick = (now) => {
      const t = Math.min(1, (now - start) / duration);
      el.textContent = (target * (1 - Math.pow(1 - t, 3))).toFixed(decimals) + suffix;   // ease-out
      if (t < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  // ---------------------------------------------------------------- constants & state
  // Colour and CSS class for each sentence type (names match the server's labels).
  const TYPES = {
    "Exact match":          { cls: "t-exact", color: "#5b21b6" },
    "Paraphrased":          { cls: "t-para",  color: "#8b5cf6" },
    "Semantically similar": { cls: "t-sim",   color: "#c4b5fd" },
    "Not flagged":          { cls: "t-none",  color: "#ede9fe" },
  };
  const RING_LENGTH = 477.5;      // circumference of the SVG ring (2 * pi * r, r = 76)
  const PAGE_SIZE = 100;          // sentence cards rendered per "Show more"

  const state = {
    config: null,
    files: { original: null, suspect: null },
    data: null,                   // last response from /api/compare
    filters: new Set(["Exact match", "Paraphrased", "Semantically similar"]),
    limit: PAGE_SIZE,
    finalDone: false,
  };

  // ---------------------------------------------------------------- scroll-reveal animation
  const revealObserver = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add("in");
      revealObserver.unobserve(entry.target);
      if (entry.target.id === "final") animateFinal();       // ring animation starts when the user reaches it
    }
  }, { threshold: 0.15 });
  const observeReveals = (root = document) => $$(".reveal", root).forEach((el) => revealObserver.observe(el));

  // ---------------------------------------------------------------- toast & loader
  let toastTimer = null;
  function toast(message, ms = 6500) {
    const el = $("#toast");
    el.textContent = message;
    el.classList.remove("out");
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.classList.add("out");
      setTimeout(() => { el.hidden = true; }, 350);
    }, ms);
  }
  const showLoader = (on) => { $("#loader").hidden = !on; };

  // ---------------------------------------------------------------- settings sliders
  // [slider id, output id, setting name in the API, how to display the value]
  const SLIDERS = [
    ["s-paraphrase", "o-paraphrase", "paraphrase_threshold", (v) => (+v).toFixed(2)],
    ["s-similar",    "o-similar",    "similar_threshold",    (v) => (+v).toFixed(2)],
    ["s-passage",    "o-passage",    "passage_threshold",    (v) => (+v).toFixed(2)],
    ["s-window",     "o-window",     "window_size",          (v) => (+v < 2 ? "off" : v)],
    ["s-minwords",   "o-minwords",   "min_words",            (v) => v],
    ["s-plag",       "o-plag",       "plagiarized_pct",      (v) => `${v}%`],
    ["s-review",     "o-review",     "review_pct",           (v) => `${v}%`],
  ];

  function applyDefaults() {
    for (const [sliderId, outId, key, fmt] of SLIDERS) {
      const slider = $("#" + sliderId);
      slider.value = state.config.defaults[key];
      $("#" + outId).textContent = fmt(slider.value);
    }
  }
  function bindSliders() {
    for (const [sliderId, outId, , fmt] of SLIDERS) {
      const slider = $("#" + sliderId);
      slider.addEventListener("input", () => { $("#" + outId).textContent = fmt(slider.value); });
    }
    $("#reset-settings").addEventListener("click", applyDefaults);
  }
  function readSettings() {
    const settings = {};
    for (const [sliderId, , key] of SLIDERS) settings[key] = Number($("#" + sliderId).value);
    return settings;
  }

  // ---------------------------------------------------------------- file selection
  function updateCompareButton() {
    const ready = Boolean(state.files.original && state.files.suspect);
    const button = $("#compare");
    button.disabled = !ready;
    button.classList.toggle("ready", ready);
  }

  function setFile(role, file) {
    if (!file) return;
    const allowed = state.config.extensions;
    if (!allowed.includes(extOf(file.name))) {
      toast(extOf(file.name) === "doc"
        ? "Old .doc files are not supported. Open it in Word and use Save As .docx."
        : `Unsupported file type. Please choose one of: ${allowed.map((e) => "." + e).join(", ")}.`);
      return;
    }
    const other = state.files[role === "original" ? "suspect" : "original"];
    if (file.size + (other ? other.size : 0) > state.config.max_upload_mb * 1048576) {
      toast(`The two files together must be under ${state.config.max_upload_mb} MB.`);
      return;
    }
    state.files[role] = file;
    const zone = $("#drop-" + role);
    $(".chip-ext", zone).textContent = extOf(file.name);
    $(".chip-name", zone).textContent = file.name;
    $(".chip-name", zone).title = file.name;
    $(".chip-size", zone).textContent = fmtSize(file.size);
    const chip = $(".chip", zone);
    chip.hidden = false;
    chip.style.animation = "none"; void chip.offsetWidth; chip.style.animation = "";   // replay the pop-in animation
    zone.classList.add("has-file");
    $(".hint", zone).hidden = true;
    updateCompareButton();
  }

  function clearFile(role) {
    state.files[role] = null;
    const zone = $("#drop-" + role);
    $("#file-" + role).value = "";
    $(".chip", zone).hidden = true;
    $(".hint", zone).hidden = false;
    zone.classList.remove("has-file");
    updateCompareButton();
  }

  function setupDropZone(role) {
    const zone = $("#drop-" + role);
    const input = $("#file-" + role);
    zone.addEventListener("click", (e) => { if (!e.target.closest(".chip-x")) input.click(); });
    zone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); }
    });
    input.addEventListener("change", () => { setFile(role, input.files[0]); });
    $(".chip-x", zone).addEventListener("click", (e) => { e.stopPropagation(); clearFile(role); });
    ["dragenter", "dragover"].forEach((type) => zone.addEventListener(type, (e) => {
      e.preventDefault(); zone.classList.add("dragover");
    }));
    ["dragleave", "drop"].forEach((type) => zone.addEventListener(type, (e) => {
      e.preventDefault(); zone.classList.remove("dragover");
    }));
    zone.addEventListener("drop", (e) => setFile(role, e.dataTransfer.files[0]));
  }

  // ---------------------------------------------------------------- calling the server
  async function compare() {
    const s = readSettings();
    if (s.similar_threshold > s.paraphrase_threshold) {
      toast("The similar-meaning threshold cannot be higher than the paraphrase threshold."); return;
    }
    if (s.review_pct > s.plagiarized_pct) {
      toast("The 'Possibly plagiarized' level cannot be higher than the 'Plagiarized' level."); return;
    }
    const form = new FormData();
    form.append("original", state.files.original);
    form.append("suspect", state.files.suspect);
    form.append("settings", JSON.stringify(s));

    showLoader(true);
    $("#compare").disabled = true;
    try {
      const response = await fetch(`${API}/api/compare`, { method: "POST", body: form });
      let data = null;
      try { data = await response.json(); } catch (_) { /* not JSON */ }
      if (!response.ok) throw new Error((data && data.error) || `The server returned an error (${response.status}).`);
      state.data = data;
      render(data);
    } catch (err) {
      toast(err instanceof TypeError ? BACKEND_HELP : err.message || "Something went wrong.");
    } finally {
      showLoader(false);
      updateCompareButton();
    }
  }

  // ---------------------------------------------------------------- rendering the results
  function render(data) {
    const S = data.summary;
    state.finalDone = false;
    state.limit = PAGE_SIZE;
    state.filters = new Set(["Exact match", "Paraphrased", "Semantically similar"]);
    $("#search").value = "";
    $("#sort").value = "order";

    $("#res-names").textContent = `Original: ${data.names.original}   |   Suspected: ${data.names.suspect}`;
    renderMetrics(S);
    renderSummaryTab(data);
    renderFilters(data);
    renderMatches();
    renderPassages(data);
    renderGlossary(data);
    renderFinal(data);

    $("#toast").hidden = true;                                   // clear any earlier error message

    // Reveal the results, restart the scroll-reveal animations and scroll down to them.
    $("#upload").hidden = true;                                  // one step at a time: results replace the upload card
    $("#disclaimer").hidden = true;
    $("#results").hidden = false;
    $$("#results .reveal").forEach((el) => el.classList.remove("in"));
    observeReveals($("#results"));
    activateTab("summary");
    window.scrollTo({ top: 0, behavior: "auto" });
  }

  function renderMetrics(S) {
    const items = [
      ["Sentences checked", S["Suspect sentences analysed"], null],
      ["Exact matches", S["Exact matches"], S["Exact matches (% of suspect sentences)"]],
      ["Paraphrased", S["Paraphrased sentences"], S["Paraphrased (% of suspect sentences)"]],
      ["Similar meaning", S["Semantically similar sentences"], S["Semantically similar (% of suspect sentences)"]],
      ["Similar passages", S["Similar passages found"], null],
    ];
    const box = $("#metrics");
    box.replaceChildren();
    items.forEach(([label, value, pct], i) => {
      const number = h("b", {}, "0");
      const card = h("div", { class: "metric" }, number, h("span", {}, label),
        pct == null ? null : h("small", {}, `${pct}% of sentences`));
      card.style.setProperty("--i", i);
      box.append(card);
      countUp(number, value, { duration: 1100 });
    });
  }

  function renderSummaryTab(data) {
    const S = data.summary;
    const plain = $("#plain-summary");
    plain.replaceChildren();
    data.plain_summary.forEach((line, i) => {
      const p = h("p", {}, line);
      p.style.setProperty("--i", i);
      plain.append(p);
    });

    // Stacked bar: one coloured segment per sentence type. Width is set after a paint so it animates.
    // Each legend row also gets its own small bar that fills in, one after another.
    const total = S["Suspect sentences analysed"] || 1;
    const parts = [
      ["Exact match", S["Exact matches"]],
      ["Paraphrased", S["Paraphrased sentences"]],
      ["Semantically similar", S["Semantically similar sentences"]],
      ["Not flagged", S["Not flagged"]],
    ];
    const bar = $("#stack-bar");
    const legend = $("#legend");
    bar.replaceChildren();
    legend.replaceChildren();
    const fills = [];
    const segments = parts.map(([label, count], i) => {
      const pct = (100 * count) / total;
      const seg = h("div", { title: `${label}: ${count}` });
      seg.style.background = TYPES[label].color;
      bar.append(seg);

      const swatch = h("i");
      swatch.style.background = TYPES[label].color;
      const fill = h("span", { class: "lg-fill" });
      fill.style.background = TYPES[label].color;
      const num = h("em", {}, "0");
      const row = h("li", {}, swatch, h("div", { class: "lg-main" },
        h("div", { class: "lg-top" }, h("span", {}, label), num),
        h("div", { class: "lg-track" }, fill)));
      row.style.setProperty("--i", i);
      legend.append(row);
      fills.push([fill, pct]);
      countUp(num, count, { duration: 1100 });
      // show "count (pct%)" once the count-up has finished
      setTimeout(() => { num.textContent = `${count}  (${pct.toFixed(1)}%)`; }, reduceMotion ? 0 : 1150);
      return [seg, pct];
    });
    afterPaint(() => {
      segments.forEach(([seg, width]) => { seg.style.width = width + "%"; });
      fills.forEach(([el, width]) => { el.style.width = width + "%"; });
    });
  }

  // ----- matching sentences tab
  function renderFilters(data) {
    const box = $("#filters");
    box.replaceChildren();
    for (const label of Object.keys(TYPES)) {
      const count = data.sentences.filter((m) => m.label === label).length;
      const dot = h("i");
      dot.style.background = TYPES[label].color;
      const chip = h("button", { type: "button", class: "fchip", "aria-pressed": String(state.filters.has(label)) },
        dot, `${label} (${count})`);
      chip.addEventListener("click", () => {
        if (state.filters.has(label)) state.filters.delete(label); else state.filters.add(label);
        chip.setAttribute("aria-pressed", String(state.filters.has(label)));
        state.limit = PAGE_SIZE;
        renderMatches();
      });
      box.append(chip);
    }
  }

  /** Mark the words that appear in both sentences, so the reader sees what is shared. */
  function highlight(text, otherText) {
    const wordRe = /[\p{L}\p{N}']+/gu;
    const other = new Set((otherText.toLowerCase().match(wordRe) || []));
    const frag = document.createDocumentFragment();
    for (const part of text.split(/([\p{L}\p{N}']+)/u)) {
      if (part.length > 3 && other.has(part.toLowerCase())) frag.append(h("mark", {}, part));
      else if (part) frag.append(part);
    }
    return frag;
  }

  function buildCard({ tagLabel, tagClass, ids, cosine, suspectText, originalText, open = false, delay = 0 }) {
    const fill = h("i");
    const head = h("button", { type: "button", class: "match-head", "aria-expanded": String(open) },
      h("span", { class: "tag " + tagClass }, tagLabel),
      h("span", { class: "ids" }, ids),
      h("span", { class: "score" }, h("span", { class: "score-bar" }, fill), cosine.toFixed(2)),
      h("span", { class: "chev" }));
    const body = h("div", { class: "match-body" },
      h("div", {}, h("h5", {}, "Suspected document"), h("p", {}, highlight(suspectText, originalText))),
      h("div", {}, h("h5", {}, "Closest text in the original"), h("p", {}, highlight(originalText, suspectText))));
    const card = h("article", { class: "match" + (open ? " open" : "") }, head, h("div", { class: "match-wrap" }, body));
    card.style.setProperty("--i", delay);
    head.addEventListener("click", () => {
      const isOpen = card.classList.toggle("open");
      head.setAttribute("aria-expanded", String(isOpen));
    });
    afterPaint(() => { fill.style.width = Math.max(0, Math.min(1, cosine)) * 100 + "%"; });
    return card;
  }

  function renderMatches() {
    const query = $("#search").value.trim().toLowerCase();
    let rows = state.data.sentences.filter((m) => state.filters.has(m.label) &&
      (!query || m.suspect_text.toLowerCase().includes(query) || m.original_text.toLowerCase().includes(query)));
    if ($("#sort").value === "score") rows = [...rows].sort((a, b) => b.cosine - a.cosine);

    const list = $("#match-list");
    list.replaceChildren();
    $("#shown-count").textContent = rows.length
      ? `${rows.length} sentence(s) match your filters. Words shared by both texts are highlighted when you open a row.`
      : "";
    if (!rows.length) {
      list.append(h("p", { class: "empty" }, "No sentences match these filters."));
    }
    rows.slice(0, state.limit).forEach((m, i) => {
      const type = TYPES[m.label];
      list.append(buildCard({
        tagLabel: m.label, tagClass: type.cls,
        ids: `Suspected #${m.suspect_number}  →  Original #${m.original_number}`,
        cosine: m.cosine, suspectText: m.suspect_text, originalText: m.original_text, delay: i % 12,
      }));
    });
    $("#more").hidden = rows.length <= state.limit;
  }

  // ----- passages & glossary
  function renderPassages(data) {
    const list = $("#passage-list");
    list.replaceChildren();
    if (data.window_size < 2) {
      list.append(h("p", { class: "empty" }, "Passage matching is turned off (passage size is below 2)."));
    } else if (!data.passages.length) {
      list.append(h("p", { class: "empty" }, "No longer passages were close enough in meaning to the original."));
    }
    data.passages.forEach((p, i) => list.append(buildCard({
      tagLabel: "Similar passage", tagClass: "t-sim",
      ids: `Suspected sentences ${p.suspect_range}  →  Original ${p.original_range}`,
      cosine: p.cosine, suspectText: p.suspect_text, originalText: p.original_text, open: true, delay: i % 12,
    })));
  }

  function renderGlossary(data) {
    const dl = $("#glossary");
    dl.replaceChildren();
    for (const [term, meaning] of data.glossary) dl.append(h("dt", {}, term), h("dd", {}, meaning));
  }

  // ----- final result (the end of the page)
  function renderFinal(data) {
    const S = data.summary;
    $("#ring-fg").style.strokeDashoffset = RING_LENGTH;        // empty ring until the user scrolls here
    $("#ring-num").textContent = "0.0%";
    const badge = $("#badge");
    badge.className = "badge";
    badge.textContent = data.verdict.label.toUpperCase();
    badge.style.color = data.verdict.fg;
    badge.style.background = data.verdict.bg;
    $("#verdict-text").textContent = data.verdict.explanation;
    const steps = $("#next-steps");
    steps.replaceChildren(...data.verdict.next_steps.map((s) => h("li", {}, s)));
    $("#final-note").textContent = "Please note: " + data.disclaimer;
    $("#dl-pdf").href = `${API}/api/report/${data.id}/report.pdf`;
    $("#dl-csv").href = `${API}/api/report/${data.id}/report.csv`;
    $("#dl-sent").href = `${API}/api/report/${data.id}/sentences.csv`;
    $("#final").dataset.pct = S["Plagiarism percentage"];
  }

  /** Runs once, when the final card scrolls into view: fills the ring, counts up, pops the badge. */
  function animateFinal() {
    if (state.finalDone || !state.data) return;
    state.finalDone = true;
    const pct = Number($("#final").dataset.pct) || 0;
    $("#ring-fg").style.strokeDashoffset = RING_LENGTH * (1 - pct / 100);
    countUp($("#ring-num"), pct, { duration: 1800, decimals: 1, suffix: "%" });
    setTimeout(() => {
      const badge = $("#badge");
      badge.classList.add("show");
      if (state.data.verdict.label !== "Not plagiarized") badge.classList.add("alert");
      else confetti();
    }, reduceMotion ? 0 : 900);
  }

  // ---------------------------------------------------------------- tabs
  function moveGlider(tab) {
    const glider = $(".tab-glider");
    glider.style.left = tab.offsetLeft + "px";
    glider.style.width = tab.offsetWidth + "px";
  }
  function activateTab(name) {
    $$(".tab").forEach((tab) => {
      const on = tab.dataset.tab === name;
      tab.classList.toggle("active", on);
      tab.setAttribute("aria-selected", String(on));
      if (on) requestAnimationFrame(() => moveGlider(tab));
    });
    $$(".panel").forEach((panel) => {
      const on = panel.id === "panel-" + name;
      panel.classList.toggle("active", on);
      panel.hidden = !on;
    });
  }
  function setupTabs() {
    const tabs = $$(".tab");
    tabs.forEach((tab, i) => {
      tab.addEventListener("click", () => activateTab(tab.dataset.tab));
      tab.addEventListener("keydown", (e) => {                    // arrow keys move between tabs
        const next = e.key === "ArrowRight" ? tabs[(i + 1) % tabs.length]
                   : e.key === "ArrowLeft" ? tabs[(i - 1 + tabs.length) % tabs.length] : null;
        if (next) { e.preventDefault(); next.focus(); activateTab(next.dataset.tab); }
      });
    });
    window.addEventListener("resize", () => { const t = $(".tab.active"); if (t) moveGlider(t); });
  }

  // ---------------------------------------------------------------- landing -> upload (no scrolling)
  /** Replay the "arrive" animation on the upload card and put the page at the top. */
  function showUpload() {
    const card = $("#upload");
    $("#disclaimer").hidden = false;
    card.hidden = false;
    card.classList.remove("arrive"); void card.offsetWidth; card.classList.add("arrive");
    window.scrollTo({ top: 0, behavior: "auto" });
  }
  function startChecking(e) {
    e.preventDefault();
    const hero = $(".hero");
    const enter = () => {
      hero.hidden = true;
      document.body.classList.add("started");
      $("#app").hidden = false;
      showUpload();
    };
    if (reduceMotion) { enter(); return; }
    hero.classList.add("leaving");
    setTimeout(enter, 450);
  }

  // ---------------------------------------------------------------- extra motion & polish
  /** Thin bar at the top of the page that fills as you scroll. */
  function setupScrollProgress() {
    const bar = $("#scroll-progress");
    const update = () => {
      const max = document.documentElement.scrollHeight - window.innerHeight;
      bar.style.transform = `scaleX(${max > 0 ? Math.min(1, window.scrollY / max) : 0})`;
    };
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    update();
  }

  /** Small glowing dots drifting upwards in the hero banner. */
  function setupParticles() {
    if (reduceMotion) return;
    const box = $("#particles");
    for (let i = 0; i < 22; i++) {
      const dot = h("i");
      const size = 4 + Math.random() * 10;
      dot.style.width = dot.style.height = size + "px";
      dot.style.left = Math.random() * 100 + "%";
      dot.style.animationDuration = 9 + Math.random() * 12 + "s";
      dot.style.animationDelay = -Math.random() * 20 + "s";
      box.append(dot);
    }
  }

  /** Gentle 3D tilt that follows the mouse (drop zones and metric cards). */
  function setupTilt() {
    if (reduceMotion || !window.matchMedia("(hover: hover)").matches) return;
    document.addEventListener("pointermove", (e) => {
      const el = e.target.closest && e.target.closest(".drop:not(.dragover), .metric");
      $$(".tilting").forEach((other) => {
        if (other !== el) { other.classList.remove("tilting"); other.style.transform = ""; }
      });
      if (!el) return;
      const r = el.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width - 0.5;
      const y = (e.clientY - r.top) / r.height - 0.5;
      el.classList.add("tilting");
      el.style.transform = `perspective(700px) rotateX(${(-y * 7).toFixed(2)}deg) rotateY(${(x * 7).toFixed(2)}deg) translateY(-4px)`;
    });
  }

  /** Ripple that spreads from the click point on every button. */
  function setupRipples() {
    document.addEventListener("click", (e) => {
      const btn = e.target.closest(".btn");
      if (!btn || btn.disabled || reduceMotion) return;
      const r = btn.getBoundingClientRect();
      const size = Math.max(r.width, r.height) * 2;
      const wave = h("span", { class: "ripple" });
      wave.style.width = wave.style.height = size + "px";
      wave.style.left = e.clientX - r.left - size / 2 + "px";
      wave.style.top = e.clientY - r.top - size / 2 + "px";
      btn.append(wave);
      setTimeout(() => wave.remove(), 650);
    });
  }

  /** A burst of purple confetti from the ring (used for a clean "Not plagiarized" result). */
  function confetti() {
    if (reduceMotion) return;
    const anchor = $(".ring-wrap").getBoundingClientRect();
    const colors = ["#7c3aed", "#a78bfa", "#c4b5fd", "#f0abfc", "#818cf8", "#4c1d95"];
    for (let i = 0; i < 36; i++) {
      const piece = h("i", { class: "confetti" });
      const angle = Math.random() * Math.PI * 2;
      const dist = 90 + Math.random() * 150;
      piece.style.left = anchor.left + anchor.width / 2 + "px";
      piece.style.top = anchor.top + anchor.height / 2 + "px";
      piece.style.background = colors[i % colors.length];
      piece.style.setProperty("--dx", Math.cos(angle) * dist + "px");
      piece.style.setProperty("--dy", Math.sin(angle) * dist - 40 + "px");
      piece.style.setProperty("--rot", Math.random() * 720 - 360 + "deg");
      document.body.append(piece);
      setTimeout(() => piece.remove(), 1500);
    }
  }

  // ---------------------------------------------------------------- start-up
  async function init() {
    // Dropping a file outside a drop zone would make the browser open it; block that.
    ["dragover", "drop"].forEach((type) => window.addEventListener(type, (e) => e.preventDefault()));

    try {
      const response = await fetch(`${API}/api/config`);
      state.config = await response.json();
    } catch (_) {
      toast(BACKEND_HELP, 12000);
      return;
    }
    const exts = state.config.extensions.map((e) => "." + e);
    $("#types-line").textContent = `Supported file types: ${exts.join(", ")}. Maximum ${state.config.max_upload_mb} MB in total.`;
    $("#disclaimer").textContent = state.config.disclaimer;
    ["original", "suspect"].forEach((role) => {
      $("#file-" + role).setAttribute("accept", exts.join(","));
      setupDropZone(role);
    });
    bindSliders();
    applyDefaults();
    setupTabs();

    $("#compare").addEventListener("click", compare);
    $("#more").addEventListener("click", () => { state.limit += PAGE_SIZE; renderMatches(); });
    $("#search").addEventListener("input", () => { state.limit = PAGE_SIZE; renderMatches(); });
    $("#sort").addEventListener("change", renderMatches);
    $("#new-compare").addEventListener("click", () => {
      clearFile("original"); clearFile("suspect");
      $("#results").hidden = true;
      showUpload();
    });
    observeReveals();
  }

  $("#start").addEventListener("click", startChecking);
  setupScrollProgress();
  setupParticles();
  setupTilt();
  setupRipples();
  init();
})();
