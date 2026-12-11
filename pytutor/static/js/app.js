/**
 * PyTutor V2 front-end controller.
 *
 * Owns the UI state machine for one exercise at a time:
 *
 *   answering -> submitting -> (followup -> diagnosing ->) complete
 *
 * The server decides whether a follow-up happens (C0/C1/C2); this file just
 * reacts to the `stage` it returns. Nothing here knows the answer: correctness
 * and explanations arrive only in the final `result`.
 */

import { api, ApiError } from "./api.js";
import { renderCode } from "./highlight.js";
import { learnerId, progress } from "./progress.js";
import { TutorThread } from "./thread.js";

const MODE_KEY = "pytutor.mode";

const CONDITIONS = {
  C0: { label: "C0 · No follow-up", chip: "Direct feedback", welcome: "In this mode I'll go straight to feedback.", followup: false },
  C1: { label: "C1 · Fixed question", chip: "1 follow-up question", welcome: "I'll ask you one follow-up question first.", followup: true },
  C2: { label: "C2 · Targeted question", chip: "1 targeted question", welcome: "I'll ask you one follow-up question first.", followup: true },
};

const TOPIC_NAMES = { loops: "Loops", conditionals: "Conditionals" };

// Presentation-only learning objectives, keyed by topic. An optional per-exercise
// `objective` field would override these (see the guide's "Decisions" section).
const TOPIC_OBJECTIVES = {
  loops: "Trace a loop line by line and predict exactly what it prints on each pass.",
  conditionals: "Work out which branch of a conditional runs, and why the others are skipped.",
};

