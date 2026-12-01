// Helpers shared by the drill pages.
const $ = (id) => document.getElementById(id);

const MENU = [
  { label: "Home", href: "/" },
  { label: "Learn", href: "/learn", pages: [
    { label: "Hangul basics", href: "/learn/basics", help: "Read Hangul and type it on a Korean keyboard. Start here if you are new." },
    { label: "Words", href: "/learn/words", help: "Meet new words, 5 at a time, by course lesson or by topic." },
    { label: "Grammar", href: "/learn/grammar", help: "Read one grammar point step by step, then try it." },
    { label: "Ask AI", href: "/learn/ask", help: "Type your own question about Korean and get an answer." },
  ] },
  { label: "Practice", href: "/practice", pages: [
    { label: "Daily review", href: "/practice/daily", help: "One run that mixes the others until you reach today's goal." },
    { label: "Spelling", href: "/practice/words", help: "Spell the words you learned, weakest first." },
    { label: "Meanings", href: "/practice/meanings", help: "Read a Korean word you learned and type what it means." },
    { label: "Sentences", href: "/practice/sentences", help: "Translate short sentences made from your words and grammar." },
    { label: "Grammar review", href: "/practice/grammar", help: "Answer questions on the grammar you learned, weakest first." },
  ] },
  { label: "Progress", href: "/progress", pages: [
    { label: "Overview", href: "/progress", help: "Weak words and grammar points." },
    { label: "Word list", href: "/progress/words", help: "Search your words." },
  ] },
  { label: "Settings", href: "/settings", right: true },
];

const SETTINGS = { romanization: false, debugToggle: true, multipleChoice: true };

function setting(name) {
  if (name === "darkMode") return prefersDark();
  try {
    const saved = localStorage.getItem(`setting.${name}`);
    return saved === null ? SETTINGS[name] : saved === "1";
  } catch {
    return SETTINGS[name];
  }
}

function saveSetting(name, on) {
  try {
    localStorage.setItem(`setting.${name}`, on ? "1" : "0");
    // A Debug checkbox that comes back later starts unchecked.
    if (name === "debugToggle" && !on) localStorage.removeItem("debug");
  } catch {}
  if (name === "debugToggle") drawDebugToggle();
}

function romanLine(korean, tag = "div") {
  return setting("romanization") && /[가-힣]/.test(korean) ? el(tag, romanize(korean), "romanization") : "";
}

function koreanChoice(korean) {
  const text = el("span", "", "choice-text");
  text.append(el("span", korean, "korean"), romanLine(korean, "span"));
  return text;
}

function koreanCell(korean) {
  const cell = el("td", korean, "korean-cell");
  cell.append(romanLine(korean));
  return cell;
}

function menuRow(items, current, section, className) {
  const row = el("div", "", className);
  for (const item of items) {
    const link = el("a", item.label);
    link.href = item.href;
    if (item.href === current) link.setAttribute("aria-current", "page");
    if (item.href === current || item.href === section) link.classList.add("on");
    if (item.right) link.classList.add("menu-right");
    row.append(link);
  }
  return row;
}

function brand() {
  const link = el("a", "", "brand");
  link.href = "/";
  link.setAttribute("aria-label", "Gongbu home");
  const korean = el("span", "", "brand-korean");
  korean.append(el("span", "공"), el("span", "부"));
  link.append(el("span", "Gongbu", "brand-name"), korean);
  return link;
}

function themeToggle() {
  const button = el("button", "", "theme-toggle");
  const label = () => { button.textContent = prefersDark() ? "Light mode" : "Dark mode"; };
  button.addEventListener("click", () => {
    saveSetting("darkMode", !prefersDark());
    applyTheme();
    label();
    const box = document.querySelector('[data-setting="darkMode"]');
    if (box) box.checked = prefersDark();
  });
  document.addEventListener("change", label);
  label();
  return button;
}

