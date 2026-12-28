/** Prompts for, and reading of, the animated visuals tutors paste from AI tools. */
import { isValidMermaid } from "@shared";
import type { Visual } from "@shared";
import type { QuestionDraft, VisualSlot } from "./parseQuestions";

/** Same limit as the backend (MAX_VISUAL_CHARS). */
const MAX_VISUAL_CHARS = 30_000;

export const VISUAL_CUT_OFF = "This visual was cut off. Ask the AI for it again.";
const NOT_A_VISUAL = "No usable visual was found. Ask the AI for it again and paste its whole reply.";

export const VISUAL_RULES = `- Choose the format that teaches best: animated SVG for drawings, processes and motion; Mermaid for flowcharts, cycles and sequences; HTML with CSS and JavaScript when students should move a slider or press a button.
- Use animation to teach, such as showing steps in order, movement or change. Keep the final state readable.
- Everything must be self-contained: no images, links, fonts or libraries from the internet.
- It must read well on a phone. In SVG use viewBox="0 0 480 300" without width or height, and text of at least 16. In HTML use widths in %, never vh or position: fixed. In Mermaid draw top to bottom (flowchart TD), not left to right.
- Use only these colours, so it works in light and dark mode: var(--ink) for text and outlines, var(--muted), var(--line), var(--soft) for filled areas, var(--surface) for the background, and var(--primary), var(--accent), var(--good), var(--bad) to highlight. Do not set colours in Mermaid. In SVG set them with style="fill:var(--primary)".
- To animate a Mermaid arrow, name it and switch it on: A e1@--> B, then on its own line e1@{ animate: true }.
- Write maths as plain characters (x², √, Ω), not LaTeX.
- Keep each visual under 6000 characters.`;

const MERMAID_START =
  /^\s*(?:---[\s\S]*?---\s*)?(?:%%.*\s*)*(?:flowchart|graph|sequenceDiagram|classDiagram|stateDiagram|erDiagram|gantt|pie|mindmap|timeline|quadrantChart|xychart|journey|gitGraph|sankey|block|packet|radar)\b/;

/** Finds the visual in pasted text, going by its content. Returns the reason if there is none. */
export function readVisual(text: string): Visual | string {
  // Prefer what is inside a code block; chat text may surround it.
  const fenced = [...text.matchAll(/```[^\n]*\n([\s\S]*?)```/g)].map((m) => m[1]);
  const source = fenced.length
    ? fenced.reduce((a, b) => (b.length > a.length ? b : a))
    : text.replace(/^\s*```.*$/gm, "");

  let visual: Visual;
  const svgStart = source.search(/<svg[\s>]/i);
  const isPage = /<(?:!doctype|html|body|div|style|script|section|main|canvas|button|input|p|table)[\s>]/i;
  const svgEnd = source.toLowerCase().lastIndexOf("</svg>");
  const outsideSvg = svgStart === -1 ? source
    : source.slice(0, svgStart) + (svgEnd === -1 ? "" : source.slice(svgEnd + 6));

  if (isPage.test(outsideSvg)) {
    const code = source.slice(source.search(/</)).replace(/>[^>]*$/, ">");
    for (const tag of ["script", "style", "svg"]) {
      const count = (pattern: string) => (code.match(new RegExp(pattern, "gi")) ?? []).length;
      if (count(`<${tag}[\\s>]`) > count(`</${tag}\\s*>`)) return VISUAL_CUT_OFF;
    }
    visual = { type: "html", code };
  } else if (svgStart !== -1) {
    if (svgEnd === -1) return VISUAL_CUT_OFF;
    const code = source.slice(svgStart, svgEnd + 6);
    // Scripts only run in the html type.
    visual = { type: /<script|\son\w+\s*=/i.test(code) ? "html" : "svg", code };
  } else {
    const lines = source.split("\n");
    const first = lines.findIndex((_, i) => MERMAID_START.test(lines.slice(i).join("\n")));
    if (first === -1) return NOT_A_VISUAL;
    visual = { type: "mermaid", code: lines.slice(first).join("\n").trim() };
  }
  if (visual.code.length > MAX_VISUAL_CHARS) return "This visual is too large. Ask the AI for a simpler one.";
  return visual;
}

/** Mermaid has its own grammar, so only Mermaid can say whether a diagram works. */
export async function checkVisual(visual: Visual): Promise<string | null> {
  if (visual.type !== "mermaid" || (await isValidMermaid(visual.code))) return null;
  return "This diagram has a mistake in it. Ask the AI to correct it.";
}

export async function checkDraftVisuals<T extends QuestionDraft>(draft: T): Promise<T> {
  const visuals = { ...draft.visuals };
  const visualErrors = { ...draft.visualErrors };
  for (const [slot, visual] of Object.entries(draft.visuals) as [VisualSlot, Visual][]) {
    const error = await checkVisual(visual);
    if (!error) continue;
    delete visuals[slot];
    visualErrors[slot] = error;
  }
  return { ...draft, visuals, visualErrors };
}

/** The request fields for a draft's visuals. null clears what was saved before. */
export function visualPayload(visuals: QuestionDraft["visuals"]) {
  const { question, explanation, ...rest } = visuals;
  const options = Object.fromEntries(Object.entries(rest).filter(([, visual]) => visual));
  return {
    question_visual: question ?? null,
    option_visuals: Object.keys(options).length ? options : null,
    explanation_visual: explanation ?? null,
  };
}

type PromptQuestion = Pick<QuestionDraft, "question" | "options" | "correct" | "explanation">;

export function buildVisualPrompt(slot: VisualSlot, q: PromptQuestion): string {
  const goal = slot === "question"
    ? "Create one visual that shows the situation in this question. It must not show or hint at the answer."
    : slot === "explanation"
      ? "Create one visual that explains why the correct answer to this question is right."
      : `Create one small, simple visual that shows option ${slot} of this question. It must not hint at whether the option is correct.`;
  const options = Object.entries(q.options).map(([letter, text]) => `${letter}) ${text}`).join("\n");

  return `${goal}

Question: ${q.question}
${options}
Answer: ${q.correct ?? ""}
Explanation: ${q.explanation}

Reply with only the code of the visual, in one code block.

Rules:
${VISUAL_RULES}`;
}
