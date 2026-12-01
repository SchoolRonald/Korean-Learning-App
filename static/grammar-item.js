// Grammar practice items, shared by Learn Grammar (the 4 items of a new point) and Grammar review.
// A page sets `drill` with startDrill:
//   itemUrl()          where the next item comes from, or null when the drill is over
//   source             "practice" or "review", saved with each answer
//   meta(item)         the small line above the item
//   shown()            optional: names the explanation read before the first answer
//   answered(result)   optional: runs after each graded answer
//   finished()         optional: runs when itemUrl() gives null
//   accepted()         optional: the learner marked the last answer as right
//   reported(answered) optional: the learner reported the item on screen
//   next()             optional: replaces loading another item when Next is pressed
//   failed(error)      runs when no item could be loaded
let drill = null;
let drillBusy = false;
let lastPoint = null;  // the point of the last answered item, which review skips next
let reviewPoints = [];  // the points chosen for review; none means all learned points

function reviewQuery() {
  const query = new URLSearchParams();
  if (lastPoint) query.set("exclude", lastPoint);
  if (reviewPoints.length) query.set("points", reviewPoints.join(","));
  return query.toString();
}

const PRACTICE_HTML = `
  <p class="muted" id="drill-meta"></p>
  <h2 id="drill-title"></h2>
  <p class="type-name" id="drill-type"></p>
  <div id="drill-prompt"></div>
  <div class="answer-row" id="answer-row">
    <input id="drill-answer" autocomplete="off" autocorrect="off" spellcheck="false" maxlength="300">
    <button id="drill-check">Check</button>
  </div>
  <div class="choices" id="choices"></div>
  <div id="drill-feedback"></div>
  <button id="drill-next" hidden>Next</button>
  <div><button id="drill-report" class="tab">Report this question</button></div>
  <details id="drill-lesson">
    <summary>Show the lesson</summary>
    <div id="drill-lesson-body"></div>
  </details>`;

function initDrill() {
  $("drill").innerHTML = PRACTICE_HTML;
  $("drill-check").addEventListener("click", () => checkItem($("drill-answer").value));
  onEnter($("drill-answer"), () => {
    if (drill && drill.done) $("drill-next").click();
    else checkItem($("drill-answer").value);
  });
  $("drill-next").addEventListener("click", () => {
    if (drill.next) drill.next();
    else nextItem().catch((e) => showError(e.message));
  });
  confirmFirst($("drill-report"), REPORT_QUESTION, "Report it", reportItem);
  $("drill-next").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      $("drill-next").click();
    }
  });
  $("drill-lesson").addEventListener("toggle", async () => {
    const body = $("drill-lesson-body");
    if (!$("drill-lesson").open || body.childElementCount || !drill || !drill.item) return;
    body.replaceChildren(spinner("Loading the lesson"));
    try {
      const x = await api(`/api/grammar/explain?point=${encodeURIComponent(drill.item.point.id)}`);
      renderWholeLesson(x, body);
    } catch (e) {
      body.replaceChildren(el("p", e.message, "wrong"));
    }
  });
}

async function reportItem() {
  const current = drill;
  if (!current || !current.item || drillBusy) return;
  try {
    await api("/api/grammar/report", postJson({ item_id: current.item.id }));
  } catch (e) {
    $("drill-feedback").replaceChildren(el("p", e.message, "wrong"));
    return;
  }
  if (drill !== current) return;
  if (current.reported) current.reported(current.done);
  refreshGrammarDebug();
  await nextItem().catch((e) => showError(e.message));
}

function startDrill(settings) {
  drill = { ...settings, item: null, done: false };
  return nextItem();
}

async function nextItem() {
  const current = drill;
  const url = current.itemUrl();
  if (!url) {
    await current.finished();
    return;
  }
  current.item = null;
  current.done = false;
  $("feedback").replaceChildren();
  $("drill-status").replaceChildren(bigSpinner("Getting a practice item. The first set for a point can take up to a minute."));
  let item;
  try {
    item = await api(url);
  } catch (e) {
    if (drill !== current) return;
    $("drill-status").replaceChildren();
    current.failed(e);
    return;
  }
  if (drill !== current) return;
  $("drill-status").replaceChildren();
  $("drill").hidden = false;
  renderItem(item);
}

