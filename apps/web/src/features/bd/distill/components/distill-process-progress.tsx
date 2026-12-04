"use client";

import { useQuery } from "@tanstack/react-query";
import { Info } from "lucide-react";
import type { ReactNode } from "react";
import { fetchPipelineUsage } from "../../rag/api";
import { ActionButton } from "../../components/action-button";
import type { DistillRun } from "../entities";

export function DistillProcessProgress({
  bookId,
  runId,
  status,
  statusText,
  error,
  actionFeedback,
  startDisabledReason,
  controls,
  onOpenInfo,
}: {
  bookId: string;
  runId: string | null;
  status: DistillRun["status"] | null;
  statusText: string;
  error: string | null;
  actionFeedback: { kind: "status" | "error"; text: string } | null;
  startDisabledReason: string | null;
  controls: ReactNode;
  onOpenInfo: () => void;
}) {
  const usage = useQuery({
    queryKey: ["bd", "pipeline", "usage", bookId, runId] as const,
    queryFn: () => fetchPipelineUsage(bookId, runId ?? ""),
    enabled: runId !== null,
    refetchInterval: status === "queued" || status === "running" ? 3_000 : false,
    retry: false,
  });
  const hasMessages = Boolean(error || actionFeedback || startDisabledReason);

  return (
    <section
      aria-label="Distill Agentic AI progress"
      className="min-w-0 rounded-md border border-border bg-card p-3"
    >
      <header className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="text-sm font-medium">Distill Agentic AI</h3>
          <span aria-live="polite" className="mt-1 block text-xs text-muted-foreground">
            {statusText}
          </span>
        </div>
        <ActionButton
          iconOnly
          type="button"
          onClick={onOpenInfo}
          aria-haspopup="dialog"
          aria-label={hasMessages ? "Open learning progress with messages" : "Open learning progress"}
          title={hasMessages ? "Learning progress and messages" : "Learning progress"}
        >
          <Info
            aria-hidden
            className={`size-4 ${hasMessages ? "text-warning-text" : "text-muted-foreground"}`}
          />
        </ActionButton>
      </header>
      <dl aria-label="Distill usage" className="mt-3 grid grid-cols-3 gap-1.5">
        {[
          { label: "LLM calls", value: usage.data?.total.calls },
          { label: "Input tokens", value: usage.data?.total.tokens_in },
          { label: "Output tokens", value: usage.data?.total.tokens_out },
        ].map(({ label, value }) => (
          <div key={label} className="min-w-0 rounded-sm border border-border px-2 py-1.5">
            <dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className="text-lg font-semibold tabular-nums">{value?.toLocaleString() ?? "—"}</dd>
          </div>
        ))}
      </dl>
      <fieldset className="mt-3 grid min-w-0 grid-cols-3 gap-1.5 border-0 p-0">
        <legend className="sr-only">Distill Agentic AI controls</legend>
        {controls}
      </fieldset>
      {actionFeedback ? (
        <span id="distill-start-feedback" className="sr-only">
          {actionFeedback.text}
        </span>
      ) : startDisabledReason ? (
        <span id="distill-start-disabled-reason" className="sr-only">
          {startDisabledReason}
        </span>
      ) : null}
    </section>
  );
}
