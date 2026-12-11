/**
 * Resizable side panels for the three-column workspace.
 *
 * Each splitter is a focusable role="separator": drag it with a pointer, or
 * use the arrow keys (16px steps, Shift for 64px) and Home to reset. Widths
 * are stored as CSS custom properties on .workspace and saved in localStorage.
 * This module is presentation only and knows nothing about the tutor.
 */

const STORAGE_KEY = "pytutor.layout.v1";
const CENTRE_MIN = 420;
const LIMITS = {
  left: { prop: "--col-left", min: 240, max: 480 },
  right: { prop: "--col-right", min: 300, max: 560 },
};

const workspace = document.getElementById("workspace");
const saved = load();

function load() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY)) || {};
  } catch {
    return {};
  }
}

function save() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(saved));
  } catch {
    /* storage disabled: widths just won't persist */
  }
}

function currentWidth(side) {
  const panel = document.getElementById(side === "left" ? "panel-left" : "panel-right");
  return panel.getBoundingClientRect().width;
}

function apply(side, width) {
  const { prop, min, max } = LIMITS[side];
  const other = side === "left" ? "right" : "left";
  // Never squeeze the code below CENTRE_MIN (12px = the two splitter columns).
  const room = workspace.clientWidth - currentWidth(other) - CENTRE_MIN - 12;
  const clamped = Math.round(Math.max(min, Math.min(max, room, width)));
  workspace.style.setProperty(prop, `${clamped}px`);
  const splitter = document.getElementById(`split-${side}`);
  splitter.setAttribute("aria-valuenow", String(clamped));
  splitter.setAttribute("aria-valuemin", String(min));
  splitter.setAttribute("aria-valuemax", String(max));
  saved[side] = clamped;
}

function reset(side) {
  workspace.style.removeProperty(LIMITS[side].prop);
  delete saved[side];
  save();
}

function bind(side) {
  const splitter = document.getElementById(`split-${side}`);
  if (!splitter) return;
  // Dragging the right splitter left makes the right panel wider.
  const direction = side === "left" ? 1 : -1;

  splitter.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    splitter.setPointerCapture(event.pointerId);
    splitter.classList.add("is-dragging");
    const startX = event.clientX;
    const startWidth = currentWidth(side);

    const move = (e) => apply(side, startWidth + direction * (e.clientX - startX));
    const up = () => {
      splitter.classList.remove("is-dragging");
      splitter.removeEventListener("pointermove", move);
      save();
    };
    splitter.addEventListener("pointermove", move);
    splitter.addEventListener("pointerup", up, { once: true });
    splitter.addEventListener("pointercancel", up, { once: true });
  });

  splitter.addEventListener("dblclick", () => reset(side));

  splitter.addEventListener("keydown", (event) => {
    const step = event.shiftKey ? 64 : 16;
    const keys = { ArrowLeft: -step * direction, ArrowRight: step * direction };
    if (event.key === "Home") {
      event.preventDefault();
      reset(side);
    } else if (event.key in keys) {
      event.preventDefault();
      apply(side, currentWidth(side) + keys[event.key]);
      save();
    }
  });
}

for (const side of ["left", "right"]) {
  if (saved[side]) apply(side, saved[side]);
  bind(side);
}
