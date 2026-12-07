"use client";

import type { AskTurn } from "../ask";
import type { AskAgenticNode, AskAgenticNodeStatus } from "./ask-agentic-types";
import { AskSources } from "./ask-sources";
import { SideSheet } from "./side-sheet";
import { StatusBadge } from "./status-badge";

const STATUS: Record<
  AskAgenticNodeStatus,
  { tone: "queued" | "running" | "done" | "failed" | "cancelled" | "na"; label: string }
> = {
  queued: { tone: "queued", label: "Queued" },
  active: { tone: "running", label: "Running" },
  done: { tone: "done", label: "Done" },
  failed: { tone: "failed", label: "Failed" },
  cancelled: { tone: "cancelled", label: "Cancelled" },
  skipped: { tone: "na", label: "Not selected" },
};

const NODE_LABELS: Readonly<Record<string, string>> = {
  prepare: "Plan research",
  contextualize: "Plan research",
  classify_query: "Plan research",
  direct_answer: "Answer directly",
  retrieve: "Retrieve video evidence",
  retrieve_evidence: "Retrieve video evidence",
  prepare_retrieval: "Prepare retrieval",
  elasticsearch: "Search full-text index",
  qdrant: "Search vector index",
  neo4j: "Search knowledge graph",
  web_search: "Search configured sources",
  fuse_evidence: "Fuse evidence",
  grade_documents: "Grade evidence",
  rewrite_query: "Rewrite the research plan",
  generate: "Generate an answer",
  check_hallucination: "Verify transcript support",
  fallback_answer: "Generate an answer",
  corroborate: "Corroborate an uncertain answer",
  format_citations: "Format citations",
  run_standard: "Standard video RAG",
  plan_research: "Plan research",
  run_subagents: "Research sub-questions",
  run_subagent: "Research sub-questions",
  synthesize: "Synthesize research",
  critic: "Critique the answer",
};

const RETRIEVAL_SOURCE_LABELS: Readonly<Record<string, string>> = {
  qdrant_hybrid: "Qdrant hybrid search",
  neo4j_graph: "Neo4j graph search",
  elasticsearch: "Elasticsearch full-text search",
};

function visitedNodes(turn: AskTurn | null): { id: string; label: string }[] {
  return (turn?.graph.visited_nodes ?? []).map((id) => ({
    id,
    label: NODE_LABELS[id] ?? id,
  }));
}

function latestActivity(node: AskAgenticNode, turn: AskTurn | null): string {
  if (node.activity) return node.activity;
  if (!turn) return "This node has not run yet.";
  if (node.status === "skipped") return "This route was not selected for the current turn.";
  if (node.status === "queued") return "Waiting for this node to run.";
  if (node.status === "failed") return "The current turn failed in this node or its route.";
  if (node.status === "cancelled")
    return "The turn was cancelled while this node was the latest active step.";
  if (node.status === "active") return "This node is processing the current question.";
  return "This node completed in the current turn.";
}