function drawMenu() {
  const nav = $("nav");
  if (!nav) return;
  const page = nav.dataset.page;
  const section = MENU.find((m) => m.href === page || (m.pages || []).some((p) => p.href === page));
  const current = section && section.href;
  const stats = el("div", "", "menu-tools");
  stats.id = "header-stats";
  const tools = el("div", "", "menu-tools");
  tools.append(stats, themeToggle(), ...menuRow(MENU.filter((m) => m.right), page, current).children);
  const top = el("div", "", "menu-top");
  top.append(brand(), menuRow(MENU.filter((m) => !m.right), page, current, "main-links"), tools);
  nav.append(top);
  if (section && section.pages) nav.append(menuRow(section.pages, page, undefined, "menu-sub"));
  refreshHeader();
}

async function refreshHeader() {
  if (!$("header-stats")) return;
  try {
    const res = await fetch(`/api/header?tz=${new Date().getTimezoneOffset()}`);
    if (!res.ok) return;
    const { goal, streak } = await res.json();
    const days = el("a", `${streak.current} day streak`, "pill");
    days.href = "/";
    const today = el("a", "", "pill");
    today.href = "/practice/daily";
    today.title = "Answers today, out of your daily goal";
    const track = el("span", "", "pill-track");
    const fill = el("span");
    fill.style.width = `${Math.min(goal.today / goal.target, 1) * 100}%`;
    track.append(fill);
    today.append(track, `${goal.today} / ${goal.target} answers today`);
    $("header-stats").replaceChildren(days, today);
  } catch {}
}

function drawHub(sectionHref) {
  const pages = MENU.find((m) => m.href === sectionHref).pages;
  $("hub").classList.toggle("featured", pages.length % 2 === 1);
  for (const page of pages) {
    const card = el("a", "", "hub-card");
    card.href = page.href;
    card.append(el("b", page.label), el("span", page.help, "muted"));
    $("hub").append(card);
  }
}

async function api(path, options) {
  const res = await fetch(path, options);
  refreshUsage();
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(body.detail || `Request failed (${res.status})`), { status: res.status });
  if (options?.method === "POST") {
    refreshDailyBar();
    refreshHeader();
  }
  return body;
}

const postJson = (body) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

// A spinning indicator with a message and the seconds elapsed, for slow AI work.
function spinner(message) {
  const box = el("p", "", "working");
  const text = el("span", message);
  const seconds = el("span", "", "muted");
  box.append(el("span", "", "spin"), text, seconds);
  const started = Date.now();
  const timer = setInterval(() => {
    if (!box.isConnected && Date.now() - started > 1000) {
      clearInterval(timer);
      return;
    }
    seconds.textContent = ` ${Math.floor((Date.now() - started) / 1000)}s`;
  }, 1000);
  return box;
}

function bigSpinner(message) {
  const box = spinner(message);
  box.classList.add("big");
  return box;
}

// "Why is this wrong?": Haiku explains an answer Jev marked wrong. The grade itself stays as it is.
function whyButton(path, body) {
  const box = el("div", "", "why");
  const button = el("button", "Why is this wrong? Ask AI", "why-button");
  button.addEventListener("click", async () => {
    button.disabled = true;
    box.replaceChildren(spinner("Asking for an explanation"));
    try {
      const why = await api(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const nodes = [el("p", why.reason)];
      if (why.verdict === "correct") {
        nodes.unshift(el("p", "The explainer thinks your answer may be right. It still counts as wrong, " +
          "so compare it with the answer yourself.", "verdict-almost"));
      }
      nodes.push(el("p", "Explained by AI (unvalidated).", "muted"));
      box.replaceChildren(...nodes);
    } catch (e) {
      box.replaceChildren(el("p", e.message, "wrong"), button);
      button.disabled = false;
    }
  });
  box.append(button);
  return box;
}

// The button's action runs only after a second click, on a question shown in its place. (Not
// confirm(): it blocks the whole page.)
function confirmFirst(button, question, yes, action) {
  button.addEventListener("click", () => {
    const box = el("span", "", "confirm");
    const go = el("button", yes);
    const cancel = el("button", "Cancel", "cancel");
    const close = () => {
      box.remove();
      button.hidden = false;
    };
    go.addEventListener("click", () => { close(); action(); });
    cancel.addEventListener("click", close);
    box.append(el("span", typeof question === "function" ? question() : question), go, cancel);
    button.hidden = true;
    button.after(box);
    cancel.focus();
  });
}

function closeConfirms() {
  for (const cancel of document.querySelectorAll(".confirm .cancel")) cancel.click();
}

// "I was right": overrides a grade the learner disagrees with. done() gets the server's reply.
function rightButton(path, attemptId, done) {
  const box = el("div");
  const button = el("button", "I was right", "tab");
  button.title = "Counts this answer as right";
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      done(await api(path, postJson({ attempt_id: attemptId })));
    } catch (e) {
      button.disabled = false;
      box.append(el("p", e.message, "wrong"));
    }
  });
  box.append(button);
  return box;
}

