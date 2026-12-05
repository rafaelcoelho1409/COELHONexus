"use client";

/** The Agentic AI graph drawn with React Flow using fixed positions (nothing
 * moves when a status changes), a button per node that opens details or a subgraph, a separate replay action, a glyph for the
 * state, a headline number once the node is done and a live line while it runs. The edge into the node now running
 * is highlighted. Loaded
 * lazily (`next/dynamic`), so the graph library stays out of every other page's JavaScript. */

import "@xyflow/react/dist/style.css";
import "./agentic-flow.css";

import {
  BaseEdge,
  Controls,
  type Edge,
  type EdgeProps,
  type FitViewOptions,
  Handle,
  MarkerType,
  type Node,
  type NodeProps,
  Position,
  ReactFlow,
} from "@xyflow/react";
import { Info } from "lucide-react";

import { ReactFlowNodeInternals } from "@/shared/lib/react-flow-node-internals";

import type { AgenticNodeStatus, AgenticNodeView } from "../domain/agentic-progress";
import {
  AGENTIC_STATUS_LABEL,
  AgenticNodeProgressBar,
  AgenticReplayButton,
  AgenticStatusGlyph,
} from "./agentic-parts";

/** Compact nodes leave operational resources to the node side view; progress remains in the node. */
const NODE_WIDTH = 216;
const NODE_HEIGHT = 136;
const NODE_GAP = 30;
const PADDING = 16;
export type AgenticFlowConnection = {
  source: string;
  target: string;
  label?: string;
  sourceHandle?: string;
  targetHandle?: string;
  feedback?: boolean;
};
export type AgenticFlowPosition = { x: number; y: number };
export type AgenticFlowGroup = AgenticFlowPosition & {
  id: string;
  label: string;
  width: number;
  height: number;
  status?: AgenticNodeStatus;
  statusLabel?: string;
  onOpen?: () => void;
};
type AgenticFlowData = {
  nodeId: string;
  label: string;
  kind: AgenticNodeView["kind"];
  status: AgenticNodeStatus;
  statusLabel: string;
  kpi: string | null;
  liveLine: string | null;
  progress: AgenticNodeView["progress"];
  onOpen: () => void;
  onPlay?: () => void;
  playDisabled: boolean;
  playPending: boolean;
  replayPending: boolean;
};
type AgenticFlowGroupData = Pick<AgenticFlowGroup, "label" | "status" | "statusLabel" | "onOpen">;
type AgenticFlowStageNode = Node<AgenticFlowData, "agentic">;
type AgenticFlowGroupNode = Node<AgenticFlowGroupData, "group">;
type AgenticFlowNode = AgenticFlowStageNode | AgenticFlowGroupNode;

