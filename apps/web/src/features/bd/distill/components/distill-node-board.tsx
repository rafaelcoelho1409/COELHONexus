"use client";

import { useQuery } from "@tanstack/react-query";
import { ChartNoAxesColumn, X } from "lucide-react";
import dynamic from "next/dynamic";
import { type ReactNode, useState } from "react";
import { apiErrorMessage } from "@/shared/lib/api-error";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui/tabs";
import { ActionButton } from "../../components/action-button";
import {
  AgenticNodeDetailsList,
  AgenticNodeList,
  AgenticPills,
  AgenticReplayButton,
  AgenticStatusBadge,
} from "../../components/agentic-parts";
import { ToggleGroup } from "../../components/toggle-group";
import type { AgenticNodeStatus } from "../../domain/agentic-progress";
import { useModalDialog } from "../../hooks/use-modal-dialog";
import { fetchPipelineUsage } from "../../rag/api";
import { PipelineUsageBreakdown, PipelineUsageSheet } from "../../rag/components/pipeline-usage-sheet";
import { SideSheet } from "../../rag/components/side-sheet";
import {
  DISTILL_DISPATCH_USAGE_COUNTERS,
  DISTILL_NODES,
  DISTILL_USAGE_COUNTERS,
  distillBoardCaption,
  distillNodeStatus,
  distillNodeViews,
} from "../domain/distill-progress";
import { distillGraphCanvas } from "../domain/distill-graph-layout";
import type { DistillGraphLevel, DistillGraphManifest, DistillGraphNode, DistillRun } from "../entities";

const AgenticFlow = dynamic(
  () => import("../../components/agentic-flow").then((module) => module.AgenticFlow),
  {
    ssr: false,
    loading: () => (
      <p role="status" className="text-xs text-muted-foreground">
        Loading graph…
      </p>
    ),
  },
);

const MODES = [
  { id: "graph", label: "Graph" },
  { id: "list", label: "List" },
] as const;

