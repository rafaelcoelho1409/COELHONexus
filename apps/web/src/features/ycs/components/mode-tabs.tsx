"use client";

import { Button } from "@/shared/ui/button";

import { SOURCE_MODES, type SourceMode } from "../params";

/** The Source mode picker — Search | Videos | Playlist | Channel. Same look as the stage tabs. */
export function ModeTabs({ mode, onChange }: { mode: SourceMode; onChange: (mode: SourceMode) => void }) {
  return (
    <nav aria-label="Source mode" className="flex flex-wrap gap-x-1">
      {SOURCE_MODES.map((m) => (
        <Button
          key={m.key}
          type="button"
          variant="ghost"
          size="lg"
          aria-pressed={m.key === mode}
          onClick={() => onChange(m.key)}
          className={`-mb-px h-auto rounded-none border-b-2 bg-transparent px-3 py-2 text-sm hover:bg-transparent ${
            m.key === mode
              ? "border-primary font-medium text-primary-text hover:text-primary-text"
              : "border-transparent text-muted-foreground hover:text-foreground"
          }`}
        >
          {m.label}
        </Button>
      ))}
    </nav>
  );
}
