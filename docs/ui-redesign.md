# Interface redesign notes

These notes cover how the PyTutor V2 workspace moved from an all-dark theme to a light, restrained layout that follows the structure of established programming-course workspaces. The work was done in three increments, each in its own commit. Each section below says what changed and why, so the same reasoning can be applied to later changes.

The redesign changes only the frontend: `static/css/styles.css`, `templates/index.html`, `static/js/app.js`, `static/js/thread.js` and `static/js/layout.js`. The diagnostic engine, API, conditions C0/C1/C2, validation and logging are unchanged.

## Before and after

| Before | After |
| --- | --- |
| ![Before: empty exercise at 1366×768](screenshots/redesign/before-1366-1-start.png) | ![After: empty exercise at 1366×768](screenshots/redesign/after-1366-1-start.png) |
| ![Before: feedback for a wrong answer at 1366×768](screenshots/redesign/before-1366-4-result-wrong.png) | ![After: feedback for a wrong answer at 1366×768](screenshots/redesign/after-1366-4-result-wrong.png) |
| ![Before: feedback at 1920×1080](screenshots/redesign/before-1920-3-result-correct.png) | ![After: feedback at 1920×1080](screenshots/redesign/after-1920-3-result-correct.png) |

## Increment 1: colour by region

**What changed.** The tokens in `:root` were replaced. Each region now has its own surface colour:

| Region | Token | Value |
| --- | --- | --- |
| Top bar and footer | `--nav-bg` | `#10162F` |
| Instructions | `--lesson-bg` | `#FFFDF5` |
| Code editor | `--editor-bg` | `#171C30` |
| Editor tabs and answer header | `--editor-tabs` | `#262C42` |
| Tutor | `--tutor-bg` | `#FFFFFF` |
| Borders on light surfaces | `--line-light` | `#D8D6CE` |
| Text on light surfaces | `--ink` | `#10162F` |
| Primary action | `--primary` | `#FFD84E` with navy text |

The tutor and lesson panels also needed their own status colours (`--success`, `--warning`, `--danger`, `--info`), because the bright greens and ambers that read well on navy fail contrast on white. Instruction and tutor text is now 16px with a 1.6 line height.

**Why.** An all-dark interface makes reading feel like using a terminal. Reading-heavy panels are easier on a light background, and a dark editor still marks the code as the thing being studied. Putting colours on regions rather than individual components cuts down on visual noise: the yellow button is the only strongly coloured element, so the next action is always obvious.

**How to apply it elsewhere.** Before adding a colour, decide which region it belongs to and which job it does. Check text contrast against that region's background: every text pairing here is at least 4.5:1, and input borders are at least 3:1. If a colour is only decoration, leave it out.

## Increment 2: proportions and a content-sized editor

**What changed.** The workspace grid now defaults to 28% / 42% / 30%:

```css
grid-template-columns:
  var(--col-left, minmax(260px, 28fr)) 6px
  minmax(420px, 42fr) 6px
  var(--col-right, minmax(300px, 30fr));
```

The editor uses `flex: 0 0 auto; max-height: 45%`, so a two-line program takes about two lines of height. The answer area below it uses `flex: 1`, and the reasoning field grows to fill the remaining space.

**Why.** The previous layout gave the editor all the spare height. For a typical 2–7 line exercise that left a large empty dark area, and the reasoning field stayed small. Fractional (`fr`) columns keep the proportions on any screen width, and the `minmax()` minimums stop panels becoming unusable on a 1366px laptop. Because the splitters set `--col-left` and `--col-right` in pixels, the `var()` fallback means dragging still works without extra code.

**How to apply it elsewhere.** Give space to whatever the learner writes in, not to whatever happens to be largest. Use `fr` for proportions, and `minmax()` for the point where a panel would stop working.

## Increment 3: less decoration, plainer wording

**What changed.**

- **Removed:** the topic and difficulty overline, the position counter in the lesson header, the tutor-mode chip, the file and padlock icons, and the empty-state glyph. The splitters now look like plain 1px borders.
- **Renamed:**

  | Before | After |
  | --- | --- |
  | "Check my thinking" | "Submit answer" |
  | "Talk it through" | "Answer the follow-up question" |
  | "Your steps" | "Tasks" |
  | "Your prediction" (dock heading) | "Your answer" |
  | "Feedback on your attempt" | "Feedback" |
  | "PyTutor asks · Question 1 of 1" | "Follow-up question" |

- **Rewritten:** the understanding labels are now "Secure", "Partly secure", "Needs review" and similar. The waiting and empty-state messages now describe what happens next, instead of speaking in the first person.

**Why.** Every label competes for attention. Information that already appears elsewhere was removed: the footer shows the exercise position, and the top bar shows the mode. Conventional wording also reads as more trustworthy in an educational tool than conversational copy does. The element IDs that `app.js` relies on were kept, so behaviour did not change.

**How to apply it elsewhere.** For each piece of text or icon, ask whether the learner would miss it if it were gone. If not, remove it. Name controls with a plain verb and object, such as "Submit answer".

## Checks run

- `pytest -q`: all 101 tests pass.
- Playwright, offline mode, at 1366×768, 1440×900 and 1920×1080:
  - no console errors, and the page never scrolls;
  - full C2 attempts with correct and with wrong output;
  - C0 asks no question, and C1 asks exactly one (the fixed question);
  - the actual output stays hidden until feedback arrives;
  - focus stays in the syllabus drawer;
  - the splitters respond to the keyboard;
  - Next is disabled on the last exercise.
