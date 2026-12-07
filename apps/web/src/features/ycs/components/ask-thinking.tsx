"use client";

/** The "Thinking" trace of one turn: the four pipeline steps with what each is doing, and — in Deep mode — the research plan
 * and a card per sub-question. Open while the turn runs, folded to "Thought for 14s" once it is done; the reader can flip it
 * either way, and a choice made stays. */

import { ChevronDown } from "lucide-react";
import type { JSX } from "react";
import { useId, useState } from "react";

import { Markdown } from "@/shared/markdown";

import {
  armLabel,
  type AskDeep,
  type AskStageId,
  type AskStageStatus,
  type AskTurn,
  thinkingLabel,
} from "../ask";
import { ASK_STAGES } from "../params";
import { type BadgeTone, StatusBadge } from "./status-badge";

const TONE: Record<AskStageStatus, BadgeTone> = {
  queued: "queued",
  active: "running",
  done: "done",
  failed: "failed",
  skipped: "na",
  cancelled: "cancelled",
};
const WORD: Record<AskStageStatus, string> = {
  queued: "waiting",
  active: "running",
  done: "done",
  failed: "failed",
  skipped: "not used",
  cancelled: "cancelled",
};

function Steps({ stages }: { stages: AskTurn["stages"] }): JSX.Element {
  return (
    <ol className="m-0 grid list-none grid-cols-2 gap-x-4 gap-y-2 p-0 sm:grid-cols-4">
      {ASK_STAGES.map((stage) => {
        const view = stages[stage.id as AskStageId];
        return (
          <li key={stage.id} className="min-w-0">
            <StatusBadge tone={TONE[view.status]} label={stage.label} />
            <span className="sr-only"> — {WORD[view.status]}</span>
            {view.action ? (
              <p className="mt-0.5 text-xs break-words text-muted-foreground">{view.action}</p>
            ) : null}
          </li>
        );
      })}
    </ol>
  );
}

