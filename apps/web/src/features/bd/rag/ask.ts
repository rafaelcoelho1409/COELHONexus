/** Book Distiller — Ask stage domain: the SSE event reducer, the stage-pill state machine,
 * citation tokenisation, duration/usage formatting and the refresh-recovery helpers. Pure — no
 * React, no fetch; everything here is unit-testable in isolation. */

import { bookPagesHref } from "../params";
import type {
  AskCitation,
  AskEvent,
  AskThinkingState,
  AskUsage,
  HistoryRow,
  ThreadSummary,
} from "./entities";
import { ASK_FAILED_ANSWER_PREFIX, ASK_STAGES, THREAD_LABEL_MAX } from "./params";

export type AskStageId = "plan" | "retrieve" | "grade" | "generate" | "verify";
export type AskStageStatus = "queued" | "active" | "done" | "failed" | "skipped";
type AskStageView = { status: AskStageStatus; action: string };
type AskDeepCard = {
  question: string;
  status: "queued" | "done";
  supported: boolean | null;
  answer: string;
  evidencePreview: string;
  retrievalSources: string[];
};
export type AskDeep = {
  banner: string | null;
  planText: string;
  coverage: string | null;
  cards: AskDeepCard[];
};
export type UsageTotal = { calls: number; tokens_in: number; tokens_out: number };
export type AskGraphState = {
  route: string;
  active_node: string | null;
  active_nodes: string[];
  visited_nodes: string[];
  retrieval_sources: string[];
  status: "idle" | "running" | "done" | "failed";
};

function normalizeGraph(
  value:
    | {
        route?: string;
        active_node?: string | null;
        active_nodes?: string[];
        visited_nodes?: string[];
        retrieval_sources?: string[];
        status?: AskGraphState["status"];
      }
    | null
    | undefined,
  fallback: AskGraphState,
): AskGraphState {
  return {
    route: value?.route || fallback.route,
    active_node: value?.active_node === undefined ? fallback.active_node : value.active_node,
    active_nodes: value?.active_nodes ?? fallback.active_nodes,
    visited_nodes: [...new Set([...fallback.visited_nodes, ...(value?.visited_nodes ?? [])])],
    retrieval_sources: value?.retrieval_sources ?? fallback.retrieval_sources,
    status: value?.status ?? fallback.status,
  };
}

/** One conversation turn — the same shape whether it streams in live, hydrates from history or is
 * recovered mid-stream after a refresh. */
export type AskTurn = {
  question: string;
  mode: string;
  stages: Record<AskStageId, AskStageView>;
  deep: AskDeep | null;
  graph: AskGraphState;
  answer: string;
  citations: AskCitation[];
  usage: UsageTotal | null;
  durationMs: number | null;
  confidence: number | null;
  followups: string[];
  /** Postgres row id (from `_meta` or the history row) — Stop and Regenerate target it. */
  turnId: number | null;
  streaming: boolean;
  /** Restored from a refresh mid-run; keeps the Thinking accordion open and the poll loop alive. */
  recovered: boolean;
  stalled: boolean;
  error: string | null;
  createdAt: string;
  /** Whether the Thinking accordion renders at all (a bare legacy row with no state and no answer doesn't). */
  hasThinking: boolean;
  /** The book this turn searched. A thread never crosses book boundaries. */
  bookId: string | null;
  /** Live external-search outcome; history may not include it in older persisted graph snapshots. */
  externalSearchStatus: string | null;
  /** Identity for rendering: a live turn's own counter value, a saved turn's row id. */
  key: string;
};

let liveTurnCount = 0;

const STAGE_INDEX: Record<AskStageId, number> = (() => {
  const map = {} as Record<AskStageId, number>;
  for (const [i, stage] of ASK_STAGES.entries()) map[stage.id as AskStageId] = i;
  return map;
})();

const QUEUED: AskStageView = { status: "queued", action: "" };
const ACTIVE: AskStageView = { status: "active", action: "" };
const DONE: AskStageView = { status: "done", action: "" };
const FAILED: AskStageView = { status: "failed", action: "" };
const SKIPPED: AskStageView = { status: "skipped", action: "" };

