"use client";

import { Gauge } from "lucide-react";
import dynamic from "next/dynamic";
import { useState } from "react";
import type {
  AgenticFlowConnection,
  AgenticFlowGroup,
  AgenticFlowPosition,
} from "../../components/agentic-flow";
import { AgenticNodeDetailsList, AgenticNodeList, AgenticStatusGlyph } from "../../components/agentic-parts";
import { ToggleGroup } from "../../components/toggle-group";
import type { AgenticNodeStatus, AgenticNodeView } from "../../domain/agentic-progress";
import { Markdown } from "@/shared/markdown";
import { type AskTurn, askRouteLabel } from "../ask";
import { ASK_MODES } from "../params";
import { AskSources } from "./ask-sources";
import { RagActionButton as Button } from "./rag-action-button";
import { SideSheet } from "./side-sheet";

const AgenticFlow = dynamic(
  () => import("../../components/agentic-flow").then((module) => module.AgenticFlow),
  {
    ssr: false,
    loading: () => (
      <p role="status" className="p-4 text-xs text-muted-foreground">
        Loading graph…
      </p>
    ),
  },
);

const VIEWS = [
  {
    id: "plan_research",
    label: "Plan research",
    description: "Choose a direct response or plan evidence-based research for the question.",
  },
  {
    id: "direct_answer",
    label: "Answer directly",
    description: "Respond to conversational questions without making unsupported book claims.",
  },
  {
    id: "retrieve_evidence",
    label: "Retrieve book evidence",
    description: "Retrieve evidence from the selected book's indexes and configured sources.",
  },
  {
    id: "prepare_retrieval",
    label: "Prepare retrieval",
    description: "Prepare retrieval requests from the research plan and the selected book's indexes.",
  },
  {
    id: "elasticsearch",
    label: "Search full-text index",
    description: "Find relevant passages in the book's full-text index.",
  },
  {
    id: "qdrant",
    label: "Search vector index",
    description: "Find semantically related book passages in the vector index.",
  },
  {
    id: "neo4j",
    label: "Search knowledge graph",
    description: "Find related concepts and relationships in the book's knowledge graph.",
  },
  {
    id: "web_search",
    label: "Search configured sources",
    description: "Optionally add outside evidence when the research plan requests it.",
  },
  {
    id: "fuse_evidence",
    label: "Fuse evidence",
    description: "Combine and rank evidence returned by the parallel retrieval sources.",
  },
  {
    id: "grade_documents",
    label: "Grade evidence",
    description: "Assess whether the retrieved evidence supports the question.",
  },
  {
    id: "rewrite_query",
    label: "Rewrite the research plan",
    description: "Refine the queries once when the evidence does not cover the question.",
  },
  {
    id: "generate",
    label: "Generate an answer",
    description: "Write a grounded answer from the selected evidence.",
  },
  {
    id: "synthesize",
    label: "Synthesize research",
    description: "Combine the planned sub-question findings into one grounded answer.",
  },
  {
    id: "critic",
    label: "Critique the answer",
    description: "Check that the answer is supported by the retrieved evidence.",
  },
  {
    id: "format_citations",
    label: "Format citations",
    description: "Attach source references to supported answer claims.",
  },
] as const;

type AskNodeId = (typeof VIEWS)[number]["id"];
type AskNodeStatus = "queued" | "active" | "done" | "failed" | "skipped";
type AskView = (typeof VIEWS)[number] & { status: AskNodeStatus; detail: string | null };
type ViewMode = "graph" | "list";

type AskNodeDetails = {
  reads: readonly string[];
  writes: readonly string[];
  llm: string;
  resources: AgenticNodeView["resources"];
};