const REPORT_QUESTION = "Never show this again? Grades it gave you will stop counting.";

// The daily review moves between the practice pages. ?daily=N marks a page as its step N.
const DAILY_PAGES = {
  words: "/practice/words", meanings: "/practice/meanings", grammar: "/practice/grammar",
  sentences: "/practice/sentences",
};
const pageQuery = new URLSearchParams(location.search);
const dailyStep = pageQuery.has("daily") ? Number(pageQuery.get("daily")) || 0 : null;
const keepGoing = pageQuery.has("extra");  // carry on after the goal is reached

const fetchDaily = () => api(`/api/daily?tz=${new Date().getTimezoneOffset()}`);

async function goToDailyStep(step, extra = keepGoing) {
  const daily = await fetchDaily();
  const done = daily.goal.today >= daily.goal.target;
  if (!daily.plan.length || (done && !extra)) {
    location.href = "/practice/daily";
    return;
  }
  const page = DAILY_PAGES[daily.plan[step % daily.plan.length]];
  location.href = `${page}?daily=${step}${extra ? "&extra=1" : ""}`;
}

const dailyNext = () => goToDailyStep(dailyStep + 1).catch((e) => showError(e.message));

// The word answered last on a page, so the daily review (a new page load each step) does not
// ask it twice in a row.
function lastAsked(page, id) {
  try {
    if (id !== undefined) sessionStorage.setItem(`last.${page}`, id);
    return Number(sessionStorage.getItem(`last.${page}`)) || null;
  } catch {
    return null;
  }
}

function drawDailyBar() {
  if (dailyStep === null || !$("nav")) return;
  const bar = el("div", "", "daily-bar");
  const count = el("b", "Daily review");
  count.id = "daily-count";
  const skip = el("button", "Skip to the next one", "tab");
  skip.addEventListener("click", dailyNext);
  const stop = el("a", "Stop");
  stop.href = "/";
  bar.append(count, skip, stop);
  $("nav").after(bar);
  refreshDailyBar();
}

async function refreshDailyBar() {
  if (!$("daily-count")) return;
  try {
    const { goal } = await fetchDaily();
    $("daily-count").textContent = goal.today >= goal.target
      ? `Daily review: goal reached (${goal.today} answers)`
      : `Daily review: ${goal.today} of ${goal.target} answers today`;
  } catch {}
}

// A bar for each of the last answers in this session. Returns the new bar, so a changed grade can recolor it.
const MARKS = 10;

function markSession(correct) {
  const marks = $("marks");
  const mark = el("span", "", correct ? "hit" : "miss");
  const empty = marks.querySelector("span:not([class])");
  if (empty) empty.replaceWith(mark);
  else {
    marks.firstElementChild.remove();
    marks.append(mark);
  }
  return mark;
}

function drawMarks() {
  $("marks")?.replaceChildren(...Array.from({ length: MARKS }, () => el("span")));
}

function confidenceMeter(label, before, after) {
  const box = el("div", "", after < before ? "confidence down" : "confidence");
  const track = el("span", "", "confidence-track");
  const fill = el("span");
  fill.style.width = pct(after);
  track.append(fill);
  box.append(el("span", `${label} ${pct(before)}`), track, el("b", `now ${pct(after)}`));
  return box;
}

