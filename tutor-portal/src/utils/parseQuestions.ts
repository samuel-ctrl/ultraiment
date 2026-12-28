/**
 * Turns multiple-choice questions pasted from an AI chat into question drafts.
 *
 * The expected pattern is the one buildQuestionPrompt() asks for. AI tools drift
 * from it, so numbering styles, bold labels and code fences are tolerated.
 * Anything unclear is left blank for the tutor to fix, never guessed.
 */

import type { Visual } from "@shared";
import { VISUAL_RULES, VISUAL_CUT_OFF, readVisual } from "./visuals";

export const OPTION_LETTERS = ["A", "B", "C", "D"] as const;
export type OptionLetter = (typeof OPTION_LETTERS)[number];

/** Where a visual can go: with the question, with the explanation, or as an option. */
export type VisualSlot = "question" | "explanation" | OptionLetter;

export interface QuestionDraft {
  question: string;
  options: Record<OptionLetter, string>;
  correct: OptionLetter | null;
  explanation: string;
  /** Option E, F... found in the paste; only four options can be saved. */
  hasExtraOptions: boolean;
  visuals: Partial<Record<VisualSlot, Visual>>;
  /** Visuals in the paste that can't be used, with the reason. */
  visualErrors: Partial<Record<VisualSlot, string>>;
}

export const QUESTION_PATTERN = `Q: Question text
A) First option
B) Second option
C) Third option
D) Fourth option
Answer: B
Explanation: Why B is correct`;

export const QUESTION_PATTERN_WITH_VISUALS = `Q: Question text
Visual: svg
<svg viewBox="0 0 480 300">...</svg>
End visual
A) First option
B) Second option
C) Third option
D) Fourth option
Answer: B
Explanation: Why B is correct
Explanation visual: html
<div>...</div>
End visual`;

export function buildQuestionPrompt(topicTitle: string, count: number, withVisuals: boolean): string {
  return `Create ${count} multiple-choice questions on "${topicTitle}".

Reply with one code block containing only the questions, each in exactly this pattern, with a blank line between questions:

${withVisuals ? QUESTION_PATTERN_WITH_VISUALS : QUESTION_PATTERN}

Rules:
- Exactly 4 options (A, B, C, D) and only one correct answer.
- "Answer:" must be only the letter of the correct option. Vary which letter is correct.
- Keep each option and each explanation on a single line.
- Write maths as LaTeX between dollar signs, for example $x^2$. Do not use the dollar sign for money.
- No headings, bold text or images.${withVisuals ? `

Visuals:
- Give every explanation a visual that shows why the answer is correct. Give the question a visual when seeing the situation helps.
- The question visual must not show or hint at the answer.
- Only when the options are themselves pictures (for example "Which graph shows...?"), put a visual after each option, starting with "A visual: svg", "B visual: svg" and so on. Still write a short text for each option.
- Start each visual with its label and format (svg, mermaid or html) and close it with a line saying "End visual".
- Do not put \`\`\` around individual visuals.
${VISUAL_RULES}` : ""}`;
}

const Q_LABEL = /^(?:(?:question|q)\s*\d*\s*[:.)]|(?:question|q)\s*\d+\s*$)\s*(.*)$/i;
const NUMBER_LABEL = /^\d+\s*[.)]\**\s+(.*)$/;
// Other ways AI tools label a question once they drift from "Q:".
const LOOSE_LABEL = /^(?:(?:question|q)\s*)?(\d+)(?:\s*[.)]\**\s+|\s*[-–—]\s*|\s+)(.*)$/i;
const OPTION_LABEL = /^\(?([A-H])[.)]\s*(.*)$/i;
const ANSWER_LABEL = /^(?:correct\s+)?(?:answer|option)(?:\s+is)?\s*[:\-]\s*(.*)$/i;
const EXPLANATION_LABEL = /^(?:explanation|solution)\s*[:\-]\s*(.*)$/i;

const VISUAL_LABEL = /^(?:(question|explanation|(?:option\s+)?([A-D]))\s+)?visual\s*[:\-]\s*(.*)$/i;
const VISUAL_END = /^end\s+(?:of\s+)?visual\b/i;
// Stands in for a visual's code while the text around it is parsed.
const VISUAL_PLACEHOLDER = /^\u0000(\d+)$/;

interface PastedVisual {
  /** Undefined when the label didn't say; its position then decides. */
  slot?: VisualSlot;
  code: string;
  closed: boolean;
}

/** Whether a visual that ends the paste without "End visual" still arrived whole. */
function looksComplete(code: string): boolean {
  const text = code.trim();
  if (/\n```$/.test(text) || /<\/svg>$/i.test(text)) return true;
  const count = (pattern: RegExp) => (text.match(pattern) ?? []).length;
  return /<\/\w+>$/.test(text) && count(/<div[\s>]/gi) === count(/<\/div>/gi);
}

