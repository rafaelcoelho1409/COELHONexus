"use client";

/** Usage returned with one BD Query generation, including any automatic repair calls. */

import type { JSX } from "react";

import type { AskUsage } from "../entities";
import { QUERY_BACKENDS, type QueryBackend } from "../params";
import { SideSheet } from "./side-sheet";

type UsageRow = {
  id: string;
  provider: string;
  model: string;
  calls: number;
  tokens_in: number;
  tokens_out: number;
};

function modelRows(usage: AskUsage): UsageRow[] {
  const rows = new Map<string, UsageRow>();
  for (const node of Object.values(usage.by_node)) {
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
  return [...rows.values()].sort((left, right) => right.tokens_in + right.tokens_out - left.tokens_in - left.tokens_out);
}

function fmt(value: number): string {
  return value.toLocaleString();
}

export function QueryUsageSheet({
  backend,
  usage,
  onClose,
}: {
  backend: QueryBackend;
  usage: AskUsage | null;
  onClose: () => void;
}): JSX.Element {
  const label = QUERY_BACKENDS.find((candidate) => candidate.id === backend)?.label ?? backend;
  const total = usage?.total;
  const rows = usage ? modelRows(usage) : [];

  return (
    <SideSheet
      title="LLM usage"
      subtitle={`${label} query generation. Counts include automatic repair attempts.`}
      closeLabel="Close LLM usage"
      onClose={onClose}
    >
      {!usage ? (
        <p className="text-sm text-muted-foreground">Usage is not available for this generation.</p>
      ) : total && (total.calls > 0 || total.errors > 0) ? (
        <div className="flex flex-col gap-4">
          <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {[
              { label: "Calls", value: total.calls },
              { label: "Input tokens", value: total.tokens_in },
              { label: "Output tokens", value: total.tokens_out },
              ...(total.errors > 0 ? [{ label: "Failed calls", value: total.errors }] : []),
              ...(total.reasoning_tokens > 0
                ? [{ label: "Reasoning tokens", value: total.reasoning_tokens }]
                : []),
            ].map((item) => (
              <div key={item.label} className="min-w-0 rounded-sm border border-border px-3 py-2">
                <dt className="text-xs text-muted-foreground">{item.label}</dt>
                <dd className="tabular text-lg font-semibold">{fmt(item.value)}</dd>
              </div>
            ))}
          </dl>

          {rows.length ? (
            <div className="overflow-x-auto rounded-sm border border-border">
              <table className="w-full text-left text-sm">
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
                  {rows.map((row) => (
                    <tr key={row.id} className="border-b border-border last:border-0">
                      <td className="px-3 py-2">{row.provider}</td>
                      <td className="max-w-72 truncate px-3 py-2" title={row.model}>
                        {row.model}
                      </td>
                      <td className="tabular px-3 py-2 text-right">{fmt(row.calls)}</td>
                      <td className="tabular px-3 py-2 text-right">{fmt(row.tokens_in)}</td>
                      <td className="tabular px-3 py-2 text-right">{fmt(row.tokens_out)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">
              No model breakdown is available; failed calls are included in the totals above.
            </p>
          )}
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">No LLM usage was recorded for this generation.</p>
      )}
    </SideSheet>
  );
}