// A click on empty space in the typing stage goes back to its answer box.
document.addEventListener("click", (e) => {
  const stage = e.target.closest?.(".stage");
  if (!stage || e.target.closest("button, a, input, label, summary, details, table, .hint") || `${getSelection()}`) return;
  const boxes = stage.querySelectorAll("#answer, #meaning-answer, #drill-answer");
  [...boxes].find((box) => !box.disabled && box.offsetParent)?.focus();
});

// A friendly page in place of the exercise when there is nothing to practice yet. The exercise
// stays in the page, hidden, so it comes back on the next successful load.
function showEmpty(message, href, label) {
  const body = document.querySelector(".stage-body");
  if (!body) return showError(message);
  let box = $("empty");
  if (!box) {
    box = el("div", "", "empty-state");
    box.id = "empty";
    body.prepend(box);
  }
  const link = el("a", label, "button-link");
  link.href = href;
  box.replaceChildren(el("p", message), link);
  body.classList.add("empty");
}

function clearEmpty() {
  document.querySelector(".stage-body")?.classList.remove("empty");
}

const NEEDS_WORDS = ["Learn some words first. Then come back to practice them.", "/learn/words", "Learn new words"];

function showError(message) {
  $("feedback").replaceChildren(el("p", message, "wrong"));
}

// With a Korean IME, Enter can arrive while the last syllable is still being composed.
// Wait for the composition to finish so the full answer is submitted.
function onEnter(input, handler) {
  let pending = false;
  input.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    if (e.isComposing || e.keyCode === 229) pending = true;
    else handler();
  });
  input.addEventListener("compositionend", () => {
    if (pending) {
      pending = false;
      setTimeout(handler, 0);
    }
  });
}

// An optional topic narrows practice and progress to its words. The server scores the words for a
// topic name once and saves the result, so asking again is free.
let topic = null;  // {id, name, count}
let topicChanged = () => {};

function savedTopic() {
  try { return localStorage.getItem("topic"); } catch { return null; }
}

function saveTopic(name) {
  try {
    if (name) localStorage.setItem("topic", name);
    else localStorage.removeItem("topic");
  } catch {}
}

function topicQuery() {
  return topic ? `topic=${topic.id}` : "";
}

