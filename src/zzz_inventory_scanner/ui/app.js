"use strict";
// Text from the game reaches the page only through textContent, never as markup.
const COLUMNS = 9, SHOWN_ROWS = 4, POLL_MS = 150, GAME_MS = 3000;
const $ = (id) => document.getElementById(id);
const app = { phase: "ready", discs: new Map(), pictures: {}, chosen: null, preview: null, follow: true, info: null, form: null, checks: 0,
  changes: { since: "", fresh: new Set(), gone: [] }, onlyNew: false };
let api;

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function toast(text, ms = 3500) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { $("toast").hidden = true; }, ms);
}

// ---- header
function showState(state) {
  const was = app.phase;
  app.phase = state.phase;
  $("title").textContent = state.title;
  if (state.count) $("title").append(" ", el("b", { className: "tick", textContent: state.count }));
  $("countdown").hidden = !state.count;
  $("countdown").replaceChildren(...(state.count ? [el("b", { textContent: state.count })] : []));
  $("text").textContent = state.text;
  $("count").textContent = `${state.read} disc${state.read === 1 ? "" : "s"} read`;
  $("flagged").textContent = `${state.flagged} to check`;
  $("flagged").hidden = !state.flagged;
  $("fae").hidden = !state.exportable;
  for (const button of document.querySelectorAll("[data-when]")) button.hidden = !button.dataset.when.split(" ").includes(app.phase);
  const busy = app.phase !== "ready";
  $("top-only").disabled = $("calibrate").disabled = busy;
  if (busy && was === "ready") { app.follow = true; app.preview = null; $("settings").hidden = $("toast").hidden = true; clearFilters(); }
  if (!busy && was !== "ready") {
    const flagged = [...app.discs.values()].find((d) => !d.ok);
    if (flagged && !app.preview) app.chosen = flagged.id;
  }
  if (busy !== (was !== "ready")) { drawWall(); drawPanel(); }
}

async function checkGame() {
  if (app.phase !== "ready" || document.hidden) return;
  showGame(await api.game());
}
function showGame(game) {
  $("game").textContent = game.text;
  $("game").className = game.found ? "muted" : "warn";
}

// ---- wall
const place = (disc) => disc.row * COLUMNS + disc.col;
const byPlace = () => [...app.discs.values()].sort((a, b) => place(a) - place(b));

function tile(disc) {
  const button = el("button", { className: "tile" });
  if (!disc) {
    button.classList.add("empty");
    button.disabled = true;
    button.setAttribute("aria-label", "Not read");
    return button;
  }
  const fresh = app.changes.fresh.has(disc.id);
  const picture = app.pictures[disc.picture];
  if (picture) button.append(el("img", { src: picture, alt: "", draggable: false }));
  button.append(el("span", { textContent: disc.slot }));
  if (!disc.ok) button.append(el("span", { className: "flag", textContent: "!" }));
  if (fresh) button.append(el("span", { className: "new", textContent: "New" }));
  button.dataset.id = disc.id;
  button.setAttribute("aria-label", `${disc.name}, slot ${disc.slot}${fresh ? ", new" : ""}${disc.ok ? "" : ", needs a check"}`);
  mark(button, disc.id === app.chosen);
  button.onclick = () => { app.follow = false; choose(disc.id); };
  button.ondblclick = () => { if (app.phase === "ready") openFix(app.discs.get(disc.id)); };
  return button;
}
function mark(button, on) { button.setAttribute("aria-pressed", on); button.tabIndex = on ? 0 : -1; }
const tileOf = (id) => id && [...$("wall").children].find((t) => t.dataset.id === id);

function drawWall() {
  const filtering = isFiltering();
  let shown;
  if (filtering) shown = byPlace().filter(matches);
  else {
    const spots = new Map([...app.discs.values()].map((d) => [place(d), d]));
    let rows = Math.floor(Math.max(-1, ...spots.keys()) / COLUMNS) + 1;
    if (app.phase !== "ready" || !spots.size) rows = Math.max(SHOWN_ROWS, rows);
    shown = Array.from({ length: rows * COLUMNS }, (_, i) => spots.get(i));
  }
  $("wall").replaceChildren(...shown.map(tile));
  if (!tileOf(app.chosen)) { const first = $("wall").querySelector(".tile:enabled"); if (first) first.tabIndex = 0; }
  $("filters").hidden = app.phase !== "ready" || !app.discs.size;
  $("matches").textContent = filtering ? `${shown.length}/${app.discs.size}` : "";
  $("clear").hidden = !filtering;
}