function ResourceSection({ label, entries }: { label: string; entries: readonly string[] }) {
  return (
    <section className="rounded-sm border border-border bg-card p-3">
      <h3 className="text-sm font-medium">{label}</h3>
      {entries.length > 0 ? (
        <ul className="mt-2 mb-0 flex list-none flex-col gap-1.5 p-0">
          {entries.map((entry) => (
            <li key={entry} className="break-words text-sm text-muted-foreground">
              {entry}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 mb-0 text-sm text-muted-foreground">None assigned to this node.</p>
      )}
    </section>
  );
}

export function AskAgenticNodeSheet({
  node,
  turn,
  onClose,
}: {
  node: AskAgenticNode;
  turn: AskTurn | null;
  onClose: () => void;
}) {
  const state = STATUS[node.status];
  const route = turn?.graph.route || turn?.mode || "Not chosen";
  const visited = visitedNodes(turn);
  const deep = turn?.deep;
  const plannedQueries = deep?.queries ?? [];
  const retrievalSources = (turn?.graph.retrieval_sources ?? []).map(
    (source) => RETRIEVAL_SOURCE_LABELS[source] ?? source,
  );
  const retrievalStatuses = Object.entries(turn?.graph.retrieval_statuses ?? {});
  const sourceStatusKey =
    node.id === "elasticsearch"
      ? "es"
      : node.id === "qdrant" || node.id === "neo4j" || node.id === "web_search"
        ? node.id
        : null;
  const visibleRetrievalStatuses =
    sourceStatusKey === null || node.id === "retrieve_evidence" || node.id === "fuse_evidence"
      ? retrievalStatuses
      : retrievalStatuses.filter(([store]) => store === sourceStatusKey);

  return (
    <SideSheet
      key={node.id}
      title={node.label}
      subtitle={`LangGraph node · ${node.id}`}
      closeLabel="Close Ask node details"
      onClose={onClose}
    >
      <div className="flex flex-col gap-4">
        <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
          <StatusBadge tone={state.tone} label={state.label} />
          <span className="font-mono">LangGraph node · {node.id}</span>
        </span>
        <section>
          <h3 className="text-sm font-medium">What this step does</h3>
          <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{node.description}</p>
          <p className="mt-2 break-words text-xs text-muted-foreground">Selected route: {route}</p>
        </section>
        <section className="grid gap-4 border-t border-border pt-4 sm:grid-cols-2">
          <ResourceSection label="Reads" entries={node.architecture.reads} />
          <ResourceSection label="Writes" entries={node.architecture.writes} />
        </section>
        <section>
          <h3 className="text-sm font-medium">Agent resources</h3>
          <div className="mt-2 flex flex-col gap-2">
            <ResourceSection label="Agents" entries={node.resources.agents} />
            <ResourceSection label="Skills" entries={node.resources.skills} />
            <ResourceSection label="Tools" entries={node.resources.tools} />
          </div>
          <div className="mt-3">
            <h4 className="text-xs font-medium text-muted-foreground">Model work</h4>
            <p className="mt-1 text-xs leading-relaxed">{node.architecture.modelWork}</p>
          </div>
        </section>
        <section aria-label="Latest node activity" className="border-t border-border pt-4">
          <h3 className="text-sm font-medium">Latest update</h3>
          <p className="mt-1 break-words text-sm leading-relaxed text-muted-foreground">
            {latestActivity(node, turn)}
          </p>
        </section>
        <section aria-label="Execution trace" className="border-t border-border pt-4">
          <h3 className="text-sm font-medium">Nodes visited</h3>
          {visited.length > 0 ? (
            <ol className="mt-2 flex list-decimal flex-col gap-1.5 pl-5 text-sm text-muted-foreground">
              {visited.map(({ id, label }) => (
                <li key={id}>{label}</li>
              ))}
            </ol>
          ) : (
            <p className="mt-1 text-sm text-muted-foreground">No nodes have run for this turn yet.</p>
          )}
        </section>
        {retrievalSources.length > 0 && (node.id === "retrieve_evidence" || node.id === "fuse_evidence") ? (
          <section aria-label="Retrieval sources" className="border-t border-border pt-4">
            <h3 className="text-sm font-medium">Retrieval sources</h3>
            <ul className="mt-2 flex list-none flex-col gap-1.5 p-0">
              {retrievalSources.map((source) => (
                <li key={source} className="text-sm text-muted-foreground">
                  {source}
                </li>
              ))}
            </ul>
          </section>
        ) : null}
        {visibleRetrievalStatuses.length > 0 && (
          node.id === "retrieve_evidence" ||
          node.id === "fuse_evidence" ||
          sourceStatusKey !== null
        ) ? (
          <section aria-label="Retrieval store outcomes" className="border-t border-border pt-4">
            <h3 className="text-sm font-medium">Retrieval store outcomes</h3>
            <ul className="mt-2 flex list-none flex-col gap-2 p-0">
              {visibleRetrievalStatuses.map(([store, status]) => {
                const label =
                  store === "es"
                    ? "Elasticsearch"
                    : store === "qdrant"
                      ? "Qdrant"
                      : store === "neo4j"
                        ? "Neo4j"
                        : store === "web_search"
                          ? "Web Search"
                        : store;
                const outcome =
                  status === "ok"
                    ? { tone: "done" as const, label: "Results found" }
                    : status === "empty"
                      ? { tone: "partial" as const, label: "No matches" }
                      : status === "failed"
                        ? { tone: "failed" as const, label: "Failed" }
                        : status === "skipped" || status === "not_requested"
                          ? { tone: "na" as const, label: "Skipped" }
                          : { tone: "na" as const, label: status };
                return (
                  <li key={store} className="flex flex-wrap items-center justify-between gap-2 text-sm">
                    <span>{label}</span>
                    <StatusBadge tone={outcome.tone} label={outcome.label} />
                  </li>
                );
              })}
            </ul>
          </section>
        ) : null}
        {node.id === "web_search" && turn?.graph.retrieval_statuses.web_search ? (
          <section aria-label="External search outcome" className="border-t border-border pt-4">
            <h3 className="text-sm font-medium">External search outcome</h3>
            <p className="mt-1 text-sm text-muted-foreground">
              {turn.graph.retrieval_statuses.web_search === "ok"
                ? "Citable sources were found."
                : turn.graph.retrieval_statuses.web_search === "empty"
                  ? "No citable sources were found."
                  : turn.graph.retrieval_statuses.web_search === "failed"
                    ? "The search could not be completed."
                    : turn.graph.retrieval_statuses.web_search}
            </p>
          </section>
        ) : null}
        {node.id === "plan_research" && deep && (deep.planText || plannedQueries.length > 0) ? (
          <section aria-label="Search plan" className="border-t border-border pt-4">
            <h3 className="text-sm font-medium">Search plan</h3>
            {deep.planText ? (
              <p className="mt-1 whitespace-pre-wrap text-sm text-muted-foreground">{deep.planText}</p>
            ) : null}
            {plannedQueries.length ? (
              <ol className="mt-3 flex list-decimal flex-col gap-3 pl-5">
                {plannedQueries.map((query) => (
                  <li key={query} className="break-words pl-1 text-sm">
                    {query}
                  </li>
                ))}
              </ol>
            ) : null}
          </section>
        ) : null}
        {node.id === "format_citations" ? (
          <section aria-label="Sources attached to this answer" className="border-t border-border pt-4">
            <h3 className="mb-2 text-sm font-medium">Sources attached to this answer</h3>
            <AskSources citations={turn?.citations ?? []} highlight={null} heading="Answer sources" />
          </section>
        ) : null}
        {turn?.error ? (
          <p role="alert" className="rounded-sm border border-destructive p-3 text-sm text-destructive-text">
            {turn.error}
          </p>
        ) : null}
      </div>
    </SideSheet>
  );
}
