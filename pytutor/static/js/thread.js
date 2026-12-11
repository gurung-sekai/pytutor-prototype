/**
 * Rendering for the Tutor panel.
 *
 * All learner and model text is inserted with textContent, never innerHTML.
 * Announcements for screen readers go to a separate, short live region so the
 * whole feedback report is not read aloud the moment it appears.
 */

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

const prefersReducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Learner-facing wording for the coarse understanding signal (see tutor.py). */
const UNDERSTANDING = {
  secure: { text: "Secure", tone: "good" },
  slip: { text: "Sound, with a slip", tone: "good" },
  developing: { text: "Still forming", tone: "mixed" },
  misconception: { text: "Needs another look", tone: "mixed" },
  unclear: { text: "Not enough to tell", tone: "neutral" },
};

export class TutorThread {
  constructor(container, liveRegion) {
    this.container = container;
    this.live = liveRegion;
  }

  clear() {
    this.container.replaceChildren();
  }

  announce(text) {
    if (!this.live) return;
    this.live.textContent = "";
    // A fresh text node after a tick makes screen readers re-announce repeats.
    requestAnimationFrame(() => (this.live.textContent = text));
  }

  /** Scroll only the thread, and only if the learner hasn't scrolled up to reread. */
  #scrollTo(top, force = false) {
    const c = this.container;
    const nearBottom = c.scrollHeight - c.scrollTop - c.clientHeight < 80;
    if (!force && !nearBottom) return;
    c.scrollTo({ top, behavior: prefersReducedMotion() ? "auto" : "smooth" });
  }

  #append(node, { force = false } = {}) {
    const wasNearBottom = this.container.scrollHeight - this.container.scrollTop - this.container.clientHeight < 80;
    this.container.append(node);
    if (force || wasNearBottom) this.#scrollTo(this.container.scrollHeight, true);
    return node;
  }

  #message({ role, who, text, variant, extra }) {
    const msg = el("div", `msg msg--${role}${variant ? ` msg--${variant}` : ""}`);
    const label = el("div", "msg__who", who);
    if (extra) label.append(el("span", "msg__count", extra));
    msg.append(label);
    if (text) {
      for (const paragraph of String(text).split(/\n{2,}/)) msg.append(el("p", "", paragraph));
    }
    return this.#append(msg, { force: true });
  }

  showWelcome(conditionText) {
    const box = el("div", "empty-state");
    box.append(el("span", "empty-state__icon", ">_"));
    box.append(el("p", "", `Submit your prediction and reasoning and I'll take it from there. ${conditionText}`));
    this.#append(box);
  }

  tutorSays(text) {
    return this.#message({ role: "tutor", who: "PyTutor", text });
  }

  question(text) {
    this.announce(`The tutor asked: ${text}`);
    return this.#message({ role: "tutor", who: "PyTutor asks", extra: "Question 1 of 1", text, variant: "question" });
  }

  /** A compact receipt instead of echoing the whole submission. */
  learnerSubmission(predicted, reasoning) {
    const msg = el("div", "msg msg--learner");
    msg.append(el("div", "msg__who", "You"));
    const lines = predicted.split("\n").length;
    const details = el("details", "receipt");
    details.append(el("summary", "", `Submitted a ${lines}-line prediction and your reasoning`));
    details.append(el("h4", "", "Prediction"), el("pre", "", predicted));
    details.append(el("h4", "", "Reasoning"), el("p", "", reasoning));
    msg.append(details);
    return this.#append(msg, { force: true });
  }

  learnerSays(text) {
    return this.#message({ role: "learner", who: "You", text });
  }

  /** One status component for every wait. Returns a function that removes it. */
  typing(label = "Reading your reasoning…") {
    const row = el("div", "status-row");
    row.append(el("span", "spinner"), el("span", "", label));
    this.announce(label);
    this.#append(row, { force: true });
    return () => row.remove();
  }

  /** Errors use the same row, with an optional retry. */
  error(text, onRetry) {
    const row = el("div", "status-row status-row--error");
    row.setAttribute("role", "alert");
    row.append(el("p", "", text));
    if (onRetry) {
      const retry = el("button", "btn btn--secondary", "Try again");
      retry.type = "button";
      retry.addEventListener("click", () => {
        row.remove();
        onRetry();
      });
      row.append(retry);
    }
    return this.#append(row, { force: true });
  }

  result(result, { onNext, onRetry, hasNext }) {
    const report = el("article", "report");
    report.setAttribute("aria-labelledby", "report-title");

    const header = el("header", "report__header");
    const title = el("h3", "", "Feedback on your attempt");
    title.id = "report-title";
    header.append(title);
    report.append(header);

    // 1 and 2: two independent verdicts, side by side.
    const verdicts = el("div", "verdicts");
    verdicts.append(
      verdict("Output", result.is_correct ? "Matches" : "Differs",
        result.is_correct ? "good" : "mixed"),
    );
    const u = UNDERSTANDING[result.understanding];
    verdicts.append(verdict("Understanding", u ? u.text : "See the tutor's notes", u ? u.tone : "neutral"));
    report.append(verdicts);

    // Output check: the learner's prediction next to the real output.
    const output = section("Output check", null);
    output.append(compare(result.your_answer, result.expected_output, !result.is_correct));
    report.append(output);

    // 2: the tutor's view of the reasoning.
    report.append(section("Your understanding", result.feedback));

    // 3: only when the diagnosis found something specific.
    if (result.focus_area) {
      report.append(section("Possible misunderstanding", `This looks related to ${result.focus_area}. Compare your reasoning with the explanation below.`));
    }

    // 4: what actually happens.
    report.append(section("What the program does", result.explanation));

    // 5: one idea to keep.
    if (result.key_idea) report.append(section("Remember", result.key_idea, "report__section--remember"));

    if (result.diagnosis) {
      const { label, confidence, source } = result.diagnosis;
      report.append(el("p", "dev-diagnosis", `dev · label=${label} · confidence=${confidence} · source=${source}`));
    }

    const actions = el("div", "report__actions");
    const retry = el("button", "btn btn--ghost", "Try again");
    retry.type = "button";
    retry.addEventListener("click", onRetry);
    const next = el("button", "btn btn--primary", hasNext ? "Next exercise →" : "Back to the syllabus");
    next.type = "button";
    next.addEventListener("click", onNext);
    actions.append(retry, next);
    report.append(actions);

    this.container.append(report);
    this.announce("Your feedback is ready.");
    // Bring the top of the report into view, not the bottom of a long card.
    this.#scrollTo(Math.max(0, report.offsetTop - 16), true);
    next.focus({ preventScroll: true });
  }
}

function verdict(label, value, tone) {
  const box = el("div", "verdict");
  box.dataset.tone = tone;
  box.append(el("span", "verdict__label", label), el("span", "verdict__value", value));
  return box;
}

function section(title, text, extraClass = "") {
  const wrap = el("section", `report__section ${extraClass}`.trim());
  wrap.append(el("h4", "", title));
  if (text) wrap.append(el("p", "", text));
  return wrap;
}

/** Side-by-side outputs; differing lines are tinted only when the answer was wrong. */
function compare(yours, actual, markDiff) {
  const grid = el("div", "compare");
  const a = yours.split("\n");
  const b = actual.split("\n");
  for (const [title, lines, other] of [["Your prediction", a, b], ["Actual output", b, a]]) {
    const col = el("div");
    const pre = el("pre");
    lines.forEach((line, i) => {
      const differs = markDiff && line.trim() !== (other[i] ?? "").trim();
      const span = el("span", differs ? "diff" : "", line || "​");
      pre.append(span, i < lines.length - 1 ? "\n" : "");
    });
    col.append(el("h5", "", title), pre);
    grid.append(col);
  }
  return grid;
}
