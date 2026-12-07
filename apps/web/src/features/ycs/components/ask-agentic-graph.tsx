"use client";

/** Adaptive YCS Ask LangGraph with live node state, graph/list views, and per-node resources. */

import { Check, Circle, CircleDot, Gauge, X } from "lucide-react";
import dynamic from "next/dynamic";
import { useState } from "react";
import type { AskTurn } from "../ask";
import { ASK_MODES } from "../params";
import { ActionButton } from "./action-button";
import { AskAgenticNodeList } from "./ask-agentic-node-list";
import { AskAgenticNodeSheet } from "./ask-agentic-node-sheet";
import type { AskAgenticNode, AskAgenticNodeGroup, AskAgenticNodeStatus } from "./ask-agentic-types";

const AskAgenticFlow = dynamic(() => import("./ask-agentic-flow").then((module) => module.AskAgenticFlow), {
  ssr: false,
  loading: () => (
    <p role="status" className="flex min-h-36 items-center justify-center text-xs text-muted-foreground">
      Loading graph…
    </p>
  ),
});

const VIEWS = [
  { id: "graph", label: "Graph" },
  { id: "list", label: "List" },
] as const;

const MODE_HINT: Record<string, string> = {
  "": "Picks Fast, Standard or Deep for each question.",
  fast: "Plans one transcript search, then grades and answers from its evidence.",
  standard: "Plans up to two transcript searches, then grades and answers from their evidence.",
  deep: "Plans up to six transcript searches, combines their evidence, then reviews answer support.",
};

type ViewMode = (typeof VIEWS)[number]["id"];
type AskRoute = "conversation" | "standard" | "deep" | "external_search" | "";

const RESOURCES = {
  plan_research: {
    agents: ["research_planner"],
    skills: ["Resolve YCS context, classify intent, and set mode-specific search queries"],
    tools: ["Chat model", "Neo4j channel lookup"],
  },
  direct_answer: {
    agents: [],
    skills: ["Answer conversational turns without transcript claims"],
    tools: ["Chat model"],
  },
  retrieve_evidence: {
    agents: [],
    skills: ["Retrieve evidence from YCS transcript and optional external sources"],
    tools: ["Elasticsearch", "Qdrant", "Neo4j", "Web Search"],
  },
  prepare_retrieval: {
    agents: [],
    skills: ["Prepare bounded query variants and channel-scoped source requests"],
    tools: [],
  },
  elasticsearch: {
    agents: [],
    skills: ["Find exact and lexical matches in transcript passages"],
    tools: ["Elasticsearch"],
  },
  qdrant: {
    agents: [],
    skills: ["Find semantic matches with dense and sparse hybrid retrieval"],
    tools: ["Qdrant"],
  },
  neo4j: {
    agents: [],
    skills: ["Resolve entities and retrieve related video evidence"],
    tools: ["Neo4j", "Chat model"],
  },
  web_search: {
    agents: [],
    skills: ["Retrieve citable current information when the planner selects external search"],
    tools: ["Web search"],
  },
  fuse_evidence: {
    agents: [],
    skills: [
      "Apply weighted reciprocal rank fusion across transcript sources and planned query facets",
      "Rerank the fused transcript evidence",
    ],
    tools: ["YCS reciprocal rank fusion", "FlashRank"],
  },
  grade_documents: {
    agents: [],
    skills: ["Keep transcript passages relevant to the question"],
    tools: ["Document grader", "Chat model"],
  },
  rewrite_query: {
    agents: [],
    skills: ["Refine the search when evidence is insufficient"],
    tools: ["Chat model"],
  },
  generate: {
    agents: [],
    skills: ["Answer from transcript evidence or state evidence limits when it is unavailable"],
    tools: ["Chat model", "Web search when transcript evidence is unavailable or external search is selected"],
  },
  format_citations: {
    agents: [],
    skills: ["Attach source cards to the answer"],
    tools: [],
  },
  synthesize: {
    agents: [],
    skills: ["Combine transcript evidence across planned searches"],
    tools: ["Chat model"],
  },
  critic: {
    agents: ["research_critic"],
    skills: ["Assess answer support and confidence"],
    tools: ["Chat model"],
  },
} satisfies Record<string, AskAgenticNode["resources"]>;