function conversationStages(
  stages: Record<AskStageId, AskStageView>,
  externalSearchVisited = false,
): Record<AskStageId, AskStageView> {
  return {
    ...stages,
    retrieve: externalSearchVisited ? stages.retrieve : SKIPPED,
    grade: SKIPPED,
    verify: SKIPPED,
  };
}

function freshStages(): Record<AskStageId, AskStageView> {
  const stages = {} as Record<AskStageId, AskStageView>;
  for (const stage of ASK_STAGES) stages[stage.id as AskStageId] = QUEUED;
  return stages;
}

export function newLiveTurn(question: string, bookId: string | null = null): AskTurn {
  liveTurnCount += 1;
  return {
    key: `live-${liveTurnCount}`,
    bookId,
    externalSearchStatus: null,
    question,
    mode: "",
    stages: freshStages(),
    deep: null,
    graph: {
      route: "",
      active_node: "plan_research",
      active_nodes: ["plan_research"],
      visited_nodes: [],
      retrieval_sources: [],
      status: "running",
    },
    answer: "",
    citations: [],
    usage: null,
    durationMs: null,
    confidence: null,
    followups: [],
    turnId: null,
    streaming: true,
    recovered: false,
    stalled: false,
    error: null,
    createdAt: "",
    hasThinking: true,
  };
}

/** `active` promotes every earlier stage to `done`; later ones stay `queued` (the legacy markStage). */
function stageMark(
  stages: Record<AskStageId, AskStageView>,
  stage: AskStageId,
  state: AskStageStatus,
): Record<AskStageId, AskStageView> {
  const idx = STAGE_INDEX[stage];
  const next = {} as Record<AskStageId, AskStageView>;
  for (const [id, view] of Object.entries(stages) as [AskStageId, AskStageView][]) {
    if (state === "active" && STAGE_INDEX[id] < idx) next[id] = DONE;
    else if (id === stage) {
      next[id] =
        state === "active"
          ? ACTIVE
          : state === "done"
            ? DONE
            : state === "failed"
              ? FAILED
              : SKIPPED;
    } else next[id] = view;
  }
  return next;
}

function failActiveStage(stages: Record<AskStageId, AskStageView>): Record<AskStageId, AskStageView> {
  const next = {} as Record<AskStageId, AskStageView>;
  for (const [id, view] of Object.entries(stages) as [AskStageId, AskStageView][]) {
    next[id] = view.status === "active" ? FAILED : { ...view, action: "" };
  }
  return next;
}

function failAtStage(
  stages: Record<AskStageId, AskStageView>,
  failedStage: string,
): Record<AskStageId, AskStageView> {
  if (!(failedStage in STAGE_INDEX)) return failActiveStage(stages);
  const target = failedStage as AskStageId;
  const targetIndex = STAGE_INDEX[target];
  const next = {} as Record<AskStageId, AskStageView>;
  for (const id of Object.keys(stages) as AskStageId[]) {
    if (STAGE_INDEX[id] < targetIndex) next[id] = DONE;
    else if (id === target) next[id] = FAILED;
    else next[id] = SKIPPED;
  }
  return next;
}

/** Drops the stale action labels of every other stage (only the active one keeps its live verb). */
function withAction(
  stages: Record<AskStageId, AskStageView>,
  stage: AskStageId,
  action: string,
): Record<AskStageId, AskStageView> {
  const next = {} as Record<AskStageId, AskStageView>;
  for (const [id, view] of Object.entries(stages) as [AskStageId, AskStageView][]) {
    next[id] = id === stage ? { ...view, action } : { ...view, action: "" };
  }
  return next;
}

/* Keys match the exact node names emitted by the LangGraph backend. STAGE_MAP routes a node to its
 * stage pill; STAGE_ORDER (via STAGE_INDEX) advances prior pills to done when a later one activates. */
const STAGE_MAP: Partial<Record<string, AskStageId>> = {
  contextualize: "plan",
  classify_query: "plan",
  direct_answer: "generate",
  run_standard: "generate",
  plan_research: "plan",
  retrieve_evidence: "retrieve",
  prepare_retrieval: "retrieve",
  elasticsearch: "retrieve",
  qdrant: "retrieve",
  neo4j: "retrieve",
  web_search: "retrieve",
  fuse_evidence: "retrieve",
  search_external: "retrieve",
  synthesize: "generate",
  critic: "verify",
  retrieve: "retrieve",
  grade_documents: "grade",
  generate: "generate",
  check_hallucination: "verify",
  rewrite_query: "retrieve",
  format_citations: "verify",
};

