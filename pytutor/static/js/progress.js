/**
 * Learner progress and anonymous id, kept in localStorage.
 *
 * Only completion is stored client-side. Everything diagnostic is logged on
 * the server, keyed by the anonymous learner id.
 */

const PROGRESS_KEY = "pytutor.progress.v1";
const LEARNER_KEY = "pytutor.learnerId";

function load() {
  try {
    return JSON.parse(localStorage.getItem(PROGRESS_KEY)) || {};
  } catch {
    return {};
  }
}

export const progress = {
  completed: load(),

  isComplete(exerciseId) {
    return Boolean(this.completed[exerciseId]);
  },

  markComplete(exerciseId, isCorrect) {
    this.completed[exerciseId] = { isCorrect, at: new Date().toISOString() };
    try {
      localStorage.setItem(PROGRESS_KEY, JSON.stringify(this.completed));
    } catch {
      /* storage full or disabled: progress just won't persist */
    }
  },

  count(exerciseIds) {
    return exerciseIds.filter((id) => this.isComplete(id)).length;
  },
};

export function learnerId() {
  let id = localStorage.getItem(LEARNER_KEY);
  if (!id) {
    id = crypto.randomUUID ? crypto.randomUUID() : String(Date.now());
    try {
      localStorage.setItem(LEARNER_KEY, id);
    } catch {
      /* ignore */
    }
  }
  return id;
}