/** Render `text` with `backtick` spans and Python calls like range() as inline code, safely. */
function renderInlineCode(target, text) {
  target.replaceChildren();
  const pattern = /`([^`]+)`|\b([A-Za-z_]\w*\(\))/g;
  let cursor = 0;
  for (const match of text.matchAll(pattern)) {
    if (match.index > cursor) target.append(text.slice(cursor, match.index));
    const code = document.createElement("code");
    code.className = "ic";
    code.textContent = match[1] ?? match[2];
    target.append(code);
    cursor = match.index + match[0].length;
  }
  if (cursor < text.length) target.append(text.slice(cursor));
}

// ---------------------------------------------------------------------------
// DOM references
// ---------------------------------------------------------------------------

const $ = (id) => document.getElementById(id);
const dom = {
  crumb: $("crumb-topic"),
  status: $("tutor-status"),
  modeSwitch: $("mode-switch"),
  modeSelect: $("mode-select"),
  topic: $("exercise-topic"),
  difficulty: $("exercise-difficulty"),
  title: $("exercise-title"),
  instructions: $("exercise-instructions"),
  stepTutor: $("step-tutor"),
  steps: [$("step-predict"), $("step-reason"), $("step-tutor")],
  objective: $("exercise-objective"),
  position: $("exercise-position"),
  modeChip: $("tutor-mode-chip"),
  code: $("code-view"),
  gutter: $("code-gutter"),
  terminalState: $("terminal-state"),
  terminalActual: $("terminal-actual"),
  terminalActualOutput: $("terminal-actual-output"),
  answerHint: $("answer-hint"),
  answerStatus: $("answer-status"),
  answerForm: $("answer-form"),
  predicted: $("predicted-output"),
  reasoning: $("reasoning"),
  answerError: $("answer-error"),
  submit: $("submit-button"),
  followupForm: $("followup-form"),
  followupInput: $("followup-response"),
  followupError: $("followup-error"),
  followupButton: $("followup-button"),
  prev: $("prev-button"),
  next: $("next-button"),
  progressLabel: $("progress-label"),
  progressPosition: $("progress-position"),
  progressSegments: $("progress-segments"),
  menu: $("exercise-menu"),
  menuButton: $("menu-button"),
  menuList: $("menu-list"),
};

const thread = new TutorThread($("tutor-thread"), $("tutor-status-live"));

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

const state = {
  config: null,
  exercises: [],
  index: 0,
  exercise: null,
  attemptId: null,
  phase: "answering",
  condition: "C2",
};

function setPhase(phase) {
  state.phase = phase;
  const answering = phase === "answering";
  dom.predicted.disabled = !answering;
  dom.reasoning.disabled = !answering;
  dom.submit.disabled = !answering;
  setBusy(dom.submit, phase === "submitting", "Checking…", "Check my thinking");

  const followup = phase === "followup" || phase === "diagnosing";
  dom.followupForm.hidden = !followup;
  dom.followupInput.disabled = phase !== "followup";
  dom.followupButton.disabled = phase !== "followup";
  setBusy(dom.followupButton, phase === "diagnosing", "Sending…", "Send answer");

  // Switching mode mid-attempt would be confusing; lock it until the next exercise.
  dom.modeSelect.disabled = !(answering || phase === "complete");

  // Presentation: the centre panel says it has been submitted, and the lesson
  // steps tick as the learner moves through the flow.
  const submitted = !(answering || phase === "submitting");
  dom.submit.hidden = submitted;
  dom.answerHint.hidden = submitted;
  dom.answerStatus.hidden = !submitted;
  dom.answerStatus.firstChild.textContent =
    phase === "complete" ? "Your feedback is in the tutor panel " : "Submitted. Continue in the tutor panel ";
  dom.terminalState.textContent = submitted ? "✓ submitted" : "";
  const done = { answering: 0, submitting: 2, followup: 2, diagnosing: 2, complete: 3 }[phase];
  dom.steps.forEach((step, i) => {
    step.dataset.done = String(i < done);
    step.dataset.current = String(i === done);
  });
  dom.next.className = `btn ${phase === "complete" ? "btn--primary" : "btn--secondary"}`;
}

function setBusy(button, busy, busyText, idleText) {
  button.replaceChildren();
  if (busy) {
    const spinner = document.createElement("span");
    spinner.className = "spinner";
    spinner.setAttribute("aria-hidden", "true");
    button.append(spinner, busyText);
  } else {
    button.append(idleText);
  }
}

function showError(target, message) {
  target.textContent = message || "";
  target.hidden = !message;
}

// ---------------------------------------------------------------------------
// Loading exercises
// ---------------------------------------------------------------------------

async function init() {
  try {
    const [config, exercises] = await Promise.all([api.config(), api.listExercises()]);
    state.config = config;
    state.exercises = exercises;
  } catch (error) {
    thread.error(error.message);
    return;
  }

  setupMode();
  dom.status.dataset.mode = state.config.tutor_mode;
  updateModeChip();
  dom.status.textContent = state.config.tutor_mode === "groq" ? "Tutor online" : "Offline tutor";
  dom.status.title =
    state.config.tutor_mode === "groq"
      ? "Follow-ups and diagnoses are generated by the language model."
      : "No API key configured: using the built-in rule-based tutor.";

  renderMenu();
  bindEvents();
  await openFromHash();
}

function setupMode() {
  const { allow_condition_switch: allow, default_condition: fallback } = state.config;
  const saved = localStorage.getItem(MODE_KEY);
  state.condition = allow && CONDITIONS[saved] ? saved : fallback;

  dom.modeSwitch.hidden = !allow;
  dom.modeSelect.replaceChildren(
    ...["C2", "C1", "C0"].map((c) => new Option(CONDITIONS[c].label, c, false, c === state.condition)),
  );
  updateStepText();
}

function updateModeChip() {
  dom.modeChip.textContent = CONDITIONS[state.condition].chip;
}

function updateStepText() {
  const followup = CONDITIONS[state.condition].followup;
  dom.stepTutor.replaceChildren();
  const strong = document.createElement("strong");
  strong.textContent = followup ? "Talk it through." : "Get feedback.";
  dom.stepTutor.append(
    strong,
    followup
      ? " Answer one question from the tutor, then see the explanation."
      : " The tutor reviews your answer and reasoning, then explains the program.",
  );
}

function indexFromHash() {
  const id = decodeURIComponent(location.hash.replace(/^#\/?/, ""));
  const index = state.exercises.findIndex((ex) => ex.id === id);
  if (index >= 0) return index;
  const firstIncomplete = state.exercises.findIndex((ex) => !progress.isComplete(ex.id));
  return firstIncomplete >= 0 ? firstIncomplete : 0;
}

async function openFromHash() {
  await loadExercise(indexFromHash());
}

function goTo(index) {
  if (index < 0 || index >= state.exercises.length) return; // no silent wrap-around
  const id = state.exercises[index].id;
  if (location.hash === `#/${id}`) loadExercise(index);
  else location.hash = `#/${id}`; // triggers hashchange -> loadExercise
}