const NODE_ACTION_TEXT: Partial<Record<string, string>> = {
  contextualize: "Resolving prior context",
  classify_query: "Classifying intent",
  retrieve: "Searching the book index",
  rewrite_query: "Refining query",
  grade_documents: "Grading documents",
  plan_research: "Choosing a response path",
  retrieve_evidence: "Researching sub-question",
  prepare_retrieval: "Preparing book searches",
  elasticsearch: "Searching Elasticsearch",
  qdrant: "Searching Qdrant",
  neo4j: "Searching Neo4j",
  web_search: "Searching the configured external source",
  fuse_evidence: "Combining book evidence",
  search_external: "Searching the configured external source",
  direct_answer: "Composing answer",
  run_standard: "Running standard pipeline",
  generate: "Writing answer",
  synthesize: "Synthesizing findings",
  check_hallucination: "Verifying grounding",
  format_citations: "Formatting citations",
  critic: "Assessing claim support",
};

function deepPlanBanner(count: number): string {
  return `Research plan — ${count} evidence question${count === 1 ? "" : "s"}`;
}

function deepConfidenceBanner(confidence: number): string {
  return `Claim support confidence ${(confidence * 100).toFixed(0)}%`;
}

function deepSynthBanner(): string {
  return "Synthesizing the final answer from retrieved evidence…";
}

function flipCard(
  cards: AskDeepCard[],
  question: string,
  evidencePreview: string,
  retrievalSources: string[],
  answer = "",
): AskDeepCard[] {
  return cards.map((card) =>
    card.question === question
      ? {
          ...card,
          status: "done" as const,
          answer: answer || card.answer,
          evidencePreview: evidencePreview || card.evidencePreview,
          retrievalSources: retrievalSources.length ? retrievalSources : card.retrievalSources,
        }
      : card,
  );
}

function withSubResult(
  turn: AskTurn,
  question: string,
  evidencePreview: string,
  retrievalSources: string[] = [],
  answer = "",
): AskTurn {
  if (!turn.deep || !question) return turn;
  if (!turn.deep.cards.some((card) => card.question === question)) return turn;
  return {
    ...turn,
    deep: {
      ...turn.deep,
      cards: flipCard(turn.deep.cards, question, evidencePreview, retrievalSources, answer),
    },
  };
}

function withSubAnswer(
  turn: AskTurn,
  question: string,
  answer: string,
  supported: boolean | null,
  evidencePreview: string,
  retrievalSources: string[],
): AskTurn {
  if (!turn.deep || !question) return turn;
  return {
    ...turn,
    deep: {
      ...turn.deep,
      cards: turn.deep.cards.map((card) =>
        card.question === question
          ? {
              ...card,
              answer,
              supported,
              evidencePreview: evidencePreview || card.evidencePreview,
              retrievalSources: retrievalSources.length
                ? retrievalSources
                : card.retrievalSources,
            }
          : card,
      ),
    },
  };
}

/** Fold one SSE node update into the turn. Mirrors the legacy applyUpdate order: stage pills first,
 * then mode, documents, generation, confidence, citations, then the Deep events. */