const NODE_ARCHITECTURE = {
  plan_research: {
    reads: ["Current question", "Recent thread turns", "Selected channel scope"],
    writes: ["Resolved question", "Question intent", "Selected route", "Mode-budgeted search queries"],
    modelWork: "Resolve YCS follow-up context, classify intent, and plan the selected conversation, transcript, or external-search route.",
  },
  direct_answer: {
    reads: ["Question", "Recent thread turns"],
    writes: ["Conversational answer"],
    modelWork: "One chat completion; transcript retrieval is skipped for conversational turns.",
  },
  retrieve_evidence: {
    reads: ["Research plan", "Selected channel scope", "Retrieval retry state"],
    writes: ["Ranked transcript passages", "Source outcomes", "External citations when requested"],
    modelWork: "Run the four source branches in parallel, then fuse transcript rankings while keeping web citations in their own evidence channel.",
  },
  prepare_retrieval: {
    reads: ["Mode-specific query plan", "Channel scope", "Source breaker state"],
    writes: ["Prepared source-by-query requests"],
    modelWork: "Normalize and bound the query variants before source fan-out.",
  },
  elasticsearch: {
    reads: ["Prepared queries", "Channel scope"],
    writes: ["Lexically ranked transcript passages", "Elasticsearch outcome"],
    modelWork: "Search every planned query against the YCS transcript passage index.",
  },
  qdrant: {
    reads: ["Prepared queries", "Channel scope"],
    writes: ["Hybrid vector-ranked transcript passages", "Qdrant outcome"],
    modelWork: "Run dense and sparse hybrid retrieval for each planned query.",
  },
  neo4j: {
    reads: ["Prepared queries", "Channel scope"],
    writes: ["Entity-linked transcript passages", "Neo4j outcome"],
    modelWork: "Extract query entities and traverse the YCS video knowledge graph for each planned query.",
  },
  web_search: {
    reads: ["Question", "External-search route"],
    writes: ["External search outcome", "Source links"],
    modelWork: "Retrieve citable external material only when the planner selects external search.",
  },
  fuse_evidence: {
    reads: ["Per-source rankings", "Per-query rankings"],
    writes: ["Weighted RRF ranking", "Reranked transcript passages", "Retrieval statuses"],
    modelWork: "Fuse transcript source and query rankings with weighted RRF, then apply the YCS reranker. External web citations remain separate.",
  },
  grade_documents: {
    reads: ["Question", "Retrieved transcript passages"],
    writes: ["Relevant passages", "Evidence sufficiency"],
    modelWork: "Grade retrieved passages for direct relevance to the question.",
  },
  rewrite_query: {
    reads: ["Question", "Graded evidence", "Retry count"],
    writes: ["Refined retrieval question"],
    modelWork: "Rewrite once when the current evidence is insufficient.",
  },
  generate: {
    reads: ["Question", "Relevant transcript passages", "Recent thread turns", "External results when selected"],
    writes: ["Answer", "Confidence and support signals", "Evidence limitations when sources are unavailable"],
    modelWork: "Answer from transcript evidence, or use YCS's cautious evidence-limited response for missing evidence and explicit online searches.",
  },
  format_citations: {
    reads: ["Final answer", "Retrieved transcript passages"],
    writes: ["Deduplicated video and external source citations"],
    modelWork: "No LLM call; format source metadata for the answer.",
  },
  synthesize: {
    reads: ["Planned search queries", "Relevance-graded transcript passages"],
    writes: ["Combined transcript-grounded answer"],
    modelWork: "Combine relevant transcript evidence across the Deep search plan into one response.",
  },
  critic: {
    reads: ["Answer", "Relevance-graded transcript passages"],
    writes: ["Final support assessment", "Confidence score"],
    modelWork: "Check the answer's claims against the transcript evidence for every mode.",
  },
} satisfies Record<keyof typeof RESOURCES, AskAgenticNode["architecture"]>;

