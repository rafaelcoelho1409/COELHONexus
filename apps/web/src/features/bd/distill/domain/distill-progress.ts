import type { AgenticNodeProgress, AgenticNodeStatus, AgenticNodeView } from "../../domain/agentic-progress";
import type { DistillGraphLevel, DistillGraphManifest, DistillGraphNode, DistillRun } from "../entities";

export const DISTILL_NODES = [
  {
    id: "prepare_units",
    label: "Prepare the book",
    detail: "Create source-linked learning units from the extracted book pages.",
    reads: ["Extracted pages", "Ingestion quality result"],
    writes: ["Learning units with page references"],
    llm: "No LLM calls. This stage deterministically prepares and chunks the selected book pages.",
    resources: { agents: [], skills: [], tools: [] },
  },
  {
    id: "extract_unit",
    label: "Extract lessons",
    detail:
      "Find source-supported claims, methods, evidence, and examples; try one bounded repair when a quotation does not resolve to the page.",
    reads: ["Learning units", "Source page references"],
    writes: ["Candidate lessons", "Exact evidence quotes"],
    llm: "Learning Extractor for each new unit.",
    resources: {
      agents: ["learning_extractor"],
      skills: ["learning-extractor"],
      tools: ["read_file"],
    },
  },
  {
    id: "verify_unit",
    label: "Verify evidence",
    detail:
      "Check whether each source passage supports its proposed lesson; retain uncertain lessons as unverified for review.",
    reads: ["Candidate lessons", "Exact evidence quotes"],
    writes: ["Verified lessons", "Evidence review flags"],
    llm: "Evidence Verifier for each unit with supported lesson candidates.",
    resources: {
      agents: ["evidence_verifier"],
      skills: ["evidence-verifier"],
      tools: ["read_file"],
    },
  },
  {
    id: "prepare_chapters",
    label: "Map chapters",
    detail:
      "Map chapter boundaries from processed contents, ignore front-matter headings, and flag empty or uncertain source sections.",
    reads: ["Verified lessons", "Book chapter outline"],
    writes: ["Chapter lesson groups"],
    llm: "No LLM calls. This stage deterministically groups persisted, source-backed lessons.",
    resources: { agents: [], skills: [], tools: [] },
  },
  {
    id: "retrieve_chapter_context",
    label: "Retrieve chapter context",
    detail:
      "For each source chapter, build one bounded topic query and retrieve within its " +
      "processed-page range before writing its guide parts.",
    reads: ["Chapter section and lesson topics", "Chapter page range", "Pinned Ingestion index"],
    writes: ["Fused chapter evidence", "Per-source retrieval status"],
    llm:
      "No retrieval planner calls. FastMCP tools query Elasticsearch, Qdrant, and Neo4j in parallel; " +
      "web search stays in the whole-book retrieval branch.",
    resources: {
      agents: [],
      skills: [],
      tools: ["bd_search_elasticsearch", "bd_search_qdrant", "bd_search_neo4j"],
    },
  },
  {
    id: "dispatch_chapter_synthesis",
    label: "Dispatch chapter synthesis",
    detail:
      "Wait for every chapter retrieval result, validate its chapter coverage, then fan out one synthesis task per guide part.",
    reads: ["Completed chapter retrieval results", "Prepared chapter guide parts"],
    writes: ["Validated synthesis tasks"],
    llm: "No LLM calls. This checkpointed control stage joins retrieval work and schedules synthesis tasks.",
    resources: { agents: [], skills: [], tools: [] },
  },
  {
    id: "synthesize_chapter",
    label: "Synthesize chapter parts",
    detail:
      "Write bounded guide parts from each logical chapter’s retrieval context and source-supported lessons.",
    reads: ["Chapter lesson groups", "Evidence quotes", "Fused chapter retrieval context"],
    writes: ["Chapter explanations", "Text-first chapter guides"],
    llm: "Chapter Synthesizer for each bounded part; parts are merged before publication.",
    resources: {
      agents: ["chapter_synthesizer"],
      skills: ["chapter-synthesizer"],
      tools: ["read_file"],
    },
  },
  {
    id: "merge_chapter_parts",
    label: "Merge chapter parts",
    detail:
      "Require every planned retrieval and synthesis part, then group the bounded outputs under one logical source chapter.",
    reads: ["Prepared logical chapters", "Completed guide parts", "Chapter retrieval results"],
    writes: ["Complete logical chapter groups", "Deterministic source coverage flags"],
    llm: "No LLM calls. This stage validates completeness and merges chapter references deterministically.",
    resources: { agents: [], skills: [], tools: [] },
  },
  {
    id: "review_chapter_coverage",
    label: "Review flagged chapters",
    detail:
      "Run deterministic citation and unit-coverage checks for each logical chapter; call the reviewer once only when a check flags a gap.",
    reads: ["Merged chapter parts", "Verified lessons", "Deterministic review flags"],
    writes: ["Chapter review status", "Unresolved gaps for human review"],
    llm: "Report Reviewer is called only for flagged chapters. Automated rewrite loops are removed.",
    resources: {
      agents: ["report_reviewer"],
      skills: ["report-reviewer"],
      tools: ["read_file"],
    },
  },
  {
    id: "build_chapter_visuals",
    label: "Build chapter visuals",
    detail:
      "Build one bounded visual set for each logical chapter from its saved guide parts and representative, source-grounded evidence.",
    reads: ["Merged chapter groups", "Saved guide parts", "Chapter-wide source evidence"],
    writes: ["Validated chapter visuals"],
    llm: "One bounded, chapter-wide Visual Artifact Builder pass; unsupported visual items are omitted.",
    resources: {
      agents: ["visual_artifact_builder"],
      skills: ["visual-artifact-builder"],
      tools: ["read_file"],
    },
  },
  {
    id: "prepare_retrieval",
    label: "Plan book retrieval",
    detail:
      "Build a concise query from the book title and mapped chapters before querying the pinned Ingestion index.",
    reads: ["Book title", "Chapter map", "Ingestion retrieval run ID"],
    writes: ["Book-level retrieval query"],
    llm: "No LLM call. The query is deterministic and bounded.",
    resources: { agents: [], skills: [], tools: [] },
  },
  {
    id: "elasticsearch",
    label: "Retrieve from Elasticsearch",
    detail:
      "Use the Elasticsearch specialist and its source-limited MCP tool against the selected book index.",
    reads: ["Book-level retrieval query", "Pinned Ingestion index"],
    writes: ["Ranked Elasticsearch passages", "Source status"],
    llm: "Elasticsearch retrieval DeepAgent using bd_search_elasticsearch.",
    resources: {
      agents: ["elasticsearch_retriever"],
      skills: ["rag-elasticsearch"],
      tools: ["retrieve_elasticsearch"],
    },
  },
  {
    id: "qdrant",
    label: "Retrieve from Qdrant",
    detail: "Use the Qdrant specialist and its source-limited MCP tool against the selected book index.",
    reads: ["Book-level retrieval query", "Pinned Ingestion index"],
    writes: ["Ranked Qdrant passages", "Source status"],
    llm: "Qdrant retrieval DeepAgent using bd_search_qdrant.",
    resources: {
      agents: ["qdrant_retriever"],
      skills: ["rag-qdrant"],
      tools: ["retrieve_qdrant"],
    },
  },
  {
    id: "neo4j",
    label: "Retrieve from Neo4j",
    detail: "Use the Neo4j specialist and its source-limited MCP tool against the selected book index.",
    reads: ["Book-level retrieval query", "Pinned Ingestion index"],
    writes: ["Ranked graph passages", "Source status"],
    llm: "Neo4j retrieval DeepAgent using bd_search_neo4j.",
    resources: {
      agents: ["neo4j_retriever"],
      skills: ["rag-neo4j"],
      tools: ["retrieve_neo4j"],
    },
  },
  {
    id: "web_search",
    label: "Web search",
    detail:
      "When external research is enabled, use the configured Search MCP to find preliminary leads for the separately attributed research stage.",
    reads: ["Book-level retrieval query", "Configured Search MCP"],
    writes: ["Unverified search leads", "Source status"],
    llm: "Search retrieval DeepAgent using the Settings-selected Search MCP tool.",
    resources: {
      agents: ["web_search_retriever"],
      skills: ["rag-web-search"],
      tools: ["search_mcp_web"],
    },
  },
  {
    id: "fuse_evidence",
    label: "Fuse retrieved evidence",
    detail: "Merge specialist results deterministically and preserve each source's status and query.",
    reads: ["Elasticsearch, Qdrant, Neo4j and optional Search MCP results"],
    writes: ["Fused evidence", "Per-source status and queries"],
    llm: "No LLM call. Evidence is fused by the shared RAG ranking service.",
    resources: { agents: [], skills: [], tools: [] },
  },
  {
    id: "synthesize_book",
    label: "Connect the book",
    detail:
      "Connect chapter findings into the book’s thesis, key takeaways, and cross-chapter relationships, with supplemental retrieval context.",
    reads: ["Chapter explanations", "Verified lessons", "Retrieved book passages"],
    writes: ["Central thesis", "Key takeaways", "Cross-chapter connections"],
    llm: "Book Synthesizer; its hierarchical batches are reported as they run.",
    resources: {
      agents: ["book_synthesizer"],
      skills: ["book-synthesizer"],
      tools: ["read_file"],
    },
  },
  {
    id: "write_decision_brief",
    label: "Write decision brief",
    detail: "Create a separate decision brief with recommendations grounded in the book’s verified lessons.",
    reads: ["Whole-book synthesis", "Verified lessons"],
    writes: ["Source-cited decision brief"],
    llm: "Decision Brief Writer when cited evidence supports a brief.",
    resources: {
      agents: ["decision_brief_writer"],
      skills: ["decision-brief-writer"],
      tools: ["read_file"],
    },
  },
  {
    id: "research_context",
    label: "Add current context",
    detail: "Gather dated external context when enabled, kept separate from claims about the book.",
    reads: ["Whole-book synthesis", "Configured search connection"],
    writes: ["Separately attributed research appendix"],
    llm: "Research Analyst when research is enabled.",
    resources: {
      agents: ["research_analyst"],
      skills: ["research-analyst"],
      tools: ["read_file", "Search MCP when configured"],
    },
  },
  {
    id: "publish_report",
    label: "Publish the guide",
    detail: "Check source coverage and citation integrity, then render the Learning Guide and its visuals.",
    reads: ["Synthesized book and chapters", "Source references"],
    writes: ["Learning Guide", "Coverage and citation checks"],
    llm: "Report Reviewer checks the assembled Learning Guide before publication.",
    resources: { agents: ["report_reviewer"], skills: ["report-reviewer"], tools: ["read_file"] },
  },
] as const;