async function loadExercise(index) {
  state.index = index;
  state.attemptId = null;
  const summary = state.exercises[index];

  try {
    state.exercise = await api.getExercise(summary.id);
  } catch (error) {
    thread.clear();
    thread.error(error.message);
    return;
  }

  const ex = state.exercise;
  document.title = `${ex.title} · PyTutor`;
  const topicName = TOPIC_NAMES[ex.topic] || ex.topic;
  const inTopic = state.exercises.filter((e) => e.topic === ex.topic);
  dom.crumb.textContent = topicName;
  dom.position.textContent = `${topicName} · ${inTopic.findIndex((e) => e.id === ex.id) + 1} of ${inTopic.length}`;
  dom.objective.textContent = ex.objective || TOPIC_OBJECTIVES[ex.topic] || "";
  dom.topic.textContent = TOPIC_NAMES[ex.topic] || ex.topic;
  dom.difficulty.textContent = ex.difficulty;
  dom.title.textContent = ex.title;
  renderInlineCode(dom.instructions, ex.instructions);
  renderCode(dom.code, ex.code, dom.gutter);

  dom.terminalActual.hidden = true;
  dom.terminalActualOutput.replaceChildren();
  dom.answerForm.reset();
  dom.followupForm.reset();
  showError(dom.answerError, "");
  showError(dom.followupError, "");
  thread.clear();
  thread.showWelcome(CONDITIONS[state.condition].welcome);

  dom.prev.disabled = index === 0;
  dom.next.disabled = index === state.exercises.length - 1;
  renderMenu();
  renderProgress();
  setPhase("answering");
}

// ---------------------------------------------------------------------------
// The learning flow
// ---------------------------------------------------------------------------

async function submitAnswer(event) {
  event.preventDefault();
  if (state.phase !== "answering") return;

  const predicted = dom.predicted.value.replace(/\s+$/, "");
  const reasoning = dom.reasoning.value.trim();
  if (!predicted.trim()) return fieldError(dom.predicted, "Please write the output you expect first.");
  if (!reasoning) return fieldError(dom.reasoning, "Please explain your reasoning too. It's what the tutor looks at.");
  showError(dom.answerError, "");

  setPhase("submitting");
  thread.clear();
  thread.learnerSubmission(predicted, reasoning);
  const stopTyping = thread.typing();

  try {
    const turn = await api.startAttempt({
      exercise_id: state.exercise.id,
      predicted_output: predicted,
      reasoning,
      condition: state.condition,
      learner_id: learnerId(),
    });
    stopTyping();
    handleTurn(turn);
  } catch (error) {
    stopTyping();
    thread.clear();
    thread.showWelcome(CONDITIONS[state.condition].welcome);
    showError(dom.answerError, error.message);
    setPhase("answering");
  }
}

async function submitFollowup(event) {
  event.preventDefault();
  if (state.phase !== "followup") return;

  const response = dom.followupInput.value.trim();
  if (!response) {
    showError(dom.followupError, "Please answer the question in your own words. A best guess is fine.");
    dom.followupInput.focus();
    return;
  }
  showError(dom.followupError, "");

  setPhase("diagnosing");
  thread.learnerSays(response);
  const stopTyping = thread.typing("Preparing your feedback…");

  try {
    const turn = await api.answerFollowup(state.attemptId, response);
    stopTyping();
    dom.followupForm.reset();
    handleTurn(turn);
  } catch (error) {
    stopTyping();
    if (error instanceof ApiError && error.status === 404) {
      thread.error(`${error.message}`);
      setPhase("answering");
      return;
    }
    thread.error(error.message, () => dom.followupForm.requestSubmit());
    setPhase("followup"); // keep their text so they can simply retry
  }
}

function handleTurn(turn) {
  state.attemptId = turn.attempt_id;
  if (turn.stage === "awaiting_followup") {
    thread.question(turn.followup.question);
    setPhase("followup");
    dom.followupInput.focus();
    return;
  }
  // stage === "complete"
  showActualOutput(turn.result);
  progress.markComplete(state.exercise.id, turn.result.is_correct);
  renderMenu();
  renderProgress();
  setPhase("complete");
  thread.result(turn.result, {
    hasNext: state.index < state.exercises.length - 1,
    onNext: () => (state.index < state.exercises.length - 1 ? goTo(state.index + 1) : openMenu()),
    onRetry: () => loadExercise(state.index),
  });
}

/**
 * After feedback (never before), show the real output in the terminal under the
 * learner's prediction. Lines are tinted only when the graded answer was wrong.
 */