/** The slot and any code on the same line, if this line starts a visual. */
function matchVisualStart(line: string): { slot?: VisualSlot; rest: string } | null {
  const match = splitDecoration(line).body.match(VISUAL_LABEL);
  if (!match) return null;
  const rest = match[3].replace(/^[*`\s]+/, "");
  // "Visual: ..." followed by ordinary words is just text. "Explanation visual: ..."
  // is not: the AI described a visual instead of making it, which must be reported.
  if (rest && !match[1] && !/^(?:(?:animated|interactive)\s+)?(?:svg|mermaid|html)\b/i.test(rest) && !rest.startsWith("<")) return null;
  const slot = match[2] ? (match[2].toUpperCase() as OptionLetter) : (match[1]?.toLowerCase() as VisualSlot | undefined);
  return { slot, rest: rest.startsWith("<") ? rest : "" };
}

/**
 * Reads a question label that isn't "Q:", such as "7." or "Question 7 -". Such a
 * line can also be ordinary text, so it counts only if options A and B follow.
 */
function matchLooseStart(lines: string[], index: number): { number: number; text: string; allOptions: boolean } | null {
  const { bold, body } = splitDecoration(lines[index]);
  const match = body.match(LOOSE_LABEL);
  // A bare number needs punctuation: "12 V is..." is text.
  if (!match || (/^\d/.test(body) && !NUMBER_LABEL.test(body))) return null;

  const letters = new Set<string>();
  let direct = true;
  for (let i = index + 1; i < lines.length; i++) {
    const line = splitDecoration(lines[i]).body;
    if (matchVisualStart(lines[i])) {
      while (i < lines.length && !VISUAL_END.test(splitDecoration(lines[i]).body)) i++;
      continue;
    }
    if (Q_LABEL.test(line) || VISUAL_END.test(line) || ANSWER_LABEL.test(line) || EXPLANATION_LABEL.test(line)) break;
    const letter = line.match(OPTION_LABEL)?.[1].toUpperCase();
    if (letter) letters.add(letter);
    else if (letters.size === 0 && NUMBER_LABEL.test(line)) direct = false;
  }
  if (!letters.has("A") || !letters.has("B")) return null;
  return {
    number: Number(match[1]),
    text: cleanValue(match[2], bold),
    allOptions: direct && OPTION_LETTERS.every((l) => letters.has(l)),
  };
}

/** Whether a full set of options and an answer starts here, before any new question. */
function startsOptionSet(lines: string[], index: number): boolean {
  let expected = 0;
  for (let i = index; i < lines.length; i++) {
    const { body } = splitDecoration(lines[i]);
    if (expected === 4 && ANSWER_LABEL.test(body)) return true;
    if (Q_LABEL.test(body) || EXPLANATION_LABEL.test(body)) return false;
    if (expected < 4 && body.match(OPTION_LABEL)?.[1].toUpperCase() === OPTION_LETTERS[expected]) expected++;
  }
  return false;
}

/**
 * Lifts the visuals out first: their code can contain anything, including lines
 * that look like options, answers or maths.
 */
function takeVisuals(lines: string[]): { lines: string[]; visuals: PastedVisual[] } {
  const kept: string[] = [];
  const visuals: PastedVisual[] = [];
  const startsQuestion = (index: number) =>
    Q_LABEL.test(splitDecoration(lines[index]).body) || matchLooseStart(lines, index) !== null;

  for (let i = 0; i < lines.length; i++) {
    const start = matchVisualStart(lines[i]);
    if (!start) {
      if (!VISUAL_END.test(splitDecoration(lines[i]).body)) kept.push(lines[i]);
      continue;
    }
    let end = i + 1;
    while (end < lines.length && !VISUAL_END.test(splitDecoration(lines[end]).body)
      && !matchVisualStart(lines[end]) && !startsQuestion(end)) end++;
    const closed = end < lines.length && VISUAL_END.test(splitDecoration(lines[end]).body);
    if (!closed) {
      // The AI forgot "End visual": stop at the next line that belongs to the question.
      const next = lines.slice(i + 1, end).findIndex((line) => {
        const { body } = splitDecoration(line);
        return OPTION_LABEL.test(body) || ANSWER_LABEL.test(body) || EXPLANATION_LABEL.test(body);
      });
      if (next !== -1) end = i + 1 + next;
    }
    kept.push(`\u0000${visuals.length}`);
    visuals.push({ slot: start.slot, code: [start.rest, ...lines.slice(i + 1, end)].join("\n"), closed: closed || end < lines.length });
    i = closed ? end : end - 1;
  }
  return { lines: kept, visuals };
}

/** Splits the markdown decoration (bullets, headings, bold) off the front of a line. */
function splitDecoration(line: string): { bold: boolean; body: string } {
  const decoration = line.match(/^[\s>#*_-]*/)![0];
  return { bold: decoration.includes("**"), body: line.slice(decoration.length).trim() };
}

function cleanValue(value: string, bold: boolean): string {
  // The opening ** was stripped with the label, so drop its closing partner.
  const text = (bold ? value.replace("**", "") : value).trim();
  return text.replace(/^\*\*(.+)\*\*$/, "$1");
}

function sameText(a: string, b: string): boolean {
  const norm = (s: string) => s.trim().toLowerCase().replace(/\s+/g, " ").replace(/\.$/, "");
  return norm(a) !== "" && norm(a) === norm(b);
}

function resolveAnswer(answer: string, options: QuestionDraft["options"]): OptionLetter | null {
  const text = answer.trim();
  // A bare letter always means that option, even if another option's text is that letter.
  const bare = text.match(/^(?:option\s+)?\(?([A-D])\)?\.?$/i);
  if (bare) return bare[1].toUpperCase() as OptionLetter;

  const byText = OPTION_LETTERS.filter((l) => sameText(options[l], text));
  if (byText.length > 0) return byText.length === 1 ? byText[0] : null;

  const labelled = text.match(/^(?:option\s+)?\(?([A-D])(?:\s*[).:\-–—]+\s*|\s+)(.+)$/i);
  if (!labelled) return null;
  const letter = labelled[1].toUpperCase() as OptionLetter;
  // "B) Paris" counts only when Paris really is option B.
  return sameText(options[letter], labelled[2]) ? letter : null;
}

export function parseQuestions(input: string): QuestionDraft[] {
  const { lines: textLines, visuals } = takeVisuals(input.replace(/\r\n?/g, "\n").split("\n"));
  const lines = textLines
    .join("\n")
    .replace(/\\\(\s*([\s\S]+?)\s*\\\)/g, (_, math) => `$${math}$`)
    .replace(/\\\[\s*([\s\S]+?)\s*\\\]/g, (_, math) => `$$${math}$$`)
    .split("\n")
    .filter((line) => !/^\s*```/.test(line));

  // When questions are marked "Q:", numbered lines are part of the content
  // (for example "Consider the statements: 1. ... 2. ...").
  const usesQLabels = lines.some((line) => Q_LABEL.test(splitDecoration(line).body));

  const drafts: QuestionDraft[] = [];
  let current: QuestionDraft | null = null;
  let answer = "";
  let field: "question" | OptionLetter | "extra" | "answer" | "explanation" = "question";

  // Unlabelled lines since the answer or explanation; they may turn out to be the next question.
  let trailing: string[] = [];

  const finish = () => {
    if (!current) return;
    current.question = current.question.trim();
    current.explanation = current.explanation.trim();
    for (const l of OPTION_LETTERS) current.options[l] = current.options[l].trim();
    current.correct = resolveAnswer(answer, current.options);
    drafts.push(current);
  };

  for (const [index, line] of lines.entries()) {
    const placeholder = line.match(VISUAL_PLACEHOLDER);
    if (placeholder) {
      if (!current) continue;
      const { slot, code, closed } = visuals[Number(placeholder[1])];
      const inferred = field === "explanation" || field === "answer" ? "explanation"
        : field === "extra" ? null : field;
      const target = slot ?? inferred;
      if (!target) continue;
      const visual = closed || looksComplete(code) ? readVisual(code) : VISUAL_CUT_OFF;
      if (typeof visual === "string") current.visualErrors[target] = visual;
      else current.visuals[target] = visual;
      continue;
    }

    const { bold, body } = splitDecoration(line);
    const hasOptions: boolean = !!current && OPTION_LETTERS.some((l) => current!.options[l]);

    const start: RegExpMatchArray | null = usesQLabels
      ? body.match(Q_LABEL)
      : !current || hasOptions
        ? body.match(NUMBER_LABEL)
        : null;
    let newQuestion: string | null = start ? cleanValue(start[1], bold) : null;
    // A question must never disappear into the one before it, so once a question
    // is complete, also accept other labels, or a new set of options on its own.
    const complete: boolean = hasOptions && (!!current!.options.D || !!answer);
    if (newQuestion === null && complete) {
      const loose = matchLooseStart(lines, index);
      if (loose && (loose.allOptions || loose.number === drafts.length + 2)) newQuestion = loose.text;
    }
    const orphanOptions: boolean = newQuestion === null && complete && !!answer
      && /^\(?a[.)]/i.test(body) && startsOptionSet(lines, index);
    if (orphanOptions) {
      const text = trailing.join("\n").trim();
      if (field === "explanation" && text) current!.explanation = current!.explanation.slice(0, -trailing.join("\n").length);
      newQuestion = text;
    }
    if (newQuestion !== null) {
      finish();
      current = {
        question: newQuestion,
        options: { A: "", B: "", C: "", D: "" },
        correct: null,
        explanation: "",
        hasExtraOptions: false,
        visuals: {},
        visualErrors: {},
      };
      answer = "";
      field = "question";
      trailing = [];
      if (!orphanOptions) continue;
    }
    if (!current) continue; // Chat text before the first question.

    const explanation = hasOptions && body.match(EXPLANATION_LABEL);
    if (explanation) {
      current.explanation = cleanValue(explanation[1], bold);
      field = "explanation";
      continue;
    }

    if (field !== "explanation") {
      const answerMatch = hasOptions && body.match(ANSWER_LABEL);
      if (answerMatch) {
        answer = cleanValue(answerMatch[1], bold);
        field = "answer";
        continue;
      }
      const option = body.match(OPTION_LABEL);
      if (option) {
        const letter = option[1].toUpperCase();
        const known = OPTION_LETTERS.find((l) => l === letter);
        if (known && !current.options[known]) {
          current.options[known] = cleanValue(option[2], bold);
          field = known;
          continue;
        }
        if (!known && current.options.D) {
          current.hasExtraOptions = true;
          field = "extra";
          continue;
        }
      }
    }

    // Unlabelled line: it continues whatever came before it.
    const text = line.trimEnd();
    if (field === "question") current.question += `\n${text}`;
    else if (field === "explanation") {
      current.explanation += `\n${text}`;
      trailing.push(text);
    } else if (field === "answer") {
      if (answer) trailing.push(text);
      else answer = cleanValue(body, bold);
    }
    else if (field !== "extra" && text.trim()) current.options[field] += ` ${text.trim()}`;
  }
  finish();
  return drafts;
}

export function slotLabel(slot: VisualSlot): string {
  if (slot === "question") return "Question visual";
  if (slot === "explanation") return "Explanation visual";
  return `Option ${slot} visual`;
}

/** Problems that must be fixed before a draft can be saved. */
export function draftProblems(draft: QuestionDraft): string[] {
  const problems: string[] = [];
  if (!draft.question.trim()) problems.push("Question text is missing.");
  const missing = OPTION_LETTERS.filter((l) => !draft.options[l].trim());
  if (missing.length) problems.push(`Missing option ${missing.join(", ")}.`);
  if (!draft.correct) problems.push("Select the correct answer.");
  for (const [slot, error] of Object.entries(draft.visualErrors)) {
    problems.push(`${slotLabel(slot as VisualSlot)}: ${error}`);
  }
  return problems;
}