const NODE_DEFINITIONS: ReadonlyArray<{
  id: keyof typeof RESOURCES;
  label: string;
  description: string;
  group: AskAgenticNodeGroup;
  aliases: readonly string[];
}> = [
  {
    id: "plan_research",
    label: "Plan research",
    description: "Resolve YCS context, classify the question, and plan a mode-budgeted transcript or external-search route.",
    group: "shared",
    aliases: ["plan_research"],
  },
  {
    id: "direct_answer",
    label: "Answer directly",
    description: "Handle conversation turns without making unsupported claims about video transcripts.",
    group: "conversation",
    aliases: ["direct_answer"],
  },
  {
    id: "retrieve_evidence",
    label: "Retrieve video evidence",
    description: "Search the selected channel's transcript indexes and the optional external source in parallel.",
    group: "shared",
    aliases: ["retrieve_evidence", "prepare_retrieval", "elasticsearch", "qdrant", "neo4j", "web_search", "fuse_evidence"],
  },
  {
    id: "prepare_retrieval",
    label: "Prepare retrieval",
    description: "Normalize the mode-specific query variants and prepare channel-scoped source requests.",
    group: "shared",
    aliases: ["prepare_retrieval"],
  },
  {
    id: "elasticsearch",
    label: "Search full-text index",
    description: "Find exact and lexical matches in the selected channel's transcript passages.",
    group: "shared",
    aliases: ["elasticsearch"],
  },
  {
    id: "qdrant",
    label: "Search vector index",
    description: "Find semantically related transcript passages with dense and sparse hybrid retrieval.",
    group: "shared",
    aliases: ["qdrant"],
  },
  {
    id: "neo4j",
    label: "Search knowledge graph",
    description: "Find videos and transcript evidence connected to entities in the question.",
    group: "shared",
    aliases: ["neo4j"],
  },
  {
    id: "web_search",
    label: "Search configured sources",
    description: "Optionally retrieve citable outside information when the plan requests external search.",
    group: "shared",
    aliases: ["web_search"],
  },
  {
    id: "fuse_evidence",
    label: "Fuse evidence",
    description: "Combine source and query rankings with weighted reciprocal rank fusion, then rerank transcript evidence.",
    group: "shared",
    aliases: ["fuse_evidence"],
  },
  {
    id: "grade_documents",
    label: "Grade evidence",
    description: "Assess which transcript passages directly support the question before answer generation.",
    group: "shared",
    aliases: ["grade_documents"],
  },
  {
    id: "rewrite_query",
    label: "Rewrite the research plan",
    description:
      "Rewrite the search when grading finds insufficient evidence, then run one bounded retrieval retry.",
    group: "shared",
    aliases: ["rewrite_query"],
  },
  {
    id: "generate",
    label: "Generate an answer",
    description: "Answer from transcript evidence, or state evidence limits when it is unavailable or external search was requested.",
    group: "standard",
    aliases: ["generate", "fallback_answer"],
  },
  {
    id: "synthesize",
    label: "Synthesize research",
    description: "Combine relevant transcript evidence across the Deep mode search plan.",
    group: "deep",
    aliases: ["synthesize"],
  },
  {
    id: "critic",
    label: "Critique the answer",
    description: "Check the generated or synthesized answer against retrieved transcript evidence.",
    group: "shared",
    aliases: ["critic"],
  },
  {
    id: "format_citations",
    label: "Format citations",
    description:
      "Build deduplicated source cards that connect the answer to video transcripts or external sources.",
    group: "shared",
    aliases: ["format_citations"],
  },
];

const RETRIEVAL_SOURCE_LABELS: Readonly<Record<string, string>> = {
  qdrant_hybrid: "Qdrant hybrid search",
  neo4j_graph: "Neo4j graph search",
  elasticsearch: "Elasticsearch full-text search",
};

function selectedRoute(turn: AskTurn | null): AskRoute {
  if (!turn) return "";
  const route = turn.graph.route.toLowerCase();
  if (["conversation", "direct", "direct_answer"].includes(route) || turn.mode === "conversation") {
    return "conversation";
  }
  if (route === "external_search") return "external_search";
  if (route === "deep" || turn.mode === "deep") return "deep";
  if (["standard", "fast", "video"].includes(route) || ["standard", "fast"].includes(turn.mode)) {
    return "standard";
  }
  return "";
}

function routeLabel(turn: AskTurn | null, route: AskRoute): string {
  if (!turn) return "Awaiting a question";
  if (route === "conversation") return "Conversation · direct answer";
  if (route === "external_search") return "Online sources · external search";
  if (route === "deep") return "Deep · expanded transcript search";
  if (route === "standard") return `${turn.mode === "fast" ? "Fast" : "Standard"} · video evidence`;
  if (turn.graph.status === "running" && turn.graph.active_node === "plan_research") {
    return "Adaptive · planning the question";
  }
  if (turn.graph.status === "running") return "Adaptive · selecting a route";
  return "Adaptive · route not selected";
}

