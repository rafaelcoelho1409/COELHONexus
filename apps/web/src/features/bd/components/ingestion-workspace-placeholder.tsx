"use client";

import type { JSX } from "react";

import { EMPTY_AGENTIC_PROGRESS } from "../domain/agentic-progress";
import { ActionButton } from "./action-button";
import { AgenticPipelineOverview, AgenticPipelineUsage, AgenticProgressBar } from "./agentic-pipeline";
import { RetrievalIndexPanel } from "./retrieval-index-panel";
import { RetrievalIndexProgress } from "./retrieval-index-progress";

const EMPTY_UNITS = { singular: "page", plural: "pages" } as const;

export function IngestionWorkspacePlaceholder(): JSX.Element {
  return (
    <div className="min-w-0">
      <section
        aria-label="Book workspace placeholder"
        className="rounded-md border border-border bg-card p-3"
      >
        <header>
          <h2 className="text-xl font-semibold tracking-tight">No book open.</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Upload a PDF or EPUB, or open a book from the library. The panels below show where its extraction,
            Agentic AI, and retrieval-index details will appear.
          </p>
        </header>
        <dl className="mt-3 grid grid-cols-2 gap-2 text-sm md:grid-cols-4">
          {[
            ["Book title", "—"],
            ["File", "—"],
            ["File size", "—"],
            ["Pages", "—"],
          ].map(([label, value]) => (
            <div key={label} className="min-w-0 rounded-sm border border-border px-3 py-2">
              <dt className="text-xs text-muted-foreground">{label}</dt>
              <dd className="mt-1 truncate font-medium">{value}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-label="Agents" className="mt-4">
        <div className="mb-4 grid grid-cols-1 items-stretch gap-3 md:grid-cols-2 xl:grid-cols-3">
          <DoclingPlaceholder />
          <section
            aria-label="Ingestion Agentic AI progress"
            className="min-w-0 rounded-md border border-border bg-card p-3"
          >
            <AgenticProgressBar
              status={null}
              progress={EMPTY_AGENTIC_PROGRESS}
              total={0}
              error={null}
              units={EMPTY_UNITS}
              extractionDone={false}
              successful={false}
              streamStatus="closed"
              actionPending={false}
              cancelPending={false}
              wipePending={false}
              hasRun={false}
              cancelRequested={false}
              onStart={() => undefined}
              onResume={() => undefined}
              onStop={() => undefined}
              onWipe={() => undefined}
              placeholder
            />
          </section>
          <RetrievalIndexProgress bookId="" run={null} index={null} placeholder />
        </div>

        <div className="grid min-w-0 grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,4fr)_minmax(0,4fr)_minmax(0,2fr)]">
          <AgenticPipelineOverview
            bookId=""
            run={null}
            status={null}
            progress={EMPTY_AGENTIC_PROGRESS}
            error={null}
            units={EMPTY_UNITS}
            chapters={[]}
            onOpenUsage={() => undefined}
            replayDisabled
            placeholder
          />
          <RetrievalIndexPanel bookId="" run={null} index={null} placeholder />
          <AgenticPipelineUsage bookId="" run={null} status={null} retrievalIndex={null} placeholder />
        </div>
      </section>
    </div>
  );
}
function DoclingPlaceholder(): JSX.Element {
  const disabledTitle = "Select or upload a book to use extraction controls.";
  return (
    <section
      aria-label="Docling extraction progress"
      className="min-w-0 rounded-md border border-border bg-card p-3"
    >
      <div className="flex min-h-9 flex-wrap items-center gap-2">
        <h3 className="text-sm font-medium">Docling extraction</h3>
        <span className="text-xs text-muted-foreground">Select a book</span>
      </div>
      <div className="mt-2 grid w-full grid-cols-3 gap-2">
        {(["Start", "Stop", "Wipe"] as const).map((label) => (
          <ActionButton
            key={label}
            className="w-full"
            disabled
            title={disabledTitle}
            aria-label={`${label} Docling extraction`}
          >
            {label}
          </ActionButton>
        ))}
      </div>
      <div
        role="progressbar"
        aria-label="Docling extraction pages"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={0}
        aria-valuetext="No book selected"
        className="mt-2 h-1.5 w-full overflow-hidden rounded-sm bg-muted"
      >
        <div className="h-full w-0 bg-primary" />
      </div>
      <p className="mt-2 text-xs text-muted-foreground">— of — pages · — pages per minute</p>
    </section>
  );
}
