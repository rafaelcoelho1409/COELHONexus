"use client";

import { useRouter, useSearchParams } from "next/navigation";
import type { ReactNode } from "react";
import { useState } from "react";
import { ContextBar } from "@/shared/layout/context-bar";
import { apiErrorMessage } from "@/shared/lib/api-error";
import { useBdOverlays } from "../../hooks/use-overlays";
import { PAGE_PARAM, parsePageParam } from "../../params";
import { fetchLearningGuideEpub, fetchLearningGuidePdf, learningGuideHtmlUrl } from "../api";
import { learningGuideMarkdown, learningGuideMarkdownFilename } from "../domain/learning-guide-markdown";
import { selectDistillRun } from "../domain/run-state";
import { useDistillRuns, useLearningGuide } from "../hooks/use-distill-data";
import { DISTILL_RUN_PARAM, distillStudyHref, STUDY_VIEW_PARAM } from "../params";

type ReportExport = "pdf" | "epub";
type ReportExportPending = ReportExport | null;

/** Page selection and report exports occupy the third Book Distiller navbar. */
export function StudyNavbar({
  bookId,
  exportPending,
  setExportPending,
}: {
  bookId: string | null;
  exportPending: ReportExportPending;
  setExportPending: (pending: ReportExportPending) => void;
}) {
  const router = useRouter();
  const params = useSearchParams();
  const pageSelectionOpen = params.get(STUDY_VIEW_PARAM) === "selection";
  const runId = params.get(DISTILL_RUN_PARAM);
  const page = parsePageParam(params.get(PAGE_PARAM));

  return (
    <div className="flex min-w-0 flex-1 flex-wrap items-center justify-end gap-x-4 gap-y-1 max-sm:w-full">
      {exportPending ? <ExportProgress format={exportPending} /> : null}
      {bookId ? (
        <StudyRunSelector bookId={bookId} runId={runId} page={page} pageSelectionOpen={pageSelectionOpen} />
      ) : null}
      {bookId ? (
        <StudyReportActions
          bookId={bookId}
          runId={runId}
          exportPending={exportPending}
          setExportPending={setExportPending}
        />
      ) : null}
      {bookId ? (
        <button
          type="button"
          onClick={() => router.push(distillStudyHref(bookId, runId, page, "selection"), { scroll: false })}
          aria-haspopup="dialog"
          aria-expanded={pageSelectionOpen}
          className="inline-flex min-h-9 items-center rounded-sm border border-border px-3 text-sm font-medium hover:bg-muted"
        >
          Page selection
        </button>
      ) : null}
    </div>
  );
}

