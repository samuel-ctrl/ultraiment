import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { Maximize2, RotateCcw, X } from "lucide-react";
import type { Visual } from "../types";
import { buildVisualDocument, isAnimated, renderMermaid, usesDarkTheme } from "../utils/visualDocument";

interface VisualFrameProps {
  visual: Visual;
  /** Describes the visual to screen readers. */
  title: string;
  /** Adds a button that opens the visual large. */
  expandable?: boolean;
  /** Picture only: no controls, and clicks go to whatever contains it. */
  passive?: boolean;
  maxHeight?: number;
  className?: string;
}

function subscribeToTheme(onChange: () => void) {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
  return () => observer.disconnect();
}
const isDarkNow = () => document.documentElement.classList.contains("dark");

const controlClass =
  "inline-flex items-center gap-1.5 min-h-[36px] px-2.5 rounded-md text-xs font-medium text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary-500";

/** Shows an SVG, Mermaid or HTML visual in a sandboxed frame. See utils/visualDocument. */
export function VisualFrame({
  visual, title, expandable = false, passive = false, maxHeight = 360, className = "",
}: VisualFrameProps) {
  const [replays, setReplays] = useState(0);
  const [expanded, setExpanded] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => setFailed(false), [visual.type, visual.code]);

  const animated = isAnimated(visual);
  // The question still works as text, so a broken visual just steps aside.
  if (failed) return null;

  return (
    <div className={`rounded-lg border border-gray-200 dark:border-gray-700 overflow-hidden ${className}`}>
      <Frame
        run={replays}
        visual={visual}
        title={title}
        passive={passive}
        maxHeight={maxHeight}
        onFail={() => setFailed(true)}
      />
      {!passive && (animated || expandable) && (
        <div className="flex justify-end gap-1 px-2 py-1 border-t border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800">
          {animated && (
            <button type="button" className={controlClass} onClick={() => setReplays((n) => n + 1)}>
              <RotateCcw className="w-3.5 h-3.5" /> Replay
            </button>
          )}
          {expandable && (
            <button type="button" className={controlClass} onClick={() => setExpanded(true)}>
              <Maximize2 className="w-3.5 h-3.5" /> Expand
            </button>
          )}
        </div>
      )}
      {expanded && <ExpandedVisual visual={visual} title={title} onClose={() => setExpanded(false)} />}
    </div>
  );
}

function ExpandedVisual({ visual, title, onClose }: { visual: Visual; title: string; onClose: () => void }) {
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      opener?.focus();
    };
  }, []);

  return createPortal(
    <div role="dialog" aria-modal="true" aria-label={title} className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-8">
      <div className="fixed inset-0 bg-black/60" onClick={onClose} />
      <div className="relative w-full max-w-5xl max-h-full overflow-y-auto rounded-lg bg-white dark:bg-gray-800 shadow-xl">
        <div className="flex items-center justify-between px-4 py-2">
          <span className="text-sm font-medium text-gray-700 dark:text-gray-200">{title}</span>
          <button ref={closeRef} type="button" className={controlClass} onClick={onClose}>
            <X className="w-4 h-4" /> Close
          </button>
        </div>
        <Frame visual={visual} title={title} passive={false} maxHeight={Math.max(300, window.innerHeight - 140)} onFail={onClose} />
      </div>
    </div>,
    document.body,
  );
}

interface FrameProps {
  visual: Visual;
  title: string;
  passive: boolean;
  maxHeight: number;
  onFail: () => void;
  /** Changing it restarts the visual. */
  run?: number;
}

function Frame({ visual, title, passive, maxHeight, onFail, run = 0 }: FrameProps) {
  const holderRef = useRef<HTMLDivElement>(null);
  const frameRef = useRef<HTMLIFrameElement>(null);
  const [near, setNear] = useState(false);
  const [height, setHeight] = useState<number | null>(null);
  const [diagram, setDiagram] = useState<string | null>(null);
  const { type, code } = visual;
  const dark = usesDarkTheme(visual, useSyncExternalStore(subscribeToTheme, isDarkNow));

  // Start only when nearly on screen, so an animation isn't over before it is
  // seen and a long review page doesn't run every visual at once.
  useEffect(() => {
    const observer = new IntersectionObserver(
      ([entry]) => entry.isIntersecting && setNear(true),
      { rootMargin: "100px" },
    );
    observer.observe(holderRef.current!);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!near || type !== "mermaid") return;
    let current = true;
    setDiagram(null);
    renderMermaid(code, dark)
      .then((svg) => current && setDiagram(svg))
      .catch(() => current && onFail());
    return () => { current = false; };
  }, [near, type, code, dark]);

  useEffect(() => {
    const onMessage = (e: MessageEvent) => {
      if (!frameRef.current || e.source !== frameRef.current.contentWindow) return;
      const reported = Number(e.data?.visualHeight);
      if (reported > 0) setHeight(Math.min(reported, maxHeight));
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [maxHeight]);

  const markup = type === "mermaid" ? diagram : code;
  const srcDoc = useMemo(
    () => (near && markup !== null ? buildVisualDocument({ type, markup, dark, maxHeight }) : null),
    [near, type, markup, dark, maxHeight],
  );

  return (
    <div ref={holderRef} style={{ height: height ?? 200 }} className={dark ? "bg-gray-900" : "bg-white"}>
      {srcDoc !== null && (
        <iframe
          key={run}
          ref={frameRef}
          title={title}
          srcDoc={srcDoc}
          sandbox="allow-scripts"
          tabIndex={passive ? -1 : undefined}
          className={`block w-full h-full border-0 ${passive ? "pointer-events-none" : ""}`}
        />
      )}
    </div>
  );
}