function nodeStatus(
  turn: AskTurn | null,
  nodeId: keyof typeof RESOURCES,
  aliases: readonly string[],
  group: AskAgenticNodeGroup,
  route: AskRoute,
): AskAgenticNodeStatus {
  const graph: AskTurn["graph"] = turn?.graph ?? {
    route: "",
    active_node: null,
    active_nodes: [],
    visited_nodes: [],
    retrieval_sources: [],
    retrieval_statuses: {},
    status: "idle" as const,
  };
  const active =
    aliases.includes(graph.active_node ?? "") ||
    aliases.some((id) => graph.active_nodes.includes(id));
  const visited = aliases.some((id) => graph.visited_nodes.includes(id));
  const lastVisited = graph.visited_nodes.at(-1);
  const arm = nodeId === "elasticsearch"
    ? "es"
    : nodeId === "qdrant"
      ? "qdrant"
      : nodeId === "neo4j"
        ? "neo4j"
        : nodeId === "web_search"
          ? "web_search"
          : null;
  const armStatus = arm ? graph.retrieval_statuses[arm] : undefined;

  if (active && graph.status === "running") return "active";
  if (route === "conversation" && nodeId !== "plan_research" && nodeId !== "direct_answer") {
    return "skipped";
  }
  if (arm === "web_search" && route && route !== "external_search") return "skipped";
  if (arm && arm !== "web_search" && route === "external_search") return "skipped";
  if (armStatus === "failed") return "failed";
  if (armStatus === "skipped" || armStatus === "not_requested") return "skipped";

  if (graph.status === "failed" && (active || (lastVisited !== undefined && aliases.includes(lastVisited)))) {
    return "failed";
  }
  if (graph.status === "cancelled" && lastVisited !== undefined && aliases.includes(lastVisited)) {
    return "cancelled";
  }
  if (visited) return "done";
  const routeGroup = route === "external_search" ? "standard" : route;
  if (group !== "shared" && routeGroup && group !== routeGroup) return "skipped";
  if (graph.status === "done") return "skipped";
  return "queued";
}

function graphStatus(turn: AskTurn | null): {
  state: AskAgenticNodeStatus;
  label: string;
} {
  if (turn?.error || turn?.graph.status === "failed") return { state: "failed", label: "Failed" };
  if (turn?.graph.status === "cancelled") return { state: "cancelled", label: "Cancelled" };
  if (turn?.streaming || turn?.graph.status === "running") return { state: "active", label: "Running" };
  if (turn?.graph.status === "done") return { state: "done", label: "Complete" };
  return { state: "queued", label: "Ready" };
}

function GraphStatusGlyph({ status }: { status: AskAgenticNodeStatus }) {
  if (status === "active") {
    return <CircleDot aria-hidden className="size-3 shrink-0 animate-pulse text-running-text" />;
  }
  if (status === "done") return <Check aria-hidden className="size-3 shrink-0 text-success-text" />;
  if (status === "failed") return <X aria-hidden className="size-3 shrink-0 text-destructive-text" />;
  if (status === "cancelled") return <Circle aria-hidden className="size-3 shrink-0 text-warning-text" />;
  return <Circle aria-hidden className="size-3 shrink-0 text-muted-foreground" />;
}

function activityForNode(nodeId: keyof typeof RESOURCES, turn: AskTurn | null): string | undefined {
  if (!turn) return undefined;
  if ((nodeId === "retrieve_evidence" || nodeId === "fuse_evidence") && turn.graph.retrieval_sources.length > 0) {
    return turn.graph.retrieval_sources
      .map((source) => RETRIEVAL_SOURCE_LABELS[source] ?? source)
      .join(" · ");
  }
  if (nodeId === "web_search") {
    const status = turn.graph.retrieval_statuses.web_search;
    if (status === "ok") return "External sources found";
    if (status === "empty") return "No citable sources found";
    if (status === "failed") return "External search failed";
    if (status === "skipped" || status === "not_requested") return "Not requested";
    return status === "pending" ? "External search queued" : undefined;
  }
  const retrievalStatus = turn.graph.retrieval_statuses[
    nodeId === "elasticsearch" ? "es" : nodeId
  ];
  if (["elasticsearch", "qdrant", "neo4j"].includes(nodeId)) {
    if (retrievalStatus === "ok") return "Transcript matches found";
    if (retrievalStatus === "empty") return "No transcript matches";
    if (retrievalStatus === "failed") return "Source failed";
    if (retrievalStatus === "skipped") return "Skipped by source breaker";
  }
  if (nodeId === "plan_research" && turn.deep?.planText) return turn.deep.planText;
  if (nodeId === "synthesize" && turn.deep?.banner) return turn.deep.banner;
  if (nodeId === "critic" && turn.confidence !== null) {
    return `Confidence ${(turn.confidence * 100).toFixed(0)}%`;
  }
  if (nodeId === "direct_answer" || nodeId === "generate") {
    return turn.stages.generate.action || undefined;
  }
  if (nodeId === "grade_documents") return turn.stages.grade.action || undefined;
  if (nodeId === "rewrite_query") return turn.stages.retrieve.action || undefined;
  if (nodeId === "critic") {
    if (turn.confidence !== null) return `Confidence ${(turn.confidence * 100).toFixed(0)}%`;
    return turn.stages.verify.action || undefined;
  }
  if (nodeId === "format_citations" && turn.citations.length) {
    return `${turn.citations.length} source${turn.citations.length === 1 ? "" : "s"} attached`;
  }
  return undefined;
}