function updateTile(disc) {
  const old = tileOf(disc.id) || (isFiltering() ? null : $("wall").children[place(disc)]);
  if (old) old.replaceWith(tile(disc)); else drawWall();
}

function moveChoice(event) {
  const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -COLUMNS, ArrowDown: COLUMNS }[event.key];
  if (event.key === "Enter" && app.phase === "ready" && app.discs.has(document.activeElement.dataset.id)) {
    event.preventDefault();
    choose(document.activeElement.dataset.id);
    openFix(app.discs.get(app.chosen));
  }
  if (!step) return;
  event.preventDefault();
  const tiles = [...$("wall").children];
  const next = tiles[tiles.indexOf(document.activeElement) + step];
  if (next?.dataset.id) { app.follow = false; choose(next.dataset.id); next.focus(); }
}

// ---- filters
const FILTERS = { "by-set": (d) => [d.name], "by-slot": (d) => [String(d.slot)], "by-main": (d) => [d.main.name + (hasTwin(d.main) ? "%" : "")],
  "by-sub": (d) => d.subs.map((s) => s.name + (hasTwin(s) ? "%" : "")) };
const NAMES = { "by-set": "Any set", "by-slot": "Any slot", "by-main": "Any main stat", "by-sub": "Any substat" };
const hasTwin = (stat) => ["HP", "ATK", "DEF"].includes(stat.name) && stat.value.endsWith("%");
const isFiltering = () => app.phase === "ready" && ($("find").value.trim() !== "" || app.onlyNew || Object.keys(FILTERS).some((id) => $(id).value));

function matches(disc) {
  if (app.onlyNew && !app.changes.fresh.has(disc.id)) return false;
  if (!Object.entries(FILTERS).every(([id, of]) => !$(id).value || of(disc).includes($(id).value))) return false;
  const text = [disc.name, `slot ${disc.slot}`, disc.rank, disc.agent || "", ...[disc.main, ...disc.subs].map((s) => [s.name, s.plus, s.value].filter(Boolean).join(" "))].join(", ").toLowerCase();
  const wanted = $("find").value.trim().toLowerCase();
  // "crit rate +2" means exactly that. Words without an upgrade may be spread over the disc: "swing slot 4".
  return text.includes(wanted) || (!wanted.includes("+") && wanted.split(/\s+/).every((word) => text.includes(word)));
}

function fillFilters() {
  for (const [id, of] of Object.entries(FILTERS)) {
    const values = [...new Set([...app.discs.values()].flatMap(of))].sort((a, b) => a.localeCompare(b));
    const kept = values.includes($(id).value) ? $(id).value : "";
    options($(id), [["", NAMES[id]], ...values.map((v) => [v, id === "by-slot" ? `Slot ${v}` : v])], kept);
  }
}

function clearFilters() {
  $("find").value = "";
  for (const id of Object.keys(FILTERS)) $(id).value = "";
  setOnlyNew(false);
}
function setOnlyNew(on) { app.onlyNew = on; $("by-new").setAttribute("aria-pressed", on); }

// ---- compared with the scan before
function showChanges(event) {
  Object.assign(app.pictures, event.pictures);
  app.changes = { since: event.since, fresh: new Set(event.fresh), gone: event.gone };
  if (!event.fresh.length) setOnlyNew(false);
  $("by-new").hidden = !event.fresh.length;
  $("by-new").textContent = `${event.fresh.length} new`;
  $("by-new").title = `Compared with the scan from ${event.since}`;
  $("gone").hidden = !event.gone.length;
  $("gone").textContent = `${event.gone.length} gone`;
  drawWall();
}

function openGone() {
  $("gone-text").textContent = `In the scan from ${app.changes.since}, but not in this one. A disc you upgraded or changed counts as gone and new.`;
  $("gone-discs").replaceChildren(...app.changes.gone.map((disc) => el("div", { className: "old" },
    el("img", { src: app.pictures[disc.picture] || "", alt: "" }),
    el("span", {}, el("strong", { textContent: disc.name }), el("small", { textContent: `Slot ${disc.slot}, ${disc.main.name} ${disc.main.value}` }),
      el("small", { textContent: disc.subs.map((s) => `${s.name}${s.plus ? ` ${s.plus}` : ""} ${s.value}`).join(", ") })))));
  $("gone-list").showModal();
}

