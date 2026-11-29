"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import type { ReactNode } from "react";
import { useState } from "react";
import { ContextBar } from "@/shared/layout/context-bar";
import { apiErrorMessage } from "@/shared/lib/api-error";
import { useBdOverlays } from "../../hooks/use-overlays";
import { PAGE_PARAM, parsePageParam } from "../../params";
import { fetchLearningGuidePdf, learningGuideHtmlUrl } from "../api";
import { learningGuideMarkdown, learningGuideMarkdownFilename } from "../domain/learning-guide-markdown";
import { selectDistillRun } from "../domain/run-state";
import { useDistillRuns, useLearningGuide } from "../hooks/use-distill-data";
import { DISTILL_RUN_PARAM, distillStudyHref, STUDY_VIEW_PARAM, type StudyViewId } from "../params";

const STUDY_VIEWS: readonly { id: StudyViewId; label: string }[] = [
  { id: "guide", label: "Learning Guide" },
  { id: "selection", label: "Page Selection" },
];

/** Study view navigation and report exports occupy the third Book Distiller navbar. */
export function StudyNavbar({
  bookId,
  pdfPending,
  setPdfPending,
}: {
  bookId: string | null;
  pdfPending: boolean;
  setPdfPending: (pending: boolean) => void;
}) {
  const params = useSearchParams();
  const activeView: StudyViewId = params.get(STUDY_VIEW_PARAM) === "selection" ? "selection" : "guide";
  const runId = params.get(DISTILL_RUN_PARAM);
  const page = parsePageParam(params.get(PAGE_PARAM));

  return (
    <div className="flex min-w-0 flex-1 flex-wrap items-center justify-end gap-x-4 gap-y-1 max-sm:w-full">
      {pdfPending ? <PdfProgress /> : null}
      {bookId && activeView === "guide" ? (
        <StudyReportActions
          bookId={bookId}
          runId={runId}
          pdfPending={pdfPending}
          setPdfPending={setPdfPending}
        />
      ) : null}
      <nav aria-label="Study views" className="flex min-w-0 flex-wrap items-center">
        {STUDY_VIEWS.map((view) => (
          <Link
            key={view.id}
            href={distillStudyHref(bookId, runId, page, view.id)}
            aria-current={view.id === activeView ? "page" : undefined}
            className={
              view.id === activeView
                ? "inline-flex min-h-9 items-center border-b-2 border-primary px-3 text-sm font-semibold text-foreground"
                : "inline-flex min-h-9 items-center border-b-2 border-transparent px-3 text-sm font-medium text-muted-foreground hover:text-foreground"
            }
          >
            {view.label}
          </Link>
        ))}
      </nav>
    </div>
  );
}

function StudyReportActions({
  bookId,
  runId,
  pdfPending,
  setPdfPending,
}: {
  bookId: string;
  runId: string | null;
  pdfPending: boolean;
  setPdfPending: (pending: boolean) => void;
}) {
  const { notice } = useBdOverlays();
  const runs = useDistillRuns(bookId);
  const selected = selectDistillRun(runs.data ?? [], runId);
  const ready = selected?.status === "done";
  const report = useLearningGuide(bookId, selected?.run_id ?? "", ready);
  if (!ready || !selected) return null;

  const downloadPdf = async () => {
    setPdfPending(true);
    try {
      const result = await fetchLearningGuidePdf(bookId, selected.run_id);
      if (result.kind === "error") {
        notice(result.message, "error");
        return;
      }
      const objectUrl = URL.createObjectURL(result.blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = report.data
        ? learningGuideMarkdownFilename(report.data).replace(/\.md$/, ".pdf")
        : "learning-guide.pdf";
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (error) {
      notice(apiErrorMessage(error), "error");
    } finally {
      setPdfPending(false);
    }
  };

  return (
    <fieldset className="m-0 inline-flex overflow-hidden rounded-sm border border-border bg-background p-0">
      <legend className="sr-only">Learning Guide exports</legend>
      <button
        type="button"
        disabled={!report.data}
        title={report.data ? "Download Markdown report" : "Preparing Markdown report"}
        onClick={() => {
          const guide = report.data;
          if (!guide) return;
          const blob = new Blob([learningGuideMarkdown(guide)], { type: "text/markdown;charset=utf-8" });
          const objectUrl = URL.createObjectURL(blob);
          const link = document.createElement("a");
          link.href = objectUrl;
          link.download = learningGuideMarkdownFilename(guide);
          link.click();
          window.setTimeout(() => URL.revokeObjectURL(objectUrl), 0);
        }}
        className="inline-flex min-h-9 items-center border-r border-border px-3 text-sm font-medium hover:bg-muted disabled:cursor-wait disabled:text-muted-foreground"
      >
        Markdown
      </button>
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
        disabled={pdfPending}
        aria-busy={pdfPending}
        onClick={() => void downloadPdf()}
        title={pdfPending ? "Preparing PDF" : "Download PDF"}
        className="inline-flex min-h-9 items-center px-3 text-sm font-medium hover:bg-muted"
      >
        {pdfPending ? "Preparing PDF…" : "PDF"}
      </button>
    </fieldset>
  );
}

/** The bar is rendered for Study at the same screen-wide slot as the other Book Distiller views. */
export function StudyContextBar({ bookId, start }: { bookId: string | null; start: ReactNode }) {
  const [pdfPending, setPdfPending] = useState(false);

  return (
    <ContextBar
      pinned
      start={start}
      end={<StudyNavbar bookId={bookId} pdfPending={pdfPending} setPdfPending={setPdfPending} />}
    />
  );
}

function PdfProgress() {
  return (
    <div className="flex min-w-0 flex-[1_1_18rem] flex-wrap items-center gap-x-3 gap-y-1" aria-live="polite">
      <span className="shrink-0 text-xs text-running-text">Rendering the Learning Guide PDF…</span>
      <div
        role="progressbar"
        aria-label="PDF generation"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuetext="PDF rendering in progress"
        className="h-1.5 min-w-32 flex-1 overflow-hidden rounded-sm bg-muted"
      >
        <div aria-hidden="true" className="h-full w-1/3 bg-primary animate-status" />
      </div>
      <span className="text-xs text-muted-foreground">This can take a few moments.</span>
    </div>
  );
}