const NO_RESOURCES: AskNodeDetails["resources"] = { agents: [], skills: [], tools: [] };
const ASK_PLANNER = { agents: ["BD Ask planner"], skills: ["ask_planner"], tools: [] };
const ASK_GRADER = { agents: ["BD Ask evidence grader"], skills: ["ask_grader"], tools: [] };
const ASK_ANSWERER = { agents: ["BD Ask answerer"], skills: ["ask_answerer"], tools: [] };
const ASK_CRITIC = { agents: ["BD Ask evidence critic"], skills: ["ask_critic"], tools: [] };
const BOOK_RETRIEVAL = {
  agents: ["Elasticsearch retrieval DeepAgent", "Qdrant retrieval DeepAgent", "Neo4j retrieval DeepAgent"],
  skills: [],
  tools: [
    "bd_search_elasticsearch",
    "bd_search_qdrant",
    "bd_search_neo4j",
    "Configured search tool",
    "Optional page-read tool",
  ],
};
const RETRIEVAL_NODE_ALIASES = [
  "retrieve_evidence",
  "prepare_retrieval",
  "elasticsearch",
  "qdrant",
  "neo4j",
  "web_search",
  "search_external",
  "fuse_evidence",
] as const;
const WEB_SEARCH_NODE_ALIASES = ["web_search", "search_external"] as const;
const RETRIEVAL_NODE_IDS: readonly AskNodeId[] = [
  "retrieve_evidence",
  "prepare_retrieval",
  "elasticsearch",
  "qdrant",
  "neo4j",
  "web_search",
  "fuse_evidence",
];

const NODE_DETAILS: Record<AskNodeId, AskNodeDetails> = {
  plan_research: {
    reads: ["Question", "Recent thread turns", "Optional suggested sub-questions"],
    writes: ["Intent", "Response effort", "Research plan", "Search queries"],
    llm: "Planner DeepAgent returns a validated response plan.",
    resources: ASK_PLANNER,
  },
  direct_answer: {
    reads: ["Question", "Recent thread turns"],
    writes: ["Conversation reply"],
    llm: "One configured chat-model call with a bounded retry and timeout.",
    resources: NO_RESOURCES,
  },
  retrieve_evidence: {
    reads: ["Question", "Research plan", "Book retrieval index manifests"],
    writes: ["Ranked book passages", "Evidence-source coverage"],
    llm: "The retrieval subgraph searches the book's full-text, vector and knowledge graph indexes.",
    resources: BOOK_RETRIEVAL,
  },
  prepare_retrieval: {
    reads: ["Question", "Research plan", "Book retrieval index manifests"],
    writes: ["Prepared full-text, vector, graph, and optional source requests"],
    llm: "No model call.",
    resources: NO_RESOURCES,
  },
  elasticsearch: {
    reads: ["Prepared full-text searches", "Book retrieval index manifests"],
    writes: ["Full-text passages"],
    llm: "The full-text retrieval agent searches the indexed book passages.",
    resources: {
      agents: ["Elasticsearch retrieval DeepAgent"],
      skills: [],
      tools: ["bd_search_elasticsearch"],
    },
  },
  qdrant: {
    reads: ["Prepared semantic searches", "Book retrieval index manifests"],
    writes: ["Semantically related book passages"],
    llm: "The vector retrieval agent searches the indexed book passages.",
    resources: {
      agents: ["Qdrant retrieval DeepAgent"],
      skills: [],
      tools: ["bd_search_qdrant"],
    },
  },
  neo4j: {
    reads: ["Prepared concept searches", "Book retrieval index manifests"],
    writes: ["Related concepts and relationships"],
    llm: "The knowledge graph retrieval agent searches indexed book relationships.",
    resources: {
      agents: ["Neo4j retrieval DeepAgent"],
      skills: [],
      tools: ["bd_search_neo4j"],
    },
  },
  web_search: {
    reads: ["Prepared outside-information query", "Configured external source"],
    writes: ["External evidence", "Source citations", "Search outcome"],
    llm: "No model call inside this step.",
    resources: { agents: [], skills: [], tools: ["Configured search tool", "Optional page-read tool"] },
  },
  fuse_evidence: {
    reads: ["Full-text passages", "Vector matches", "Knowledge graph results", "Optional outside evidence"],
    writes: ["Ranked passages", "Evidence-source coverage"],
    llm: "No model call.",
    resources: NO_RESOURCES,
  },
  grade_documents: {
    reads: ["Question", "Book and external evidence"],
    writes: ["Relevant evidence", "Coverage decision"],
    llm: "Evidence grader DeepAgent returns a validated relevance assessment.",
    resources: ASK_GRADER,
  },
  rewrite_query: {
    reads: ["Question", "Research plan", "Evidence coverage feedback"],
    writes: ["One bounded set of revised search queries"],
    llm: "The planner DeepAgent refines the search after weak evidence coverage.",
    resources: ASK_PLANNER,
  },
  generate: {
    reads: ["Question", "Recent thread turns", "Selected evidence"],
    writes: ["Grounded answer", "Evidence ids"],
    llm: "Answerer DeepAgent returns a validated answer and evidence references.",
    resources: ASK_ANSWERER,
  },
  synthesize: {
    reads: ["Question", "Research plan", "Sub-question findings", "Selected evidence"],
    writes: ["Synthesized answer", "Evidence ids"],
    llm: "Answerer DeepAgent synthesizes the planned findings into a validated answer.",
    resources: ASK_ANSWERER,
  },
  critic: {
    reads: ["Question", "Draft answer", "Referenced evidence"],
    writes: ["Claim support assessment", "Claim support confidence", "Fallback when unsupported"],
    llm: "Evidence critic DeepAgent returns a validated support assessment.",
    resources: ASK_CRITIC,
  },
  format_citations: {
    reads: ["Draft answer", "Selected evidence ids", "Evidence citations"],
    writes: ["Final answer with source references", "Citation records"],
    llm: "Deterministic formatting; no model call.",
    resources: NO_RESOURCES,
  },
};