export type DistillNode = (typeof DISTILL_NODES)[number];

export const DISTILL_REPORT_STAGE_NODE_IDS = [
  "prepare_retrieval",
  "elasticsearch",
  "qdrant",
  "neo4j",
  "web_search",
  "fuse_evidence",
  "synthesize_book",
  "research_context",
  "write_decision_brief",
] as const;

export const DISTILL_USAGE_COUNTERS: Partial<Record<DistillNode["id"], readonly string[]>> = {
  extract_unit: ["learning_extractor"],
  verify_unit: ["evidence_verifier"],
  synthesize_chapter: ["chapter_synthesizer"],
  merge_chapter_parts: [],
  review_chapter_coverage: ["report_reviewer"],
  build_chapter_visuals: ["visual_artifact_builder"],
  elasticsearch: ["distill_retrieval_elasticsearch"],
  qdrant: ["distill_retrieval_qdrant"],
  neo4j: ["distill_retrieval_neo4j"],
  web_search: ["distill_retrieval_web_search"],
  synthesize_book: ["book_synthesizer"],
  write_decision_brief: ["decision_brief_writer"],
  research_context: ["research_analyst"],
  publish_report: ["report_reviewer"],
};

/** The report branch usage is the sum of its directly compiled stages. */
export const DISTILL_REPORT_STAGE_USAGE_COUNTERS: readonly string[] = DISTILL_REPORT_STAGE_NODE_IDS.flatMap(
  (nodeId) => DISTILL_USAGE_COUNTERS[nodeId] ?? [],
);

