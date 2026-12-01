"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { apiErrorMessage } from "@/shared/lib/api-error";
import type { StreamStatus } from "@/shared/sse";
import { ActionButton } from "../../components/action-button";
import type { ContentSelection } from "../../entities";
import { SideSheet } from "../../rag/components/side-sheet";
import { DISTILL_NODES, distillNodeViews } from "../domain/distill-progress";
import type { DistillRunViewState } from "../domain/run-state";
import type { DistillRun } from "../entities";
import { STUDY_VIEW_PARAM, type StudyViewId } from "../params";
import { ContentSelectionReview } from "./content-selection-review";
import { DistillRunPanel } from "./distill-run-panel";

/** Study separates the published guide from the Agentic Ingestion page-selection record. */
export function DistillOutputPanel({
  bookId,
  agenticRunId,
  selection,
  selectionPending,
  selectionError,
  onRetrySelection,
  run,
  runState,
  studyView,
  streamStatus,
  runsPending,
  runsError,
  onRetryRuns,
}: {
  bookId: string;
  agenticRunId: string | null;
  selection: ContentSelection | null;
  selectionPending: boolean;
  selectionError: unknown;
  onRetrySelection: () => void;
  run: DistillRun | null;
  runState: DistillRunViewState | null;
  studyView: StudyViewId;
  streamStatus: StreamStatus;
  runsPending: boolean;
  runsError: unknown;
  onRetryRuns: () => void;
}) {
  const router = useRouter();
  const params = useSearchParams();
  const status = runState?.status ?? run?.status ?? null;
  const progress = runState?.progress ?? run?.progress ?? null;
  const guideAvailable = status === "done" && run !== null && runState !== null;
  const pageSelectionSheet =
    studyView === "selection" ? (
      <SideSheet
        title="Page selection"
        subtitle="Review the source-page decisions made by Agentic Ingestion."
        closeLabel="Close page selection"
        onClose={() => {
          const nextParams = new URLSearchParams(params.toString());
          nextParams.delete(STUDY_VIEW_PARAM);
          const query = nextParams.toString();
          router.replace(query ? `/bd/study?${query}` : "/bd/study", { scroll: false });
        }}
      >
        <div className="space-y-3">
          {status === "queued" || status === "running" ? (
            <p role="status" className="text-sm text-muted-foreground">
              {status === "queued"
                ? "Your Learning Guide is queued."
                : "Your Learning Guide is being prepared."}
            </p>
          ) : null}
          {status === "failed" ? (
            <p role="alert" className="text-sm text-destructive-text">
              {runState?.error ?? run?.error ?? "The latest Distill run failed."}
            </p>
          ) : null}
          {status === "cancelled" ? (
            <p role="status" className="text-sm text-muted-foreground">
              The latest Distill run was stopped.
            </p>
          ) : null}
          <p className="text-sm text-muted-foreground">
            {guideAvailable
              ? "This Learning Guide keeps the page selection used for its run. Agentic Ingestion creates page decisions for future guides."
              : "Review which extracted pages Agentic Ingestion selected for Distill. Original book pages remain in the Pages tab."}
          </p>
          <ContentSelectionReview
            bookId={bookId}
            agenticRunId={agenticRunId}
            selection={selection}
            pending={selectionPending}
            error={selectionError}
            onRetry={onRetrySelection}
          />
        </div>
      </SideSheet>
    ) : null;

  if (runsPending) {
    return (
      <>
        <section
          aria-label="Study content"
          role="status"
          className="flex min-h-0 flex-1 items-center justify-center"
        >
          <p className="text-sm text-muted-foreground">Loading Study content…</p>
        </section>
        {pageSelectionSheet}
      </>
    );
  }

  if (runsError) {
    return (
      <>
        <section
          aria-label="Study content"
          role="alert"
          className="flex min-h-0 flex-1 flex-col items-center justify-center gap-3 p-4 text-sm"
        >
          <p className="text-destructive-text">
            Distill results could not be loaded — {apiErrorMessage(runsError)}
          </p>
          <ActionButton onClick={onRetryRuns}>Try again</ActionButton>
        </section>
        {pageSelectionSheet}
      </>
    );
  }

  if (guideAvailable && run && runState) {
    return (
      <>
        <DistillRunPanel bookId={bookId} run={run} state={runState} streamStatus={streamStatus} />
        {pageSelectionSheet}
      </>
    );
  }

  return (
    <>
      <section
        aria-label="Learning Guide status"
        className="flex min-h-0 flex-1 flex-col items-center justify-center p-6 text-center"
      >
        <div aria-live="polite" className="max-w-prose">
          <h2 className="text-lg font-semibold tracking-tight">
            {status === "queued" || status === "running"
              ? status === "queued"
                ? "Learning Guide queued"
                : "Learning Guide in progress"
              : status === "failed"
                ? "Learning Guide run failed"
                : status === "cancelled"
                  ? "Learning Guide run stopped"
                  : "Learning Guide not available yet"}
          </h2>
          {status === "queued" || status === "running" ? (
            <DistillWorkflowProgress status={status} progress={progress} />
          ) : (
            <p className="mt-2 text-sm text-muted-foreground">
              {status === "failed"
                ? (runState?.error ?? run?.error ?? "The latest Distill run failed.")
                : status === "cancelled"
                  ? "Open Distill to resume the saved run."
                  : "Complete Ingestion and start a Distill run to create a Learning Guide."}
            </p>
          )}
          {streamStatus === "reconnecting" ? (
            <p className="mt-2 text-xs text-warning-text">Connection lost — reconnecting to run updates…</p>
          ) : null}
        </div>
      </section>
      {pageSelectionSheet}
    </>
  );
}

