import React from "react";

interface CardGridProps {
  children: React.ReactNode;
}

/**
 * Responsive grid for cards.
 * - Phones: one full-width card per line.
 * - Larger screens: as many columns as fit. Cards shrink with the screen and
 *   never grow past 260px, so wide screens get more columns, not bigger cards.
 */
export function CardGrid({ children }: CardGridProps) {
  return (
    <div className="grid gap-4 grid-cols-1 sm:grid-cols-[repeat(auto-fill,minmax(180px,1fr))] lg:grid-cols-[repeat(auto-fill,minmax(220px,1fr))] sm:[&>*]:max-w-[260px] [&>*]:min-w-0">
      {children}
    </div>
  );
}