/** The dispatcher has no model call of its own; these are the branches it schedules. */
export const DISTILL_DISPATCH_USAGE_COUNTERS: readonly string[] = [
  "visual_artifact_builder",
  ...DISTILL_REPORT_STAGE_USAGE_COUNTERS,
];

export function distillNodeViews(
  status: DistillRun["status"] | null,
  progress: DistillRun["progress"] | null,
): AgenticNodeView[] {
  return DISTILL_NODES.map((node) => {
    const nodeStatus = distillNodeStatus(node.id, status, progress);
    return {
      id: node.id,
      label: node.label,
      status: nodeStatus,
      kpi: nodeKpi(node.id, nodeStatus, progress),
      liveLine: nodeLiveLine(node.id, status, progress),
      resources: node.resources,
      progress: nodeProgress(node.id, nodeStatus, progress),
    };
  });
}

export function distillGraphNodeViews(
  graph: DistillGraphLevel,
  manifest: DistillGraphManifest,
  status: DistillRun["status"] | null,
  progress: DistillRun["progress"] | null,
): AgenticNodeView[] {
  const stageViews = new Map(distillNodeViews(status, progress).map((view) => [view.id, view]));
  const nodesById = new Map(graph.nodes.map((node) => [node.id, node]));
  const statusById = new Map<string, AgenticNodeStatus>();

  function statusForNode(node: DistillGraphNode): AgenticNodeStatus {
    const cached = statusById.get(node.id);
    if (cached) return cached;
    if (node.kind === "boundary") {
      if (node.id === "__start__") {
        const started = graph.edges
          .filter((edge) => edge.source === node.id)
          .some((edge) => statusForId(edge.target) !== "pending");
        return started ? "done" : "pending";
      }
      const incoming = graph.edges.filter((edge) => edge.target === node.id);
      return incoming.length > 0 && incoming.every((edge) => statusForId(edge.source) === "done")
        ? "done"
        : "pending";
    }
    if (node.kind === "subgraph") {
      const child = manifest.graphs.find((candidate) => candidate.id === node.id);
      if (child) {
        const children = child.nodes.filter((candidate) => candidate.kind !== "boundary");
        const childStatuses = children.map((childNode) => statusForNodeInGraph(child, childNode));
        if (childStatuses.includes("failed")) return "failed";
        if (childStatuses.includes("running")) return "running";
        if (childStatuses.length > 0 && childStatuses.every((childStatus) => childStatus === "done")) {
          return "done";
        }
        const childNodeIds = new Set(children.map((childNode) => childNode.id));
        if (
          status === "running" &&
          progress?.current_node !== null &&
          progress?.current_node !== undefined &&
          !childNodeIds.has(progress.current_node) &&
          childStatuses.includes("done")
        ) {
          return "done";
        }
        if (status === "done" && childStatuses.some((childStatus) => childStatus !== "pending"))
          return "done";
        return "pending";
      }
    }
    if (node.kind === "control") {
      const recordedControlStatus = distillNodeStatus(node.id, status, progress);
      if (recordedControlStatus !== "pending") return recordedControlStatus;
      const outgoing = graph.edges.filter((edge) => edge.source === node.id);
      if (outgoing.some((edge) => statusForId(edge.target) !== "pending")) return "done";
      const incoming = graph.edges.filter((edge) => edge.target === node.id);
      if (incoming.some((edge) => statusForId(edge.source) === "running")) return "running";
      if (
        status === "running" &&
        incoming.length > 0 &&
        incoming.every((edge) => statusForId(edge.source) === "done")
      ) {
        return "running";
      }
      if (
        status === "done" &&
        incoming.length > 0 &&
        incoming.every((edge) => statusForId(edge.source) === "done")
      ) {
        return "done";
      }
      return "pending";
    }
    return distillNodeStatus(node.id, status, progress);
  }

  function statusForId(nodeId: string): AgenticNodeStatus {
    const node = nodesById.get(nodeId);
    return node ? statusForNode(node) : "pending";
  }

  function statusForNodeInGraph(level: DistillGraphLevel, node: DistillGraphNode): AgenticNodeStatus {
    if (node.kind === "boundary") {
      const incoming = level.edges.filter((edge) => edge.target === node.id);
      if (node.id === "__start__") {
        const outgoing = level.edges.filter((edge) => edge.source === node.id);
        return outgoing.some((edge) => statusForIdInGraph(level, edge.target) !== "pending")
          ? "done"
          : "pending";
      }
      if (
        incoming.length > 0 &&
        incoming.every((edge) => statusForIdInGraph(level, edge.source) === "done")
      ) {
        return "done";
      }
      const currentNode = progress?.current_node;
      const movedPastGraph =
        currentNode !== null &&
        currentNode !== undefined &&
        !level.nodes.some((candidate) => candidate.id === currentNode);
      const conditionalExitCompleted = incoming.some(
        (edge) => edge.conditional && statusForIdInGraph(level, edge.source) === "done",
      );
      return movedPastGraph && conditionalExitCompleted ? "done" : "pending";
    }
    if (node.kind === "control") {
      const recordedControlStatus = distillNodeStatus(node.id, status, progress);
      if (recordedControlStatus !== "pending") return recordedControlStatus;
      const incoming = level.edges.filter((edge) => edge.target === node.id);
      const outgoing = level.edges.filter((edge) => edge.source === node.id);
      if (outgoing.some((edge) => statusForIdInGraph(level, edge.target) !== "pending")) return "done";
      if (incoming.some((edge) => statusForIdInGraph(level, edge.source) === "running")) return "running";
      if (
        status === "running" &&
        incoming.length > 0 &&
        incoming.every((edge) => statusForIdInGraph(level, edge.source) === "done")
      ) {
        return "running";
      }
      if (
        status === "done" &&
        incoming.length > 0 &&
        incoming.every((edge) => statusForIdInGraph(level, edge.source) === "done")
      ) {
        return "done";
      }
      return "pending";
    }
    return distillNodeStatus(node.id, status, progress);
  }

  function statusForIdInGraph(level: DistillGraphLevel, nodeId: string): AgenticNodeStatus {
    const node = level.nodes.find((candidate) => candidate.id === nodeId);
    return node ? statusForNodeInGraph(level, node) : "pending";
  }

  return graph.nodes.map((node) => {
    const nodeStatus = statusForNode(node);
    statusById.set(node.id, nodeStatus);
    const stageView = stageViews.get(node.id);
    const childGraph =
      node.kind === "subgraph" ? manifest.graphs.find((candidate) => candidate.id === node.id) : undefined;
    const childStages = childGraph?.nodes.filter((candidate) => candidate.kind !== "boundary") ?? [];
    const childStatuses = childGraph
      ? childStages.map((child) => statusForNodeInGraph(childGraph, child))
      : [];
    const completedChildren = childStatuses.filter((childStatus) => childStatus === "done").length;
    const activeChildren = childStatuses.filter((childStatus) => childStatus === "running").length;
    const label = stageView?.label ?? node.label;
    return {
      id: node.id,
      label,
      kind: node.kind,
      status: nodeStatus,
      kpi:
        stageView?.kpi ??
        (childStages.length > 0 && nodeStatus === "done"
          ? `${completedChildren}/${childStages.length} stages`
          : null),
      liveLine:
        stageView?.liveLine ??
        (nodeStatus === "running" && node.kind === "subgraph" ? "Subgraph active" : null),
      resources: stageView?.resources ?? { agents: [], skills: [], tools: [] },
      progress:
        stageView?.progress ??
        (childStages.length > 0
          ? {
              current: completedChildren,
              total: childStages.length,
              label: "stages complete",
              active: activeChildren,
            }
          : null),
      replayable: node.replayable,
    };
  });
}