function renderItem(item) {
  closeConfirms();
  drill.item = item;
  $("drill-meta").textContent = drill.meta(item);
  $("drill-title").textContent = item.point.title;
  $("drill-type").textContent = item.type_name;
  $("drill-feedback").replaceChildren();
  $("drill-next").hidden = true;
  $("drill-lesson").open = false;
  $("drill-lesson-body").replaceChildren();

  const prompt = [];
  const input = $("drill-answer");
  input.value = "";
  $("drill-check").disabled = false;
  $("answer-row").hidden = item.type === "compare";
  $("choices").replaceChildren();
  if (item.type === "fill" || item.type === "compare") {
    prompt.push(blankLine(item.sentence), romanLine(item.sentence), el("div", item.english, "english"));
    input.placeholder = "Type what goes in the blank";
  } else if (item.type === "conjugate") {
    const line = el("div", "", "korean");
    line.append(el("b", item.verb), ` (${item.meaning})`);
    prompt.push(el("p", "Conjugate this word.", "muted"), line, romanLine(item.verb), el("div", `→ ${item.ending_name}`, "english"));
    input.placeholder = "Type the conjugated form";
  } else if (item.type === "transform") {
    prompt.push(el("p", `${item.instruction}. Type the whole sentence.`, "muted"),
      el("div", item.sentence, "korean"), romanLine(item.sentence),
      el("div", `Meaning after the change: ${item.english}`, "english"));
    input.value = item.sentence;
    input.placeholder = "The changed sentence";
  } else if (item.type === "spot") {
    prompt.push(el("p", "This sentence has one grammar mistake. Fix it and type the whole sentence.", "muted"),
      el("div", item.wrong, "korean"), romanLine(item.wrong), el("div", `Meaning: ${item.english}`, "english"));
    input.value = item.wrong;
    input.placeholder = "The corrected sentence";
  } else {
    prompt.push(el("p", "Translate into Korean, using this point.", "muted"), el("div", item.english, "prompt-english"));
    input.placeholder = "Type the Korean";
  }
  if (item.type === "compare") {
    for (const choice of item.choices) {
      const b = el("button", choice, "choice");
      b.addEventListener("click", () => checkItem(choice));
      $("choices").append(b);
    }
  }
  $("drill-prompt").replaceChildren(...prompt);
  if (item.type !== "compare") input.focus();
}

function blankLine(sentence) {
  const [before, after] = sentence.split("___");
  const line = el("div", "", "korean");
  line.append(before, el("span", "____", "blank"), after);
  return line;
}

async function checkItem(answer) {
  const current = drill;
  if (!current || !current.item || current.done || drillBusy || !answer.trim()) return;
  const item = current.item;
  drillBusy = true;
  $("drill-check").disabled = true;
  $("drill-feedback").replaceChildren(spinner("Checking"));
  let result;
  try {
    result = await api("/api/grammar/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        item_id: item.id, answer, source: current.source, shown: current.shown ? current.shown() : null,
      }),
    });
  } catch (e) {
    $("drill-feedback").replaceChildren(el("p", e.message, "wrong"));
    return;
  } finally {
    drillBusy = false;
    $("drill-check").disabled = false;
  }
  if (drill !== current || current.item !== item) return;
  showVerdict(result, item, answer);
  if (result.verdict === "ungraded") return;
  current.done = true;
  $("drill-check").disabled = true;
  lastPoint = item.point.id;
  for (const b of $("choices").children) {
    b.disabled = true;
    if (result.answers.includes(b.textContent)) b.classList.add("right");
    else if (b.textContent === answer) b.classList.add("picked-wrong");
  }
  if (current.answered) current.answered(result);
  $("drill-next").hidden = false;
  $("drill-next").focus();
  refreshGrammarDebug();
}