function findTopic(name) {
  return api("/api/topics", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

const topicSummary = (t) => `${t.count} words for "${t.name}" (picked by AI, not validated)`;

// Buttons for the topics asked for before. Their words are saved, so choosing one costs nothing
// unless words were added since.
async function drawTopicHistory(box, current, choose) {
  let past;
  try {
    past = await api("/api/topics");
  } catch {
    return;
  }
  const buttons = past.map((t) => {
    const b = el("button", t.name, "tab");
    b.title = `${t.count} words`;
    b.classList.toggle("on", t.name === current);
    b.setAttribute("aria-pressed", `${t.name === current}`);
    b.addEventListener("click", () => choose(t.name));
    return b;
  });
  box.replaceChildren(...(buttons.length ? [el("span", "Earlier topics:", "muted"), ...buttons] : []));
}

function showTopicLabel() {
  $("topic-label").textContent = `Topic: ${topic ? topic.name : "all words"}`;
}

function clearTopic() {
  topic = null;
  saveTopic(null);
  showTopicLabel();
  $("topic").value = "";
  $("topic-status").textContent = "";
}

async function applyTopic(name) {
  $("topic-status").textContent = " Finding words for this topic...";
  try {
    topic = await findTopic(name);
  } catch (e) {
    clearTopic();
    $("topic-status").textContent = ` ${e.message}`;
    $("topic-filter").querySelector("details").open = true;
    return;
  }
  saveTopic(topic.name);
  showTopicLabel();
  $("topic").value = topic.name;
  const clear = el("button", "Clear topic");
  clear.addEventListener("click", () => { clearTopic(); showTopicHistory(); topicChanged(); });
  $("topic-status").replaceChildren(el("span", ` ${topicSummary(topic)} `, "muted"), clear);
}

async function chooseTopic(name) {
  await applyTopic(name);
  showTopicHistory();
  topicChanged();
}

function showTopicHistory() {
  return drawTopicHistory($("topic-history"), topic && topic.name, chooseTopic);
}

async function initTopicFilter(onChange) {
  if (dailyStep !== null) return;  // the daily review covers everything learned
  topicChanged = onChange;
  const input = el("input");
  input.id = "topic";
  input.placeholder = "Topic (optional), e.g. food";
  input.autocomplete = "off";
  const apply = el("button", "Apply");
  const status = el("span");
  status.id = "topic-status";
  $("topic-filter").className = "topic";
  const past = el("div", "", "topic-history");
  past.id = "topic-history";
  const label = el("summary", "Topic: all words");
  label.id = "topic-label";
  const box = el("div", "", "topic-box");
  box.append(input, apply, status, past);
  const details = el("details");
  details.append(label, box);
  $("topic-filter").append(details);

  const go = () => {
    const name = input.value.trim();
    if (name) chooseTopic(name);
  };
  apply.addEventListener("click", go);
  onEnter(input, go);

  const saved = savedTopic();
  if (saved) await applyTopic(saved);
  showTopicHistory();
}

// A word with its meaning on hover (title) or click (shown in #hint, for touch screens).
function hintSpan(text, meaning, kind) {
  const span = el("span", text, kind ? `hint ${kind}` : "hint");
  span.title = meaning;
  span.addEventListener("click", () => { $("hint").textContent = meaning; });
  return span;
}

function tokenKind(t) {
  return t.name ? "name" : t.new ? "new" : "";
}

function tokenMeaning(t) {
  const label = t.name ? " (name)" : t.new ? " (new word)" : "";
  return `${t.base} = ${t.english}${label}`;
}

// Debug panel for the demo (Words and Sentences): every learned word in scope with its
// confidence broken down, how it changed since the last refresh, and where the next pick
// comes from. Toggled with the "Debug" checkbox in the nav bar; remembered per browser.
let debugOn = false;
let debugToggled = () => {};
let debugMode = "words";
let debugExclude = null;
let lastSeen = null;  // word id -> {confidence, attempts} at the previous refresh
const DEBUG_ROWS = 20;

function initDebug(mode) {
  debugMode = mode;
  const panel = el("div");
  panel.id = "debug";
  document.body.append(panel);
  debugToggled = (on) => {
    panel.hidden = !on;
    refreshDebug();
  };
  panel.hidden = !debugOn;
}

function drawDebugToggle() {
  debugOn = debugStored();
  const row = $("nav")?.querySelector(".menu-top > .menu-tools:last-child");
  if (!row) return;
  row.querySelector(".debug-toggle")?.remove();
  if (usageBox) showUsageCounter(debugOn);
  if (!setting("debugToggle")) return;
  const box = el("input");
  box.type = "checkbox";
  box.checked = debugOn;
  const label = el("label", "", "debug-toggle");
  label.append(box, " Debug");
  row.insertBefore(label, row.querySelector(".menu-right"));
  box.addEventListener("change", () => {
    debugOn = box.checked;
    try { localStorage.setItem("debug", debugOn ? "1" : "0"); } catch {}
    showUsageCounter(debugOn);
    debugToggled(debugOn);
  });
}

function debugStored() {
  try { return setting("debugToggle") && localStorage.getItem("debug") === "1"; } catch { return false; }
}

// With Debug on, every page shows the AI calls made in this server run in the bottom-left corner.
let usageBox = null;

function showUsageCounter(on) {
  if (!usageBox) {
    usageBox = el("div", "", "usage-counter");
    document.body.append(usageBox);
  }
  usageBox.hidden = !on;
  refreshUsage();
}

async function refreshUsage() {
  if (!usageBox || usageBox.hidden) return;
  try {
    const u = await (await fetch("/api/usage")).json();
    usageBox.textContent = `AI calls: ${u.calls} / ${u.cap} · Jev: ${u.jev_calls}`;
  } catch {}
}

document.addEventListener("DOMContentLoaded", () => showUsageCounter(debugStored()));
drawMenu();
drawDebugToggle();
drawDailyBar();
drawMarks();

const pct = (x) => `${Math.round(x * 100)}%`;

// exclude: the word on screen, which the next pick skips. Omit to keep the previous one.
async function refreshDebug(exclude) {
  if (exclude !== undefined) debugExclude = exclude;
  if (!debugOn) return;
  let d;
  try {
    d = await api(`/api/debug?${topicQuery()}${debugExclude ? `&exclude=${debugExclude}` : ""}`);
  } catch (e) {
    $("debug").replaceChildren(el("h2", "Debug"), el("p", e.message, "wrong"));
    return;
  }
  const pool = new Set(debugMode === "words" ? d.next_pool : d.focus_pool);
  // Compare rounded percentages, so a row only shows a change you can see.
  const changed = (w) => lastSeen && w.id in lastSeen &&
    (pct(w.confidence) !== pct(lastSeen[w.id].confidence) || w.attempts !== lastSeen[w.id].attempts);
  // Least confident first; always include rows that just changed or can be picked next.
  const rows = d.words.filter((w, i) => i < DEBUG_ROWS || changed(w) || pool.has(w.id));

  const table = el("table");
  const head = el("tr");
  for (const h of ["Word", "English", "Confidence", "Accuracy", "Time decay", "Answers since last right", "Streak", "Half-life", "Pick credit"]) {
    head.append(el("th", h));
  }
  table.append(head);
  for (const w of rows) {
    const answered = changed(w) && w.attempts !== lastSeen[w.id].attempts;
    const tr = el("tr", "", [pool.has(w.id) ? "pool" : "", answered ? "answered" : ""].join(" ").trim());
    const conf = el("td", pct(w.confidence));
    if (changed(w)) {
      const before = lastSeen[w.id];
      if (!w.last_correct) {
        conf.append(el("span", " (not answered right yet)", "muted"));
      } else {
        // The answered word goes up or down; every other drilled word only decays a little.
        const cls = !answered ? "decay" : w.confidence > before.confidence ? "up" : "down";
        conf.append(el("span", ` (${pct(before.confidence)} → ${pct(w.confidence)})`, cls));
      }
    }
    const right = Boolean(w.last_correct);
    const since = right ? `${w.gap} (×${w.answer_decay.toFixed(2)})` : w.attempts ? "never right" : "never drilled";
    tr.append(
      el("td", w.hangul), el("td", w.english), conf, el("td", w.attempts ? pct(w.accuracy) : "-"),
      el("td", right ? `×${w.time_decay.toFixed(2)}` : "-"), el("td", since),
      el("td", `${w.streak}`), el("td", right ? `${w.half_life}d / ${w.half_life * d.answers_per_day} answers` : "-"),
      el("td", w.picks ? pct(w.pick_credit) : "-"),
    );
    table.append(tr);
  }
  const pickNote = debugMode === "words"
    ? `Highlighted: the next word is picked at random from these (the ${d.top_k} least confident, not counting the word on screen; ties included).`
    : `Highlighted: the next generated sentence's ${d.focus_count} focus words are picked at random from these (your weakest words). Each learned word in a graded sentence gets its own right or wrong.`;
  $("debug").replaceChildren(
    el("h2", "Debug"),
    el("p", "confidence = accuracy × time decay × answer decay. Accuracy = (correct + 1) / (attempts + 2) " +
      "over the last 10 answers. " +
      "Both decays count from your last correct answer and halve once per half-life: " +
      `1 day or ${d.answers_per_day} answers after a miss, doubling with each correct answer in a row. ` +
      "So a wrong answer can only lower confidence, and a word never answered right is 0%. Pick credit from " +
      "multiple choice raises it toward 70%.", "muted"),
    el("p", pickNote + " Bold: the word just answered. Light red: decay from other answers.", "muted"),
    d.words.length ? table : el("p", "No learned words yet.", "muted"),
    d.words.length > rows.length ? el("p", `${d.words.length - rows.length} more words (see Stats).`, "muted") : el("span"),
  );
  lastSeen = Object.fromEntries(d.words.map((w) => [w.id, { confidence: w.confidence, attempts: w.attempts }]));
}