export function distillGraphConnections(graph: DistillGraphLevel) {
  return graph.edges.map((edge) => ({
    source: edge.source,
    target: edge.target,
    ...(edge.kind === "direct" ? {} : { label: edge.kind === "fanout" ? "fan-out" : edge.kind }),
  }));
}

export function distillGraphPositions(graph: DistillGraphLevel): Record<string, { x: number; y: number }> {
  const nodeIds = graph.nodes.map((node) => node.id);
  const ranks = new Map(nodeIds.map((nodeId) => [nodeId, 0]));
  for (let pass = 0; pass < nodeIds.length; pass += 1) {
    let changed = false;
    for (const edge of graph.edges) {
      const sourceRank = ranks.get(edge.source);
      if (sourceRank === undefined || !ranks.has(edge.target)) continue;
      const nextRank = sourceRank + 1;
      if ((ranks.get(edge.target) ?? 0) < nextRank) {
        ranks.set(edge.target, nextRank);
        changed = true;
      }
    }
    if (!changed) break;
  }

  const columns = new Map<number, string[]>();
  for (const nodeId of nodeIds) {
    const rank = ranks.get(nodeId) ?? 0;
    const column = columns.get(rank) ?? [];
    column.push(nodeId);
    columns.set(rank, column);
  }

  const positions: Record<string, { x: number; y: number }> = {};
  for (const [rank, column] of columns) {
    column.forEach((nodeId, index) => {
      positions[nodeId] = { x: 24 + rank * 300, y: 28 + index * 168 };
    });
  }
  return positions;
}

