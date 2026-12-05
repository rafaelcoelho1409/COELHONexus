"use client";

/** Per-model LLM usage for the latest YCS Query generation. */

import type { JSX } from "react";

import type { AskUsage } from "../entities";

type UsageRow = {
  id: string;
  provider: string;
  model: string;
  calls: number;
  tokens_in: number;
  tokens_out: number;
};

function modelRows(usage: AskUsage | null): UsageRow[] {
  const rows = new Map<string, UsageRow>();
  for (const node of Object.values(usage?.by_node ?? {})) {
    for (const [id, counts] of Object.entries(node.by_model)) {
      const separator = id.indexOf("/");
      const row = rows.get(id) ?? {
        id,
        provider: separator < 0 ? "—" : id.slice(0, separator),
        model: separator < 0 ? id : id.slice(separator + 1),
        calls: 0,
        tokens_in: 0,
        tokens_out: 0,
      };
      row.calls += counts.calls;
      row.tokens_in += counts.tokens_in;
      row.tokens_out += counts.tokens_out;
      rows.set(id, row);
    }
  }
  return [...rows.values()].sort(
    (left, right) => right.tokens_in + right.tokens_out - left.tokens_in - left.tokens_out,
  );
}

function fmt(value: number): string {
  return value.toLocaleString();
}

export function QueryUsageTable({
  usage,
  waiting,
}: {
  usage: AskUsage | null;
  waiting: boolean;
}): JSX.Element {
  const rows = modelRows(usage);

  return (
    <section
      // biome-ignore lint/a11y/noNoninteractiveTabindex: keyboard users need to focus and scroll the wide table (WCAG 2.1.1)
      tabIndex={0}
      aria-label="LLM usage for the latest query generation"
      className="overflow-x-auto rounded-sm border border-border"
    >
      <table className="w-full min-w-[34rem] text-left text-sm">
        <thead className="border-b border-border bg-muted/40 text-xs text-muted-foreground">
          <tr>
            <th scope="col" className="px-3 py-2 font-medium">Provider</th>
            <th scope="col" className="px-3 py-2 font-medium">Model</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Calls</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Input</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Output</th>
          </tr>
        </thead>
        <tbody>
          {rows.length ? (
            rows.map((row) => (
              <tr key={row.id} className="border-b border-border last:border-0">
                <td className="px-3 py-2">{row.provider}</td>
                <td className="max-w-72 truncate px-3 py-2" title={row.model}>
                  {row.model}
                </td>
                <td className="tabular px-3 py-2 text-right">{fmt(row.calls)}</td>
                <td className="tabular px-3 py-2 text-right">{fmt(row.tokens_in)}</td>
                <td className="tabular px-3 py-2 text-right">{fmt(row.tokens_out)}</td>
              </tr>
            ))
          ) : (
            <tr>
              <td colSpan={5} className="px-3 py-2 text-sm text-muted-foreground">
                {waiting ? "Waiting for usage from this generation…" : "No usage was recorded for this generation."}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </section>
  );
}
