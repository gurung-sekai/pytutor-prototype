/**
 * Thin wrapper around the Flask JSON API.
 *
 * Every function resolves with parsed JSON or rejects with an ApiError whose
 * message is safe to show to the learner.
 */

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request(path, { method = "GET", body } = {}) {
  let response;
  try {
    response = await fetch(path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Couldn't reach the server. Check your connection and try again.", 0);
  }

  let data = {};
  try {
    data = await response.json();
  } catch {
    /* non-JSON error page: fall through to the generic message */
  }
  if (!response.ok) {
    throw new ApiError(data.error || `Something went wrong (HTTP ${response.status}).`, response.status);
  }
  return data;
}

export const api = {
  config: () => request("/api/config"),
  listExercises: () => request("/api/exercises").then((d) => d.exercises),
  getExercise: (id) => request(`/api/exercises/${encodeURIComponent(id)}`).then((d) => d.exercise),
  startAttempt: (payload) => request("/api/attempts", { method: "POST", body: payload }),
  answerFollowup: (attemptId, response) =>
    request(`/api/attempts/${encodeURIComponent(attemptId)}/followup`, {
      method: "POST",
      body: { response },
    }),
};