function DistillWorkflowProgress({
  status,
  progress,
}: {
  status: "queued" | "running";
  progress: DistillRun["progress"] | null;
}) {
  const nodeViews = distillNodeViews(status, progress);
  const stageProgress = nodeViews.reduce(
    (total, node) => total + stageCompletion(node.id, node.status, node.progress, progress),
    0,
  );
  const completedStageCount = nodeViews.filter(
    (node) => stageCompletion(node.id, node.status, node.progress, progress) >= 1,
  ).length;
  const percent = Math.round((stageProgress / DISTILL_NODES.length) * 100);
  const activeNode =
    DISTILL_NODES.find((node) => node.id === progress?.current_node) ??
    DISTILL_NODES.find((node) => nodeViews.find((view) => view.id === node.id)?.status === "running");
  const activeView = nodeViews.find((node) => node.id === activeNode?.id);
  const activeStage = activeNode?.label ?? "Distill is processing the Learning Guide";
  const activeTask = activeView?.progress;
  const currentTask = activeNode
    ? (progress?.active_tasks[activeNode.id] ??
      (progress?.current_node === activeNode.id ? progress.current_task : null))
    : progress?.current_task;

  return (
    <div className="mt-5 w-full max-w-prose space-y-2 text-left">
      <div className="flex items-center justify-between gap-3 text-xs">
        <span className="font-medium text-foreground">Distill workflow</span>
        <span className="tabular-nums text-muted-foreground">{percent}%</span>
      </div>
      <div
        role="progressbar"
        aria-label="Learning Guide workflow progress"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-valuetext={`${completedStageCount} of ${DISTILL_NODES.length} workflow stages complete; ${activeStage} is active.`}
        className="h-2 w-full overflow-hidden rounded-sm bg-muted"
      >
        <div className="h-full bg-primary" style={{ width: `${percent}%` }} />
      </div>
      <p className="text-xs text-muted-foreground">
        {completedStageCount} of {DISTILL_NODES.length} workflow stages complete
      </p>
      <div className="space-y-1 text-sm">
        <p className="font-medium text-foreground">
          {status === "queued" ? "Waiting for a worker" : activeStage}
        </p>
        {status === "running" ? (
          <p className="break-words text-muted-foreground">
            {activeTask && activeTask.total > 0
              ? `${activeTask.current.toLocaleString()} of ${activeTask.total.toLocaleString()} ${activeTask.label}`
              : (currentTask ?? "The run is active; detailed stage progress is still arriving.")}
          </p>
        ) : (
          <p className="text-muted-foreground">Distill will begin when a worker is available.</p>
        )}
      </div>
    </div>
  );
}

function isStageComplete(
  nodeId: string,
  status: ReturnType<typeof distillNodeViews>[number]["status"],
  progress: DistillRun["progress"] | null,
): boolean {
  return status === "done" || progress?.node_status[nodeId] === "skipped";
}

function stageCompletion(
  nodeId: string,
  status: ReturnType<typeof distillNodeViews>[number]["status"],
  nodeProgress: ReturnType<typeof distillNodeViews>[number]["progress"],
  progress: DistillRun["progress"] | null,
): number {
  if (isStageComplete(nodeId, status, progress)) return 1;

  const recorded = progress?.node_progress?.[nodeId];
  if (recorded && recorded.total_count > 0) {
    return Math.min(recorded.completed_count, recorded.total_count) / recorded.total_count;
  }
  if (nodeProgress && nodeProgress.total > 0) {
    return Math.min(nodeProgress.current, nodeProgress.total) / nodeProgress.total;
  }
  if (!progress) return 0;
  if (nodeId === "extract_unit" && progress.total_units > 0) {
    return Math.min(progress.completed_extractions, progress.total_units) / progress.total_units;
  }
  if (nodeId === "verify_unit" && progress.total_units > 0) {
    return Math.min(progress.completed_units, progress.total_units) / progress.total_units;
  }
  if (progress.total_chapters <= 0) return 0;
  if (nodeId === "prepare_chapters") {
    return Math.min(progress.completed_chapters, progress.total_chapters) / progress.total_chapters;
  }
  if (nodeId === "synthesize_chapter") {
    return Math.min(progress.completed_chapter_guides, progress.total_chapters) / progress.total_chapters;
  }
  if (nodeId === "build_chapter_visuals") {
    return Math.min(progress.completed_chapter_visuals, progress.total_chapters) / progress.total_chapters;
  }
  return 0;
}
