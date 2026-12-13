// A `computed` field's formula (S2-12): the same grammar and arithmetic as zm_schema.formula, so the value the form
// shows is the one the API stores. Both are held to packages/schema/tests/fixtures/formula_cases.json.
//
//   expr   := term (("+" | "-") term)*
//   term   := factor (("*" | "/") factor)*
//   factor := NUMBER | FIELD | ("sum" | "count") "(" FIELD ")" | "(" expr ")" | "-" factor

export class FormulaError extends Error {}

type Node =
  | { kind: "num"; value: number }
  | { kind: "field"; key: string }
  | { kind: "sum" | "count"; key: string }
  | { kind: "neg"; operand: Node }
  | { kind: "bin"; op: "+" | "-" | "*" | "/"; left: Node; right: Node };

type Token = { kind: "num" | "name" | "op"; text: string };

// ASCII only, as the API's: a formula reads the same on both sides
const TOKEN = /[ \t\n\r]*(?:([0-9]+(?:\.[0-9]+)?)|([a-z][a-z0-9_]*)|([\s\S]))/y;
/** Parentheses and minus signs nest at most this deep (the API's MAX_DEPTH). */
export const MAX_DEPTH = 32;

const SPACE = " \t\n\r";

/** `source` without trailing ASCII space, as Python's `rstrip(SPACE)`: a loop, not a `+$` regex that
 * backtracks on a long run of spaces. Unicode spaces stay, and the tokenizer refuses them. */
function trimmed(source: string): string {
  let end = source.length;
  while (end > 0 && SPACE.includes(source.charAt(end - 1))) end--;
  return source.slice(0, end);
}

function tokens(source: string): Token[] {
  const text = trimmed(source);
  const out: Token[] = [];
  TOKEN.lastIndex = 0;
  while (TOKEN.lastIndex < text.length) {
    const m = TOKEN.exec(text);
    if (!m) throw new FormulaError(`can't read the formula at ${TOKEN.lastIndex + 1}`);
    const [, num, name, other] = m;
    if (num !== undefined) out.push({ kind: "num", text: num });
    else if (name !== undefined) out.push({ kind: "name", text: name });
    else if (other !== undefined && "+-*/()".includes(other)) out.push({ kind: "op", text: other });
    else throw new FormulaError(`'${other ?? ""}' isn't allowed in a formula`);
  }
  return out;
}

/** The formula's tree; a FormulaError says what is wrong, in the API's words. */
export function parse(source: string): Node {
  const toks = tokens(source);
  if (toks.length === 0) throw new FormulaError("the formula is empty");
  let pos = 0;
  let depth = 0;
  const peek = () => toks[pos];
  const isOp = (t: Token | undefined, op: string) => t?.kind === "op" && t.text === op;

  function take(kind: Token["kind"], value?: string): string {
    const t = peek();
    if (!t || t.kind !== kind || (value !== undefined && t.text !== value)) {
      const want = value ?? (kind === "name" ? "a field or a number" : kind);
      throw new FormulaError(`expected ${want}, found ${t ? `'${t.text}'` : "the end"}`);
    }
    pos++;
    return t.text;
  }

  function factor(): Node {
    depth++;
    if (depth > MAX_DEPTH) throw new FormulaError(`the formula nests deeper than ${MAX_DEPTH}`);
    try {
      return atom();
    } finally {
      depth--;
    }
  }

  function atom(): Node {
    const t = peek();
    if (isOp(t, "-")) {
      pos++;
      return { kind: "neg", operand: factor() };
    }
    if (isOp(t, "(")) {
      pos++;
      const node = expr();
      take("op", ")");
      return node;
    }
    if (t?.kind === "num") {
      pos++;
      return { kind: "num", value: Number(t.text) };
    }
    const name = take("name");
    // `count` alone stays a field: only `sum` is a reserved key
    if (name === "sum" || (name === "count" && isOp(peek(), "("))) {
      take("op", "(");
      const key = take("name");
      take("op", ")");
      return { kind: name, key };
    }
    return { kind: "field", key: name };
  }

  function term(): Node {
    let node = factor();
    for (let t = peek(); t && (isOp(t, "*") || isOp(t, "/")); t = peek()) {
      pos++;
      node = { kind: "bin", op: t.text as "*" | "/", left: node, right: factor() };
    }
    return node;
  }

  function expr(): Node {
    let node = term();
    for (let t = peek(); t && (isOp(t, "+") || isOp(t, "-")); t = peek()) {
      pos++;
      node = { kind: "bin", op: t.text as "+" | "-", left: node, right: term() };
    }
    return node;
  }

  const node = expr();
  const rest = toks[pos];
  if (rest) throw new FormulaError(`unexpected '${rest.text}'`);
  return node;
}

const isNumber = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

function evaluate(node: Node, values: Record<string, unknown>): number | null {
  const found = evaluateNode(node, values);
  return found !== null && Number.isFinite(found) ? found : null;
}

function evaluateNode(node: Node, values: Record<string, unknown>): number | null {
  switch (node.kind) {
    case "num":
      return node.value;
    case "field": {
      const v = values[node.key];
      return isNumber(v) ? v : null;
    }
    case "sum": {
      // absent: unknown, as the API reads it; only a list with no rows sums to 0
      const rows = values[node.key];
      if (!Array.isArray(rows)) return null;
      let total = 0;
      for (const row of rows) {
        const amount = row && typeof row === "object" ? (row as Record<string, unknown>).amount : undefined;
        if (!isNumber(amount)) return null;
        total += amount;
      }
      return Number.isFinite(total) ? total : null;
    }
    case "count": {
      const rows = values[node.key];
      return Array.isArray(rows) ? rows.length : null;
    }
    case "neg": {
      const v = evaluateNode(node.operand, values);
      return v === null ? null : -v;
    }
    case "bin": {
      const a = evaluateNode(node.left, values);
      const b = evaluateNode(node.right, values);
      if (a === null || b === null) return null;
      if (node.op === "+") return a + b;
      if (node.op === "-") return a - b;
      if (node.op === "*") return a * b;
      return b === 0 ? null : a / b;
    }
  }
}

/** The formula's value over `values`, or null while an input has no number or it divides by zero. */
export function compute(formula: string, values: Record<string, unknown>): number | null {
  return evaluate(parse(formula), values);
}

/** `values` with every computed field of `properties` worked out, after those it reads (the API's `with_computed`):
 * a computed field may read another. One that can't be computed yet is left out. */
export function withComputed(properties: Record<string, { "x-zm-type"?: string; [k: string]: unknown }>, values: Record<string, unknown>): Record<string, unknown> {
  const computed = Object.entries(properties).filter(([, p]) => p["x-zm-type"] === "computed");
  const given = Object.entries(values).filter(([k]) => !computed.some(([c]) => c === k));
  let worked: Record<string, number> = {};
  for (let pass = 0; pass < computed.length; pass++) {
    const next: Record<string, number> = {};
    for (const [key, p] of computed) {
      const formula = p["x-zm-formula"];
      if (typeof formula !== "string") continue;
      try {
        const v = compute(formula, { ...Object.fromEntries(given), ...worked });
        if (v !== null) next[key] = v;
      } catch (e) {
        if (!(e instanceof FormulaError)) throw e;
      }
    }
    worked = next;
  }
  return { ...Object.fromEntries(given), ...worked };
}