/** The title and metrics remain clickable; replay has its own header cell with no overlapping hit area. */
function AgenticNodeCard({ data }: NodeProps<AgenticFlowStageNode>) {
  const borderTone =
    data.status === "running"
      ? "border-running"
      : data.status === "failed"
        ? "border-destructive"
        : "border-border";

  return (
    <>
      <Handle id="target-top" type="target" position={Position.Top} isConnectable={false} />
      <Handle
        id="target-top-left"
        type="target"
        position={Position.Top}
        style={{ left: "35%" }}
        isConnectable={false}
      />
      <Handle
        id="target-top-right"
        type="target"
        position={Position.Top}
        style={{ left: "65%" }}
        isConnectable={false}
      />
      <Handle
        id="target-bottom-left"
        type="target"
        position={Position.Bottom}
        style={{ left: "35%" }}
        isConnectable={false}
      />
      <Handle id="target-left" type="target" position={Position.Left} isConnectable={false} />
      <Handle id="target-right" type="target" position={Position.Right} isConnectable={false} />
      <div
        data-node-id={data.nodeId}
        className={`flex h-full w-full flex-col overflow-hidden rounded-md border bg-card ${borderTone}`}
        style={{ width: NODE_WIDTH, height: NODE_HEIGHT }}
      >
        {data.onPlay ? (
          <div className="flex min-h-9 items-center gap-1 border-b border-border/60 px-1.5">
            <button
              type="button"
              onClick={data.onOpen}
              aria-label={`Open ${data.label} node details — ${data.statusLabel}`}
              aria-haspopup="dialog"
              className="nodrag nopan pointer-events-auto flex min-w-0 flex-1 items-center gap-1.5 rounded-sm px-1 text-left hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring"
            >
              <AgenticStatusGlyph status={data.status} />
              <span className="min-w-0 truncate text-sm">{data.label}</span>
              <span className="sr-only">— {data.statusLabel}</span>
              <Info aria-hidden className="ml-auto size-3.5 shrink-0 text-muted-foreground" />
            </button>
            <AgenticReplayButton
              label={data.label}
              onPlay={data.onPlay}
              pending={data.playPending}
              disabled={data.playDisabled || data.replayPending}
            />
          </div>
        ) : null}
        <button
          type="button"
          data-status={data.status}
          onClick={data.onOpen}
          aria-label={
            data.onPlay
              ? `Open ${data.label} node progress details`
              : data.kind === "subgraph"
                ? `Open ${data.label} subgraph`
                : `Open ${data.label} details — ${data.statusLabel}`
          }
          aria-haspopup="dialog"
          className={`nodrag nopan pointer-events-auto flex min-h-0 min-w-0 flex-1 flex-col justify-start overflow-hidden text-left hover:bg-muted focus-visible:z-10 focus-visible:outline-2 focus-visible:outline-ring ${
            data.onPlay ? "px-3 py-2" : "h-full rounded-md px-3 py-2.5"
          }`}
        >
          <span className="flex min-w-0 flex-col gap-y-1">
            {!data.onPlay ? (
              <span className="flex items-center gap-1.5">
                <AgenticStatusGlyph status={data.status} />
                <span className="min-w-0 truncate text-sm">{data.label}</span>
                <span className="sr-only">— {data.statusLabel}</span>
                <Info aria-hidden className="ml-auto size-3.5 shrink-0 text-muted-foreground" />
              </span>
            ) : null}
            <span className="truncate font-mono text-xs text-muted-foreground">{data.nodeId}</span>
            {data.kind && data.kind !== "stage" ? (
              <span className="truncate text-[10px] uppercase tracking-wide text-muted-foreground">
                {data.kind}
              </span>
            ) : null}
            {data.kpi ? <span className="truncate text-xs text-muted-foreground">{data.kpi}</span> : null}
            {data.liveLine ? (
              <span className="truncate font-mono text-xs text-muted-foreground">{data.liveLine}</span>
            ) : null}
            {data.progress ? (
              <span className="mt-auto block">
                <AgenticNodeProgressBar label={data.label} progress={data.progress} />
              </span>
            ) : null}
          </span>
        </button>
      </div>
      <Handle id="source-bottom" type="source" position={Position.Bottom} isConnectable={false} />
      <Handle
        id="source-bottom-left"
        type="source"
        position={Position.Bottom}
        style={{ left: "35%" }}
        isConnectable={false}
      />
      <Handle
        id="source-bottom-right"
        type="source"
        position={Position.Bottom}
        style={{ left: "65%" }}
        isConnectable={false}
      />
      <Handle id="source-left" type="source" position={Position.Left} isConnectable={false} />
      <Handle id="source-right" type="source" position={Position.Right} isConnectable={false} />
    </>
  );
}

function AgenticFlowGroupCard({ data }: NodeProps<AgenticFlowGroupNode>) {
  return (
    <>
      <Handle id="target-top" type="target" position={Position.Top} isConnectable={false} />
      <Handle id="target-left" type="target" position={Position.Left} isConnectable={false} />
      <Handle id="source-bottom" type="source" position={Position.Bottom} isConnectable={false} />
      <Handle id="source-right" type="source" position={Position.Right} isConnectable={false} />
      <div
        role={!data.onOpen ? "group" : undefined}
        aria-label={!data.onOpen ? data.label : undefined}
        className="pointer-events-none relative h-full rounded-md border border-dashed border-border bg-muted/30"
      >
        {data.onOpen ? (
          <button
            type="button"
            onClick={data.onOpen}
            aria-label={`Open ${data.label} node details — ${data.statusLabel ?? "Waiting"}`}
            aria-haspopup="dialog"
            className="nodrag nopan pointer-events-auto absolute left-2 top-1 inline-flex min-h-9 items-center gap-1.5 rounded-sm px-1.5 text-left font-mono text-xs text-muted-foreground hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring"
          >
            {data.status ? <AgenticStatusGlyph status={data.status} /> : null}
            <span>{data.label}</span>
          </button>
        ) : (
          <span className="absolute left-3 top-2 font-mono text-xs text-muted-foreground">{data.label}</span>
        )}
      </div>
    </>
  );
}

// Stable identity: React Flow re-registers its types whenever this object changes.
const NODE_TYPES = { agentic: AgenticNodeCard, group: AgenticFlowGroupCard };

/** Return Ask retry edges around the left margin and back into the earlier node from below. */
function AgenticFeedbackEdge({ sourceX, sourceY, targetX, targetY, markerEnd, style }: EdgeProps) {
  const outsideX = Math.min(sourceX, targetX) - NODE_GAP;
  const bypassY = targetY + NODE_GAP / 2;
  const path = `M ${sourceX},${sourceY} H ${outsideX} V ${bypassY} H ${targetX} V ${targetY}`;

  return <BaseEdge path={path} markerEnd={markerEnd} style={style} />;
}

const EDGE_TYPES = { feedback: AgenticFeedbackEdge };

const ARROW = { type: MarkerType.ArrowClosed, width: 14, height: 14 } as const;