function nodeViews(turn: AskTurn | null): AskAgenticNode[] {
  const route = selectedRoute(turn);
  return NODE_DEFINITIONS.map((definition) => ({
    id: definition.id,
    label: definition.label,
    description: definition.description,
    group: definition.group,
    status: nodeStatus(turn, definition.id, definition.aliases, definition.group, route),
    resources: RESOURCES[definition.id],
    architecture: NODE_ARCHITECTURE[definition.id],
    activity: activityForNode(definition.id, turn),
  }));
}

export function YcsAskAgenticGraph({
  turn,
  mode,
  onMode,
  onUsage,
}: {
  turn: AskTurn | null;
  mode: string;
  onMode: (mode: string) => void;
  onUsage: () => void;
}) {
  const [viewMode, setViewMode] = useState<ViewMode>("graph");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const nodes = nodeViews(turn);
  const selectedNode = nodes.find((node) => node.id === selectedId);
  const status = graphStatus(turn);
  const route = selectedRoute(turn);

  return (
    <>
      <section
        aria-label="Adaptive Agentic RAG graph"
        className="min-w-0 rounded-md border border-border bg-card p-3"
      >
        <header className="flex min-w-0 items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-sm font-medium">Adaptive Agentic RAG</h2>
            <p aria-live="polite" className="mt-1 text-xs text-muted-foreground">
              Route: {routeLabel(turn, route)}
            </p>
          </div>
          <span
            aria-live="polite"
            className="inline-flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground"
          >
            <GraphStatusGlyph status={status.state} />
            {status.label}
          </span>
        </header>

        <div className="mt-3 grid min-w-0 grid-cols-1 gap-2 sm:grid-cols-3">
          <label htmlFor="ycs-ask-mode" className="flex h-10 min-w-0 items-center gap-2 text-xs">
            <span className="shrink-0 font-medium">Effort</span>
            <select
              id="ycs-ask-mode"
              name="ycs-ask-mode"
              aria-label="Retrieval effort"
              value={mode}
              title={MODE_HINT[mode] ?? MODE_HINT[""]}
              onChange={(event) => onMode(event.target.value)}
              className="h-10 min-w-0 flex-1 rounded-sm border border-input bg-background px-1.5 text-xs text-foreground outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
            >
              {ASK_MODES.map((option) => (
                <option key={option.id || "auto"} value={option.id}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <ActionButton
            type="button"
            onClick={onUsage}
            className="h-10 w-full min-w-0 justify-center gap-1.5 px-2 text-xs whitespace-nowrap"
          >
            <Gauge aria-hidden data-icon="inline-start" />
            LLM usage
          </ActionButton>
          <fieldset className="m-0 flex w-full min-w-0 overflow-hidden rounded-sm border border-border bg-background p-0">
            <legend className="sr-only">YCS Ask graph shown as</legend>
            {VIEWS.map((view) => (
              <ActionButton
                key={view.id}
                type="button"
                aria-pressed={viewMode === view.id}
                onClick={() => setViewMode(view.id)}
                className="min-h-10 min-w-0 flex-1 justify-center rounded-none border-0 border-r border-r-border px-2.5 text-xs last:border-r-0"
              >
                {view.label}
              </ActionButton>
            ))}
          </fieldset>
        </div>

        <div className="mt-3 min-w-0 overflow-hidden rounded-sm border border-border bg-background">
          {viewMode === "graph" ? (
            <AskAgenticFlow nodes={nodes} onOpen={setSelectedId} />
          ) : (
            <div className="p-3">
              <AskAgenticNodeList nodes={nodes} onOpen={setSelectedId} />
            </div>
          )}
        </div>

        {turn ? (
          <footer className="mt-3 border-t border-border pt-3">
            <p className="break-words text-xs text-muted-foreground">
              Current turn: <span className="text-foreground">{turn.question}</span>
            </p>
          </footer>
        ) : null}
      </section>

      {selectedNode ? (
        <AskAgenticNodeSheet node={selectedNode} turn={turn} onClose={() => setSelectedId(null)} />
      ) : null}
    </>
  );
}