function choose(id) {
  for (const old of $("wall").querySelectorAll("[aria-pressed=true], [tabindex='0']")) mark(old, false);
  app.chosen = id;
  app.preview = null;
  $("settings").hidden = true;
  const chosen = tileOf(id);
  if (chosen) mark(chosen, true);
  drawPanel();
}

function showDiscs(event) {
  Object.assign(app.pictures, event.pictures);
  if (event.reset) {
    app.discs = new Map(event.discs.map((d) => [d.id, d]));
    if (!app.discs.has(app.chosen)) app.chosen = (event.discs.find((d) => !d.ok) || event.discs[0] || {}).id ?? null;
    clearFilters();
    fillFilters();
    drawWall();
    drawPanel();
    return;
  }
  for (const disc of event.discs) { app.discs.set(disc.id, disc); updateTile(disc); }
  if (app.phase === "ready") fillFilters();
  const newest = event.discs.at(-1);
  if (app.phase !== "ready" && app.follow && newest) {
    choose(newest.id);
    tileOf(newest.id)?.scrollIntoView({ block: "nearest" });
  } else drawPanel();
}

// ---- disc panel
const statLine = (stat, first) => el("div", { className: first ? "stat first" : "stat" },
  el("span", {}, stat.name, " ", el("b", { textContent: stat.plus || "" })), el("span", { textContent: stat.value }));

function drawPanel() {
  const disc = app.preview?.disc || app.discs.get(app.chosen);
  $("panel").hidden = !$("settings").hidden;
  if (!disc) {
    $("panel").replaceChildren(el("p", { className: "muted", textContent: "Each disc lands here in the same spot it has in your storage." }));
    return;
  }
  const parts = [];
  const picture = app.preview?.picture || app.pictures[disc.picture];
  if (picture) parts.push(el("div", { className: "art" }, el("img", { src: picture, alt: "" })));
  const under = el("span", { className: "muted", textContent: `Slot ${disc.slot}, ${disc.rank}` });
  parts.push(el("div", {}, el("h2", { textContent: disc.name }), under));
  if (app.changes.fresh.has(disc.id) && !app.preview) parts.push(el("span", { className: "tag", textContent: `New since ${app.changes.since}` }));
  if (disc.agent) parts.push(el("span", { textContent: `Worn by ${disc.agent}` }));
  if (disc.corrected) parts.push(el("span", { className: "tag", textContent: "Corrected by you" }));
  parts.push(statLine(disc.main, true), el("div", { className: "stats" }, ...disc.subs.map((s) => statLine(s))));
  for (const problem of disc.problems) parts.push(el("p", { className: "warn", textContent: problem }));
  if (app.preview) {
    if (!disc.ok) parts.push(el("img", { className: "shot", src: app.preview.card, alt: "Screenshot of the disc" }));
  } else if (app.phase === "ready") {
    parts.push(el("button", { className: disc.ok ? "" : "alert", textContent: "Correct this disc", onclick: () => openFix(disc) }));
  }
  $("panel").replaceChildren(...parts);
}

function toggleSettings(open) {
  $("settings").hidden = !open;
  drawPanel();
}

// ---- correcting
const options = (select, items, chosen) => {
  select.replaceChildren(...items.map(([value, text]) => el("option", { value, textContent: text })));
  select.value = chosen;
};

async function openFix(disc) {
  const form = structuredClone(disc.form);
  while (form.subs.length < 4) form.subs.push({ key: "", plus: 0 });
  app.form = { id: disc.id, ...form };
  $("fix-card").removeAttribute("src");
  drawFix();
  $("fix").showModal();
  const card = await api.card(disc.id);
  if (app.form?.id === disc.id) $("fix-card").src = card;
}

