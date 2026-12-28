import type { Visual } from "../types";

/**
 * Visuals are code pasted from AI tools, so they never touch the page itself.
 * They run in an iframe with sandbox="allow-scripts" and no allow-same-origin:
 * no access to the portal, its storage or its login token. The CSP built here
 * also blocks the network, and blocks the visual's own scripts unless its type
 * is "html".
 */

const FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';

/** Colours the tutor's AI prompt tells visuals to use, so they follow the theme. */
const LIGHT = {
  ink: "#1f2937", muted: "#6b7280", surface: "#ffffff", soft: "#eff6ff", line: "#d1d5db",
  primary: "#2563eb", accent: "#d97706", good: "#059669", bad: "#dc2626",
};
const DARK: typeof LIGHT = {
  ink: "#f3f4f6", muted: "#9ca3af", surface: "#111827", soft: "#1e293b", line: "#4b5563",
  primary: "#60a5fa", accent: "#fbbf24", good: "#34d399", bad: "#f87171",
};

/** A visual with its own fixed colours was drawn for a white page: keep it on one. */
export function usesDarkTheme(visual: Visual, isDark: boolean): boolean {
  return isDark && (visual.type === "mermaid" || visual.code.includes("var(--"));
}

/** Whether replaying the visual would show anything. */
export function isAnimated(visual: Visual): boolean {
  return /<animate|<set\b|@keyframes|<script|animate\s*:\s*(true|fast|slow)/i.test(visual.code);
}

// Reports the content height (the parent can't measure a sandboxed frame),
// makes fixed-size drawings scale, and stops links leaving the visual.
// loopGuard is called by every loop in the visual; see guardLoops.
const FRAME_SCRIPT = `
var loopStart = 0;
function loopGuard() {
  if (!loopStart) {
    loopStart = performance.now();
    setTimeout(function () { loopStart = 0; });
  } else if (performance.now() - loopStart > 1500) {
    throw new Error("Stopped a loop that never ends");
  }
}
addEventListener("DOMContentLoaded", function () {
  var root = document.getElementById("visual");
  root.querySelectorAll("svg").forEach(function (svg) {
    var w = parseFloat(svg.getAttribute("width")), h = parseFloat(svg.getAttribute("height"));
    if (!svg.hasAttribute("viewBox") && w && h) svg.setAttribute("viewBox", "0 0 " + w + " " + h);
    if (matchMedia("(prefers-reduced-motion: reduce)").matches && svg.pauseAnimations) {
      svg.setCurrentTime(3);
      svg.pauseAnimations();
    }
  });
  addEventListener("click", function (e) {
    if (e.target.closest && e.target.closest("a")) e.preventDefault();
  }, true);
  var report = function () {
    parent.postMessage({ visualHeight: Math.ceil(root.getBoundingClientRect().height) }, "*");
  };
  new ResizeObserver(report).observe(root);
  report();
});`;

/**
 * Not every browser gives a sandboxed frame its own process, so an endless loop
 * in a visual could freeze the whole quiz. This makes each loop body in its
 * scripts start with a call that stops the loop once it has run too long.
 */
function guardLoops(html: string): string {
  return html.replace(/(<script\b[^>]*>)([\s\S]*?)(<\/script\s*>)/gi, (_, open, code: string, close) => {
    const loop = /\b(?:for|while)\s*(?:await\s*)?\(|\bdo\s*\{/g;
    let out = "";
    let done = 0;
    for (let match = loop.exec(code); match; match = loop.exec(code)) {
      let end = loop.lastIndex;
      if (match[0].endsWith("(")) {
        // Skip the loop's (...) to reach its body.
        for (let depth = 1; depth > 0 && end < code.length; end++) {
          if (code[end] === "(") depth++;
          else if (code[end] === ")") depth--;
        }
        const body = code.slice(end).match(/^\s*\{/);
        if (!body) continue;
        end += body[0].length;
      }
      out += code.slice(done, end) + "loopGuard();";
      done = end;
      loop.lastIndex = end;
    }
    return open + out + code.slice(done) + close;
  });
}

interface VisualDocumentOptions {
  type: Visual["type"];
  /** SVG or HTML. Mermaid is turned into SVG first. */
  markup: string;
  dark: boolean;
  maxHeight: number;
}

export function buildVisualDocument({ type, markup, dark, maxHeight }: VisualDocumentOptions): string {
  const nonce = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16)).join("");
  const scripts = type === "html" ? "'unsafe-inline'" : `'nonce-${nonce}'`;
  const colours = Object.entries(dark ? DARK : LIGHT).map(([name, value]) => `--${name}:${value}`).join(";");

  return `<!DOCTYPE html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'; script-src ${scripts}; base-uri 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{${colours};color-scheme:${dark ? "dark" : "light"}}
*{box-sizing:border-box}
html,body{margin:0;background:var(--surface);color:var(--ink);font:16px/1.5 ${FONT}}
#visual{padding:12px;overflow-x:auto;display:flow-root}
#visual>svg{display:block;margin:0 auto;max-width:100%;max-height:${maxHeight - 24}px${type === "svg" ? ";width:100%;height:auto" : ""}}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation-duration:.001s!important;animation-delay:0s!important;animation-iteration-count:1!important;transition-duration:.001s!important}}
</style><script nonce="${nonce}">${FRAME_SCRIPT}</script></head><body><div id="visual">${type === "html" ? guardLoops(markup) : markup}</div></body></html>`;
}

// Mermaid is large, so it is fetched only when a diagram is actually shown.
const loadMermaid = () => import("mermaid").then((m) => m.default);
let renderCount = 0;

export async function renderMermaid(code: string, dark: boolean): Promise<string> {
  const mermaid = await loadMermaid();
  mermaid.initialize({
    startOnLoad: false,
    securityLevel: "strict",
    suppressErrorRendering: true,
    theme: dark ? "dark" : "default",
    fontFamily: FONT,
  });
  const { svg } = await mermaid.render(`visual-mermaid-${++renderCount}`, code);
  return svg;
}

export async function isValidMermaid(code: string): Promise<boolean> {
  const mermaid = await loadMermaid();
  return (await mermaid.parse(code, { suppressErrors: true })) !== false;
}
