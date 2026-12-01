"use client";

import Link from "next/link";
import { useState } from "react";

import { apiErrorMessage } from "@/shared/lib/api-error";

import { ActionButton } from "../../components/action-button";
import { bookPagesHref } from "../../params";
import type { ContentSelection } from "../entities";

const PAGE_SIZE = 20;
type SelectionFilter = "all" | "include" | "exclude";

export function ContentSelectionReview({
  bookId,
  agenticRunId,
  selection,
  pending,
  error,
  onRetry,
}: {
  bookId: string;
  agenticRunId: string | null;
  selection: ContentSelection | null;
  pending: boolean;
  error: unknown;
  onRetry: () => void;
}) {
  return (
    <section aria-label="Distill page selection" className="min-w-0">
      <p className="text-sm text-muted-foreground">
        Agentic Ingestion classifies pages for the Learning Guide. Confident navigation, legal, blank, and noise
        pages are left out; uncertain pages stay included by default. These decisions are read-only here.
      </p>

      {agenticRunId === null ? (
        <p className="mt-3 rounded-sm border border-border px-3 py-2 text-sm text-muted-foreground">
          Complete Agentic ingestion to classify book pages for Distill.
        </p>
      ) : pending ? (
        <p role="status" className="mt-3 text-sm text-muted-foreground">
          Loading the page selection…
        </p>
      ) : error ? (
        <div role="alert" className="mt-3 rounded-sm border border-border p-3 text-sm">
          <p className="text-destructive-text">
            Page selection could not be loaded — {apiErrorMessage(error)}
          </p>
          <div className="mt-2">
            <ActionButton onClick={onRetry}>Try again</ActionButton>
          </div>
        </div>
      ) : selection ? (
        <SelectionList
          key={`${selection.revision}:${selection.sha256}`}
          bookId={bookId}
          selection={selection}
        />
      ) : (
        <p className="mt-3 rounded-sm border border-border px-3 py-2 text-sm text-muted-foreground">
          Page selection will be available when Agentic ingestion finishes.
        </p>
      )}
    </section>
  );
}

function SelectionList({
  bookId,
  selection,
}: {
  bookId: string;
  selection: ContentSelection;
}) {
  const [filter, setFilter] = useState<SelectionFilter>("all");
  const [pageIndex, setPageIndex] = useState(0);
  const filtered = selection.pages.filter((page) => filter === "all" || page.disposition === filter);
  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const currentIndex = Math.min(pageIndex, pageCount - 1);
  const visiblePages = filtered.slice(currentIndex * PAGE_SIZE, (currentIndex + 1) * PAGE_SIZE);

  const changeFilter = (next: SelectionFilter) => {
    setFilter(next);
    setPageIndex(0);
  };

  return (
    <div className="mt-3 min-w-0">
      <dl className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        <SelectionMetric label="Included" count={selection.included_page_count} />
        <SelectionMetric label="Excluded" count={selection.excluded_page_count} />
        <SelectionMetric label="Book pages" count={selection.expected_page_count} />
      </dl>

      <div className="mt-3 border-y border-border py-3">
        <div>
          <p className="text-xs text-muted-foreground">
            Selection revision {selection.revision} · uncertain pages remain included by default
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            New runs pin this revision. Existing reports keep the selection used for their run.
          </p>
        </div>
      </div>

      <div className="mt-3">
        <label htmlFor="page-selection-filter" className="text-sm text-muted-foreground">
          Show Agentic Ingestion decisions
        </label>
        <select
          id="page-selection-filter"
          value={filter}
          onChange={(event) => {
            const nextFilter = event.currentTarget.value;
            if (nextFilter === "all" || nextFilter === "include" || nextFilter === "exclude") {
              changeFilter(nextFilter);
            }
          }}
          className="mt-1 block min-h-9 w-full rounded-sm border border-border bg-background px-2 text-sm text-foreground sm:w-auto"
        >
          <option value="all">All pages ({selection.expected_page_count})</option>
          <option value="include">Included ({selection.included_page_count})</option>
          <option value="exclude">Excluded ({selection.excluded_page_count})</option>
        </select>
      </div>

      {visiblePages.length === 0 ? (
        <p className="mt-3 rounded-sm border border-border p-3 text-sm text-muted-foreground">
          There are no pages in this selection.
        </p>
      ) : (
        <ol
          aria-label="Agentic page-selection decisions"
          className="mt-3 divide-y divide-border border-y border-border"
        >
          {visiblePages.map((page) => {
            const included = page.disposition === "include";
            return (
              <li
                key={page.page_number}
                className="flex min-w-0 flex-wrap items-start justify-between gap-3 py-3"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <Link
                      href={bookPagesHref(bookId, page.page_number)}
                      className="font-mono text-sm font-medium underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                    >
                      Page {page.page_number}
                    </Link>
                    <span className="rounded-sm border border-border px-2 py-0.5 text-xs text-muted-foreground">
                      {page.role.replaceAll("_", " ")}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {Math.round(page.confidence * 100)}% confidence
                    </span>
                    <span className={included ? "text-xs text-success-text" : "text-xs text-warning-text"}>
                      {included ? "Included" : "Excluded"}
                    </span>
                    {page.decision_source === "user" ? (
                      <span className="text-xs text-warning-text">Prior manual override</span>
                    ) : null}
                  </div>
                  <p className="mt-1 break-words text-sm text-muted-foreground">{page.rationale}</p>
                </div>
              </li>
            );
          })}
        </ol>
      )}

      {filtered.length > PAGE_SIZE ? (
        <nav aria-label="Page selection pages" className="mt-3 flex items-center justify-between gap-3">
          <p className="text-xs text-muted-foreground">
            {currentIndex * PAGE_SIZE + 1}–{Math.min((currentIndex + 1) * PAGE_SIZE, filtered.length)} of{" "}
            {filtered.length}
          </p>
          <div className="flex gap-2">
            <ActionButton
              onClick={() => setPageIndex((index) => Math.max(0, index - 1))}
              disabled={currentIndex === 0}
            >
              Previous
            </ActionButton>
            <ActionButton
              onClick={() => setPageIndex((index) => Math.min(pageCount - 1, index + 1))}
              disabled={currentIndex >= pageCount - 1}
            >
              Next
            </ActionButton>
          </div>
        </nav>
      ) : null}
    </div>
  );
}

function SelectionMetric({ label, count }: { label: string; count: number }) {
  return (
    <div className="border-l-2 border-border pl-3">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-lg font-semibold tabular-nums">{count.toLocaleString()}</dd>
    </div>
  );
}