function nodeProgress(
  nodeId: DistillNode["id"],
  status: AgenticNodeStatus,
  progress: DistillRun["progress"] | null,
): AgenticNodeProgress | null {
  if (progress === null || status === "pending") return null;
  const recorded = progress.node_progress?.[nodeId];
  if (recorded && recorded.total_count > 0) {
    return {
      current: Math.min(recorded.completed_count, recorded.total_count),
      total: recorded.total_count,
      label: nodeProgressLabel(nodeId),
      active: recorded.active_count,
    };
  }
  if (nodeId === "extract_unit" && progress.total_units > 0) {
    return {
      current: Math.min(progress.completed_extractions, progress.total_units),
      total: progress.total_units,
      label: "units extracted",
      active: 0,
    };
  }
  if (nodeId === "verify_unit" && progress.total_units > 0) {
    return {
      current: Math.min(progress.completed_units, progress.total_units),
      total: progress.total_units,
      label: "units checked",
      active: 0,
    };
  }
  if (nodeId === "synthesize_chapter" && progress.total_chapters > 0) {
    return {
      current: Math.min(progress.completed_chapter_guides, progress.total_chapters),
      total: progress.total_chapters,
      label: "chapter guides written",
      active: 0,
    };
  }
  if (nodeId === "build_chapter_visuals" && progress.total_chapters > 0) {
    return {
      current: Math.min(progress.completed_chapter_visuals, progress.total_chapters),
      total: progress.total_chapters,
      label: "visual stages complete",
      active: 0,
    };
  }
  return null;
}

