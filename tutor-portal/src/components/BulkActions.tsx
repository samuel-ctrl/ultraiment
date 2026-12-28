import { useState } from "react";
import { Info } from "lucide-react";
import { DropdownMenu } from "@shared";
import type { DropdownMenuItem } from "@shared";

/** Tracks ticked rows. Rows that no longer exist drop out of the selection by themselves. */
export function useSelection<T>(ids: T[]) {
  const [ticked, setTicked] = useState<ReadonlySet<T>>(new Set());
  const selected = ids.filter((id) => ticked.has(id));
  const allSelected = ids.length > 0 && selected.length === ids.length;

  return {
    selected,
    allSelected,
    isSelected: (id: T) => ticked.has(id),
    toggle: (id: T) =>
      setTicked((prev) => {
        const next = new Set(prev);
        if (!next.delete(id)) next.add(id);
        return next;
      }),
    toggleAll: () => setTicked(new Set(allSelected ? [] : ids)),
    clear: () => setTicked(new Set()),
  };
}

const checkboxClass = "w-4 h-4 rounded border-gray-300 cursor-pointer";

interface BulkActionsProps {
  selectedCount: number;
  allSelected: boolean;
  onToggleAll: () => void;
  actions: DropdownMenuItem[];
  className?: string;
}

/** "Select all" and a menu of actions for the ticked questions. */
export function BulkActions({ selectedCount, allSelected, onToggleAll, actions, className = "" }: BulkActionsProps) {
  const none = selectedCount === 0;

  return (
    <div className={`flex flex-wrap items-center justify-between gap-3 px-4 py-2 bg-white border border-gray-200 rounded-lg ${className}`}>
      <label className="inline-flex items-center gap-3 py-1 text-sm text-gray-700 cursor-pointer">
        <input
          type="checkbox"
          checked={allSelected}
          ref={(el) => { if (el) el.indeterminate = !none && !allSelected; }}
          onChange={onToggleAll}
          className={checkboxClass}
        />
        {none ? "Select all" : `${selectedCount} selected`}
      </label>
      <div className="flex items-center gap-1">
        {none && <DisabledReason text="Select one or more questions first, then choose an action for all of them." />}
        <DropdownMenu label="Bulk actions" disabled={none} items={actions} />
      </div>
    </div>
  );
}

/** Info icon that explains a disabled control, on hover, keyboard focus or tap. */
function DisabledReason({ text }: { text: string }) {
  // Kept apart because a tap also sends mouse events, and one of them would close the text again.
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  return (
    <span className="relative inline-flex" onMouseEnter={() => setHovered(true)} onMouseLeave={() => setHovered(false)}>
      <button
        type="button"
        aria-label={`Why is this disabled? ${text}`}
        // Safari does not focus a button when it is tapped.
        onClick={(e) => e.currentTarget.focus()}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        className="p-2 rounded-full text-gray-400 hover:text-gray-600 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary-500"
      >
        <Info className="w-4 h-4" />
      </button>
      {(hovered || focused) && (
        <span role="tooltip" className="absolute right-0 top-full z-20 w-48 p-2 rounded-lg bg-gray-800 text-xs text-white shadow-lg">
          {text}
        </span>
      )}
    </span>
  );
}

export function SelectQuestion({ number, checked, onToggle }: { number: number; checked: boolean; onToggle: () => void }) {
  return (
    // The row around it opens on click; ticking must not.
    <label className="shrink-0 p-2 -m-2 cursor-pointer" onClick={(e) => e.stopPropagation()}>
      <input
        type="checkbox"
        aria-label={`Select question ${number}`}
        checked={checked}
        onChange={onToggle}
        className={`${checkboxClass} block`}
      />
    </label>
  );
}