export function applyAskEvent(turn: AskTurn, event: AskEvent): AskTurn {
  if (event.node === "_meta") return { ...turn, turnId: event.turn_id ?? turn.turnId };
  if (event.node === "end") {
    const graph = normalizeGraph(event.graph, { ...turn.graph, active_node: null, status: "done" });
    const externalSearchVisited =
      graph.visited_nodes.includes("web_search") || graph.visited_nodes.includes("search_external");
    const failed = graph.status === "failed" || turn.error !== null;
    const stages = failed
      ? graph.route === "conversation"
        ? conversationStages(turn.stages, externalSearchVisited)
        : event.failure_stage
          ? failAtStage(turn.stages, event.failure_stage)
          : turn.stages
      : graph.route === "conversation"
        ? conversationStages(stageMark(turn.stages, "generate", "done"), externalSearchVisited)
        : stageMark(turn.stages, "verify", "done");
    return {
      ...turn,
      graph,
      streaming: false,
      stages,
      followups: (turn.deep?.cards ?? []).map((card) => card.question),
      durationMs: event.duration_ms ?? turn.durationMs,
      usage: event.usage?.total ?? turn.usage,
      externalSearchStatus: event.external_search_status ?? turn.externalSearchStatus,
    };
  }
  if (event.node === "error") {
    const graph = normalizeGraph(event.graph, { ...turn.graph, active_node: null, status: "failed" });
    return {
      ...turn,
      graph,
      stages:
        graph.route === "conversation"
          ? conversationStages(
              failActiveStage(turn.stages),
              graph.visited_nodes.includes("web_search") || graph.visited_nodes.includes("search_external"),
            )
          : failActiveStage(turn.stages),
      streaming: false,
      error: event.error ?? "stream error",
      externalSearchStatus: event.external_search_status ?? turn.externalSearchStatus,
    };
  }

  let graph = normalizeGraph(event.graph, {
    ...turn.graph,
    route:
      event.graph?.route ||
      (event.intent === "conversation" ? "conversation" : event.mode || turn.graph.route),
    active_node: event.node,
    active_nodes: event.graph?.active_nodes ?? [event.node],
    visited_nodes: turn.graph.visited_nodes.includes(event.node)
      ? turn.graph.visited_nodes
      : [...turn.graph.visited_nodes, event.node],
    status: "running" as const,
  });
  if (!graph.visited_nodes.includes(event.node)) {
    graph = { ...graph, visited_nodes: [...graph.visited_nodes, event.node] };
  }
  let next = { ...turn, graph };
  if (event.external_search_status != null) {
    next = { ...next, externalSearchStatus: event.external_search_status };
  }
  const mapped = STAGE_MAP[event.node];
  if (mapped) {
    next = {
      ...next,
      stages: withAction(
        stageMark(next.stages, mapped, "active"),
        mapped,
        NODE_ACTION_TEXT[event.node] ?? "",
      ),
    };
  }
  if (event.mode) next = { ...next, mode: event.mode };
  if (event.retrieval_sources) {
    next = { ...next, graph: { ...next.graph, retrieval_sources: [...event.retrieval_sources] } };
  }
  if (event.documents != null && event.document_count != null) {
    next = { ...next, stages: stageMark(next.stages, "retrieve", "done") };
  }
  if (event.generation) {
    next = { ...next, stages: stageMark(next.stages, "generate", "active"), answer: event.generation };
  }
  if (event.confidence_score != null) {
    next = {
      ...next,
      stages: stageMark(next.stages, "verify", "active"),
      confidence: event.confidence_score,
    };
    if (next.deep) {
      next = { ...next, deep: { ...next.deep, banner: deepConfidenceBanner(event.confidence_score) } };
    }
  }
  if (event.retrieval_coverage && next.deep) {
    next = {
      ...next,
      deep: { ...next.deep, coverage: event.retrieval_coverage },
    };
  }
  if (event.citations?.length) next = { ...next, citations: [...event.citations] };
  if (event.sub_questions?.length) {
    next = {
      ...next,
      deep: {
        banner: deepPlanBanner(event.sub_questions.length),
        planText: event.research_plan ?? "",
        coverage: null,
        cards: event.sub_questions.map((question) => ({
          question,
          status: "queued",
          supported: null,
          answer: "",
          evidencePreview: "",
          retrievalSources: [],
        })),
      },
    };
  }
  if (event.sub_results?.length) {
    for (const result of event.sub_results) {
      next = withSubResult(
        next,
        result.sub_question,
        result.evidence_preview ?? "",
        result.retrieval_sources,
        result.answer ?? "",
      );
    }
  } else if (event.latest_sub_question) {
    next = withSubResult(
      next,
      event.latest_sub_question,
      event.latest_sub_answer ?? event.latest_sub_answer_preview ?? "",
    );
  }
  if (event.sub_answers?.length) {
    for (const result of event.sub_answers) {
      next = withSubAnswer(
        next,
        result.sub_question,
        result.answer,
        result.supported ?? null,
        result.evidence_preview,
        result.retrieval_sources,
      );
    }
  }
  if (event.node === "synthesize" && next.deep) {
    next = { ...next, deep: { ...next.deep, banner: deepSynthBanner() } };
  }
  if (next.graph.route === "conversation") {
    next = {
      ...next,
      stages: conversationStages(
        next.stages,
        next.graph.visited_nodes.includes("web_search") ||
          next.graph.visited_nodes.includes("search_external"),
      ),
    };
  }
  return next;
}

