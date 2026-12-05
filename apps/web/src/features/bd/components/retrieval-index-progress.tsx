"use client";

import { Check } from "lucide-react";
import { apiErrorMessage } from "@/shared/lib/api-error";
import {
  retrievalIndexNeedsUpdate,
  retrievalIndexProgress,
  retrievalIndexStatusLabel,
} from "../domain/retrieval-index";
import type { AgenticRunStatus, RetrievalIndexStatus } from "../entities";
import {
  useCancelRetrievalIndex,
  useResumeRetrievalIndex,
  useStartRetrievalIndex,
  useWipeRetrievalIndex,
} from "../hooks/use-bd-data";
import { useBdOverlays } from "../hooks/use-overlays";
import { ActionButton } from "./action-button";

export function RetrievalIndexProgress({
  bookId,
  run,
  index,
  placeholder = false,
}: {
  bookId: string;
  run: AgenticRunStatus | null;
  index: RetrievalIndexStatus | null;
  placeholder?: boolean;
}) {
  const start = useStartRetrievalIndex();
  const resume = useResumeRetrievalIndex();
  const cancel = useCancelRetrievalIndex();
  const wipe = useWipeRetrievalIndex();
  const { confirm, notice } = useBdOverlays();
  const agenticRunId = run?.agentic_run_id ?? "";
  const live = index?.status === "queued" || index?.status === "running";
  const stopping = index?.cancel_requested === true;
  const busy = start.isPending || resume.isPending || cancel.isPending || wipe.isPending;
  const outdated = retrievalIndexNeedsUpdate(index, run);
  const canStart = run !== null && (!index || outdated);
  const canResume = !outdated && (index?.status === "failed" || index?.status === "cancelled");
  const completedNodes = Object.values(index?.node_status ?? {}).filter((status) => status === "done").length;
  const totalNodes = Math.max(5, Object.keys(index?.node_status ?? {}).length);
  const progress = retrievalIndexProgress(index, completedNodes, totalNodes);
  const statusText = placeholder ? "Select a book" : retrievalIndexStatusLabel(index, run);
  const successful = index?.status === "done" && !outdated;
  const mutationError = start.error ?? resume.error ?? cancel.error ?? wipe.error;
  const error = mutationError ? apiErrorMessage(mutationError) : index?.error;

  const startIndex = () => {
    if (!run || !canStart || busy || live) return;
    start.mutate(
      { bookId, agenticRunId },
      {
        onSuccess: () => notice("Agentic RAG queued."),
        onError: (cause) => notice(apiErrorMessage(cause), "error"),
      },
    );
  };
  const resumeIndex = () => {
    if (!run || !canResume || busy) return;
    resume.mutate(
      { bookId, agenticRunId },
      {
        onSuccess: () => notice("Agentic RAG queued to resume."),
        onError: (cause) => notice(apiErrorMessage(cause), "error"),
      },
    );
  };
  const stopIndex = () => {
    if (!run || !live || busy) return;
    cancel.mutate(
      { bookId, agenticRunId },
      {
        onSuccess: (result) =>
          notice(result.status === "cancelled" ? "Agentic RAG stopped." : "Agentic RAG stop requested."),
        onError: (cause) => notice(apiErrorMessage(cause), "error"),
      },
    );
  };
  const wipeIndex = async () => {
    if (!run || !index || live || busy) return;
    const confirmed = await confirm({
      title: "Wipe all BD indexes for this book?",
      message:
        "Deletes this book’s indexed data from Elasticsearch, Qdrant, and Neo4j across all runs and revisions, plus its Agentic RAG artifacts, manifests, and usage counters. The uploaded book, Docling extraction, and processed pages are preserved. Stop Docling extraction and all BD Agentic AI/RAG runs for this book before wiping.",
      confirmLabel: "Wipe",
    });
    if (!confirmed) return;
    wipe.mutate(
      { bookId, agenticRunId },
      {
        onSuccess: () => notice("All BD indexes for this book were wiped. Ingestion pages are unchanged."),
        onError: (cause) => notice(apiErrorMessage(cause), "error"),
      },
    );
  };

  return (
    <section
      aria-label="Agentic RAG progress"
      className="min-w-0 rounded-md border border-border bg-card p-3"
    >
      <div className="flex min-h-9 flex-wrap items-center gap-2">
        <h3 className="flex items-center gap-1.5 text-sm font-medium">
          Agentic RAG
          {successful ? (
            <span
              role="img"
              aria-label="Completed successfully"
              title="Completed successfully"
              className="inline-flex text-success-text"
            >
              <Check className="size-4" aria-hidden="true" />
            </span>
          ) : null}
        </h3>
        <span aria-live="polite" className="text-xs text-muted-foreground">
          {statusText}
          {index ? ` · ${completedNodes} / ${totalNodes} stages` : ""}
        </span>
      </div>
      <div className="mt-2 grid w-full grid-cols-3 gap-2">
        <ActionButton
          onClick={canResume ? resumeIndex : startIndex}
          disabled={busy || live || (!canResume && !canStart)}
          aria-busy={start.isPending || resume.isPending}
          aria-label={canResume ? "Resume Agentic RAG" : "Start Agentic RAG"}
          className="w-full"
          title={
            !canResume && !canStart && index?.status === "done"
              ? "This retrieval index is current. Wipe it to build it again."
              : undefined
          }
        >
          {start.isPending ? "Starting…" : resume.isPending ? "Resuming…" : canResume ? "Resume" : "Start"}
        </ActionButton>
        <ActionButton
          onClick={stopIndex}
          disabled={!live || busy || stopping}
          aria-busy={cancel.isPending || stopping}
          aria-label="Stop Agentic RAG"
          className="w-full"
          title={stopping ? "Stop requested; the active indexing batch is finishing." : undefined}
        >
          {cancel.isPending || stopping ? "Stopping…" : "Stop"}
        </ActionButton>
        <ActionButton
          onClick={() => void wipeIndex()}
          disabled={!run || !index || live || busy}
          aria-busy={wipe.isPending}
          aria-label="Wipe Agentic RAG"
          className="w-full"
        >
          {wipe.isPending ? "Wiping…" : "Wipe"}
        </ActionButton>
      </div>
      <div
        role="progressbar"
        aria-label="Agentic RAG progress"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={progress}
        aria-valuetext={
          placeholder
            ? "No book selected"
            : `${progress}% · ${completedNodes} of ${totalNodes} stages complete`
        }
        className="mt-2 h-1.5 w-full overflow-hidden rounded-sm bg-muted"
      >
        <div className="h-full bg-primary" style={{ width: `${progress}%` }} />
      </div>
      {error ? (
        <p role="alert" className="mt-2 break-words text-xs text-destructive-text">
          Agentic RAG failed — {error}
        </p>
      ) : null}
    </section>
  );
}