/** Distill's Agents view uses the same graph/list and node-detail pattern as BD's other agent pipelines. */
export function DistillNodeBoard({
  bookId,
  status,
  progress,
  statusText,
  runId,
  progressError,
  actionFeedback,
  startDisabledReason,
  processProgress,
  progressDetails,
  progressOpen,
  onProgressOpenChange,
  onPlayNode,
  replayDisabled,
  replayPending,
  replayPendingNodeId,
  replayMessage,
  graphManifest,
  graphLoading,
  graphError,
  onRetryGraph,
  runWorkflowVersion,
}: {
  bookId: string;
  status: DistillRun["status"] | null;
  progress: DistillRun["progress"] | null;
  statusText: string;
  runId: string | null;
  progressError: string | null;
  actionFeedback: { kind: "status" | "error"; text: string } | null;
  startDisabledReason: string | null;
  processProgress: ReactNode;
  progressDetails: ReactNode;
  progressOpen: boolean;
  onProgressOpenChange: (open: boolean) => void;
  onPlayNode?: (nodeId: string) => void;
  replayDisabled: boolean;
  replayPending: boolean;
  replayPendingNodeId: string | null;
  replayMessage: { kind: "status" | "error"; text: string } | null;
  graphManifest: DistillGraphManifest | null;
  graphLoading: boolean;
  graphError: string | null;
  onRetryGraph: () => void;
  runWorkflowVersion: string | null;
}) {
  const [mode, setMode] = useState<(typeof MODES)[number]["id"]>("graph");
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [usageOpen, setUsageOpen] = useState(false);
  const rootGraph = graphManifest
    ? (graphManifest.graphs.find((graph) => graph.id === graphManifest.root_graph_id) ?? null)
    : null;
  const graphCanvas = graphManifest ? distillGraphCanvas(graphManifest, status, progress) : null;
  const views = graphCanvas?.views ?? [];
  const progressViews = distillNodeViews(status, progress);
  const selectedGraphLevel = graphManifest?.graphs.find((graph) =>
    graph.nodes.some((node) => node.id === selectedNodeId),
  );
  const selectedGraphNode = selectedGraphLevel?.nodes.find((node) => node.id === selectedNodeId);
  const selectedStage = DISTILL_NODES.find((node) => node.id === selectedNodeId);
  const selectedView =
    views.find((view) => view.id === selectedNodeId) ??
    progressViews.find((view) => view.id === selectedNodeId);
  const caption = distillBoardCaption(status, progress);
  const workflowMismatch = Boolean(
    runWorkflowVersion && graphManifest && runWorkflowVersion !== graphManifest.workflow_version,
  );

  const openNode = (nodeId: string) => setSelectedNodeId(nodeId);

  return (
    <>
      <section
        aria-label="Distill agent pipeline"
        className="min-w-0 rounded-md border border-border bg-card p-3"
      >
        <header className="flex min-w-0 flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            <h3 className="text-sm font-medium">Distill pipeline</h3>
            <p aria-live="polite" className="mt-1 text-xs text-muted-foreground">
              {caption}
            </p>
          </div>
          <div className="flex min-w-0 flex-col items-start gap-1 sm:items-end">
            <span aria-live="polite" className="text-xs text-muted-foreground">
              {statusText}
            </span>
          </div>
        </header>
        {replayMessage ? (
          <p
            role={replayMessage.kind === "error" ? "alert" : "status"}
            className={`mt-3 break-words text-sm ${
              replayMessage.kind === "error" ? "text-destructive-text" : "text-muted-foreground"
            }`}
          >
            {replayMessage.text}
          </p>
        ) : null}
        {workflowMismatch && graphManifest ? (
          <p
            role="status"
            className="mt-3 rounded-sm border border-warning/40 bg-warning/10 p-2 text-xs text-muted-foreground"
          >
            This run used workflow {runWorkflowVersion}; the graph below shows current workflow{" "}
            {graphManifest.workflow_version}. Some stages may differ from the run that produced this progress.
          </p>
        ) : null}

        <div className="mt-3 grid min-w-0 grid-cols-1 items-start gap-3 xl:grid-cols-[minmax(0,4fr)_minmax(0,1fr)]">
          <div className="min-w-0 overflow-hidden rounded-sm border border-border bg-background">
            {graphLoading ? (
              <p role="status" className="p-4 text-sm text-muted-foreground">
                Loading the current LangGraph structure…
              </p>
            ) : graphError || !graphManifest || !rootGraph || !graphCanvas ? (
              <div className="flex flex-col items-start gap-2 p-4">
                <p role="alert" className="text-sm text-destructive-text">
                  {graphError ?? "The Distill graph structure is unavailable."}
                </p>
                <ActionButton onClick={onRetryGraph}>Retry graph loading</ActionButton>
              </div>
            ) : (
              <>
                <div className="flex min-h-12 items-center gap-2 border-b border-border px-3 py-2">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{rootGraph.label}</p>
                    <p className="truncate font-mono text-[11px] text-muted-foreground">{rootGraph.id}</p>
                  </div>
                </div>
                {mode === "graph" ? (
                  <AgenticFlow
                    key={rootGraph.id}
                    views={views}
                    onOpenNode={openNode}
                    onPlayNode={onPlayNode}
                    replayDisabled={replayDisabled}
                    replayPending={replayPending}
                    replayPendingNodeId={replayPendingNodeId}
                    ariaLabel={`${rootGraph.label} LangGraph`}
                    connections={graphCanvas.connections}
                    positions={graphCanvas.positions}
                    groups={graphCanvas.groups}
                    fitView
                    fitViewOptions={{ padding: 0.14, maxZoom: 0.9 }}
                  />
                ) : (
                  <div className="max-h-[min(76vh,880px)] overflow-y-auto p-3">
                    <AgenticNodeList
                      rows={views}
                      onOpen={openNode}
                      onPlay={onPlayNode}
                      replayDisabled={replayDisabled}
                      replayPending={replayPending}
                      replayPendingNodeId={replayPendingNodeId}
                      label={`${rootGraph.label} stages`}
                    />
                    <section
                      aria-label={`${rootGraph.label} graph connections`}
                      className="mt-4 border-t border-border pt-3"
                    >
                      <h4 className="text-xs font-medium">Graph connections</h4>
                      <ol className="mt-2 flex flex-col gap-1 text-xs text-muted-foreground">
                        {graphCanvas.connections.map((connection) => (
                          <li key={`${connection.source}-${connection.target}`}>
                            <code className="font-mono">{connection.source}</code>
                            <span> — {connection.label ?? "direct"} → </span>
                            <code className="font-mono">{connection.target}</code>
                          </li>
                        ))}
                      </ol>
                    </section>
                  </div>
                )}
              </>
            )}
          </div>
          <div className="flex min-w-0 flex-col gap-3">
            {processProgress}
            <div className="flex min-w-0 flex-col gap-2">
              <ActionButton
                className="w-full justify-center whitespace-nowrap px-2"
                onClick={() => setUsageOpen(true)}
                aria-haspopup="dialog"
              >
                <ChartNoAxesColumn aria-hidden />
                LLM usage
              </ActionButton>
              <ToggleGroup
                legend="Distill pipeline shown as"
                options={MODES}
                value={mode}
                onChange={setMode}
                fullWidth
              />
            </div>
            {progressDetails}
          </div>
        </div>
      </section>

      {selectedGraphNode && selectedGraphLevel &&
      selectedGraphNode.kind !== "subgraph" &&
      (selectedGraphNode.kind !== "stage" || !selectedStage) ? (
        <DistillGraphNodeSheet
          node={selectedGraphNode}
          graph={selectedGraphLevel}
          status={selectedView?.status ?? "pending"}
          runStatus={status}
          bookId={bookId}
          runId={runId}
          onPlayNode={onPlayNode}
          replayDisabled={replayDisabled}
          replayPending={replayPending}
          replayPendingNodeId={replayPendingNodeId}
          onClose={() => setSelectedNodeId(null)}
        />
      ) : selectedStage ? (
        <DistillNodeSheet
          key={selectedStage.id}
          bookId={bookId}
          node={selectedStage}
          runId={runId}
          status={selectedView?.status ?? distillNodeStatus(selectedStage.id, status, progress)}
          runStatus={status}
          kpi={selectedView?.kpi ?? null}
          onClose={() => setSelectedNodeId(null)}
        />
      ) : null}
      {progressOpen ? (
        <LearningProgressSheet
          status={status}
          statusText={statusText}
          progress={progress}
          error={progressError}
          actionFeedback={actionFeedback}
          startDisabledReason={startDisabledReason}
          onClose={() => onProgressOpenChange(false)}
        />
      ) : null}
      {usageOpen ? (
        <PipelineUsageSheet
          bookId={bookId}
          runId={runId}
          nodeIds={[
            "learning_extractor",
            "evidence_verifier",
            "chapter_synthesizer",
            "web_search",
            "visual_artifact_builder",
            "book_synthesizer",
            "decision_brief_writer",
            "research_analyst",
            "report_reviewer",
          ]}
          live={status === "queued" || status === "running"}
          title="Distill LLM usage"
          subtitle="Calls and token counts recorded for this book run."
          onClose={() => setUsageOpen(false)}
        />
      ) : null}
    </>
  );
}