function drawFix() {
  const form = app.form, info = app.info;
  options($("fix-set"), [...(form.set ? [] : [["", "Choose a set"]]), ...info.sets.map((s) => [s, s])], form.set);
  options($("fix-slot"), Object.keys(info.mains).map((s) => [s, s]), form.slot);
  options($("fix-rarity"), Object.keys(info.maxLevel).map((r) => [r, r]), form.rarity);
  options($("fix-level"), Array.from({ length: info.maxLevel[form.rarity] + 1 }, (_, i) => [i, i]), form.level);
  options($("fix-main"), info.mains[form.slot].map((m) => [m.key, m.name]), form.main);
  $("fix-subs").replaceChildren(...form.subs.map((sub, i) => {
    const select = el("select", { ariaLabel: `Substat ${i + 1}`, onchange: (e) => { sub.key = e.target.value; if (!sub.key) sub.plus = 0; drawFix(); } });
    options(select, [["", "None"], ...info.subs.map((s) => [s.key, s.name])], sub.key);
    const step = (by, text, label, off) => el("button", { type: "button", textContent: text, ariaLabel: label, disabled: off || !sub.key,
      onclick: () => { sub.plus += by; drawFix(); $("fix-subs").children[i].querySelectorAll("button")[by < 0 ? 0 : 1].focus(); } });
    return el("div", { className: "sub" }, select, step(-1, "−", "One upgrade less", sub.plus < 1),
      el("b", { textContent: `+${sub.plus}` }), step(1, "+", "One upgrade more", sub.plus > 4), el("output"));
  }));
  checkFix();
}

async function checkFix() {
  const form = app.form, turn = ++app.checks;
  $("fix-save").disabled = true;
  const result = form.set ? await api.check(form) : { main: "", subs: [], problems: ["Choose the set."] };
  if (turn !== app.checks || form !== app.form) return;
  $("fix-main-value").textContent = result.main;
  [...$("fix-subs").children].forEach((row, i) => { row.querySelector("output").textContent = result.subs[i] || ""; });
  $("fix-problems").replaceChildren(...result.problems.map((p) => el("p", { textContent: p })));
  $("fix-save").disabled = result.problems.length > 0;
}

function fixKeys(event) {
  if (event.key === "Enter" && event.ctrlKey && !$("fix-save").disabled) { event.preventDefault(); saveFix(); }
  const by = { "+": 1, "=": 1, "-": -1 }[event.key], row = event.target.closest(".sub");
  if (!by || !row) return;
  event.preventDefault();
  const sub = app.form.subs[[...$("fix-subs").children].indexOf(row)], at = [...row.parentNode.children].indexOf(row);
  if (sub.key && sub.plus + by >= 0 && sub.plus + by <= 5) { sub.plus += by; drawFix(); $("fix-subs").children[at].querySelector("select").focus(); }
}

function closeFix() { app.form = null; app.checks += 1; $("fix").close(); }

async function saveFix() {
  $("fix-save").disabled = true;
  const result = await api.correct(app.form.id, app.form);
  if (result.problems.length) {
    $("fix-problems").replaceChildren(...result.problems.map((p) => el("p", { textContent: p })));
    return;
  }
  const id = app.form.id;
  closeFix();
  await poll();
  tileOf(id)?.focus();
  toast("Disc corrected");
}

// ---- game language
function drawLanguages() {
  for (const select of document.querySelectorAll("select.language")) {
    options(select, app.info.languages.map((l) => [l.code, l.megabytes ? `${l.name} (downloads ${l.megabytes} MB)` : l.name]), app.info.language);
    select.onchange = async () => {
      const r = await api.set_language(select.value);
      if (r.error) { toast(r.error); drawLanguages(); }
    };
  }
}
function showLanguage(event) {
  app.info.language = event.language;
  if (event.percent !== null) { toast(`Downloading the text model: ${event.percent}%`); return; }
  if (event.done) app.info.languages = event.done;
  drawLanguages();
  toast(event.text, 6000);
}

// ---- new sets
const waiting = [];
function showSets(event) {
  app.info.sets = event.sets;
  if (event.added) toast(`New set added: ${event.added}`, 8000);
  if (event.ask) waiting.push(event.ask);
  drawNewSet();
}
function drawNewSet() {
  const next = waiting[0];
  $("newset").hidden = !next;
  if (next) $("newset-text").textContent = `The game has a new set, ${next.name}. The optimizer does not list it yet, so its key "${next.key}" follows the usual pattern but is not confirmed.`;
}

