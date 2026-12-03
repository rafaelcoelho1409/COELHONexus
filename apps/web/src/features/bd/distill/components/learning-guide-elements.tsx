import Link from "next/link";

import type { ReportLesson, ResearchSource, SourceRef } from "../entities";

export function GuideFact({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return (
    <div className="min-w-0 rounded-sm border border-border bg-background px-3 py-2.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 break-words text-lg font-semibold tabular-nums">{value}</dd>
      {detail ? <p className="mt-0.5 text-xs text-muted-foreground">{detail}</p> : null}
    </div>
  );
}

export function Lesson({
  lesson,
  pageHref,
  onPreviewPage,
  id,
  externalSources,
}: {
  lesson: ReportLesson;
  pageHref: (page: number) => string;
  onPreviewPage?: (page: number, quote?: string) => void;
  id?: string;
  externalSources?: readonly ResearchSource[];
}) {
  return (
    <section className="border-l border-border pl-3">
      <h4 id={id} className="font-medium">
        {lesson.title}
      </h4>
      <Attribution value={lesson.attribution} />
      <p className="mt-1 whitespace-pre-wrap text-sm text-muted-foreground">{lesson.explanation}</p>
      <p className="mt-1 text-xs text-muted-foreground">
        {lesson.verification_status === "verified" ? "Evidence checked" : "Evidence needs review"} ·
        confidence {Math.round(lesson.confidence * 100)}%
      </p>
      <CitationList sources={lesson.source_refs} pageHref={pageHref} onPreviewPage={onPreviewPage} />
      <ExternalCitationList sourceIds={lesson.external_source_ids} sources={externalSources ?? []} />
    </section>
  );
}

export function Attribution({ value }: { value: "book" | "agent_inference" }) {
  return (
    <p className="mt-1 text-xs text-muted-foreground">
      {value === "book" ? "From the book" : "AI inference"}
    </p>
  );
}

export function CitationList({
  sources,
  pageHref,
  onPreviewPage,
}: {
  sources: readonly SourceRef[];
  pageHref: (page: number) => string;
  onPreviewPage?: (page: number, quote?: string) => void;
}) {
  if (sources.length === 0) return null;
  const pages = [...new Set(sources.map((source) => source.page_number))].sort((left, right) => left - right);
  return (
    <p className="mt-2 flex flex-wrap gap-x-2 gap-y-1 text-xs">
      <span className="text-muted-foreground">Sources:</span>
      {pages.map((page) => (
        <SourcePageReference
          key={page}
          page={page}
          quote={sources.find((source) => source.page_number === page)?.quote}
          pageHref={pageHref}
          onPreviewPage={onPreviewPage}
        />
      ))}
    </p>
  );
}

export function SourcePageReference({
  page,
  pageHref,
  quote,
  onPreviewPage,
}: {
  page: number;
  pageHref: (page: number) => string;
  quote?: string;
  onPreviewPage?: (page: number, quote?: string) => void;
}) {
  const className = "inline-flex min-h-9 items-center text-primary-text underline underline-offset-2";
  return onPreviewPage ? (
    <button type="button" onClick={() => onPreviewPage(page, quote)} className={className}>
      Page {page}
    </button>
  ) : (
    <Link href={pageHref(page)} className={className}>
      Page {page}
    </Link>
  );
}

export function ExternalCitationList({
  sourceIds,
  sources,
}: {
  sourceIds: readonly string[];
  sources: readonly ResearchSource[];
}) {
  if (sourceIds.length === 0) return null;
  const citedSources = sourceIds
    .map((sourceId) => sources.find((source) => source.source_id === sourceId))
    .filter((source) => source !== undefined);
  if (citedSources.length === 0) return null;
  return (
    <ul aria-label="External source references" className="mt-2 space-y-1 text-xs">
      {citedSources.map((source) => (
        <li key={source.source_id}>
          <a
            href={source.url}
            target="_blank"
            rel="noreferrer noopener"
            className="inline-flex min-h-9 items-center text-primary-text underline underline-offset-2"
          >
            {source.title}
          </a>
          <span className="text-muted-foreground">
            {source.publisher ? ` · ${source.publisher}` : ""}
            {source.published_at ? ` · Published ${source.published_at}` : ""}
          </span>
        </li>
      ))}
    </ul>
  );
}