/** Humanize a millisecond duration for the per-turn "Answered in …" badge. Buckets: <1s → "<1s",
 * <60s → "12.4s", <60m → "2m 14s", else "1h 03m". Empty on invalid input so the badge stays hidden. */
function formatDuration(ms: number | null | undefined): string {
  if (ms == null || !Number.isFinite(ms) || ms < 0) return "";
  if (ms < 1000) return "<1s";
  const s = ms / 1000;
  if (s < 60) return `${s.toFixed(1)}s`;
  const m = Math.floor(s / 60);
  const rs = Math.round(s - m * 60);
  if (m < 60) return `${m}m ${String(rs).padStart(2, "0")}s`;
  const h = Math.floor(m / 60);
  const rm = m - h * 60;
  return `${h}h ${String(rm).padStart(2, "0")}m`;
}

export function formatTurnDuration(ms: number | null | undefined): string {
  const text = formatDuration(ms);
  return text ? `in ${text}` : "";
}

function fmtTokens(n: number | null | undefined): string {
  return Number.isFinite(Number(n)) ? Number(n ?? 0).toLocaleString("en-US") : "0";
}

/** Per-turn usage chip: "1,234 in · 5,678 out", or "" when zero calls (the chip renders disabled then). */
export function usageLabel(usage: UsageTotal | null): string {
  if (!usage?.calls) return "";
  return `${fmtTokens(usage.tokens_in)} in · ${fmtTokens(usage.tokens_out)} out`;
}

