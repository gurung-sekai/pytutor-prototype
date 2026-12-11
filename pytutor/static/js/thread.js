/**
 * Rendering for the Interactive tutor panel.
 *
 * All learner and model text is inserted with textContent, never innerHTML.
 */

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export class TutorThread {
  constructor(container) {
    this.container = container;
  }

  clear() {
    this.container.replaceChildren();
  }

  scrollToEnd() {
    this.container.scrollTo({ top: this.container.scrollHeight, behavior: "smooth" });
  }

  #append(node) {
    this.container.append(node);
    this.scrollToEnd();
    return node;
  }

  #message({ role, meta, text, pre, variant }) {
    const isLearner = role === "learner";
    const msg = el("div", `msg msg--${isLearner ? "learner" : "tutor"}${variant ? ` msg--${variant}` : ""}`);
    msg.append(el("span", "msg__avatar", isLearner ? "You" : ">_"));
    const bubble = el("div", "msg__bubble");
    if (meta) bubble.append(el("div", "msg__meta", meta));
    if (text) {
      for (const paragraph of String(text).split(/\n{2,}/)) bubble.append(el("p", "", paragraph));
    }
    if (pre !== undefined) bubble.append(el("pre", "msg__pre", pre));
    msg.append(bubble);
    return this.#append(msg);
  }

  showWelcome(conditionLabel) {
    const box = el("div", "empty-state");
    box.append(el("span", "empty-state__icon", ">_"));
    box.append(
      el("p", "", `Submit your prediction and reasoning, and I'll pick it up from there. ${conditionLabel}`),
    );
    this.#append(box);
  }

  tutorSays(text, meta) {
    return this.#message({ role: "tutor", text, meta });
  }

  question(text) {
    return this.#message({ role: "tutor", meta: "Follow-up question", text, variant: "question" });
  }

  learnerSubmission(predicted, reasoning) {
    const msg = this.#message({ role: "learner", meta: "Your prediction", pre: predicted });
    const bubble = msg.querySelector(".msg__bubble");
    bubble.append(el("div", "msg__meta", "Your reasoning"));
    bubble.append(el("p", "", reasoning));
    return msg;
  }

  learnerSays(text) {
    return this.#message({ role: "learner", text });
  }

  error(text) {
    return this.#message({ role: "tutor", meta: "Something went wrong", text, variant: "error" });
  }

  /** Show a typing indicator; returns a function that removes it. */
  typing(label = "Tutor is thinking") {
    const msg = el("div", "msg msg--tutor");
    msg.append(el("span", "msg__avatar", ">_"));
    const bubble = el("div", "msg__bubble");
    const dots = el("span", "typing");
    dots.setAttribute("role", "status");
    dots.setAttribute("aria-label", label);
    dots.append(el("span"), el("span"), el("span"));
    bubble.append(dots);
    msg.append(bubble);
    this.#append(msg);
    return () => msg.remove();
  }

  result(result, { onNext, onRetry, hasNext }) {
    const card = el("article", `result result--${result.is_correct ? "correct" : "incorrect"}`);

    const header = el("header", "result__header");
    header.append(el("span", "result__icon", result.is_correct ? "✓" : "!"));
    header.append(el("span", "", result.is_correct ? "Your prediction was correct" : "Not quite this time"));
    card.append(header);

    const body = el("div", "result__body");

    const compare = el("div", "compare");
    for (const [title, value] of [
      ["Your prediction", result.your_answer],
      ["Actual output", result.expected_output],
    ]) {
      const col = el("div", "compare__col");
      col.append(el("h4", "", title), el("pre", "", value));
      compare.append(col);
    }
    body.append(compare);

    body.append(section("Tutor feedback", result.feedback));
    if (result.key_idea) body.append(section("Key idea", result.key_idea, "key-idea"));
    body.append(section("What happened", result.explanation));

    if (result.diagnosis) {
      const { label, confidence, source } = result.diagnosis;
      body.append(el("p", "dev-diagnosis", `dev · label=${label} · confidence=${confidence} · source=${source}`));
    }

    const actions = el("div", "result__actions");
    const retry = el("button", "btn btn--ghost", "Try again");
    retry.type = "button";
    retry.addEventListener("click", onRetry);
    actions.append(retry);
    const next = el("button", "btn btn--primary", hasNext ? "Next exercise →" : "Back to the first exercise");
    next.type = "button";
    next.addEventListener("click", onNext);
    actions.append(next);
    body.append(actions);

    card.append(body);
    this.container.append(card);
    // Bring the start of the result into view, not the bottom of a long card.
    this.container.scrollTo({ top: Math.max(0, card.offsetTop - 16), behavior: "smooth" });
    next.focus({ preventScroll: true });
  }
}

function section(title, text, extraClass = "") {
  const wrap = el("section", `result__section ${extraClass}`.trim());
  wrap.append(el("h4", "", title), el("p", "", text));
  return wrap;
}