// ---- accuracy check
const statText = (d) => `${d.main.name} ${d.main.value}; ${d.subs.map((s) => `${s.name}${s.plus ? ` ${s.plus}` : ""} ${s.value}`).join(", ")}`;
async function runShowcase(event) {
  event.preventDefault();
  $("showcase-go").disabled = true;
  $("showcase-result").replaceChildren(el("p", { className: "muted", textContent: "Asking Enka..." }));
  const r = await api.check_showcase($("uid").value);
  $("showcase-go").disabled = false;
  if (r.error) { $("showcase-result").replaceChildren(el("p", { className: "warn", textContent: r.error })); return; }
  app.info.settings.uid = $("uid").value.trim();
  const total = r.same + r.different.length + r.missing.length;
  const parts = [el("h3", { textContent: `${r.same} of ${total} showcased discs match your scan exactly` })];
  if (r.skipped) parts.push(el("small", { textContent: `${r.skipped} below S-rank level 15 left out, because the scan leaves them out too.` }));
  for (const d of r.different) parts.push(el("div", { className: "old" }, el("span", {}, el("strong", { textContent: `${d.agent}: ${d.disc.name}, slot ${d.disc.slot}` }),
    el("small", { textContent: `Showcase: ${statText(d.disc)}` }), el("small", { textContent: `Scan: ${statText(d.scanned)}` })),
    el("button", { textContent: "Show", onclick: () => { $("showcase").close(); clearFilters(); drawWall(); choose(d.id); tileOf(d.id)?.scrollIntoView({ block: "nearest" }); } })));
  for (const d of r.missing) parts.push(el("div", { className: "old" }, el("span", {}, el("strong", { textContent: `Not in the scan: ${d.agent}'s ${d.disc.name}, slot ${d.disc.slot}` }), el("small", { textContent: statText(d.disc) }))));
  if (r.different.length + r.missing.length) parts.push(el("small", { textContent: "Discs you changed since the scan differ too. The showcase itself can lag a few minutes behind the game." }));
  $("showcase-result").replaceChildren(...parts);
}

// ---- setup check, history, settings
let screenCheck = null;
async function openSetup() {
  if (!$("setup").open) $("setup").showModal();
  const checks = await api.setup();
  const all = [...checks, screenCheck || { ok: null, name: "Disc storage", text: "Open Storage > Drive Discs in the game, sorted by highest level first, then check it." }];
  $("checks").replaceChildren(...all.map((c) => el("div", { className: "check" },
    el("i", { className: c.ok === null ? "" : c.ok ? "yes" : "no", textContent: c.ok === null ? "?" : c.ok ? "✓" : "!", ariaLabel: c.ok === null ? "Not checked" : c.ok ? "Ready" : "Needs attention" }),
    el("span", {}, el("strong", { textContent: c.name }), el("small", { textContent: c.text })),
    ...(c.link ? [el("button", { textContent: "Get it", onclick: () => api.open_link(c.link) })] : []))));
  $("setup-screen").disabled = !checks.every((c) => c.ok);
}
async function runScreenCheck() {
  $("setup-screen").disabled = true;
  screenCheck = await api.check_screen();
  openSetup();
}
function closeSetup() { $("setup").close(); setting("setup_done", true); }

async function openHistory() {
  const scans = await api.history();
  $("scans").replaceChildren(...(scans.length ? scans.map((s) => el("div", { className: "scan" },
    el("span", {}, el("strong", { textContent: s.when }),
      el("small", { textContent: `${s.mode === "test" ? "4-row test" : s.complete ? "Full scan" : s.flagged ? "Full scan, some discs to check" : "Not complete"}, ${s.discs} disc${s.discs === 1 ? "" : "s"}` })),
    s.open ? el("span", { className: "tag", style: "flex:none", textContent: "Showing" })
      : el("button", { textContent: "Open", onclick: async () => { const r = await api.open_scan(s.folder); if (r.error) { toast(r.error); return; } $("history").close(); } })))
    : [el("p", { className: "muted", textContent: "No scans yet." })]));
  if (!$("history").open) $("history").showModal();
}