function showActualOutput(result) {
  const predicted = result.your_answer.split("\n");
  const lines = result.expected_output.split("\n");
  dom.terminalActualOutput.replaceChildren();
  lines.forEach((line, i) => {
    const span = document.createElement("span");
    if (!result.is_correct && line.trim() !== (predicted[i] ?? "").trim()) span.className = "diff";
    span.textContent = line || "\u200b";
    dom.terminalActualOutput.append(span, i < lines.length - 1 ? "\n" : "");
  });
  dom.terminalActual.hidden = false;
}

function fieldError(field, message) {
  showError(dom.answerError, message);
  field.focus();
}

// ---------------------------------------------------------------------------
// Navigation chrome
// ---------------------------------------------------------------------------

function renderProgress() {
  const ids = state.exercises.map((e) => e.id);
  const done = progress.count(ids);
  dom.progressPosition.textContent = `Exercise ${state.index + 1} of ${ids.length}`;
  dom.progressLabel.textContent = `${done} complete`;
  dom.progressSegments.replaceChildren(
    ...ids.map((id, i) => {
      const li = document.createElement("li");
      li.dataset.done = String(progress.isComplete(id));
      li.dataset.current = String(i === state.index);
      return li;
    }),
  );
}

function renderMenu() {
  dom.menuList.replaceChildren();
  const groups = new Map();
  state.exercises.forEach((ex, i) => {
    if (!groups.has(ex.topic)) groups.set(ex.topic, []);
    groups.get(ex.topic).push([ex, i]);
  });

  for (const [topic, items] of groups) {
    const group = document.createElement("section");
    group.className = "menu-group";
    const heading = document.createElement("h3");
    const doneInTopic = items.filter(([ex]) => progress.isComplete(ex.id)).length;
    heading.append(TOPIC_NAMES[topic] || topic);
    const count = document.createElement("span");
    count.textContent = `${doneInTopic}/${items.length}`;
    heading.append(count);
    const list = document.createElement("ul");

    for (const [ex, i] of items) {
      const li = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "menu-item";
      if (i === state.index) button.setAttribute("aria-current", "true");

      const status = document.createElement("span");
      status.className = "menu-item__status";
      status.dataset.done = String(progress.isComplete(ex.id));
      status.textContent = progress.isComplete(ex.id) ? "✓" : "";
      const title = document.createElement("span");
      title.className = "menu-item__title";
      title.textContent = ex.title;
      const level = document.createElement("span");
      level.className = "menu-item__level";
      level.textContent = ex.difficulty;

      button.append(status, title, level);
      button.addEventListener("click", () => {
        closeMenu();
        goTo(i);
      });
      li.append(button);
      list.append(li);
    }
    group.append(heading, list);
    dom.menuList.append(group);
  }
}

function openMenu() {
  dom.menu.hidden = false;
  dom.menu.querySelector('[aria-current="true"]')?.focus();
}

/** Keep Tab and Shift+Tab inside the open drawer (it is aria-modal). */
function trapFocus(event) {
  if (event.key !== "Tab" || dom.menu.hidden) return;
  const focusable = [...dom.menu.querySelectorAll("button:not([disabled])")];
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

function closeMenu() {
  dom.menu.hidden = true;
  dom.menuButton.focus();
}

function submitOnCtrlEnter(form) {
  form.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
}

function bindEvents() {
  dom.answerForm.addEventListener("submit", submitAnswer);
  dom.followupForm.addEventListener("submit", submitFollowup);
  submitOnCtrlEnter(dom.answerForm);
  submitOnCtrlEnter(dom.followupForm);

  dom.prev.addEventListener("click", () => goTo(state.index - 1));
  dom.next.addEventListener("click", () => goTo(state.index + 1));
  window.addEventListener("hashchange", openFromHash);

  dom.menuButton.addEventListener("click", openMenu);
  dom.menu.querySelectorAll("[data-close-menu]").forEach((n) => n.addEventListener("click", closeMenu));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !dom.menu.hidden) closeMenu();
    trapFocus(event);
  });

  dom.modeSelect.addEventListener("change", () => {
    state.condition = dom.modeSelect.value;
    localStorage.setItem(MODE_KEY, state.condition);
    updateStepText();
    updateModeChip();
    if (state.phase === "answering") {
      thread.clear();
      thread.showWelcome(CONDITIONS[state.condition].welcome);
    }
  });
}

init();