const CONNECTIONS: readonly AgenticFlowConnection[] = [
  {
    source: "plan_research",
    target: "direct_answer",
    sourceHandle: "source-bottom-left",
  },
  { source: "plan_research", target: "retrieve_evidence", targetHandle: "target-top" },
  {
    source: "prepare_retrieval",
    target: "elasticsearch",
    sourceHandle: "source-bottom-left",
    targetHandle: "target-top-right",
  },
  {
    source: "prepare_retrieval",
    target: "qdrant",
    targetHandle: "target-top",
  },
  {
    source: "prepare_retrieval",
    target: "neo4j",
    sourceHandle: "source-bottom-right",
    targetHandle: "target-top-left",
  },
  {
    source: "prepare_retrieval",
    target: "web_search",
    sourceHandle: "source-right",
    targetHandle: "target-top-left",
  },
  {
    source: "elasticsearch",
    target: "fuse_evidence",
    sourceHandle: "source-bottom-right",
    targetHandle: "target-top-left",
  },
  {
    source: "qdrant",
    target: "fuse_evidence",
    targetHandle: "target-top",
  },
  {
    source: "neo4j",
    target: "fuse_evidence",
    sourceHandle: "source-bottom-left",
    targetHandle: "target-top-right",
  },
  {
    source: "web_search",
    target: "fuse_evidence",
    sourceHandle: "source-left",
    targetHandle: "target-right",
  },
  { source: "retrieve_evidence", target: "grade_documents", sourceHandle: "source-bottom" },
  {
    source: "grade_documents",
    target: "rewrite_query",
    sourceHandle: "source-left",
    targetHandle: "target-right",
  },
  { source: "grade_documents", target: "generate" },
  {
    source: "grade_documents",
    target: "synthesize",
    sourceHandle: "source-bottom-left",
  },
  {
    source: "rewrite_query",
    target: "retrieve_evidence",
    sourceHandle: "source-left",
    targetHandle: "target-left",
    feedback: true,
  },
  {
    source: "generate",
    target: "critic",
    sourceHandle: "source-bottom-left",
    targetHandle: "target-top-left",
  },
  {
    source: "synthesize",
    target: "critic",
    sourceHandle: "source-bottom-left",
    targetHandle: "target-top-right",
  },
  { source: "critic", target: "format_citations" },
];

const POSITIONS: Readonly<Record<string, AgenticFlowPosition>> = {
  plan_research: { x: 662, y: 0 },
  direct_answer: { x: 16, y: 150 },
  prepare_retrieval: { x: 662, y: 180 },
  elasticsearch: { x: 278, y: 325 },
  qdrant: { x: 523, y: 325 },
  neo4j: { x: 768, y: 325 },
  web_search: { x: 1013, y: 325 },
  fuse_evidence: { x: 662, y: 470 },
  grade_documents: { x: 662, y: 635 },
  rewrite_query: { x: 250, y: 780 },
  generate: { x: 662, y: 780 },
  synthesize: { x: 1074, y: 780 },
  critic: { x: 662, y: 925 },
  format_citations: { x: 662, y: 1070 },
};