function citationHref(url: string, videoId: string): string | null {
  if (/^https?:\/\//i.test(url)) return url;
  return videoId ? `https://www.youtube.com/watch?v=${encodeURIComponent(videoId)}` : null;
}

function DeepPlan({ deep }: { deep: AskDeep }): JSX.Element {
  const withEvidence = deep.cards.filter((card) => card.status === "done").length;
  const failed = deep.cards.filter((card) => card.status === "failed").length;
  const deadlines = deep.cards.filter((card) => card.status === "deadline").length;
  const empty = deep.cards.filter((card) => card.status === "empty").length;
  const cancelled = deep.cards.filter((card) => card.status === "cancelled").length;
  const settled = withEvidence + failed + deadlines + empty + cancelled;
  const progress = deep.cards.length === 0 ? 0 : Math.round((settled / deep.cards.length) * 100);

  return (
    <div className="mt-3 border-t border-border pt-3">
      {deep.banner ? <p className="text-sm font-medium">{deep.banner}</p> : null}
      {deep.planText ? (
        <p className="mt-1 text-xs whitespace-pre-wrap text-muted-foreground">{deep.planText}</p>
      ) : null}
      {deep.cards.length ? (
        <>
          <div className="mt-2 flex items-center justify-between gap-2 text-xs text-muted-foreground">
            <span>Research progress</span>
            <span className="tabular-nums">
              {withEvidence} found evidence · {failed + deadlines + empty} incomplete · {cancelled} cancelled · {deep.cards.length - settled} pending
            </span>
          </div>
          <div
            role="progressbar"
            aria-label="Deep research sub-question progress"
            aria-valuemin={0}
            aria-valuemax={deep.cards.length}
            aria-valuenow={settled}
            aria-valuetext={`${settled} of ${deep.cards.length} research sub-questions settled`}
            className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted"
          >
            <div className="h-full rounded-full bg-primary transition-[width]" style={{ width: `${progress}%` }} />
          </div>
          <ul className="m-0 mt-2 flex list-none flex-col gap-1.5 p-0">
            {deep.cards.map((card) => (
              <li key={card.question}>
                <details className="rounded-sm border border-border">
                  <summary className="flex min-h-9 cursor-pointer items-center gap-3 px-3 py-1.5 text-sm">
                    <StatusBadge
                      tone={
                        card.status === "done"
                          ? "done"
                          : card.status === "failed"
                            ? "failed"
                            : card.status === "deadline"
                              ? "partial"
                              : card.status === "empty"
                                ? "partial"
                                : card.status === "cancelled"
                                  ? "cancelled"
                                  : "queued"
                      }
                      label={
                        card.status === "done"
                          ? card.resultKind === "evidence"
                            ? "Evidence found"
                            : "Answered"
                          : card.status === "failed"
                            ? "Failed"
                            : card.status === "deadline"
                              ? "Timed out"
                              : card.status === "empty"
                                ? "No evidence"
                                : card.status === "cancelled"
                                  ? "Cancelled"
                                  : "Waiting"
                      }
                    />
                    <span className="min-w-0 flex-1 break-words">{card.question}</span>
                  </summary>
                  {card.resultKind === "answer" && card.answer ? (
                    <div className="border-t border-border px-3 py-2 text-sm">
                      <div className="mb-1 flex flex-wrap items-center gap-2">
                        <p className="text-xs font-medium text-muted-foreground">
                          Sub-question answer
                        </p>
                        {!card.grounded && card.status === "done" ? (
                          <span className="text-xs text-muted-foreground">
                            Not independently verified
                          </span>
                        ) : null}
                      </div>
                      <Markdown text={card.answer} />
                    </div>
                  ) : card.resultKind === "evidence" && card.answer && !card.citations.length ? (
                    <div className="border-t border-border px-3 py-2 text-sm">
                      <p className="mb-1 text-xs font-medium text-muted-foreground">
                        Retrieval result
                      </p>
                      <Markdown text={card.answer} />
                    </div>
                  ) : (
                    null
                  )}
                  <details className="border-t border-border">
                    <summary className="flex min-h-9 cursor-pointer flex-wrap items-center gap-2 px-3 py-1.5 text-xs text-muted-foreground hover:text-foreground">
                      <span>
                        Retrieved evidence
                        {card.citations.length ? ` (${card.citations.length})` : ""}
                      </span>
                      {card.retrievalSources.length ? (
                        <span className="flex flex-wrap gap-1">
                          {card.retrievalSources.map((source) => (
                            <span
                              key={source}
                              className="rounded-sm border border-border px-1.5 py-0.5"
                            >
                              {armLabel(source)}
                            </span>
                          ))}
                        </span>
                      ) : null}
                    </summary>
                    <div className="flex flex-col gap-2 px-3 py-2 text-sm">
                      {card.citations.length ? (
                        card.citations.map((citation, index) => {
                          const href = citationHref(citation.url, citation.video_id);
                          const sources = citation.matched_sources.length
                            ? citation.matched_sources
                            : citation.source
                              ? [citation.source]
                              : card.retrievalSources;
                          return (
                            <article
                              key={citation.video_id || citation.url || `${citation.title}-${index}`}
                              className="rounded-sm border border-border px-2.5 py-2"
                            >
                              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                                {href ? (
                                  <a
                                    href={href}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="font-medium underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-ring"
                                  >
                                    {citation.title || "Untitled video"}
                                  </a>
                                ) : (
                                  <span className="font-medium">
                                    {citation.title || "Untitled video"}
                                  </span>
                                )}
                                {citation.channel ? (
                                  <span className="text-xs text-muted-foreground">
                                    {citation.channel}
                                  </span>
                                ) : null}
                                {sources.map((source) => (
                                  <span
                                    key={source}
                                    className="rounded-sm border border-border px-1.5 py-0.5 text-xs text-muted-foreground"
                                  >
                                    {armLabel(source)}
                                  </span>
                                ))}
                              </div>
                              {citation.snippet ? (
                                <div className="mt-1 text-muted-foreground">
                                  <Markdown text={citation.snippet} />
                                </div>
                              ) : null}
                            </article>
                          );
                        })
                      ) : (
                        <p className="text-xs text-muted-foreground">
                          No source passages were recorded for this sub-question.
                        </p>
                      )}
                    </div>
                  </details>
                </details>
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </div>
  );
}

export function AskThinking({ turn }: { turn: AskTurn }): JSX.Element {
  const panelId = useId();
  // The reader's own choice wins; until there is one the turn decides — open while it runs, folded when it is done.
  const [chosen, setChosen] = useState<boolean | null>(null);
  const open = chosen ?? (turn.streaming || turn.recovered);
  return (
    <div className="rounded-sm border border-border">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setChosen(!open)}
        className="flex min-h-9 w-full cursor-pointer items-center gap-2 px-3 py-1.5 text-left text-sm text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
      >
        <ChevronDown
          aria-hidden
          className={`size-4 shrink-0 transition-transform ${open ? "" : "-rotate-90"}`}
        />
        {thinkingLabel(turn)}
      </button>
      <div id={panelId} hidden={!open} className="border-t border-border px-3 py-3">
        <Steps stages={turn.stages} />
        {turn.deep ? <DeepPlan deep={turn.deep} /> : null}
      </div>
    </div>
  );
}