function StudyReportActions({
  bookId,
  runId,
  exportPending,
  setExportPending,
}: {
  bookId: string;
  runId: string | null;
  exportPending: ReportExportPending;
  setExportPending: (pending: ReportExportPending) => void;
}) {
  const { notice } = useBdOverlays();
  const runs = useDistillRuns(bookId);
  const selected = selectDistillRun(runs.data ?? [], runId);
  const ready = selected?.status === "done";
  const report = useLearningGuide(bookId, selected?.run_id ?? "", ready);
  if (!ready || !selected) return null;

  const downloadReport = async (format: ReportExport) => {
    setExportPending(format);
    try {
      const result =
        format === "pdf"
          ? await fetchLearningGuidePdf(bookId, selected.run_id)
          : await fetchLearningGuideEpub(bookId, selected.run_id);
      if (result.kind === "error") {
        notice(result.message, "error");
        return;
      }
      const objectUrl = URL.createObjectURL(result.blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = learningGuideFilename(report.data?.title ?? "Learning Guide", format);
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (error) {
      notice(apiErrorMessage(error), "error");
    } finally {
      setExportPending(null);
    }
  };

  return (
    <fieldset className="m-0 inline-flex flex-wrap overflow-hidden rounded-sm border border-border bg-background p-0">
      <legend className="sr-only">Learning Guide exports</legend>
      <a
        href={learningGuideHtmlUrl(bookId, selected.run_id)}
        target="_blank"
        rel="noreferrer noopener"
        className="inline-flex min-h-9 items-center border-r border-border px-3 text-sm font-medium hover:bg-muted"
      >
        HTML
      </a>
      <button
        type="button"
        disabled={!report.data}
        onClick={() => {
          if (!report.data) return;
          const blob = new Blob([learningGuideMarkdown(report.data)], {
            type: "text/markdown;charset=utf-8",
          });
          const objectUrl = URL.createObjectURL(blob);
          const link = document.createElement("a");
          link.href = objectUrl;
          link.download = learningGuideMarkdownFilename(report.data.title);
          link.click();
          window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1_000);
        }}
        className="inline-flex min-h-9 items-center border-r border-border px-3 text-sm font-medium hover:bg-muted disabled:cursor-not-allowed disabled:opacity-60"
      >
        Markdown
      </button>
      <button
        type="button"
        disabled={exportPending !== null}
        aria-busy={exportPending === "pdf"}
        onClick={() => void downloadReport("pdf")}
        title={exportPending === "pdf" ? "Preparing PDF" : "Download PDF"}
        className="inline-flex min-h-9 items-center border-r border-border px-3 text-sm font-medium hover:bg-muted disabled:cursor-not-allowed disabled:opacity-60"
      >
        {exportPending === "pdf" ? "Preparing PDF…" : "PDF"}
      </button>
      <button
        type="button"
        disabled={exportPending !== null}
        aria-busy={exportPending === "epub"}
        onClick={() => void downloadReport("epub")}
        title={exportPending === "epub" ? "Preparing EPUB" : "Download EPUB"}
        className="inline-flex min-h-9 items-center px-3 text-sm font-medium hover:bg-muted disabled:cursor-not-allowed disabled:opacity-60"
      >
        {exportPending === "epub" ? "Preparing EPUB…" : "EPUB"}
      </button>
    </fieldset>
  );
}

function StudyRunSelector({
  bookId,
  runId,
  page,
  pageSelectionOpen,
}: {
  bookId: string;
  runId: string | null;
  page: number | null;
  pageSelectionOpen: boolean;
}) {
  const router = useRouter();
  const runs = useDistillRuns(bookId);
  const selected = selectDistillRun(runs.data ?? [], runId);
  if (!selected || (runs.data?.length ?? 0) < 2) return null;

  return (
    <label className="inline-flex min-h-9 min-w-0 items-center gap-2 text-sm">
      <span className="shrink-0 text-muted-foreground">Guide version</span>
      <select
        aria-label="Learning Guide version"
        value={selected.run_id}
        onChange={(event) => {
          router.push(
            distillStudyHref(
              bookId,
              event.currentTarget.value,
              page,
              pageSelectionOpen ? "selection" : "guide",
            ),
            { scroll: false },
          );
        }}
        className="h-9 max-w-52 min-w-36 rounded-sm border border-border bg-background px-2 text-sm"
      >
        {runs.data?.map((run) => (
          <option key={run.run_id} value={run.run_id}>
            {statusLabel(run.status)} · {formatRunDate(run.created_at)} · {run.run_id.slice(-8)}
          </option>
        ))}
      </select>
    </label>
  );
}

/** The bar is rendered for Study at the same screen-wide slot as the other Book Distiller views. */
export function StudyContextBar({ bookId, start }: { bookId: string | null; start: ReactNode }) {
  const [exportPending, setExportPending] = useState<ReportExportPending>(null);

  return (
    <ContextBar
      pinned
      start={start}
      end={<StudyNavbar bookId={bookId} exportPending={exportPending} setExportPending={setExportPending} />}
    />
  );
}

function ExportProgress({ format }: { format: ReportExport }) {
  const label = format.toUpperCase();
  return (
    <div className="flex min-w-0 flex-[1_1_18rem] flex-wrap items-center gap-x-3 gap-y-1" aria-live="polite">
      <span className="shrink-0 text-xs text-running-text">Rendering the Learning Guide {label}…</span>
      <div
        role="progressbar"
        aria-label={`${label} generation`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuetext={`${label} rendering in progress`}
        className="h-1.5 min-w-32 flex-1 overflow-hidden rounded-sm bg-muted"
      >
        <div aria-hidden="true" className="h-full w-1/3 bg-primary animate-status" />
      </div>
      <span className="text-xs text-muted-foreground">This can take a few moments.</span>
    </div>
  );
}

function learningGuideFilename(title: string, format: ReportExport): string {
  const readableTitle = title
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^A-Za-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")
    .toLowerCase();
  return `${readableTitle || "learning-guide"}.${format}`;
}

function statusLabel(status: "queued" | "running" | "done" | "failed" | "cancelled"): string {
  if (status === "done") return "Complete";
  if (status === "queued") return "Queued";
  if (status === "running") return "Running";
  if (status === "failed") return "Failed";
  return "Cancelled";
}

function formatRunDate(timestamp: number): string {
  const date = new Date(timestamp * 1_000);
  return Number.isNaN(date.getTime()) ? "Date unavailable" : date.toLocaleString();
}