const RETRIEVAL_GROUP = {
  id: "retrieve_evidence",
  label: "Retrieve book evidence",
  x: 262,
  y: 145,
  width: 1000,
  height: 475,
} as const;

const VIEW_MODES: readonly { id: ViewMode; label: string }[] = [
  { id: "graph", label: "Graph" },
  { id: "list", label: "List" },
];

const MODE_HINT: Record<string, string> = {
  "": "Choose a direct reply or book research, then select retrieval effort automatically.",
  fast: "One quick pass over the best book matches.",
  standard: "Search focused facets, check the evidence, then answer.",
  deep: "Research focused sub-questions, then synthesize the findings.",
};

const STATUS_LABEL: Record<AskNodeStatus, string> = {
  queued: "Waiting",
  active: "Running",
  done: "Done",
  failed: "Failed",
  skipped: "Not selected",
};

function flowStatus(status: AskNodeStatus): AgenticNodeStatus {
  if (status === "active") return "running";
  if (status === "done" || status === "failed") return status;
  return "pending";
}

function graphState(turn: AskTurn | null): AskTurn["graph"] {
  const graph = turn?.graph ?? {
    route: "",
    active_node: null,
    active_nodes: [],
    visited_nodes: [],
    retrieval_sources: [],
    status: "idle" as const,
  };
  return turn?.error && graph.status !== "failed" ? { ...graph, status: "failed" } : graph;
}

function stepStatus(graph: AskTurn["graph"], aliases: readonly string[], selected: boolean): AskNodeStatus {
  const hasVisited = aliases.some((node) => graph.visited_nodes.includes(node));
  const isActive =
    aliases.includes(graph.active_node ?? "") || aliases.some((node) => graph.active_nodes.includes(node));
  const lastVisited = graph.visited_nodes.at(-1);
  if (
    graph.status === "failed" &&
    (isActive || (lastVisited !== undefined && aliases.includes(lastVisited)))
  ) {
    return "failed";
  }
  if (isActive && graph.status === "running") return "active";
  if (hasVisited || (graph.status === "done" && selected)) return "done";
  return selected ? "queued" : "skipped";
}

function retrievalStatus(graph: AskTurn["graph"], selected: boolean): AskNodeStatus {
  if (!selected) return "skipped";
  const hasVisitedRetrievalNode = RETRIEVAL_NODE_ALIASES.some((node) => graph.visited_nodes.includes(node));
  const activeRetrievalNode =
    RETRIEVAL_NODE_ALIASES.some((node) => node === graph.active_node) ||
    RETRIEVAL_NODE_ALIASES.some((node) => graph.active_nodes.includes(node));
  if (activeRetrievalNode) return graph.status === "failed" ? "failed" : "active";
  if (graph.visited_nodes.includes("grade_documents")) return "done";
  if (graph.status === "failed" && hasVisitedRetrievalNode) return "failed";
  if (graph.status === "done") return "done";
  return hasVisitedRetrievalNode ? "active" : "queued";
}