export function AgenticFlow({
  views,
  onOpenNode,
  onPlayNode,
  replayDisabled = false,
  replayPending = false,
  replayPendingNodeId = null,
  ariaLabel = "Book Distiller agentic ingestion graph",
  connections,
  positions,
  groups,
  className,
  fitView = false,
  fitViewOptions,
  preventScrolling = true,
}: {
  views: readonly AgenticNodeView[];
  onOpenNode: (nodeId: string) => void;
  onPlayNode?: (nodeId: string) => void;
  replayDisabled?: boolean;
  replayPending?: boolean;
  replayPendingNodeId?: string | null;
  ariaLabel?: string;
  /** Supply the LangGraph topology for DAGs; when omitted, nodes remain connected in list order. */
  connections?: readonly AgenticFlowConnection[];
  /** Supply node coordinates for DAG layouts; omitted nodes use the standard vertical layout. */
  positions?: Readonly<Record<string, AgenticFlowPosition>>;
  /** Add boundaries around nested graphs; a status-enabled boundary can open its parent node details. */
  groups?: readonly AgenticFlowGroup[];
  className?: string;
  fitView?: boolean;
  fitViewOptions?: FitViewOptions;
  /** Allow wheel gestures over the graph to scroll its page instead of being consumed by the canvas. */
  preventScrolling?: boolean;
}) {
  const groupNodes: AgenticFlowGroupNode[] = (groups ?? []).map((group) => ({
    id: group.id,
    type: "group",
    position: { x: group.x, y: group.y },
    width: group.width,
    height: group.height,
    zIndex: -1,
    selectable: false,
    draggable: false,
    data: {
      label: group.label,
      status: group.status,
      statusLabel: group.statusLabel,
      onOpen: group.onOpen,
    },
  }));
  const stageNodes: AgenticFlowStageNode[] = views.map((view, index) => ({
    id: view.id,
    type: "agentic",
    position: positions?.[view.id] ?? { x: PADDING, y: PADDING + index * (NODE_HEIGHT + NODE_GAP) },
    width: NODE_WIDTH,
    height: NODE_HEIGHT,
    data: {
      nodeId: view.id,
      label: view.label,
      kind: view.kind,
      status: view.status,
      statusLabel: view.statusLabel ?? AGENTIC_STATUS_LABEL[view.status],
      kpi: view.kpi,
      liveLine: view.liveLine,
      progress: view.progress,
      onOpen: () => onOpenNode(view.id),
      ...(onPlayNode && view.replayable !== false ? { onPlay: () => onPlayNode(view.id) } : {}),
      playDisabled: replayDisabled,
      playPending: replayPending && replayPendingNodeId === view.id,
      replayPending,
    },
  }));
  const nodes: AgenticFlowNode[] = [...groupNodes, ...stageNodes];
  const flowConnections: readonly AgenticFlowConnection[] =
    connections ??
    views.slice(0, -1).flatMap((view, index) => {
      const next = views[index + 1];
      return next ? [{ source: view.id, target: next.id }] : [];
    });
  const statusById = new Map(views.map((view) => [view.id, view.status]));
  for (const group of groups ?? []) {
    if (group.status) statusById.set(group.id, group.status);
  }
  const edges: Edge[] = flowConnections.flatMap(
    ({ source, target, sourceHandle, targetHandle, feedback, label }) => {
      if (!statusById.has(source) || !statusById.has(target)) return [];
      const active = statusById.get(source) === "done" && statusById.get(target) === "running";
      return [
        {
          id: `${source}->${target}`,
          source,
          target,
          sourceHandle,
          targetHandle,
          label,
          labelStyle: { fill: "var(--muted-foreground)", fontSize: 10 },
          labelBgStyle: { fill: "var(--background)", fillOpacity: 0.9 },
          type: feedback ? "feedback" : connections ? "smoothstep" : "default",
          markerEnd: ARROW,
          focusable: false,
          className: [feedback ? "agentic-edge-feedback" : "", active ? "agentic-edge-active" : ""]
            .filter(Boolean)
            .join(" "),
        },
      ];
    },
  );

  return (
    <figure
      className={`bd-agentic-flow mx-auto w-full min-w-0 ${className ?? "h-[min(76vh,880px)] min-h-[440px]"}`}
      aria-label={ariaLabel}
    >
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={NODE_TYPES}
        edgeTypes={EDGE_TYPES}
        defaultViewport={{ x: 0, y: 0, zoom: 0.82 }}
        fitView={fitView}
        fitViewOptions={fitViewOptions}
        minZoom={0.18}
        maxZoom={2.25}
        nodesDraggable={false}
        nodesConnectable={false}
        nodesFocusable={false}
        edgesFocusable={false}
        elementsSelectable={false}
        panOnDrag
        zoomOnScroll
        zoomOnPinch
        zoomOnDoubleClick={false}
        preventScrolling={preventScrolling}
        proOptions={{ hideAttribution: false }}
      >
        <ReactFlowNodeInternals nodeIds={nodes.map((node) => node.id)} revision={nodes} />
        <Controls showInteractive={false} position="bottom-right" />
      </ReactFlow>
    </figure>
  );
}
