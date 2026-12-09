"use client";

/** The filters a search ran with, as chips under the query: each removes itself and searches again. */

import { X } from "lucide-react";
import type { JSX } from "react";

import type { FilterChip } from "../domain";
import { ActionButton } from "./action-button";

export function FilterChips({
  chips,
  onRemove,
  onClear,
}: {
  chips: ReadonlyArray<FilterChip>;
  onRemove: (key: string) => void;
  onClear: () => void;
}): JSX.Element | null {
  if (chips.length === 0) return null;
  return (
    <ul aria-label="Active filters" className="flex flex-wrap items-center gap-2">
      {chips.map((chip) => (
        <li key={chip.key}>
          <ActionButton
            type="button"
            onClick={() => onRemove(chip.key)}
            aria-label={`Remove filter: ${chip.label}`}
            className="bg-muted px-2.5 text-xs"
          >
            {chip.label}
            <X aria-hidden className="size-3.5 text-muted-foreground" />
          </ActionButton>
        </li>
      ))}
      <li>
        <ActionButton
          type="button"
          onClick={onClear}
          className="px-2 text-xs text-muted-foreground"
        >
          Clear all
        </ActionButton>
      </li>
    </ul>
  );
}