function LearningProgressSheet({
  status,
  statusText,
  progress,
  error,
  actionFeedback,
  startDisabledReason,
  onClose,
}: {
  status: DistillRun["status"] | null;
  statusText: string;
  progress: DistillRun["progress"] | null;
  error: string | null;
  actionFeedback: { kind: "status" | "error"; text: string } | null;
  startDisabledReason: string | null;
  onClose: () => void;
}) {
  const dialog = useModalDialog();
  const totalUnits = progress?.total_units ?? 0;

  return (
    <dialog
      ref={dialog}
      aria-labelledby="distill-progress-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      className="m-0 ml-auto h-dvh max-h-none w-full max-w-2xl overflow-y-auto border-l border-border bg-background p-0 text-foreground backdrop:bg-background/80"
    >
      <header className="sticky top-0 z-10 flex items-start gap-3 border-b border-border bg-background px-5 py-4">
        <div className="min-w-0 flex-1">
          <h2 id="distill-progress-title" className="text-lg font-semibold tracking-tight">
            Learning progress
          </h2>
          <p className="mt-1 text-xs text-muted-foreground">{statusText}</p>
        </div>
        <ActionButton iconOnly onClick={onClose} aria-label="Close learning progress">
          <X aria-hidden />
        </ActionButton>
      </header>
      <div className="flex flex-col gap-4 px-5 py-4">
        {error || actionFeedback || startDisabledReason ? (
          <section aria-label="Distill messages" className="flex flex-col gap-2">
            <h3 className="text-sm font-medium">Messages</h3>
            {error ? (
              <p role="alert" className="break-words text-sm text-destructive-text">
                {error}
              </p>
            ) : null}
            {actionFeedback ? (
              <p
                role={actionFeedback.kind === "error" ? "alert" : "status"}
                className={`break-words text-sm ${
                  actionFeedback.kind === "error" ? "text-destructive-text" : "text-muted-foreground"
                }`}
              >
                {actionFeedback.text}
              </p>
            ) : startDisabledReason ? (
              <p role="status" className="break-words text-sm text-muted-foreground">
                {startDisabledReason}
              </p>
            ) : null}
          </section>
        ) : null}
        {status === null ? (
          <p className="text-sm text-muted-foreground">
            Unit and chapter progress appears here when a run starts.
          </p>
        ) : progress ? (
          <>
            <section className="rounded-sm border border-border bg-card p-4">
              <h3 className="text-sm font-medium">Learning unit stages</h3>
              <div className="mt-3 flex flex-col gap-3">
                <ProgressMetric
                  label="Units extracted"
                  current={progress.completed_extractions}
                  total={totalUnits}
                />
                <ProgressMetric
                  label="Evidence checks complete"
                  current={progress.completed_units}
                  total={totalUnits}
                />
              </div>
            </section>
            <section
              aria-label="Chapter stage progress"
              className="rounded-sm border border-border bg-card p-4"
            >
              <div className="flex flex-col gap-3">
                <ProgressMetric
                  label="Chapter guides written"
                  current={progress.completed_chapter_guides}
                  total={progress.total_chapters}
                />
                <ProgressMetric
                  label="Visual stages complete"
                  current={progress.completed_chapter_visuals}
                  total={progress.total_chapters}
                />
                <ProgressMetric
                  label="Chapters ready"
                  current={progress.completed_chapters}
                  total={progress.total_chapters}
                />
              </div>
            </section>
          </>
        ) : (
          <p className="text-sm text-muted-foreground">This run has not reported progress totals yet.</p>
        )}
      </div>
    </dialog>
  );
}