function makeViews(turn: AskTurn | null): AskView[] {
  const graph = graphState(turn);
  const route = graph.route || turn?.mode || "";
  const routeKnown = Boolean(route);
  const isConversation = route === "conversation";
  const bookRoute = !isConversation;
  const webSearchVisited = graph.visited_nodes.some((node) =>
    WEB_SEARCH_NODE_ALIASES.some((alias) => alias === node),
  );
  const externalStatus = turn?.externalSearchStatus?.toLowerCase() ?? "";
  const webSearchNotRequested = externalStatus === "not_requested";
  const retrievalActive = RETRIEVAL_NODE_ALIASES.some(
    (node) => node === graph.active_node || graph.active_nodes.includes(node),
  );
  const webSearchPastDecision =
    (graph.visited_nodes.includes("grade_documents") && !retrievalActive) ||
    (isConversation && graph.visited_nodes.includes("direct_answer") && !webSearchVisited);
  const webSearchSkipped =
    !bookRoute ||
    (webSearchNotRequested && !webSearchVisited) ||
    ((graph.status === "done" || webSearchPastDecision) && !webSearchVisited);
  let webSearchNodeStatus: AskNodeStatus = webSearchSkipped
    ? "skipped"
    : stepStatus(graph, WEB_SEARCH_NODE_ALIASES, true);
  if (bookRoute && externalStatus === "unavailable") {
    webSearchNodeStatus = "failed";
  } else if (
    ["complete", "no_results", "invalid_query"].includes(externalStatus) &&
    webSearchNodeStatus === "queued"
  ) {
    webSearchNodeStatus = "done";
  }
  const rewriteVisited = graph.visited_nodes.includes("rewrite_query");
  const rewriteResolved =
    rewriteVisited || graph.visited_nodes.includes("generate") || graph.visited_nodes.includes("synthesize");
  const rewriteStatus =
    !bookRoute || ((graph.status === "done" || rewriteResolved) && !rewriteVisited)
      ? "skipped"
      : stepStatus(graph, ["rewrite_query"], true);

  const statusFor = (id: AskNodeId): AskNodeStatus => {
    if (id === "plan_research") return stepStatus(graph, [id], true);
    if (id === "direct_answer")
      return isConversation ? stepStatus(graph, [id], true) : routeKnown ? "skipped" : "queued";
    if (id === "retrieve_evidence") return retrievalStatus(graph, bookRoute);
    if (id === "web_search") return webSearchNodeStatus;
    if (RETRIEVAL_NODE_IDS.includes(id)) return stepStatus(graph, [id], bookRoute);
    if (id === "grade_documents") return stepStatus(graph, [id], bookRoute);
    if (id === "rewrite_query") return rewriteStatus;
    if (id === "generate")
      return !isConversation && route !== "deep"
        ? stepStatus(graph, [id], true)
        : routeKnown
          ? "skipped"
          : "queued";
    if (id === "synthesize")
      return route === "deep" ? stepStatus(graph, [id], true) : routeKnown ? "skipped" : "queued";
    if (id === "critic" || id === "format_citations") return stepStatus(graph, [id], bookRoute);
    return "queued";
  };

  return VIEWS.map((view) => {
    const status = statusFor(view.id);
    let detail: string | null = null;
    if (view.id === "plan_research") detail = turn?.deep?.planText || null;
    if (view.id === "retrieve_evidence") {
      detail =
        status === "active"
          ? "Running the retrieval sources."
          : status === "done"
            ? graph.retrieval_sources.length > 0
              ? `${graph.retrieval_sources.length} retrieval source${graph.retrieval_sources.length === 1 ? "" : "s"} returned evidence.`
              : "Retrieval completed without evidence from the book indexes."
            : status === "failed"
              ? "Book retrieval did not complete."
              : null;
    }
    if (view.id === "web_search") {
      detail =
        externalStatus === "not_requested"
          ? "No outside search was requested."
          : externalStatus === "complete"
            ? "External sources were added to the evidence set."
            : externalStatus === "no_results"
              ? "The search returned no usable sources."
              : externalStatus === "unavailable"
                ? "The configured search source could not be used."
                : externalStatus === "invalid_query"
                  ? "A search query could not be prepared."
                  : status === "skipped"
                    ? "Not used for this question."
                    : status === "active"
                      ? "Searching the configured external source."
                      : status === "failed"
                        ? "External search did not complete."
                        : status === "done"
                          ? "The source step completed."
                          : "Optional; used when the plan requests outside information.";
    }
    if (view.id === "prepare_retrieval" && status === "active") {
      detail = "Preparing full-text, vector, graph, and configured-source searches.";
    }
    if (view.id === "fuse_evidence" && status === "active") {
      detail = "Combining results from the retrieval sources.";
    }
    if (view.id === "grade_documents" && status === "active") detail = "Checking evidence coverage.";
    if (view.id === "rewrite_query" && status === "done")
      detail = "The search query was refined and retrieval ran again.";
    if (view.id === "rewrite_query" && status === "active")
      detail = "Refining the search after weak evidence coverage.";
    if (view.id === "critic" && turn?.confidence !== null && turn?.confidence !== undefined) {
      detail = `Claim support confidence: ${(turn.confidence * 100).toFixed(0)}%.`;
    }
    if (view.id === "format_citations" && turn?.citations.length) {
      detail = `${turn.citations.length} source${turn.citations.length === 1 ? "" : "s"} attached to the answer.`;
    }
    if (
      (view.id === "generate" || view.id === "synthesize" || view.id === "direct_answer") &&
      status === "active"
    ) {
      detail = "Writing the response.";
    }
    return { ...view, status, detail };
  });
}

