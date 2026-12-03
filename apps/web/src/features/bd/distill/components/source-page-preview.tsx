"use client";

import Link from "next/link";
import { apiErrorMessage } from "@/shared/lib/api-error";
import { Markdown } from "@/shared/markdown";
import { ActionButton } from "../../components/action-button";
import { bookPagesHref } from "../../params";
import { SideSheet } from "../../rag/components/side-sheet";
import { useLearningGuideSourcePage } from "../hooks/use-distill-data";

export function SourcePagePreview({
  bookId,
  ingestionAiRunId,
  page,
  quote,
  onClose,
}: {
  bookId: string;
  ingestionAiRunId: string;
  page: number | null;
  quote: string | null;
  onClose: () => void;
}) {
  const source = useLearningGuideSourcePage(bookId, ingestionAiRunId, page, page !== null);

  if (page === null) return null;

  return (
    <SideSheet
      title={`Source page ${page}`}
      subtitle={`Evidence from the ingestion run used to create this Learning Guide.`}
      closeLabel="Close source preview"
      onClose={onClose}
    >
      <div className="space-y-4">
        {quote ? (
          <blockquote className="border-l-2 border-border pl-3 text-sm text-muted-foreground">
            “{quote}”
          </blockquote>
        ) : null}
        {source.isPending ? (
          <p role="status" className="text-sm text-muted-foreground">
            Loading the cited source page…
          </p>
        ) : source.isError ? (
          <div role="alert" className="space-y-2 text-sm">
            <p className="text-destructive-text">
              The source page could not be loaded — {apiErrorMessage(source.error)}
            </p>
            <ActionButton disabled={source.isFetching} onClick={() => void source.refetch()}>
              {source.isFetching ? "Retrying…" : "Try again"}
            </ActionButton>
          </div>
        ) : source.data ? (
          <div className="reader-prose min-w-0">
            <Markdown text={source.data.markdown} />
          </div>
        ) : null}
        <Link
          href={bookPagesHref(bookId, page)}
          className="inline-flex min-h-9 items-center rounded-sm border border-border px-3 text-sm font-medium hover:bg-muted"
        >
          Open in Pages
        </Link>
      </div>
    </SideSheet>
  );
}
