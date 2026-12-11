/**
 * A tiny, dependency-free Python syntax highlighter.
 *
 * It tokenises with a single regular expression and builds DOM nodes with
 * textContent, so exercise code is never interpreted as HTML. It is
 * intentionally small: enough for short teaching snippets, not a full lexer.
 */

const KEYWORDS = new Set([
  "False", "None", "True", "and", "as", "assert", "break", "class", "continue", "def",
  "del", "elif", "else", "except", "finally", "for", "from", "global", "if", "import",
  "in", "is", "lambda", "nonlocal", "not", "or", "pass", "raise", "return", "try",
  "while", "with", "yield",
]);

const BUILTINS = new Set([
  "print", "range", "len", "int", "str", "float", "bool", "list", "dict", "set", "tuple",
  "sum", "min", "max", "abs", "enumerate", "zip", "input", "sorted", "reversed",
]);

// Order matters: comments and strings before anything that could match inside them.
const TOKEN_RE = new RegExp(
  [
    String.raw`(?<comment>#.*)`,
    String.raw`(?<string>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')`,
    String.raw`(?<number>\b\d+(?:\.\d+)?\b)`,
    String.raw`(?<name>\b[A-Za-z_]\w*\b)`,
    String.raw`(?<operator>[-+*/%=<>!]=?|//|\*\*)`,
  ].join("|"),
  "g",
);

function classify(groups) {
  if (groups.comment) return "comment";
  if (groups.string) return "string";
  if (groups.number) return "number";
  if (groups.operator) return "operator";
  if (KEYWORDS.has(groups.name)) return "keyword";
  if (BUILTINS.has(groups.name)) return "builtin";
  return null;
}

function highlightLine(line) {
  const fragment = document.createDocumentFragment();
  let cursor = 0;
  for (const match of line.matchAll(TOKEN_RE)) {
    if (match.index > cursor) fragment.append(line.slice(cursor, match.index));
    const kind = classify(match.groups);
    if (kind) {
      const span = document.createElement("span");
      span.className = `tok-${kind}`;
      span.textContent = match[0];
      fragment.append(span);
    } else {
      fragment.append(match[0]);
    }
    cursor = match.index + match[0].length;
  }
  if (cursor < line.length) fragment.append(line.slice(cursor));
  return fragment;
}

/**
 * Render `source` into `target` as highlighted lines, and the matching line
 * numbers into `gutter`. Numbers live in their own column so they never
 * wrap, are never selected with the code, and can be styled independently.
 */
export function renderCode(target, source, gutter) {
  target.replaceChildren();
  gutter?.replaceChildren();
  const lines = source.replace(/\n+$/, "").split("\n");
  lines.forEach((line, i) => {
    const row = document.createElement("span");
    row.className = "line";
    row.append(highlightLine(line));
    if (line === "") row.append("\u200b"); // keep empty lines visible
    target.append(row);

    if (gutter) {
      const number = document.createElement("span");
      number.textContent = String(i + 1);
      gutter.append(number);
    }
  });
}