function nodeProgressLabel(nodeId: string): string {
  switch (nodeId) {
    case "prepare_units":
      return "source pages prepared";
    case "extract_unit":
      return "units extracted";
    case "verify_unit":
      return "units checked";
    case "prepare_chapters":
      return "source units read";
    case "retrieve_chapter_context":
      return "source chapters retrieved";
    case "synthesize_chapter":
      return "chapter parts synthesized";
    case "merge_chapter_parts":
      return "logical chapters merged";
    case "review_chapter_coverage":
      return "logical chapters reviewed";
    case "build_chapter_visuals":
      return "logical chapter visual stages complete";
    case "synthesize_book":
      return "synthesis batches complete";
    case "publish_report":
      return "source units assembled";
    case "write_decision_brief":
    case "research_context":
      return "items complete";
    default:
      return "items complete";
  }
}

function nodeProgressSummary(nodeId: string, progress: DistillRun["progress"]): string | null {
  const recorded = progress.node_progress?.[nodeId];
  if (!recorded || recorded.total_count <= 0) return null;
  return `${Math.min(recorded.completed_count, recorded.total_count).toLocaleString()}/${recorded.total_count.toLocaleString()} ${nodeProgressLabel(nodeId)}`;
}

export function distillNodeStatus(
  nodeId: string,
  status: DistillRun["status"] | null,
  progress: DistillRun["progress"] | null,
): AgenticNodeStatus {
  const recorded = progress?.node_status[nodeId];
  const current = progress?.current_node === nodeId;
  const recordedProgress = progress?.node_progress?.[nodeId];

  // Live activity from the current checkpoint wins over stale completion metadata.
  if (status === "running" && current) return "running";
  if (status === "running" && recordedProgress && recordedProgress.active_count > 0) return "running";
  if (status === "failed" && current) return "failed";
  if (status === "cancelled" && current) return "pending";
  if (recorded === "failed") return "failed";

  const chapterReviewStatus = progress?.node_status.review_chapter_coverage;
  if (
    nodeId === "synthesize_chapter" &&
    (chapterReviewStatus === "running" || chapterReviewStatus === "done" || chapterReviewStatus === "failed")
  ) {
    return "done";
  }
  if (
    recordedProgress &&
    recordedProgress.total_count > 0 &&
    recordedProgress.completed_count >= recordedProgress.total_count &&
    recordedProgress.active_count === 0
  ) {
    return "done";
  }
  if (recorded === "done") return "done";
  if (status === "done" && (!progress || Object.keys(progress.node_status).length === 0)) return "done";

  if (status === "failed") return "pending";
  if (status === "cancelled") return "pending";
  if (status === "running" && recorded === "running") return "running";
  if (recorded === "running" && status !== "queued") return "running";
  return "pending";
}

