"use client";

import { useRouter, useSearchParams } from "next/navigation";
import type { ReactNode } from "react";
import { useState } from "react";
import { ContextBar } from "@/shared/layout/context-bar";
import { apiErrorMessage } from "@/shared/lib/api-error";
import { useBdOverlays } from "../../hooks/use-overlays";
import { PAGE_PARAM, parsePageParam } from "../../params";
import { fetchLearningGuideHtml, fetchLearningGuidePdf, learningGuideHtmlUrl } from "../api";
import { learningGuideMarkdown, learningGuideMarkdownFilename } from "../domain/learning-guide-markdown";
import type { LearningGuide, ReportChart, ReportDiagram, ReportMap } from "../entities";
import { selectDistillRun } from "../domain/run-state";
import { useDistillRuns, useLearningGuide } from "../hooks/use-distill-data";
import { DISTILL_RUN_PARAM, distillStudyHref, STUDY_VIEW_PARAM } from "../params";

/** Page selection and report exports occupy the third Book Distiller navbar. */
export function StudyNavbar({
  bookId,
  pdfPending,
  setPdfPending,
}: {
  bookId: string | null;
  pdfPending: boolean;
  setPdfPending: (pending: boolean) => void;
}) {
  const router = useRouter();
  const params = useSearchParams();
  const pageSelectionOpen = params.get(STUDY_VIEW_PARAM) === "selection";
  const runId = params.get(DISTILL_RUN_PARAM);
  const page = parsePageParam(params.get(PAGE_PARAM));

  return (
    <div className="flex min-w-0 flex-1 flex-wrap items-center justify-end gap-x-4 gap-y-1 max-sm:w-full">
      {pdfPending ? <PdfProgress /> : null}
      {bookId ? (
        <StudyReportActions
          bookId={bookId}
          runId={runId}
          pdfPending={pdfPending}
          setPdfPending={setPdfPending}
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
  pdfPending,
  setPdfPending,
}: {
  bookId: string;
  runId: string | null;
  pdfPending: boolean;
  setPdfPending: (pending: boolean) => void;
}) {
  const { notice } = useBdOverlays();
  const [archivePending, setArchivePending] = useState(false);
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

  const downloadMarkdownArchive = async () => {
    if (!report.data) return;
    setArchivePending(true);
    try {
      const html = await fetchLearningGuideHtml(bookId, selected.run_id);
      const archive = createVisualArchive(report.data, html);
      const objectUrl = URL.createObjectURL(archive.blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = learningGuideMarkdownFilename(report.data).replace(/\.md$/, ".zip");
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (error) {
      notice(apiErrorMessage(error), "error");
    } finally {
      setArchivePending(false);
    }
  };

  return (
    <fieldset className="m-0 inline-flex flex-wrap overflow-hidden rounded-sm border border-border bg-background p-0">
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
      <button
        type="button"
        disabled={!report.data || archivePending}
        aria-busy={archivePending}
        title={archivePending ? "Preparing Markdown and visuals" : "Download Markdown with visual assets"}
        onClick={() => void downloadMarkdownArchive()}
        className="inline-flex min-h-9 items-center border-r border-border px-3 text-sm font-medium hover:bg-muted disabled:cursor-wait disabled:text-muted-foreground"
      >
        {archivePending ? "Preparing ZIP…" : "Markdown + assets"}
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

type ArchiveBytes = Uint8Array<ArrayBuffer>;
type ArchiveFile = { name: string; content: ArchiveBytes };

function createVisualArchive(report: LearningGuide, html: string): { blob: Blob } {
  const parsedHtml = new DOMParser().parseFromString(html, "text/html");
  const sourceImages = Array.from(parsedHtml.querySelectorAll<HTMLImageElement>(".source-figure img"));
  const usedSourceImages = new Set<HTMLImageElement>();
  const visualAssets = new Map<object, string>();
  const files: ArchiveFile[] = [];

  const addSvg = (visual: object, titleId: string) => {
    const svg = parsedHtml.getElementById(titleId)?.closest("svg");
    if (!svg) return;
    svg.setAttribute("xmlns", "http://www.w3.org/2000/svg");
    const name = `assets/visual-${String(files.length + 1).padStart(4, "0")}.svg`;
    visualAssets.set(visual, name);
    files.push({ name, content: new TextEncoder().encode(svg.outerHTML) });
  };

  const addChapterVisuals = (
    chapterIndex: number,
    diagrams: ReportDiagram[],
    charts: ReportChart[],
    maps: ReportMap[],
  ) => {
    diagrams.forEach((diagram, index) => addSvg(diagram, `diagram-${chapterIndex}-${index + 1}-title`));
    charts.forEach((chart, index) => addSvg(chart, `chart-${chapterIndex}-${index + 1}-title`));
    maps.forEach((map, index) => addSvg(map, `map-${chapterIndex}-${index + 1}-title`));
  };

  for (const [chapterIndex, chapter] of report.chapters.entries()) {
    const htmlChapterIndex = chapterIndex + 1;
    addChapterVisuals(htmlChapterIndex, chapter.diagrams, chapter.charts, chapter.maps);
    for (const figure of chapter.source_figures) {
      const image = sourceImages.find((candidate) =>
        !usedSourceImages.has(candidate) &&
        candidate.alt === `Book figure: ${figure.caption}` &&
        candidate.closest("figure")?.textContent?.includes(`source page ${figure.page_number}`),
      );
      const content = image ? imageData(image.src) : null;
      if (!image || !content) continue;
      usedSourceImages.add(image);
      const name = `assets/source-figure-${String(files.length + 1).padStart(4, "0")}.png`;
      visualAssets.set(figure, name);
      files.push({ name, content });
    }
  }
  report.diagrams.forEach((diagram, index) => addSvg(diagram, `book-diagram-${index + 1}-title`));
  report.charts.forEach((chart, index) => addSvg(chart, `book-chart-${index + 1}-title`));
  report.maps.forEach((map, index) => addSvg(map, `book-map-${index + 1}-title`));

  files.push({
    name: "learning-guide.md",
    content: new TextEncoder().encode(learningGuideMarkdown(report, visualAssets)),
  });
  return { blob: createStoredZip(files) };
}

function imageData(value: string): ArchiveBytes | null {
  const encoded = value.match(/^data:image\/png;base64,([A-Za-z0-9+/=]+)$/)?.[1];
  if (!encoded) return null;
  const decoded = atob(encoded);
  const bytes = new Uint8Array(decoded.length);
  for (let index = 0; index < decoded.length; index += 1) {
    bytes[index] = decoded.charCodeAt(index);
  }
  return bytes;
}

function createStoredZip(files: ArchiveFile[]): Blob {
  const encoder = new TextEncoder();
  const localParts: BlobPart[] = [];
  const directoryParts: ArchiveBytes[] = [];
  let offset = 0;

  for (const file of files) {
    const name = encoder.encode(file.name);
    const checksum = crc32(file.content);
    const localHeader = new Uint8Array(30 + name.length);
    const localView = new DataView(localHeader.buffer);
    localView.setUint32(0, 0x04034b50, true);
    localView.setUint16(4, 20, true);
    localView.setUint16(6, 0x0800, true);
    localView.setUint16(8, 0, true);
    localView.setUint16(10, 0, true);
    localView.setUint16(12, 0x21, true);
    localView.setUint32(14, checksum, true);
    localView.setUint32(18, file.content.length, true);
    localView.setUint32(22, file.content.length, true);
    localView.setUint16(26, name.length, true);
    localView.setUint16(28, 0, true);
    localHeader.set(name, 30);
    localParts.push(localHeader, file.content);

    const directoryEntry = new Uint8Array(46 + name.length);
    const directoryView = new DataView(directoryEntry.buffer);
    directoryView.setUint32(0, 0x02014b50, true);
    directoryView.setUint16(4, 20, true);
    directoryView.setUint16(6, 20, true);
    directoryView.setUint16(8, 0x0800, true);
    directoryView.setUint16(10, 0, true);
    directoryView.setUint16(12, 0, true);
    directoryView.setUint16(14, 0x21, true);
    directoryView.setUint32(16, checksum, true);
    directoryView.setUint32(20, file.content.length, true);
    directoryView.setUint32(24, file.content.length, true);
    directoryView.setUint16(28, name.length, true);
    directoryView.setUint16(30, 0, true);
    directoryView.setUint16(32, 0, true);
    directoryView.setUint16(34, 0, true);
    directoryView.setUint16(36, 0, true);
    directoryView.setUint32(38, 0, true);
    directoryView.setUint32(42, offset, true);
    directoryEntry.set(name, 46);
    directoryParts.push(directoryEntry);
    offset += localHeader.length + file.content.length;
  }

  const directorySize = directoryParts.reduce((total, part) => total + part.length, 0);
  const endRecord = new Uint8Array(22);
  const endView = new DataView(endRecord.buffer);
  endView.setUint32(0, 0x06054b50, true);
  endView.setUint16(4, 0, true);
  endView.setUint16(6, 0, true);
  endView.setUint16(8, files.length, true);
  endView.setUint16(10, files.length, true);
  endView.setUint32(12, directorySize, true);
  endView.setUint32(16, offset, true);
  endView.setUint16(20, 0, true);
  return new Blob([...localParts, ...directoryParts, endRecord], { type: "application/zip" });
}

function crc32(bytes: ArchiveBytes): number {
  let checksum = 0xffffffff;
  for (const byte of bytes) {
    checksum ^= byte;
    for (let bit = 0; bit < 8; bit += 1) {
      checksum = (checksum >>> 1) ^ ((checksum & 1) === 1 ? 0xedb88320 : 0);
    }
  }
  return (checksum ^ 0xffffffff) >>> 0;
}