/** "2h ago" relative timestamp from an ISO string; falls back to the raw string when parsing fails. */
function relTime(iso: string): string {
  if (!iso) return "";
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return iso;
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return `${Math.floor(s)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  if (s < 2592000) return `${Math.floor(s / 86400)}d ago`;
  return new Date(t).toISOString().slice(0, 10);
}

/** Friendly labels for the retriever arms; falls back to the raw value for any new arm. */
const ARM_LABEL: Record<string, string> = {
  qdrant_hybrid: "vector",
  neo4j_graph: "graph",
  elasticsearch: "full-text",
  elasticsearch_bm25: "full-text",
  external_search: "external search",
};

export function armLabel(source: string | null | undefined): string {
  if (!source) return "";
  return ARM_LABEL[source] ?? source;
}

/** Route text shared by the turn badge and the execution graph. */
export function askRouteLabel(route: string | null | undefined, mode = ""): string {
  const selected = route || mode;
  if (selected === "conversation") return "Conversation";
  if (selected === "fast") return "Fast";
  if (selected === "standard") return "Standard";
  if (selected === "deep") return "Deep";
  return "Adaptive · planning";
}

/** Book citation markers → `⟦CITE-N⟧`. Page markers resolve by page number; source/book markers
 * resolve by title with a substring fallback because generated text sometimes paraphrases. */
function citeTokens(text: string, citations: readonly AskCitation[]): string {
  if (!citations.length) return text;
  const index = new Map<string, number>();
  const pages = new Map<number, number>();
  citations.forEach((c, i) => {
    const title = c.title.trim().toLowerCase();
    if (title) index.set(title, i + 1);
    if (c.page != null && !pages.has(c.page)) pages.set(c.page, i + 1);
  });
  const byPage = text.replace(/\[Page:\s*(\d+)\]/gi, (match, raw: string) => {
    const n = pages.get(Number(raw));
    return n ? `⟦CITE-${n}⟧` : match;
  });
  return byPage.replace(/\[(?:Source|Book):\s*([^\]]+?)\]/gi, (match, raw: string) => {
    const key = raw.trim().toLowerCase();
    let n = index.get(key);
    if (!n) {
      for (const [k, i] of index) {
        if (k.includes(key) || key.includes(k)) {
          n = i;
          break;
        }
      }
    }
    return n ? `⟦CITE-${n}⟧` : match;
  });
}

/** 12-char id for a fresh thread candidate; the Postgres row appears with the first message. */
export function shortId(): string {
  const uuid = typeof crypto.randomUUID === "function" ? crypto.randomUUID() : `t-${Date.now()}-1`;
  return uuid.replaceAll("-", "").slice(0, 12);
}

/** The picker button's text for the current thread: its first question, trimmed; "New" while it has none (no saved turns). */
export function threadLabel(firstQuestion: string): string {
  const text = firstQuestion.trim().replace(/\s+/g, " ");
  if (!text) return "New";
  return text.length > THREAD_LABEL_MAX ? `${text.slice(0, THREAD_LABEL_MAX).trimEnd()}…` : text;
}

/** Why an answer failed, when the answer text is the server's error (the generate step reports a failed model call as the
 * answer itself); null for a real answer. */
export function failedAnswerReason(answer: string): string | null {
  const text = answer.trim();
  if (!text.startsWith(ASK_FAILED_ANSWER_PREFIX)) return null;
  return text.slice(ASK_FAILED_ANSWER_PREFIX.length).trim() || "The model gave no reason.";
}

/** The reason a turn failed — a stream error, or an answer that is really the server's error — or null. */
export function turnFailure(turn: Pick<AskTurn, "answer" | "error">): string | null {
  return turn.error ?? failedAnswerReason(turn.answer);
}

/** Picker row title: first question, or the placeholder when a thread somehow has none. */
export function threadPreview(firstQuestion: string): string {
  return firstQuestion ? firstQuestion.slice(0, 64) : "(no title)";
}

/** Picker row meta: "2 turns · 3h ago". */
export function threadRowMeta(row: Pick<ThreadSummary, "turn_count" | "last_seen">): string {
  const turns = `${row.turn_count} turn${row.turn_count === 1 ? "" : "s"}`;
  return `${turns} · ${relTime(row.last_seen)}`;
}

/** True when a persisted snapshot represents a mid-stream pipeline (no answer, some stage active). */
export function isTurnInProgress(state: AskThinkingState | null | undefined, answer: string): boolean {
  if (answer) return false;
  if (!state) return false;
  return Object.values(state.stages ?? {}).some((stage) => stage?.status === "active");
}

/** Cheap fingerprint of an in-progress snapshot for the stall detector: the backend's `_seq`
 * heartbeat, the answer length, stage statuses + actions and the per-sub-question statuses. */
export function snapshotKey(row: HistoryRow | null | undefined): string {
  if (!row) return "";
  const ts = row.thinking_state;
  const stages = ts?.stages ?? {};
  const stageKey = ASK_STAGES.map((s) => {
    const entry = stages[s.id];
    return `${s.id}:${entry?.status ?? ""}:${entry?.action ?? ""}`;
  }).join("|");
  const subKey = (ts?.deep?.sub_questions ?? []).map((q) => q.status).join(",");
  const graphKey = ts?.graph
    ? `${ts.graph.status}:${ts.graph.active_node ?? ""}:${ts.graph.visited_nodes.join(",")}:${ts.graph.route}`
    : "";
  return `seq:${ts?._seq ?? ""}|${row.answer.length}|${stageKey}|${subKey}|${graphKey}`;
}

export const STALLED_SUBTITLE = "Stalled — pipeline lost (likely backend restart)";

/** Stage pills for a history turn. No persisted state + an answer = all done (the legacy default);
 * a mid-stream snapshot keeps its active/queued pills as persisted. */
function stagesFromThinking(state: AskThinkingState | null | undefined): Record<AskStageId, AskStageView> {
  const stages = freshStages();
  if (!state) {
    for (const stage of ASK_STAGES) stages[stage.id as AskStageId] = DONE;
    return stages;
  }
  for (const stage of ASK_STAGES) {
    const entry = state.stages?.[stage.id];
    let view = QUEUED;
    if (entry?.status === "active") view = { status: "active", action: entry.action ?? "" };
    else if (entry?.status === "done") view = DONE;
    else if (entry?.status === "failed") view = FAILED;
    else if (entry?.status === "skipped") view = SKIPPED;
    stages[stage.id as AskStageId] = view;
  }
  return stages;
}

/** Build a turn from one history row (hydrate + recovery polls). */
export function turnFromHistory(row: HistoryRow): AskTurn {
  const ts = row.thinking_state;
  const deep = ts?.deep ?? null;
  const hasDeep = Boolean(deep?.sub_questions.length);
  const graph = normalizeGraph(ts?.graph, {
    route: hasDeep ? "deep" : row.mode,
    active_node: null,
    active_nodes: [],
    visited_nodes: [],
    retrieval_sources: [],
    status: row.answer ? "done" : isTurnInProgress(ts, row.answer) ? "running" : "idle",
  });
  const historicalStages = stagesFromThinking(ts);
  if (graph.visited_nodes.includes("plan_research") && historicalStages.plan.status === "queued") {
    historicalStages.plan = graph.active_node === "plan_research" ? ACTIVE : DONE;
  }
  return {
    question: row.question,
    mode: row.mode,
    stages:
      graph.route === "conversation"
        ? conversationStages(
            historicalStages,
            graph.visited_nodes.includes("web_search") || graph.visited_nodes.includes("search_external"),
          )
        : historicalStages,
    deep: hasDeep
      ? {
          banner:
            deep?.confidence_score != null
              ? deepConfidenceBanner(deep.confidence_score)
              : deepPlanBanner(deep?.sub_questions.length ?? 0),
          planText: deep?.research_plan ?? "",
          coverage: ts?.retrieval_coverage ?? null,
          cards: (deep?.sub_questions ?? []).map((sq) => ({
            question: sq.question,
            status: sq.status === "done" ? ("done" as const) : ("queued" as const),
            supported: sq.supported ?? null,
            answer: sq.answer ?? sq.answer_preview ?? "",
            evidencePreview: sq.evidence_preview ?? "",
            retrievalSources: sq.retrieval_sources ?? [],
          })),
        }
      : null,
    graph,
    answer: row.answer,
    citations: ts?.citations ?? [],
    usage: ts?.usage?.total ?? null,
    durationMs: ts?.duration_ms ?? null,
    confidence: deep?.confidence_score ?? null,
    followups: [],
    turnId: row.id ?? null,
    streaming: false,
    recovered: isTurnInProgress(ts, row.answer),
    stalled: false,
    error: null,
    createdAt: row.created_at,
    hasThinking: Boolean(row.answer) || Boolean(ts),
    bookId: ts?.book_id ?? null,
    externalSearchStatus: null,
    key: `row-${row.id ?? row.created_at}`,
  };
}

/** The status line under the composer (one line, aria-live). */
export type AskStatus = { text: string; tone: "" | "running" | "error" };

/** Derive the next status line from one SSE node update (mirrors the legacy applyUpdate writes). */
export function statusFromEvent(prev: AskStatus, event: AskEvent): AskStatus {
  // A failed answer stays "Failed" to the end of the run: the later nodes and `end` must not paint over it with "Done.".
  const failure = event.generation ? failedAnswerReason(event.generation) : null;
  if (failure) return { text: `Failed: ${failure}`, tone: "error" };
  if (prev.tone === "error" && event.node !== "error") return prev;
  if (event.node === "end") return { text: "Done.", tone: "" };
  if (event.node === "error") {
    return { text: `Failed: ${event.error || "Ask run failed."}`, tone: "error" };
  }
  if (event.external_search_status && event.external_search_status !== "not_requested") {
    const searchStatus: Record<string, string> = {
      complete: "External search found sources.",
      no_results: "External search returned no sources.",
      unavailable: "The configured external search source is unavailable.",
      invalid_query: "External search could not prepare a query.",
    };
    return {
      text: searchStatus[event.external_search_status] ?? "External search updated.",
      tone: "running",
    };
  }
  if (event.node === "web_search" || event.node === "search_external") {
    return { text: "Searching the configured external source.", tone: "running" };
  }
  if (event.node === "direct_answer") {
    return { text: "Preparing a direct conversation reply.", tone: "running" };
  }
  if (event.confidence_score != null) {
    return {
      text: `Claim support confidence: ${(event.confidence_score * 100).toFixed(0)}%`,
      tone: "running",
    };
  }
  if (event.documents != null && event.document_count != null) {
    return { text: `Retrieved ${event.document_count} document(s).`, tone: "running" };
  }
  if (event.mode) return { text: `Mode: ${event.mode}`, tone: "running" };
  return prev;
}

/** Shape an SSE-reader failure into one readable line — the reader throws `StreamHttpError` (duck-typed:
 * `status` + up to 500 chars of the response body) or a plain fetch error. */
export function streamErrorText(error: unknown): string {
  const candidate = error as { status?: unknown; body?: unknown; message?: unknown } | null;
  if (candidate && typeof candidate === "object" && typeof candidate.body === "string" && candidate.body) {
    try {
      const parsed = JSON.parse(candidate.body) as { detail?: unknown };
      if (typeof parsed.detail === "string") return parsed.detail;
      if (Array.isArray(parsed.detail)) {
        const lines = parsed.detail
          .map((item) =>
            typeof item === "object" && item && "msg" in item ? String((item as { msg: unknown }).msg) : "",
          )
          .filter(Boolean);
        if (lines.length) return lines.join("; ");
      }
    } catch {
      // not JSON — fall through to the message
    }
  }
  return typeof candidate?.message === "string" && candidate.message ? candidate.message : "request failed";
}

/** Hash prefix of a citation pill's link: `[2](#cite-2)` is how the answer's markdown carries pill 2. */
const CITE_HREF = /^#cite-(\d+)$/;

/** The answer with every resolvable book citation turned into a `[N](#cite-N)` source pill. */
export function citeMarkdown(text: string, citations: readonly AskCitation[]): string {
  return citeTokens(text, citations).replace(/⟦CITE-(\d+)⟧/g, "[$1](#cite-$1)");
}

/** The pill number carried by a link href, or null for any other link. */
export function citeNumber(href: string | undefined): number | null {
  const match = href ? CITE_HREF.exec(href) : null;
  return match?.[1] ? Number(match[1]) : null;
}

export function citationUrl(citation: AskCitation): string {
  if (citation.url) return citation.url;
  return citation.book_id && citation.page ? bookPagesHref(citation.book_id, citation.page) : "";
}

export function fmtInt(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}

export type UsageModelRow = {
  model: string;
  calls: number;
  tokens_in: number;
  tokens_out: number;
  reasoning_tokens: number;
};

/** Aggregate the per-node model counters into one row per runtime model id. */
export function usageModelRows(usage: AskUsage | null): UsageModelRow[] {
  const rows = new Map<string, UsageModelRow>();
  for (const node of Object.values(usage?.by_node ?? {})) {
    for (const [model, counts] of Object.entries(node.by_model)) {
      const row = rows.get(model) ?? {
        model,
        calls: 0,
        tokens_in: 0,
        tokens_out: 0,
        reasoning_tokens: 0,
      };
      row.calls += counts.calls;
      row.tokens_in += counts.tokens_in;
      row.tokens_out += counts.tokens_out;
      row.reasoning_tokens += counts.reasoning_tokens;
      rows.set(model, row);
    }
  }
  return [...rows.values()].sort((a, b) => b.tokens_in + b.tokens_out - (a.tokens_in + a.tokens_out));
}

/** "Thought for 14s" once a turn is done, "Thinking" while it runs. */
export function thinkingLabel(turn: Pick<AskTurn, "streaming" | "recovered" | "durationMs">): string {
  if (turn.streaming || turn.recovered) return "Thinking";
  const took = formatDuration(turn.durationMs);
  return took ? `Thought for ${took}` : "Thinking trace";
}

/** The turn whose sources the rail shows by default: the latest one that has any and did not fail (a failed turn has no
 * answer for them to back). */
export function lastSourcedTurn(
  turns: readonly Pick<AskTurn, "citations" | "answer" | "error">[],
): number | null {
  for (let i = turns.length - 1; i >= 0; i--) {
    const turn = turns[i];
    if (turn?.citations.length && !turnFailure(turn)) return i;
  }
  return null;
}