function ProgressMetric({ label, current, total }: { label: string; current: number; total: number }) {
  const value = total > 0 ? Math.max(0, Math.min(current, total)) : 0;
  const percent = total > 0 ? Math.round((value / total) * 100) : null;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2 text-xs">
        <span className="text-muted-foreground">{label}</span>
        <span className="tabular-nums text-foreground">
          {total > 0 ? `${value.toLocaleString()} / ${total.toLocaleString()}` : "Not reported"}
        </span>
      </div>
      {percent !== null ? (
        <div
          role="progressbar"
          aria-label={label}
          aria-valuemin={0}
          aria-valuemax={total}
          aria-valuenow={value}
          aria-valuetext={`${value} of ${total}`}
          className="mt-2 h-1.5 overflow-hidden rounded-sm bg-muted"
        >
          <div className="h-full bg-primary" style={{ width: `${percent}%` }} />
        </div>
      ) : null}
    </div>
  );
}

function DistillNodeSheet({
  bookId,
  node,
  runId,
  status,
  runStatus,
  kpi,
  onClose,
}: {
  bookId: string;
  node: (typeof DISTILL_NODES)[number];
  runId: string | null;
  status: AgenticNodeStatus;
  runStatus: DistillRun["status"] | null;
  kpi: string | null;
  onClose: () => void;
}) {
  const usageCounterIds = DISTILL_USAGE_COUNTERS[node.id] ?? [];
  const usageQuery = useQuery({
    queryKey: ["bd", "pipeline", "usage", bookId, runId] as const,
    queryFn: () => fetchPipelineUsage(bookId, runId ?? ""),
    enabled: runId !== null,
    refetchInterval: runStatus === "queued" || runStatus === "running" ? 3_000 : false,
    retry: false,
  });
  const detail =
    runStatus === null
      ? "This stage runs when you start Distill."
      : runStatus === "cancelled" && status === "pending"
        ? "The run stopped before this stage completed."
        : runStatus === "done" && status === "pending"
          ? "This stage was not part of the completed run path."
          : status === "done"
            ? "This stage completed successfully."
            : status === "running"
              ? "This stage is active. Its committed progress appears in the board as the run updates."
              : status === "failed"
                ? "This stage failed before completing. The run error is shown in the Distill progress panel."
                : runStatus === "queued"
                  ? "This stage has not started; the run is queued for processing."
                  : "This stage has not run yet.";

  return (
    <SideSheet
      title={node.label}
      subtitle={
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <AgenticStatusBadge status={status} />
          <span className="font-mono">distill · {node.id}</span>
          {kpi ? <span className="font-medium tabular-nums">{kpi}</span> : null}
        </span>
      }
      closeLabel="Close node details"
      onClose={onClose}
    >
      <div className="flex flex-col gap-5">
        <Tabs defaultValue="overview" className="w-full">
          <TabsList aria-label="Node details">
            <TabsTrigger value="overview">Overview</TabsTrigger>
            <TabsTrigger value="llm-calls">LLM Calls</TabsTrigger>
            <TabsTrigger value="resources">Resources</TabsTrigger>
          </TabsList>
          <TabsContent value="overview" className="flex flex-col gap-3 pt-4">
            <p className="text-sm">{node.detail}</p>
            <p className="text-sm text-muted-foreground">{detail}</p>
            <div className="grid grid-cols-[auto_1fr] items-baseline gap-x-3 gap-y-2 text-xs text-muted-foreground">
              <span>Reads</span>
              <AgenticPills items={node.reads} />
              <span>Writes</span>
              <AgenticPills items={node.writes} />
              <span>LLM</span>
              <span className="text-sm text-foreground">{node.llm}</span>
            </div>
          </TabsContent>
          <TabsContent value="llm-calls" className="flex flex-col gap-3 pt-4">
            <section aria-label="Node LLM usage" className="flex flex-col gap-3">
              <div>
                <h3 className="text-sm font-medium">LLM usage</h3>
                <p className="mt-1 text-xs text-muted-foreground">
                  Calls and token counts recorded for this graph stage.
                </p>
              </div>
              <PipelineUsageBreakdown
                usage={usageQuery.data}
                nodeIds={usageCounterIds}
                hasRun={runId !== null}
                loading={usageQuery.isPending}
                failed={usageQuery.isError}
                errorMessage={usageQuery.isError ? apiErrorMessage(usageQuery.error) : null}
                onRetry={() => void usageQuery.refetch()}
                emptyMessage="Usage appears here when Distill has a run."
                noCallsMessage={
                  usageCounterIds.length === 0
                    ? "This deterministic stage does not make LLM calls."
                    : "No LLM calls were recorded for this stage. It may reuse saved unit results; otherwise, its configured agent call did not reach the usage counter."
                }
              />
            </section>
          </TabsContent>
          <TabsContent value="resources" className="pt-4">
            <section aria-label="Agents, skills, and tools">
              <AgenticNodeDetailsList resources={node.resources} />
            </section>
          </TabsContent>
        </Tabs>
      </div>
    </SideSheet>
  );
}

