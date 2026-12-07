/** YouTube Content Search — Ask stage domain: the SSE event reducer, the stage-pill state machine,
 * citation tokenisation, duration/scope/usage formatting and the refresh-recovery helpers. Pure — no
 * React, no fetch; everything here is unit-testable in isolation. */

import type { AskCitation, AskEvent, AskThinkingState, HistoryRow, ThreadSummary } from "./entities";
import { ASK_FAILED_ANSWER_PREFIX, ASK_STAGES, THREAD_LABEL_MAX } from "./params";

export type AskStageId = "retrieve" | "grade" | "generate" | "verify";
export type AskStageStatus = "queued" | "active" | "done" | "failed" | "skipped" | "cancelled";
type AskStageView = { status: AskStageStatus; action: string };
type AskDeepCard = {
  question: string;
  status: "queued" | "done" | "failed" | "deadline" | "empty" | "cancelled";
  answer: string;
  grounded: boolean;
  resultKind: "answer" | "evidence";
  citations: AskCitation[];
  retrievalSources: string[];
};
export type AskDeep = {
  banner: string | null;
  planText: string;
  queries?: string[];
  cards: AskDeepCard[];
};
export type UsageTotal = { calls: number; tokens_in: number; tokens_out: number };
export type AskGraphState = {
  route: string;
  active_node: string | null;
  active_nodes: string[];
  visited_nodes: string[];
  retrieval_sources: string[];
  retrieval_statuses: Record<string, string>;
  status: "idle" | "running" | "done" | "failed" | "cancelled";
};

