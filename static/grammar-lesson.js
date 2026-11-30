// How a grammar lesson is drawn. A lesson is a list of parts, which Learn Grammar shows one per step.
function lessonParts(x) {
  const parts = [];
  if (x.intro) parts.push({ title: "Intro", nodes: paragraphs(x.intro) });
  x.sections.forEach((section, i) => {
    parts.push({ title: section.heading, nodes: [renderSection(section, i + 1)], examples: section.examples });
  });
  const practical = [];
  if (x.worked_example) practical.push(renderWorked(x.worked_example));
  if (x.mistakes.length) practical.push(el("h3", "Common mix-ups"), renderMistakes(x.mistakes));
  if (practical.length) parts.push({ title: "Put it together", nodes: practical });
  const summary = [];
  if (x.summary.length) {
    const box = el("div", "", "box");
    const list = el("ul");
    for (const line of x.summary) list.append(el("li", line));
    box.append(el("h3", "Summary"), list);
    summary.push(box);
  }
  parts.push({ title: "Summary", nodes: summary });
  if (x.style !== "lesson") {
    parts[0].nodes.unshift(el("p", x.request ? `Explained like: "${x.request}"` : x.style_name, "muted"));
  }
  return parts;
}

function unlearnedNote(examples = []) {
  const unlearned = examples.some((ex) => ex.tokens.some((t) => t.new));
  return unlearned ? "Underlined words are not learned yet. Hover or click to see them." : "";
}

function renderWholeLesson(x, target) {
  const parts = lessonParts(x);
  const note = unlearnedNote(x.sections.flatMap((s) => s.examples));
  target.replaceChildren(...parts.flatMap((p) => p.nodes), note ? el("p", note, "muted") : "");
}

function renderSection(section, number) {
  const box = el("section", "", "lesson-section");
  box.append(el("h3", `${number}. ${section.heading}`), ...paragraphs(section.body));
  if (section.table.length) box.append(renderTable(section.table));
  if (section.examples.length) box.append(renderExamples(section.examples));
  for (const quiz of section.quizzes) box.append(renderQuiz(quiz));
  if (section.nuances.length) {
    const list = el("div", "", "nuances");
    section.nuances.forEach((n, i) => {
      const p = el("p");
      p.append(el("b", `Nuance ${i + 1}: `), n);
      list.append(p);
    });
    box.append(list);
  }
  return box;
}

function renderQuiz(quiz) {
  const box = el("div", "", "quiz");
  const feedback = el("p", "", "quiz-feedback");
  const buttons = quiz.choices.map((choice) => {
    const b = el("button", choice.text, "quiz-choice");
    b.addEventListener("click", () => {
      for (const other of buttons) other.classList.remove("right", "picked-wrong");
      b.classList.add(choice.correct ? "right" : "picked-wrong");
      feedback.className = `quiz-feedback ${choice.correct ? "correct" : "wrong"}`;
      feedback.textContent = `${choice.correct ? "Yes. " : "Not quite. "}${choice.why}`;
    });
    return b;
  });
  const choices = el("div", "", "quiz-choices");
  choices.append(...buttons);
  box.append(el("span", "Check yourself", "quiz-label"), el("p", quiz.question), choices, feedback);
  return box;
}

function renderWorked(w) {
  const box = el("div", "", "box");
  const steps = el("ol");
  for (const step of w.steps) steps.append(el("li", step));
  const answer = el("p");
  answer.append(el("b", "Result: "), el("span", w.answer, "korean"));
  box.append(el("h3", "Worked example"), el("p", w.task), steps, answer);
  return box;
}

function paragraphs(text) {
  return text.split(/\n\s*\n/).map((t) => el("p", t.trim()));
}

