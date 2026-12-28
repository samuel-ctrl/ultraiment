import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Check, Copy, Sparkles } from "lucide-react";
import { Button, VisualFrame } from "@shared";
import type { Visual } from "@shared";
import { checkVisual, readVisual } from "../utils/visuals";

const TYPE_NAMES: Record<Visual["type"], string> = {
  svg: "Drawing",
  mermaid: "Diagram",
  html: "Interactive",
};

interface VisualFieldProps {
  /** For example "Question visual". */
  label: string;
  visual: Visual | undefined;
  /** Why the pasted visual can't be used. */
  error?: string;
  /** Prompt that asks an AI tool for this visual. */
  prompt: string;
  onChange: (visual: Visual | undefined) => void;
  /** Offer to add a visual when there is none. */
  canAdd?: boolean;
  className?: string;
}

/** A visual as tutors see it: a preview they can replace or remove, never its code. */
export function VisualField({ label, visual, error, prompt, onChange, canAdd = true, className = "" }: VisualFieldProps) {
  const [open, setOpen] = useState(false);
  if (!visual && !error && !canAdd) return null;

  return (
    <div className={className}>
      {visual || error ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-x-3 mb-1">
            <span className="text-xs font-medium text-gray-600">
              {label}
              {visual && <span className="font-normal text-gray-500"> · {TYPE_NAMES[visual.type]}</span>}
            </span>
            <span className="flex">
              <Button type="button" variant="ghost" size="xs" onClick={() => setOpen(true)}>Replace</Button>
              <Button type="button" variant="ghost" color="danger" size="xs" onClick={() => onChange(undefined)}>Remove</Button>
            </span>
          </div>
          {visual ? (
            <VisualFrame visual={visual} title={label} maxHeight={320} className="max-w-lg" />
          ) : (
            <p className="p-3 rounded-lg border border-amber-300 bg-amber-50 text-sm text-amber-800">{error}</p>
          )}
        </>
      ) : (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="inline-flex items-center gap-1 text-sm text-primary-600 hover:text-primary-700"
        >
          <Sparkles className="w-3.5 h-3.5" /> Add {label.charAt(0).toLowerCase() + label.slice(1)}
        </button>
      )}
      {open && (
        <VisualDialog
          label={label}
          prompt={prompt}
          onClose={() => setOpen(false)}
          onUse={(v) => { onChange(v); setOpen(false); }}
        />
      )}
    </div>
  );
}

interface VisualDialogProps {
  label: string;
  prompt: string;
  onClose: () => void;
  onUse: (visual: Visual) => void;
}

// Not a FormDialog: this can sit inside the question form, and its submit
// would bubble through React and save that form too.
function VisualDialog({ label, prompt, onClose, onUse }: VisualDialogProps) {
  const [copied, setCopied] = useState(false);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [visual, setVisual] = useState<Visual | null>(null);
  const latest = useRef("");

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const copyPrompt = async () => {
    try {
      await navigator.clipboard.writeText(prompt);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Could not copy the prompt. Allow clipboard access and try again.");
    }
  };

  const read = async (value: string) => {
    setText(value);
    setError("");
    latest.current = value;
    if (!value.trim()) return;
    const result = readVisual(value);
    const problem = typeof result === "string" ? result : await checkVisual(result);
    if (latest.current !== value) return; // Newer text was pasted meanwhile.
    if (problem) setError(problem);
    else setVisual(result as Visual);
  };

  return createPortal(
    <div role="dialog" aria-modal="true" aria-label={label} className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="fixed inset-0 bg-black/50" onClick={onClose} />
      <div className="relative bg-white rounded-lg shadow-xl max-w-xl w-full max-h-full overflow-y-auto p-6">
        <h3 className="text-lg font-semibold text-gray-900 mb-4">{label}</h3>
        {visual ? (
          <VisualFrame visual={visual} title={label} maxHeight={360} />
        ) : (
          <>
            <div className="flex items-center justify-between gap-3">
              <p className="text-sm text-gray-700">1. Copy the prompt into your AI tool</p>
              <Button type="button" size="sm" variant="outline" onClick={copyPrompt}>
                {copied ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
                {copied ? "Copied" : "Copy prompt"}
              </Button>
            </div>
            <label className="block text-sm text-gray-700 mt-4">
              2. Paste the AI's answer here to see it
              <textarea
                autoFocus
                value={text}
                onChange={(e) => read(e.target.value)}
                rows={4}
                className="w-full mt-2 px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent"
              />
            </label>
            {error && <p role="alert" className="text-sm text-red-600 mt-2">{error}</p>}
          </>
        )}
        <div className="flex justify-end gap-3 mt-6">
          {visual && (
            <Button type="button" variant="ghost" onClick={() => { setVisual(null); setText(""); }}>Paste another</Button>
          )}
          <Button type="button" variant="outline" color="secondary" onClick={onClose}>Cancel</Button>
          <Button type="button" disabled={!visual} onClick={() => { if (visual) onUse(visual); }}>Use this visual</Button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