const THEMES = { yellow: ["Proxy yellow", "#ffd400"], graphite: ["Graphite", "#83888e"], mint: ["Mint", "#62e6b5"], grape: ["Grape", "#c9a0ff"], cherry: ["Cherry", "#ff6079"] };
function setting(name, value) { app.info.settings[name] = value; api.set_setting(name, value); }
function drawTheme() {
  const now = THEMES[app.info.settings.theme] ? app.info.settings.theme : "yellow";
  document.documentElement.dataset.theme = now;
  const row = el("div", {}, ...Object.entries(THEMES).map(([key, [name, colour]]) => {
    const button = el("button", { title: name, ariaLabel: name, onclick: () => { setting("theme", key); drawTheme(); $("themes").querySelector("[aria-pressed=true]").focus(); } });
    button.style.background = colour;
    button.setAttribute("aria-pressed", key === now);
    return button;
  }));
  $("themes").querySelector("div")?.remove();
  $("themes").append(row);
}

// ---- calibrating
const BOXES = {
  title: ["Title", "the 'Drive Disc Storage [ n/3000 ]' line"],
  grid: ["Disc grid", "the disc grid, from just left of the first disc to just right of the last, above the filter button"],
  scrollbar: ["Scrollbar", "the thin scrollbar between the grid and the disc details"],
  detail: ["Disc details", "the whole DETAIL card on the right"],
};
const cal = { name: "title", boxes: {}, size: null };

async function openCalibrate() {
  const shot = await api.calibration();
  if (shot.error) { toast(shot.error); return; }
  Object.assign(cal, { name: "title", boxes: shot.boxes, size: shot.size });
  $("cal-image").src = shot.image;
  drawCalibrate();
  $("cal").showModal();
}

function drawCalibrate() {
  $("cal-help").textContent = `Drag a box around ${BOXES[cal.name][1]}.`;
  $("cal-tabs").replaceChildren(...Object.keys(BOXES).map((name) => el("button", { textContent: BOXES[name][0],
    className: name === cal.name ? "main" : "", onclick: () => { cal.name = name; drawCalibrate(); } })));
  $("cal-stage").querySelectorAll(".box").forEach((b) => b.remove());
  for (const [name, [x0, y0, x1, y1]] of Object.entries(cal.boxes)) {
    const box = el("div", { className: name === cal.name ? "box on" : "box" });
    Object.assign(box.style, { left: `${x0 * 100}%`, top: `${y0 * 100}%`, width: `${(x1 - x0) * 100}%`, height: `${(y1 - y0) * 100}%` });
    $("cal-stage").append(box);
  }
}

function dragBox(event) {
  const area = $("cal-stage").getBoundingClientRect();
  const at = (e) => [(e.clientX - area.left) / area.width, (e.clientY - area.top) / area.height].map((v) => Math.min(1, Math.max(0, v)));
  const from = at(event);
  $("cal-stage").setPointerCapture(event.pointerId);
  $("cal-stage").onpointermove = (e) => {
    const to = at(e), xs = [from[0], to[0]].sort((a, b) => a - b), ys = [from[1], to[1]].sort((a, b) => a - b);
    if (xs[1] - xs[0] > 0.004 && ys[1] - ys[0] > 0.004) { cal.boxes[cal.name] = [xs[0], ys[0], xs[1], ys[1]]; drawCalibrate(); }
  };
  $("cal-stage").onpointerup = $("cal-stage").onpointercancel = () => { $("cal-stage").onpointermove = null; };
}

// ---- wiring
const handlers = {
  state: showState,
  discs: showDiscs,
  changes: showChanges,
  language: showLanguage,
  sets: showSets,
  update: (event) => { $("update-text").textContent = `Version ${event.version} is out. You have ${app.info.version}.`; $("update").hidden = false; },
  selected: (event) => { app.preview = event; $("settings").hidden = true; drawPanel(); },
};
async function poll() { for (const event of await api.poll()) handlers[event.kind](event); }
async function pollForever() {
  try { await poll(); } finally { setTimeout(pollForever, POLL_MS); }
}
const start = async (mode) => { const r = await api.start(mode, $("top-only").checked); if (r.error) toast(r.error); };
const file = async (kind) => { const r = await api.show_file(kind); if (r.error) toast(r.error); };