function DistillGraphNodeSheet({
  node,
  graph,
  status,
  runStatus,
  bookId,
  runId,
  onPlayNode,
  replayDisabled,
  replayPending,
  replayPendingNodeId,
  onClose,
}: {
  node: DistillGraphNode;
  graph: DistillGraphLevel | null;
  status: AgenticNodeStatus;
  runStatus: DistillRun["status"] | null;
  bookId: string;
  runId: string | null;
  onPlayNode?: (nodeId: string) => void;
  replayDisabled: boolean;
  replayPending: boolean;
  replayPendingNodeId: string | null;
  onClose: () => void;
}) {
  const outgoing = graph?.edges.filter((edge) => edge.source === node.id) ?? [];
  const incoming = graph?.edges.filter((edge) => edge.target === node.id) ?? [];
  const isDispatcher = node.id === "dispatch_parallel_stages";
  const usageCounterIds = isDispatcher ? DISTILL_DISPATCH_USAGE_COUNTERS : [];
  const detail =
    node.kind === "boundary"
      ? node.id === "__start__"
        ? "LangGraph entry point for this graph level. Conditional routes may skip work that is already complete."
        : "LangGraph terminal point for this graph level."
      : isDispatcher
        ? "Checkpointed graph control that routes normal runs through chapter retrieval and report synthesis; chapter visuals fan out after verified research is ready."
        : node.kind === "control"
          ? "Checkpointed control node that routes or schedules work without making an LLM call."
          : "Stage registered in the current LangGraph workflow.";

  return (
    <SideSheet
      title={node.label}
      subtitle={
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <AgenticStatusBadge status={status} />
          <span className="font-mono">distill · {node.id}</span>
        </span>
      }
      closeLabel="Close node details"
      onClose={onClose}
    >
      <Tabs defaultValue="overview" className="w-full">
        <TabsList aria-label="Node details">
          <TabsTrigger value="overview">Overview</TabsTrigger>
          {isDispatcher ? <TabsTrigger value="llm-calls">LLM Calls</TabsTrigger> : null}
        </TabsList>
        <TabsContent value="overview" className="flex flex-col gap-4 pt-4">
          <p className="text-sm">
            {runStatus === "done" && status === "pending"
              ? "This graph node was not reached by the completed run path."
              : detail}
          </p>
          <p className="text-xs text-muted-foreground">
            {node.kind === "boundary"
              ? "Boundary node · no replay action."
              : node.kind === "control"
                ? node.replayable
                  ? "Control node · replay restarts this checkpoint and its downstream work."
                  : "Control node · not replayable."
                : node.replayable
                  ? "Stage · replay restarts this checkpoint and its downstream work."
                  : "Stage · not replayable."}
          </p>
          {node.replayable && onPlayNode ? (
            <AgenticReplayButton
              label={node.label}
              onPlay={() => onPlayNode(node.id)}
              pending={replayPending && replayPendingNodeId === node.id}
              disabled={replayDisabled || replayPending}
            />
          ) : null}
          <section className="rounded-sm border border-border bg-card p-3">
            <h3 className="text-sm font-medium">Graph connections</h3>
            <ul className="mt-2 flex flex-col gap-1 text-sm text-muted-foreground">
              {incoming.map((edge) => (
                <li key={`in-${edge.source}-${edge.target}`}>
                  <span className="text-xs">{edge.kind} from </span>
                  <code className="font-mono text-xs">{edge.source}</code>
                </li>
              ))}
              {outgoing.map((edge) => (
                <li key={`out-${edge.source}-${edge.target}`}>
                  <span className="text-xs">{edge.kind} to </span>
                  <code className="font-mono text-xs">{edge.target}</code>
                </li>
              ))}
            </ul>
          </section>
        </TabsContent>
        {isDispatcher ? (
          <TabsContent value="llm-calls" className="pt-4">
            <DistillNodeUsage
              bookId={bookId}
              runId={runId}
              runStatus={runStatus}
              nodeIds={usageCounterIds}
              description="Calls and token counts from the report and visual stages routed after this checkpoint."
              emptyMessage="Usage appears here when Distill has a run."
              noCallsMessage="No LLM calls have been recorded for the dispatched branches."
            />
          </TabsContent>
        ) : null}
      </Tabs>
    </SideSheet>
  );
}