export function distillBoardCaption(
  status: DistillRun["status"] | null,
  progress: DistillRun["progress"] | null,
): string {
  if (status === null) return "Select a stage to inspect its inputs and outputs.";
  if (status === "queued") return "Run queued · waiting for a worker.";
  if (status === "done") return "Learning Guide published.";
  if (status === "cancelled") return "Run stopped before the Learning Guide was published.";
  if (status === "failed") {
    const failed = DISTILL_NODES.find((node) => distillNodeStatus(node.id, status, progress) === "failed");
    return failed ? `Run failed during ${failed.label.toLowerCase()}.` : "Run failed before completion.";
  }
  const running = DISTILL_NODES.filter((node) => distillNodeStatus(node.id, status, progress) === "running");
  if (running.length > 1) {
    const labels = running.map((node) => node.label.toLowerCase()).join(", ");
    return `${running.length} stages are running in parallel: ${labels}.`;
  }
  const current = running[0] ?? DISTILL_NODES.find((node) => node.id === progress?.current_node);
  const task = current ? (progress?.active_tasks[current.id] ?? progress?.current_task) : null;
  if (current && task) return `Working on ${current.label.toLowerCase()} · ${task}.`;
  return current ? `Working on ${current.label.toLowerCase()}.` : "Distill is processing the book.";
}

function nodeKpi(
  nodeId: string,
  status: AgenticNodeStatus,
  progress: DistillRun["progress"] | null,
): string | null {
  if (status !== "done" || progress === null) return null;
  const recorded = nodeProgressSummary(nodeId, progress);
  if (recorded !== null) return recorded;
  if (nodeId === "extract_unit" && progress.total_units > 0) {
    return `${progress.completed_extractions.toLocaleString()} / ${progress.total_units.toLocaleString()} units`;
  }
  if (nodeId === "verify_unit" && progress.total_units > 0) {
    return `${progress.completed_units.toLocaleString()} / ${progress.total_units.toLocaleString()} units`;
  }
  if (nodeId === "synthesize_chapter" && progress.total_chapters > 0) {
    return `${progress.completed_chapter_guides.toLocaleString()} / ${progress.total_chapters.toLocaleString()} chapters`;
  }
  if (nodeId === "build_chapter_visuals" && progress.total_chapters > 0) {
    return `${progress.completed_chapter_visuals.toLocaleString()} / ${progress.total_chapters.toLocaleString()} chapters`;
  }
  return null;
}

function nodeLiveLine(
  nodeId: string,
  status: DistillRun["status"] | null,
  progress: DistillRun["progress"] | null,
): string | null {
  const nodeIsRunning = progress?.node_status[nodeId] === "running" || progress?.current_node === nodeId;
  if (status !== "running" || progress === null || !nodeIsRunning) return null;
  const activeTask =
    progress.active_tasks[nodeId] ?? (progress.current_node === nodeId ? progress.current_task : null);
  if (activeTask) return activeTask;
  const recorded = nodeProgressSummary(nodeId, progress);
  if (recorded !== null) return recorded;
  if (nodeId === "extract_unit" && progress.total_units > 0) {
    return `${progress.completed_extractions.toLocaleString()}/${progress.total_units.toLocaleString()} units`;
  }
  if (nodeId === "verify_unit" && progress.total_units > 0) {
    return `${progress.completed_units.toLocaleString()}/${progress.total_units.toLocaleString()} units`;
  }
  if (nodeId === "synthesize_chapter" && progress.total_chapters > 0) {
    return `${progress.completed_chapter_guides.toLocaleString()}/${progress.total_chapters.toLocaleString()} chapter guides`;
  }
  if (nodeId === "build_chapter_visuals" && progress.total_chapters > 0) {
    return `${progress.completed_chapter_visuals.toLocaleString()}/${progress.total_chapters.toLocaleString()} chapter visuals`;
  }
  if (nodeId === "prepare_chapters" && progress.total_chapters > 0) {
    return `${progress.completed_chapters.toLocaleString()}/${progress.total_chapters.toLocaleString()} chapters`;
  }
  return null;
}