function renderExamples(examples) {
  const list = el("ol", "", "examples");
  for (const ex of examples) {
    const item = el("li");
    item.append(koreanLine(ex), el("div", ex.english, "english"));
    if (ex.parts.length) item.append(partsLine(ex.parts));
    if (ex.note) item.append(el("div", ex.note, "muted"));
    list.append(item);
  }
  return list;
}

// The Korean sentence with the grammar point highlighted and unlearned words underlined.
function koreanLine(ex) {
  const line = el("div", "", "korean");
  const start = ex.highlight ? ex.korean.indexOf(ex.highlight) : -1;
  const end = start < 0 ? -1 : start + ex.highlight.length;
  const words = ex.korean.split(" ");
  const useTokens = ex.tokens.length === words.length;
  let pos = 0;
  words.forEach((word, i) => {
    if (i) line.append(" ");
    const container = useTokens && (ex.tokens[i].new || ex.tokens[i].name)
      ? hintSpan("", tokenMeaning(ex.tokens[i]), tokenKind(ex.tokens[i]))
      : document.createDocumentFragment();
    const wStart = pos;
    const wEnd = pos + word.length;
    const a = Math.max(wStart, start);
    const b = Math.min(wEnd, end);
    if (start >= 0 && a < b) {
      container.append(word.slice(0, a - wStart), el("mark", word.slice(a - wStart, b - wStart)), word.slice(b - wStart));
    } else {
      container.append(word);
    }
    line.append(container);
    pos = wEnd + 1;
  });
  return line;
}

function partsLine(parts) {
  const line = el("div", "", "parts");
  parts.forEach((p, i) => {
    if (i) line.append(" + ");
    const chip = el("span", "", "part");
    chip.append(el("span", p.text, "part-text"), el("span", p.label, "part-label"));
    line.append(chip);
  });
  return line;
}

function renderTable(rows) {
  const table = el("table");
  const head = el("tr");
  for (const h of ["When", "Form", "Example"]) head.append(el("th", h));
  table.append(head);
  for (const r of rows) {
    const tr = el("tr");
    tr.append(el("td", r.when), el("td", r.form, "korean-cell"), el("td", r.example, "korean-cell"));
    table.append(tr);
  }
  return table;
}

function renderMistakes(mistakes) {
  const list = el("ul", "", "mistakes");
  for (const m of mistakes) {
    const item = el("li");
    item.append(el("div", `✗ ${m.wrong}`, "wrong"), el("div", `✓ ${m.right}`, "correct"), el("div", m.why, "muted"));
    list.append(item);
  }
  return list;
}

function renderSources(s, box) {
  if (!s.entries.length) {
    box.replaceChildren(el("p", "No dictionary entry matches this point, so this explanation comes from AI alone.", "muted"));
    return;
  }
  const details = el("details");
  details.append(el("summary", `Source: ${s.attribution} (${s.license})`));
  for (const entry of s.entries) {
    const p = el("p");
    const link = el("a", entry.word);
    link.href = entry.url;
    link.target = "_blank";
    link.rel = "noopener";
    p.append(link, ` ${entry.pos ? `(${entry.pos})` : ""}`);
    const ul = el("ul");
    for (const sense of entry.senses) ul.append(el("li", sense));
    details.append(p, ul);
  }
  const license = el("a", s.license);
  license.href = s.license_url;
  license.target = "_blank";
  license.rel = "noopener";
  const note = el("p", "Dictionary content is licensed under ", "muted");
  note.append(license, ".");
  details.append(note);
  box.replaceChildren(details);
}

// One question with its AI answer and example sentences.
function renderAnswer(q) {
  const box = el("div", "", "qa");
  box.append(el("p", `Q: ${q.question}`, "question"), ...paragraphs(q.answer));
  if (q.examples.length) {
    const ul = el("ul");
    for (const ex of q.examples) {
      const li = el("li");
      li.append(el("span", ex.korean, "korean"), " ", el("span", ex.english, "muted"));
      ul.append(li);
    }
    box.append(ul);
  }
  return box;
}