function DistillNodeUsage({
  bookId,
  runId,
  runStatus,
  nodeIds,
  description,
  emptyMessage,
  noCallsMessage,
}: {
  bookId: string;
  runId: string | null;
  runStatus: DistillRun["status"] | null;
  nodeIds: readonly string[];
  description: string;
  emptyMessage: string;
  noCallsMessage: string;
}) {
  const usageQuery = useQuery({
    queryKey: ["bd", "pipeline", "usage", bookId, runId] as const,
    queryFn: () => fetchPipelineUsage(bookId, runId ?? ""),
    enabled: runId !== null,
    refetchInterval: runStatus === "queued" || runStatus === "running" ? 3_000 : false,
    retry: false,
  });

  return (
    <section aria-label="Node LLM usage" className="flex flex-col gap-3">
      <div>
        <h3 className="text-sm font-medium">LLM usage</h3>
        <p className="mt-1 text-xs text-muted-foreground">{description}</p>
      </div>
      <PipelineUsageBreakdown
        usage={usageQuery.data}
        nodeIds={nodeIds}
        hasRun={runId !== null}
        loading={usageQuery.isPending}
        failed={usageQuery.isError}
        errorMessage={usageQuery.isError ? apiErrorMessage(usageQuery.error) : null}
        onRetry={() => void usageQuery.refetch()}
        emptyMessage={emptyMessage}
        noCallsMessage={noCallsMessage}
      />
    </section>
  );
}