function normalizeGraph(
  value:
    | {
        route?: string;
        active_node?: string | null;
        active_nodes?: string[];
        visited_nodes?: string[];
        retrieval_sources?: string[];
        retrieval_statuses?: Record<string, string>;
        status?: AskGraphState["status"];
      }
    | null
    | undefined,
  fallback: AskGraphState,
): AskGraphState {
  return {
    route: value?.route ?? fallback.route,
    active_node: value?.active_node === undefined ? fallback.active_node : value.active_node,
    active_nodes: value?.active_nodes ?? fallback.active_nodes,
    visited_nodes: value?.visited_nodes ?? fallback.visited_nodes,
    retrieval_sources: value?.retrieval_sources ?? fallback.retrieval_sources,
    retrieval_statuses: value?.retrieval_statuses ?? fallback.retrieval_statuses,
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
  /** The channels this turn searched (empty = all); null when the history row does not say. A thread's first turn fixes the
   * scope of all its turns. */
  channelIds: string[] | null;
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
const CANCELLED: AskStageView = { status: "cancelled", action: "" };
type StageMarkState = Exclude<AskStageStatus, "queued">;
const STAGE_VIEW: Record<StageMarkState, AskStageView> = {
  active: ACTIVE,
  done: DONE,
  failed: FAILED,
  skipped: SKIPPED,
  cancelled: CANCELLED,
};

function freshStages(): Record<AskStageId, AskStageView> {
  const stages = {} as Record<AskStageId, AskStageView>;
  for (const stage of ASK_STAGES) stages[stage.id as AskStageId] = QUEUED;
  return stages;
}

export function newLiveTurn(question: string, channelIds: string[] | null = null): AskTurn {
  liveTurnCount += 1;
  return {
    key: `live-${liveTurnCount}`,
    channelIds,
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
      retrieval_statuses: {},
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

/** `active` promotes earlier non-terminal stages to `done`; later ones stay queued. */
function stageMark(
  stages: Record<AskStageId, AskStageView>,
  stage: AskStageId,
  state: StageMarkState,
): Record<AskStageId, AskStageView> {
  const idx = STAGE_INDEX[stage];
  const next = {} as Record<AskStageId, AskStageView>;
  for (const [id, view] of Object.entries(stages) as [AskStageId, AskStageView][]) {
    if (state === "active" && STAGE_INDEX[id] < idx) {
      next[id] = ["failed", "skipped", "cancelled"].includes(view.status) ? view : DONE;
    } else if (id === stage) {
      next[id] = STAGE_VIEW[state];
    } else next[id] = view;
  }
  return next;
}

function failActiveStage(
  stages: Record<AskStageId, AskStageView>,
): Record<AskStageId, AskStageView> {
  const next = {} as Record<AskStageId, AskStageView>;
  for (const [id, view] of Object.entries(stages) as [AskStageId, AskStageView][]) {
    next[id] = view.status === "active" ? FAILED : { ...view, action: "" };
  }
  return next;
}

function cancelActiveStage(
  stages: Record<AskStageId, AskStageView>,
): Record<AskStageId, AskStageView> {
  const next = {} as Record<AskStageId, AskStageView>;
  for (const [id, view] of Object.entries(stages) as [AskStageId, AskStageView][]) {
    next[id] = view.status === "active" ? CANCELLED : { ...view, action: "" };
  }
  return next;
}

function stagesForRoute(
  stages: Record<AskStageId, AskStageView>,
  route: string,
): Record<AskStageId, AskStageView> {
  if (route === "conversation") {
    return { ...stages, retrieve: SKIPPED, grade: SKIPPED, verify: SKIPPED };
  }
  if (route === "external_search") {
    return { ...stages, grade: SKIPPED, verify: SKIPPED };
  }
  return stages;
}

function completedStages(
  stages: Record<AskStageId, AskStageView>,
  route: string,
): Record<AskStageId, AskStageView> {
  if (route === "conversation") {
    return stagesForRoute(stageMark(stages, "generate", "done"), route);
  }
  if (route === "external_search") {
    return stagesForRoute(stageMark(stages, "generate", "done"), route);
  }
  return stageMark(stages, "verify", "done");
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
  prepare: "retrieve",
  contextualize: "retrieve",
  classify_query: "retrieve",
  direct_answer: "generate",
  run_standard: "generate",
  fallback_answer: "generate",
  plan_research: "retrieve",
  retrieve_evidence: "retrieve",
  prepare_retrieval: "retrieve",
  elasticsearch: "retrieve",
  qdrant: "retrieve",
  neo4j: "retrieve",
  fuse_evidence: "retrieve",
  run_subagents: "retrieve",
  run_subagent: "retrieve",
  synthesize: "generate",
  critic: "verify",
  retrieve: "retrieve",
  grade_documents: "grade",
  generate: "generate",
  check_hallucination: "verify",
  corroborate: "verify",
  rewrite_query: "retrieve",
  web_search: "retrieve",
  format_citations: "verify",
};

const NODE_ACTION_TEXT: Partial<Record<string, string>> = {
  prepare: "Preparing question and route",
  contextualize: "Resolving prior context",
  classify_query: "Classifying intent",
  retrieve: "Searching transcripts",
  retrieve_evidence: "Retrieving transcript evidence",
  prepare_retrieval: "Preparing transcript searches",
  elasticsearch: "Searching Elasticsearch",
  qdrant: "Searching Qdrant",
  neo4j: "Searching Neo4j",
  fuse_evidence: "Combining transcript evidence",
  rewrite_query: "Refining query",
  grade_documents: "Grading documents",
  plan_research: "Planning transcript searches",
  web_search: "Searching online sources",
  run_subagents: "Researching sub-questions",
  run_subagent: "Researching sub-question",
  direct_answer: "Composing answer",
  run_standard: "Running standard pipeline",
  fallback_answer: "Preparing a fallback answer",
  generate: "Writing answer",
  synthesize: "Synthesizing transcript evidence",
  check_hallucination: "Verifying grounding",
  corroborate: "Checking external support",
  format_citations: "Formatting citations",
  critic: "Assessing confidence",
};

function deepPlanBanner(count: number): string {
  return `Search plan — ${count} additional facet${count === 1 ? "" : "s"}`;
}

function deepConfidenceBanner(confidence: number): string {
  return `Critic confidence ${(confidence * 100).toFixed(0)}%`;
}

function deepSynthBanner(): string {
  return "Synthesizing transcript evidence…";
}

function flipCard(
  cards: AskDeepCard[],
  question: string,
  answer: string,
  errorKind: string | null = null,
  citations: AskCitation[] = [],
  retrievalSources: string[] = [],
  grounded?: boolean,
  resultKind?: "answer" | "evidence",
): AskDeepCard[] {
  return cards.map((card) =>
    card.question === question
      ? {
          ...card,
          status:
            errorKind === "cancelled"
              ? "cancelled"
              : errorKind === "deadline"
                ? "deadline"
                : errorKind === "no_docs"
                  ? "empty"
                  : errorKind
                    ? "failed"
                    : "done",
          answer,
          grounded: grounded ?? card.grounded,
          resultKind: resultKind ?? card.resultKind,
          citations: citations.length ? citations : card.citations,
          retrievalSources: retrievalSources.length ? retrievalSources : card.retrievalSources,
        }
      : card,
  );
}

function withSubResult(
  turn: AskTurn,
  question: string,
  answer: string,
  errorKind: string | null = null,
  citations: AskCitation[] = [],
  retrievalSources: string[] = [],
  grounded?: boolean,
  resultKind?: "answer" | "evidence",
): AskTurn {
  if (!turn.deep || !question) return turn;
  if (!turn.deep.cards.some((card) => card.question === question)) return turn;
  return {
    ...turn,
    deep: {
      ...turn.deep,
      cards: flipCard(
        turn.deep.cards,
        question,
        answer,
        errorKind,
        citations,
        retrievalSources,
        grounded,
        resultKind,
      ),
    },
  };
}

/** Fold one SSE node update into the turn. Mirrors the legacy applyUpdate order: stage pills first,
 * then mode, documents, generation, confidence, citations, then the Deep events. */
export function applyAskEvent(turn: AskTurn, event: AskEvent): AskTurn {
  if (event.node === "_meta") return { ...turn, turnId: event.turn_id ?? turn.turnId };
  if (event.node === "end") {
    const cancelled = event.status === "cancelled" || event.graph?.status === "cancelled";
    const failed =
      !cancelled &&
      (["stalled", "deadline", "failed", "error"].includes(event.status ?? "") ||
        event.graph?.status === "failed" ||
        (event.error !== null && event.error !== undefined) ||
        turn.error !== null);
    const graphStatus: AskGraphState["status"] = cancelled
      ? "cancelled"
      : failed
        ? "failed"
        : "done";
    const graph = {
      ...normalizeGraph(event.graph, { ...turn.graph, active_node: null, status: graphStatus }),
      active_node: null,
      active_nodes: [],
      status: graphStatus,
    };
    const stages = failed
      ? stagesForRoute(failActiveStage(turn.stages), graph.route)
      : cancelled
        ? stagesForRoute(cancelActiveStage(turn.stages), graph.route)
        : completedStages(turn.stages, graph.route);
    return {
      ...turn,
      graph,
      streaming: false,
      stages,
      followups: turn.deep?.cards.length
        ? turn.deep.cards.map((card) => card.question)
        : (turn.deep?.queries ?? []),
      durationMs: event.duration_ms ?? turn.durationMs,
      usage: event.usage?.total ?? turn.usage,
      stalled: turn.stalled || event.status === "stalled" || event.status === "deadline",
      error:
        turn.error ??
        event.error ??
        (failed
          ? `YCS Ask ${event.status === "complete" ? "workflow failed" : (event.status ?? "failed")}.`
          : null),
    };
  }
  if (event.node === "error") {
    const graph = {
      ...normalizeGraph(event.graph, {
        ...turn.graph,
        active_node: null,
        active_nodes: [],
        status: "failed",
      }),
      active_node: null,
      active_nodes: [],
      status: "failed" as const,
    };
    return {
      ...turn,
      graph,
      stages: stagesForRoute(failActiveStage(turn.stages), graph.route),
      streaming: false,
      error: event.error ?? "stream error",
    };
  }

  const graph = normalizeGraph(event.graph, {
    ...turn.graph,
    route:
      event.intent === "conversation"
        ? "conversation"
        : event.mode === "deep"
          ? "deep"
          : event.mode
            ? "standard"
            : turn.graph.route,
    active_node:
      event.node_status === "done" || event.node_status === "failed" ? null : event.node,
    active_nodes:
      event.node_status === "done" || event.node_status === "failed" ? [] : [event.node],
    visited_nodes: turn.graph.visited_nodes.includes(event.node)
      ? turn.graph.visited_nodes
      : [...turn.graph.visited_nodes, event.node],
    status: "running" as const,
  });
  let next = { ...turn, graph };
  const mapped = STAGE_MAP[event.node];
  if (mapped) {
    if (event.node_status !== "done") {
      next = {
        ...next,
        stages: withAction(
          stageMark(next.stages, mapped, "active"),
          mapped,
          NODE_ACTION_TEXT[event.node] ?? "",
        ),
      };
    }
  }
  next = { ...next, stages: stagesForRoute(next.stages, graph.route) };
  if (event.mode) next = { ...next, mode: event.mode };
  if (event.retrieval_sources) {
    next = { ...next, graph: { ...next.graph, retrieval_sources: [...event.retrieval_sources] } };
  }
  if (event.retrieval_statuses) {
    next = {
      ...next,
      graph: {
        ...next.graph,
        retrieval_statuses: { ...event.retrieval_statuses },
      },
    };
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
  if (event.citations?.length) next = { ...next, citations: [...event.citations] };
  if (event.sub_questions?.length) {
    next = {
      ...next,
      deep: {
        banner: deepPlanBanner(event.sub_questions.length),
        planText: event.research_plan ?? "",
        queries: [...event.sub_questions],
        cards: [],
      },
    };
  }
  if (
    (event.node === "run_subagents" ||
      event.node === "run_subagent" ||
      Boolean(event.sub_results?.length) ||
      Boolean(event.latest_sub_question)) &&
    next.deep &&
    next.deep.cards.length === 0
  ) {
    next = {
      ...next,
      deep: {
        ...next.deep,
        cards: (next.deep.queries ?? []).map((question) => ({
          question,
          status: "queued",
          answer: "",
          grounded: false,
          resultKind: "answer",
          citations: [],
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
        result.answer,
        result.error_kind,
        result.citations,
        result.retrieval_sources,
        result.grounded,
        result.result_kind ?? undefined,
      );
    }
  } else if (event.latest_sub_question) {
    next = withSubResult(
      next,
      event.latest_sub_question,
      event.latest_sub_answer ?? event.latest_sub_answer_preview ?? "",
      event.latest_sub_error_kind,
    );
  }
  if (event.node === "synthesize" && next.deep) {
    next = { ...next, deep: { ...next.deep, banner: deepSynthBanner() } };
  }
  return next;
}

/** Humanize a millisecond duration for the per-turn "Answered in …" badge. Buckets: <1s → "<1s",
 * <60s → "12.4s", <60m → "2m 14s", else "1h 03m". Empty on invalid input so the badge stays hidden. */
export function formatDuration(ms: number | null | undefined): string {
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
  qdrant: "vector",
  qdrant_hybrid: "vector",
  neo4j: "graph",
  neo4j_graph: "graph",
  elasticsearch: "full-text",
  web_search: "web",
};

export function armLabel(source: string | null | undefined): string {
  if (!source) return "";
  return ARM_LABEL[source] ?? source;
}

/** `[Video: title]` / `[Source: title]` → `⟦CITE-N⟧`, title-aware with a substring fallback because LLMs sometimes
 * paraphrase. The Unicode brackets have no markdown semantics, so they pass a markdown renderer
 * verbatim — unlike the old `__CITE_N__` placeholder, which CommonMark rewrote into bold. */
function citeTokens(text: string, citations: readonly AskCitation[]): string {
  if (!citations.length) return text;
  const index = new Map<string, number>();
  citations.forEach((c, i) => {
    const title = c.title.trim().toLowerCase();
    if (title) index.set(title, i + 1);
  });
  return text.replace(/\[(?:Video|Source):\s*([^\]]+?)\]/gi, (match, raw: string) => {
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

/** Scope trigger label: "All channels" / one name / up to two names / "first +N more". */
export function scopeLabel(
  selected: readonly string[],
  nameFor: (id: string) => string,
  loaded: boolean,
): string {
  const n = selected.length;
  if (n === 0) return "All channels";
  if (!loaded) return n === 1 ? "Loading channel…" : `${n} channels (loading…)`;
  const first = selected[0];
  if (n === 1 && first) return nameFor(first);
  const names = selected.map(nameFor);
  const head = names[0] ?? "";
  return n <= 2 ? names.join(", ") : `${head} +${n - 1} more`;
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
    stages[stage.id as AskStageId] =
      entry?.status === "active"
        ? { status: "active", action: entry.action ?? "" }
        : entry?.status === "done"
          ? DONE
          : entry?.status === "failed"
            ? FAILED
            : entry?.status === "skipped"
              ? SKIPPED
              : entry?.status === "cancelled"
                ? CANCELLED
                : QUEUED;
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
    retrieval_statuses: {},
    status: row.answer ? "done" : isTurnInProgress(ts, row.answer) ? "running" : "idle",
  });
  return {
    question: row.question,
    mode: row.mode,
    stages: stagesFromThinking(ts),
    deep: hasDeep
      ? {
          banner:
            deep?.confidence_score != null
              ? deepConfidenceBanner(deep.confidence_score)
              : deepPlanBanner(deep?.sub_questions.length ?? 0),
          planText: deep?.research_plan ?? "",
          queries: (deep?.sub_questions ?? []).map((sq) => sq.question),
          cards: (deep?.sub_questions ?? []).map((sq) => {
            const missingTerminalResult =
              sq.status === "queued" &&
              graph.status !== "running" &&
              graph.status !== "idle";
            const status =
              sq.status === "cancelled" || sq.error_kind === "cancelled" ||
              (missingTerminalResult && graph.status === "cancelled")
                ? "cancelled"
                : sq.status === "deadline" || sq.error_kind === "deadline"
                  ? "deadline"
                  : sq.status === "empty" || sq.error_kind === "no_docs"
                    ? "empty"
                    : sq.status === "failed" || Boolean(sq.error_kind) || missingTerminalResult
                      ? "failed"
                      : sq.status === "done"
                        ? "done"
                        : "queued";
            return {
              question: sq.question,
              status,
              answer:
                sq.answer ??
                sq.answer_preview ??
                (missingTerminalResult
                  ? "No per-question retrieval result was recorded for this completed run."
                  : ""),
              grounded: sq.grounded ?? false,
              resultKind:
                sq.result_kind ??
                (sq.citations?.length && !sq.grounded ? "evidence" : "answer"),
              citations: sq.citations ?? [],
              retrievalSources: sq.retrieval_sources ?? [],
            };
          }),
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
    channelIds: ts?.channel_ids ?? null,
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
  if (event.node === "error") return { text: "Stream error", tone: "error" };
  if (event.confidence_score != null) {
    return { text: `Confidence: ${(event.confidence_score * 100).toFixed(0)}%`, tone: "running" };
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

/** The answer with every resolvable `[Video: title]` turned into a `[N](#cite-N)` link the renderer shows as a pill. */
export function citeMarkdown(text: string, citations: readonly AskCitation[]): string {
  return citeTokens(text, citations).replace(/⟦CITE-(\d+)⟧/g, "[$1](#cite-$1)");
}

/** The pill number carried by a link href, or null for any other link. */
export function citeNumber(href: string | undefined): number | null {
  const match = href ? CITE_HREF.exec(href) : null;
  return match?.[1] ? Number(match[1]) : null;
}

/** Where a source opens: its own URL, else the watch page of its video. */
export function citationUrl(citation: AskCitation): string {
  if (citation.url) return citation.url;
  return citation.video_id ? `https://www.youtube.com/watch?v=${citation.video_id}` : "";
}

export function citationThumb(citation: AskCitation): string {
  return citation.video_id ? `https://i.ytimg.com/vi/${citation.video_id}/mqdefault.jpg` : "";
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
