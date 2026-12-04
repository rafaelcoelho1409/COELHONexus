"use client";

import { useQuery } from "@tanstack/react-query";
import type { StreamStatus } from "@/shared/sse";
import { fetchPipelineUsage } from "../../rag/api";
import { DISTILL_NODES } from "../domain/distill-progress";
import type { DistillRun } from "../entities";

export function DistillProgressPanel({
  bookId,
  run,
  status,
  progress,
  error,
  streamStatus,
  stopping,
  capabilitiesPending,
  capabilitiesError,
  canExecute,
}: {
  bookId: string;
  run: DistillRun | null;
  status: DistillRun["status"] | null;
  progress: DistillRun["progress"] | null;
  error: string | null;
  streamStatus: StreamStatus;
  stopping: boolean;
  capabilitiesPending: boolean;
  capabilitiesError: string | null;
  canExecute: boolean;
}) {
  const usage = useQuery({
    queryKey: ["bd", "pipeline", "usage", bookId, run?.run_id ?? null] as const,
    queryFn: () => fetchPipelineUsage(bookId, run?.run_id ?? ""),
    enabled: run !== null,
    refetchInterval: status === "queued" || status === "running" ? 3_000 : false,
    retry: false,
  });
  const completed = progress?.completed_units ?? 0;
  const total = progress?.total_units ?? 0;
  const percent = total > 0 ? Math.round((Math.min(completed, total) / total) * 100) : null;
  const currentNode = DISTILL_NODES.find((node) => node.id === progress?.current_node);
  const quality = run?.structural_quality;

  return (
    <section
      aria-label="Distill Agentic AI progress"
      className="min-w-0 rounded-md border border-border bg-card p-3"
    >
      <h3 className="text-sm font-medium">Distill run details</h3>

      <dl aria-label="Distill usage" className="mt-2 grid grid-cols-3 gap-1.5">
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

      <div
        role="progressbar"
        aria-label="Learning units completed"
        aria-valuemin={0}
        aria-valuemax={total > 0 ? total : 100}
        aria-valuenow={total > 0 ? Math.min(completed, total) : 0}
        aria-valuetext={
          total > 0
            ? `${completed} of ${total} learning units completed`
            : "No learning unit progress reported"
        }
        className="mt-2 h-1.5 w-full overflow-hidden rounded-sm bg-muted"
      >
        <div className="h-full bg-primary" style={{ width: `${percent ?? 0}%` }} />
      </div>

      <dl className="mt-2 grid grid-cols-1 gap-2 text-xs">
        <ProgressMetric
          label="Learning units"
          value={
            total > 0
              ? `${completed.toLocaleString()} / ${total.toLocaleString()}${percent === null ? "" : ` · ${percent}%`}`
              : "—"
          }
        />
        <ProgressMetric
          label="Chapters"
          value={
            progress && progress.total_chapters > 0
              ? `${progress.completed_chapters.toLocaleString()} / ${progress.total_chapters.toLocaleString()}`
              : "—"
          }
        />
        <ProgressMetric
          label="Active stage"
          value={
            status === "running"
              ? (currentNode?.label ?? "Processing")
              : status
                ? runStatusLabel(status)
                : "Idle"
          }
        />
        {status === "running" && progress?.current_task ? (
          <ProgressMetric label="Current task" value={progress.current_task} />
        ) : null}
        <ProgressMetric
          label="Page coverage"
          value={quality ? `${Math.round(quality.page_coverage_rate * 100)}%` : "—"}
        />
        <ProgressMetric
          label="Valid source references"
          value={
            quality ? `${quality.valid_source_reference_count} / ${quality.source_reference_count}` : "—"
          }
        />
        <ProgressMetric
          label="Evidence checks"
          value={
            quality ? `${quality.supported_evidence_quote_count} / ${quality.evidence_quote_count}` : "—"
          }
        />
      </dl>

      {capabilitiesPending ? (
        <p role="status" className="mt-2 text-xs text-muted-foreground">
          Checking Distill availability…
        </p>
      ) : capabilitiesError ? (
        <p role="alert" className="mt-2 text-xs text-destructive-text">
          Distill availability could not be checked — {capabilitiesError}
        </p>
      ) : !canExecute ? (
        <p className="mt-2 text-xs text-muted-foreground">
          Distill runs are unavailable in this environment. Existing runs can still be stopped or wiped.
        </p>
      ) : null}

      {run?.review_required && status === "done" ? (
        <p className="mt-2 text-xs text-warning-text">
          Review required · {run.uncovered_pages.length} source pages are not covered by the Learning Guide.
        </p>
      ) : status === "done" && quality ? (
        <p className="mt-2 text-xs text-success-text">
          Quality checks complete · {quality.covered_substantive_pages} of {quality.substantive_page_count}{" "}
          substantive pages covered.
        </p>
      ) : null}

      {error ? (
        <p role="alert" className="mt-2 break-words text-xs text-destructive-text">
          {error}
        </p>
      ) : null}
      {streamStatus === "reconnecting" ? (
        <p role="status" className="mt-2 text-xs text-warning-text">
          Connection lost — reconnecting to run updates…
        </p>
      ) : null}
      {stopping ? (
        <p role="status" className="mt-2 text-xs text-muted-foreground">
          Stop requested; active work is draining before the run ends.
        </p>
      ) : null}
    </section>
  );
}

function ProgressMetric({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0 rounded-sm border border-border bg-background px-2.5 py-1.5">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="break-words font-medium tabular-nums text-foreground">{value}</dd>
    </div>
  );
}

function runStatusLabel(status: DistillRun["status"]): string {
  if (status === "done") return "Complete";
  if (status === "queued") return "Queued";
  if (status === "running") return "Processing";
  if (status === "failed") return "Failed";
  return "Cancelled";
}