async function main() {
  api = window.pywebview.api;
  const on = (id, action) => { $(id).onclick = action; };
  on("read", () => start("selected")); on("test", () => start("test")); on("scan", () => start("full"));
  on("pause", () => api.pause()); on("resume", () => api.resume()); on("stop", () => api.stop());
  on("fae", async () => { const r = await api.import_to_fae(); toast(r.error || (r.copied ? "File path copied. On your FAE Stash page, choose Import ZOD and paste it as the file name." : `In FAE, import ${r.path}`), 12000); });
  on("fae-file", () => file("fae")); on("old", () => file("old")); on("folder", () => api.open_folder());
  on("flagged", () => { const next = [...app.discs.values()].find((d) => !d.ok); if (next) { app.follow = false; clearFilters(); drawWall(); choose(next.id); tileOf(next.id)?.scrollIntoView({ block: "nearest" }); } });
  on("settings-open", () => toggleSettings($("settings").hidden)); on("settings-close", () => toggleSettings(false));
  on("calibrate", openCalibrate); on("cal-cancel", () => $("cal").close());
  on("cal-save", async () => { await api.save_calibration(cal.size, cal.boxes); $("cal").close(); toast("Saved. Try Read selected disc next."); checkGame(); });
  on("cal-reset", async () => { await api.reset_calibration(cal.size); $("cal").close(); toast("Automatic layout is back on."); checkGame(); });
  $("cal-stage").onpointerdown = dragBox;
  on("setup-open", openSetup); on("setup-again", openSetup); on("setup-screen", runScreenCheck); on("setup-close", closeSetup);
  on("history-open", openHistory); on("history-close", () => $("history").close());
  on("history-add", async () => { const r = await api.add_scans(); toast(r.added ? `${r.added} scan${r.added === 1 ? "" : "s"} added` : "No new scans found there"); openHistory(); });
  on("showcase-open", () => { $("uid").value = app.info.settings.uid; $("showcase-result").replaceChildren(); $("showcase").showModal(); });
  on("showcase-close", () => $("showcase").close()); $("showcase-form").onsubmit = runShowcase;
  on("newset-add", () => { api.accept_set(waiting.shift().number); drawNewSet(); }); on("newset-close", () => { waiting.shift(); drawNewSet(); });
  on("gone", openGone); on("gone-close", () => $("gone-list").close());
  on("update-open", () => api.open_link("release")); on("update-close", () => { $("update").hidden = true; });
  on("by-new", () => { setOnlyNew(!app.onlyNew); drawWall(); });
  on("clear", () => { clearFilters(); drawWall(); });
  $("find").oninput = drawWall;
  for (const id of Object.keys(FILTERS)) $(id).onchange = drawWall;
  $("wall").onkeydown = moveChoice;
  $("fix").onkeydown = fixKeys;
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && !$("filters").hidden && !document.querySelector("dialog[open]") && !e.target.matches("input, select")) { e.preventDefault(); $("find").focus(); }
    if (e.key === "Escape" && isFiltering() && !document.querySelector("dialog[open]")) { clearFilters(); drawWall(); }
  });
  on("fix-cancel", closeFix); on("fix-save", saveFix);
  $("fix").oncancel = () => { app.form = null; app.checks += 1; };
  const change = (id, apply) => { $(id).onchange = (e) => { apply(app.form, e.target.value); drawFix(); }; };
  change("fix-set", (f, v) => { f.set = v; });
  change("fix-slot", (f, v) => { f.slot = +v; const keys = app.info.mains[v].map((m) => m.key); if (!keys.includes(f.main)) f.main = keys[0]; });
  change("fix-rarity", (f, v) => { f.rarity = v; f.level = Math.min(f.level, app.info.maxLevel[v]); });
  change("fix-level", (f, v) => { f.level = +v; });
  change("fix-main", (f, v) => { f.main = v; });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { poll(); checkGame(); } });
  app.info = await api.boot();
  drawTheme();
  drawLanguages();
  $("top-only").checked = app.info.settings.top_only;
  for (const [id, name] of [["top-only", "top_only"], ["alerts", "alerts"], ["updates", "updates"]]) {
    $(id).checked = app.info.settings[name];
    $(id).onchange = (e) => setting(name, e.target.checked);
  }
  $("version").textContent = `Version ${app.info.version}`;
  showGame(app.info.game);
  pollForever();
  setInterval(checkGame, GAME_MS);
  if (!app.info.settings.setup_done) openSetup();
}
if (window.pywebview?.api?.boot) main(); else window.addEventListener("pywebviewready", main, { once: true });