function showVerdict(r, item, answer) {
  const box = $("drill-feedback");
  if (r.verdict === "ungraded") {
    box.replaceChildren(el("p", `Could not grade this answer: ${r.reason} Try again.`, "wrong"));
    return;
  }
  const head = { correct: "✓ Correct", almost: "≈ Almost", incorrect: "✗ Not quite" }[r.verdict];
  const cls = { correct: "correct", almost: "verdict-almost", incorrect: "wrong" }[r.verdict];
  const jevWrong = r.graded_by === "jev" && !r.correct;
  const nodes = [el("p", head, cls), el("p", jevWrong ? `About the answer: ${r.reason}` : r.reason)];
  if (!r.correct || r.answers.length > 1) {
    const answers = r.answers.join("  /  ");
    nodes.push(el("p", `${r.answers.length > 1 ? "Accepted answers" : "Answer"}: ${answers}`, "korean"), romanLine(answers));
  }
  const actions = el("div", "", "result-actions");
  if (jevWrong) actions.append(whyButton("/api/grammar/why", { item_id: item.id, answer }));
  if (r.graded_by === "jev") {
    nodes.push(el("p", "Checked by Jev (AI, unvalidated): same meaning, spelled exactly right, and uses this point.", "label"));
  }
  if (r.graded_by === "llm") nodes.push(el("p", "Graded by AI (unvalidated). Compare with the answers yourself.", "label"));
  nodes.push(confidenceMeter("Confidence for this point", r.confidence_before, r.confidence));
  if (!r.correct) {
    const current = drill;
    actions.append(rightButton("/api/grammar/accept", r.attempt_id, (accepted) => {
      if (drill !== current || current.item !== item) return;
      box.replaceChildren(el("p", "✓ You marked this answer as right.", "correct"),
        confidenceMeter("Confidence for this point", r.confidence_before, accepted.confidence));
      if (current.accepted) current.accepted();
      refreshGrammarDebug();
      $("drill-next").focus();
    }));
  }
  if (actions.childElementCount) nodes.splice(nodes.findIndex((n) => n.classList?.contains("label")) + 1 || nodes.length, 0, actions);
  box.replaceChildren(...nodes);
}

function initGrammarDebug() {
  const panel = el("div");
  panel.id = "debug";
  document.body.append(panel);
  debugToggled = (on) => {
    panel.hidden = !on;
    refreshGrammarDebug();
  };
  panel.hidden = !debugOn;
}

async function refreshGrammarDebug() {
  if (!debugOn) return;
  let d;
  try {
    d = await api(`/api/grammar/debug?${reviewQuery()}`);
  } catch (e) {
    $("debug").replaceChildren(el("h2", "Debug"), el("p", e.message, "wrong"));
    return;
  }
  const pool = new Set(d.review_pool);
  const table = el("table");
  const head = el("tr");
  for (const h of ["Point", "Lesson", "Confidence", "Accuracy", "Time decay", "Answers since last right", "Streak", "Half-life"]) {
    head.append(el("th", h));
  }
  table.append(head);
  for (const p of d.points) {
    const tr = el("tr", "", [pool.has(p.id) ? "pool" : "", p.id === lastPoint ? "answered" : ""].join(" ").trim());
    const right = Boolean(p.last_correct);
    tr.append(
      el("td", p.title), el("td", `${p.lesson}`), el("td", pct(p.confidence)),
      el("td", p.attempts ? pct(p.accuracy) : "-"), el("td", right ? `×${p.time_decay.toFixed(2)}` : "-"),
      el("td", right ? `${p.gap} (×${p.answer_decay.toFixed(2)})` : p.attempts ? "never right" : "never practiced"),
      el("td", `${p.streak}`), el("td", right ? `${p.half_life}d / ${p.half_life * d.answers_per_day} answers` : "-"),
    );
    table.append(tr);
  }
  $("debug").replaceChildren(
    el("h2", "Debug: grammar"),
    el("p", "Grammar confidence uses the word formula, counting grammar answers only (practice, review, and " +
      `Sentences). Highlighted: the next review item comes from these (the ${d.pool_size} least confident, not counting ` +
      "the point just answered). Bold: the point just answered.", "muted"),
    d.points.length ? table : el("p", "No learned grammar points yet.", "muted"),
    el("h3", "Profile"),
    el("p", `Notes in lesson prompts: ${d.profile.notes.map((n) => `${n.text} (${n.source})`).join("; ") || "none"}. ` +
      `Notes are rewritten after ${d.profile.records_until_update} more record(s).`, "muted"),
    el("p", `Recent records: ${d.profile.records.join(" | ") || "none"}`, "muted"),
  );
}