function toNodeViews(steps: readonly AskView[]): AgenticNodeView[] {
  return steps.map((step) => ({
    id: step.id,
    label: step.label,
    status: flowStatus(step.status),
    statusLabel: STATUS_LABEL[step.status],
    kpi: STATUS_LABEL[step.status],
    liveLine: step.detail,
    resources: NODE_DETAILS[step.id].resources,
    progress: null,
  }));
}

function AskNodeSheet({ step, turn, onClose }: { step: AskView; turn: AskTurn | null; onClose: () => void }) {
  const details = NODE_DETAILS[step.id];
  return (
    <SideSheet
      title={step.label}
      subtitle={`LangGraph node · ${step.id}`}
      closeLabel={`Close ${step.label} details`}
      onClose={onClose}
    >
      <div className="flex flex-col gap-4">
        <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
          <AgenticStatusGlyph status={flowStatus(step.status)} />
          {STATUS_LABEL[step.status]}
        </span>
        <section>
          <h3 className="text-sm font-medium">What this step does</h3>
          <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{step.description}</p>
          {step.detail ? <p className="mt-2 break-words text-sm leading-relaxed">{step.detail}</p> : null}
        </section>
        <section className="grid gap-4 border-t border-border pt-4 sm:grid-cols-2">
          <div>
            <h3 className="text-sm font-medium">Reads</h3>
            <ul className="mt-1 flex list-disc flex-col gap-1 pl-5 text-xs leading-relaxed text-muted-foreground">
              {details.reads.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
          <div>
            <h3 className="text-sm font-medium">Writes</h3>
            <ul className="mt-1 flex list-disc flex-col gap-1 pl-5 text-xs leading-relaxed text-muted-foreground">
              {details.writes.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        </section>
        <section>
          <h3 className="text-sm font-medium">
            {RETRIEVAL_NODE_IDS.includes(step.id) ? "Retrieval resources" : "Agent resources"}
          </h3>
          <AgenticNodeDetailsList resources={details.resources} />
          <div className="mt-3">
            <h4 className="text-xs font-medium text-muted-foreground">Model work</h4>
            <p className="mt-1 text-xs leading-relaxed">{details.llm}</p>
          </div>
        </section>
        {step.id === "web_search" ? (
          <section className="rounded-sm border border-border bg-muted/30 p-3">
            <h3 className="text-sm font-medium">Optional source</h3>
            <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
              This source is used when it is configured and the research plan requests outside information.
            </p>
            <p className="mt-2 text-xs leading-relaxed text-muted-foreground">
              Its results join the other retrieval results before evidence is graded.
            </p>
          </section>
        ) : null}
        {step.id === "plan_research" && turn?.deep ? (
          <section>
            <h3 className="text-sm font-medium">Research plan</h3>
            {turn.deep.planText ? (
              <p className="mt-1 whitespace-pre-wrap text-sm text-muted-foreground">{turn.deep.planText}</p>
            ) : null}
            {turn.deep.cards.length ? (
              <ol className="mt-3 flex list-decimal flex-col gap-3 pl-5">
                {turn.deep.cards.map((card) => (
                  <li key={card.question} className="pl-1 text-sm">
                    <p>{card.question}</p>
                    {card.evidencePreview ? (
                      <div className="mt-1 text-xs leading-relaxed text-muted-foreground">
                        <p className="mb-1 font-medium">Retrieved evidence</p>
                        <Markdown text={card.evidencePreview} />
                      </div>
                    ) : null}
                  </li>
                ))}
              </ol>
            ) : null}
          </section>
        ) : null}
        {step.id === "format_citations" ? (
          <section>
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

export function BdAskAgenticGraph({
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
  const [selectedNode, setSelectedNode] = useState<AskNodeId | null>(null);
  const steps = makeViews(turn);
  const graph = graphState(turn);
  const route = graph.route || turn?.mode || "";
  const routeLabel = !turn
    ? "Awaiting a question"
    : !route
      ? "Adaptive · planning"
      : `${askRouteLabel(route, turn.mode)} · ${route === "conversation" ? "direct response" : "book evidence"}`;
  const flowNodes = toNodeViews(steps.filter((step) => step.id !== "retrieve_evidence"));
  const listNodes = toNodeViews(steps);
  const retrievalNodeStatus = retrievalStatus(graph, route !== "conversation");
  const retrievalGroup: AgenticFlowGroup = {
    ...RETRIEVAL_GROUP,
    status: flowStatus(retrievalNodeStatus),
    statusLabel: STATUS_LABEL[retrievalNodeStatus],
    onOpen: () => setSelectedNode("retrieve_evidence"),
  };
  const activeStep = steps.find((step) => step.id === selectedNode);
  const overallStatus = turn?.error ? "failed" : graph.status;
  const overallStatusLabel =
    overallStatus === "idle"
      ? "Ready"
      : overallStatus === "done"
        ? "Complete"
        : overallStatus === "failed"
          ? "Failed"
          : "Running";
  const overallFlowStatus: AgenticNodeStatus = overallStatus === "idle" ? "pending" : overallStatus;

  return (
    <section
      aria-label="Adaptive Agentic RAG graph"
      className="min-w-0 rounded-md border border-border bg-card p-3"
    >
      <header className="flex min-w-0 items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-sm font-medium">Adaptive Agentic RAG</h2>
          <p aria-live="polite" className="mt-1 text-xs text-muted-foreground">
            Route: {routeLabel}
          </p>
        </div>
        <span
          aria-live="polite"
          className="inline-flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground"
        >
          <AgenticStatusGlyph status={overallFlowStatus} />
          {overallStatusLabel}
        </span>
      </header>
      <div className="mt-3 grid min-w-0 grid-cols-1 gap-2 sm:grid-cols-3">
        <label htmlFor="bd-ask-mode" className="flex h-10 min-w-0 items-center gap-2 text-xs">
          <span className="shrink-0 font-medium">Effort</span>
          <select
            id="bd-ask-mode"
            name="bd-ask-mode"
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
        <Button
          type="button"
          onClick={onUsage}
          className="w-full min-w-0 justify-center gap-1.5 px-2 text-xs whitespace-nowrap"
        >
          <Gauge aria-hidden data-icon="inline-start" />
          LLM usage
        </Button>
        <div className="min-w-0">
          <ToggleGroup
            legend="BD Ask graph shown as"
            options={VIEW_MODES}
            value={viewMode}
            onChange={setViewMode}
            fullWidth
          />
        </div>
      </div>
      <div className="mt-3 min-w-0 overflow-hidden rounded-sm border border-border bg-background">
        {viewMode === "graph" ? (
          <AgenticFlow
            views={flowNodes}
            onOpenNode={(nodeId) => setSelectedNode(nodeId as AskNodeId)}
            ariaLabel="BD Ask LangGraph execution graph"
            connections={CONNECTIONS}
            positions={POSITIONS}
            groups={[retrievalGroup]}
            fitView
            fitViewOptions={{ padding: 0.08, maxZoom: 0.9 }}
            className="page-scrollable h-[min(100vh,1040px)] min-h-[800px]"
            preventScrolling={false}
          />
        ) : (
          <div className="p-3">
            <AgenticNodeList
              rows={listNodes}
              onOpen={(nodeId) => setSelectedNode(nodeId as AskNodeId)}
              label="BD Ask workflow nodes"
            />
          </div>
        )}
      </div>
      {turn ? (
        <footer className="border-t border-border px-3 py-3">
          <p className="m-0 break-words text-xs text-muted-foreground">Current turn: {turn.question}</p>
        </footer>
      ) : null}
      {activeStep ? (
        <AskNodeSheet step={activeStep} turn={turn} onClose={() => setSelectedNode(null)} />
      ) : null}
    </section>
  );
}
