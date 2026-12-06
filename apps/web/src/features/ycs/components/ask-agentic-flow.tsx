"use client";

/** Read-only view of the YCS Ask adaptive LangGraph. */

import "@xyflow/react/dist/style.css";
import "./ask-agentic-flow.css";

import {
  BaseEdge,
  Controls,
  type Edge,
  type EdgeProps,
  Handle,
  MarkerType,
  type Node,
  type NodeProps,
  Position,
  ReactFlow,
} from "@xyflow/react";
import { Check, Circle, CircleDot, Info, X } from "lucide-react";

import { ReactFlowNodeInternals } from "@/shared/lib/react-flow-node-internals";

import type { AskAgenticNode, AskAgenticNodeStatus } from "./ask-agentic-types";

const NODE_GAP = 24;
const NODE_WIDTH = 216;
const NODE_HEIGHT = 136;

const POSITIONS: Readonly<Record<string, { x: number; y: number }>> = {
  prepare: { x: 662, y: 0 },
  plan_research: { x: 662, y: 180 },
  direct_answer: { x: 16, y: 325 },
  web_search: { x: 1_074, y: 325 },
  retrieve: { x: 662, y: 325 },
  grade_documents: { x: 662, y: 470 },
  rewrite_query: { x: 250, y: 615 },
  generate: { x: 662, y: 615 },
  synthesize: { x: 1_074, y: 615 },
  fallback_answer: { x: 250, y: 780 },
  critic: { x: 662, y: 780 },
  format_citations: { x: 662, y: 925 },
};

const FLOW_LABELS: Readonly<Record<string, string>> = {
  prepare: "Prepare and route question",
  direct_answer: "Conversation reply",
  web_search: "Search online sources",
  retrieve: "Retrieve transcript evidence",
  plan_research: "Plan mode-specific search",
  grade_documents: "Grade transcript evidence",
  rewrite_query: "Refine the retrieval query",
  fallback_answer: "Answer from available evidence",
  generate: "Generate a grounded answer",
  format_citations: "Format source citations",
  synthesize: "Synthesize findings",
  critic: "Review answer support",
};

const STATUS: Record<AskAgenticNodeStatus, { label: string }> = {
  queued: { label: "Queued" },
  active: { label: "Running" },
  done: { label: "Done" },
  failed: { label: "Failed" },
  cancelled: { label: "Cancelled" },
  skipped: { label: "Not selected" },
};

type AskFlowNodeData = {
  id: string;
  label: string;
  accessibleLabel: string;
  status: AskAgenticNodeStatus;
  activity: string | undefined;
  width: number;
  onOpen: () => void;
};

type AskFlowNode = Node<AskFlowNodeData, "ask-agentic">;

function AskFlowNodeCard({ data }: NodeProps<AskFlowNode>) {
  const state = STATUS[data.status];
  const border =
    data.status === "active"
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
        data-node-id={data.id}
        data-status={data.status}
        style={{ width: data.width, height: NODE_HEIGHT }}
        className={`flex h-full w-full flex-col overflow-hidden rounded-md border bg-card ${border}${data.status === "skipped" ? " opacity-65" : ""}`}
      >
        <button
          type="button"
          onClick={data.onOpen}
          aria-label={`Open ${data.accessibleLabel} node details — ${state.label}`}
          aria-haspopup="dialog"
          className="nodrag nopan pointer-events-auto flex h-full min-h-0 min-w-0 flex-col justify-start overflow-hidden rounded-md px-3 py-2.5 text-left text-foreground hover:bg-muted focus-visible:z-10 focus-visible:outline-2 focus-visible:outline-ring"
        >
          <span className="flex min-w-0 items-center gap-1.5">
            <AskStatusGlyph status={data.status} />
            <span className="min-w-0 truncate text-sm">{data.label}</span>
            <Info aria-hidden className="ml-auto size-3.5 shrink-0 text-muted-foreground" />
          </span>
          <span className="mt-1 truncate font-mono text-xs text-muted-foreground">{data.id}</span>
          <span className="sr-only">— {state.label}</span>
          {data.activity ? (
            <span className="mt-1 w-full truncate font-mono text-xs text-muted-foreground">
              {data.activity}
            </span>
          ) : null}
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

function AskStatusGlyph({ status }: { status: AskAgenticNodeStatus }) {
  if (status === "active") {
    return <CircleDot aria-hidden className="size-3 shrink-0 animate-pulse text-running-text" />;
  }
  if (status === "done") return <Check aria-hidden className="size-3 shrink-0 text-success-text" />;
  if (status === "failed") return <X aria-hidden className="size-3 shrink-0 text-destructive-text" />;
  if (status === "cancelled") return <Circle aria-hidden className="size-3 shrink-0 text-warning-text" />;
  return <Circle aria-hidden className="size-3 shrink-0 text-muted-foreground" />;
}

function FeedbackEdge({ id, sourceX, sourceY, targetX, targetY, markerEnd, style }: EdgeProps) {
  const outsideX = 0;
  const bypassY = targetY - NODE_GAP / 2;
  const path = `M ${sourceX},${sourceY} H ${outsideX} V ${bypassY} H ${targetX} V ${targetY}`;
  return <BaseEdge id={id} path={path} markerEnd={markerEnd} style={style} />;
}

const NODE_TYPES = {
  "ask-agentic": AskFlowNodeCard,
};
const EDGE_TYPES = {
  feedback: FeedbackEdge,
};
const ARROW = { type: MarkerType.ArrowClosed, width: 12, height: 12 } as const;

const LINKS: ReadonlyArray<{
  source: string;
  target: string;
  kind: "route" | "flow" | "fallback" | "feedback";
  sourceHandle?: string;
  targetHandle?: string;
}> = [
  { source: "prepare", target: "plan_research", kind: "flow" },
  {
    source: "plan_research",
    target: "direct_answer",
    kind: "route",
    sourceHandle: "source-bottom-left",
    targetHandle: "target-top",
  },
  {
    source: "plan_research",
    target: "retrieve",
    kind: "route",
    sourceHandle: "source-bottom",
    targetHandle: "target-top",
  },
  {
    source: "plan_research",
    target: "web_search",
    kind: "route",
    sourceHandle: "source-bottom-right",
    targetHandle: "target-top",
  },
  { source: "web_search", target: "fallback_answer", kind: "flow" },
  { source: "retrieve", target: "grade_documents", kind: "flow" },
  {
    source: "grade_documents",
    target: "rewrite_query",
    kind: "flow",
    sourceHandle: "source-left",
    targetHandle: "target-right",
  },
  { source: "grade_documents", target: "generate", kind: "flow" },
  {
    source: "grade_documents",
    target: "fallback_answer",
    kind: "fallback",
    sourceHandle: "source-bottom-left",
    targetHandle: "target-top-right",
  },
  {
    source: "grade_documents",
    target: "synthesize",
    kind: "route",
    sourceHandle: "source-bottom-right",
    targetHandle: "target-top-left",
  },
  {
    source: "rewrite_query",
    target: "retrieve",
    kind: "feedback",
    sourceHandle: "source-left",
    targetHandle: "target-top-left",
  },
  { source: "generate", target: "critic", kind: "flow" },
  { source: "critic", target: "format_citations", kind: "flow" },
  {
    source: "fallback_answer",
    target: "format_citations",
    kind: "flow",
    sourceHandle: "source-right",
    targetHandle: "target-left",
  },
  { source: "synthesize", target: "critic", kind: "flow" },
];

export function AskAgenticFlow({
  nodes,
  onOpen,
}: {
  nodes: readonly AskAgenticNode[];
  onOpen: (nodeId: string) => void;
}) {
  const nodeById = new Map(nodes.map((node) => [node.id, node]));
  const flowNodes: AskFlowNode[] = [];

  for (const node of nodes) {
    const position = POSITIONS[node.id] ?? { x: 8, y: 16 };
    const width = NODE_WIDTH;
    flowNodes.push({
      id: node.id,
      type: "ask-agentic",
      position: { x: position.x, y: position.y },
      width,
      height: NODE_HEIGHT,
      data: {
        id: node.id,
        label: FLOW_LABELS[node.id] ?? node.label,
        accessibleLabel: node.label,
        status: node.status,
        activity: node.activity,
        width,
        onOpen: () => onOpen(node.id),
      },
    });
  }

  const edges: Edge[] = LINKS.flatMap(({ source, target, kind, sourceHandle, targetHandle }) => {
    const sourceNode = nodeById.get(source);
    const targetNode = nodeById.get(target);
    if (!sourceNode || !targetNode) return [];

    const active = sourceNode.status === "done" && targetNode.status === "active";
    const className = active
      ? "ask-agentic-edge-active"
      : kind === "route"
        ? "ask-agentic-edge-branch"
        : kind === "fallback"
          ? "ask-agentic-edge-fallback"
          : kind === "feedback"
            ? "ask-agentic-edge-feedback"
            : "";

    return [
      {
        id: `${source}->${target}`,
        source,
        target,
        type: kind === "feedback" ? "feedback" : "smoothstep",
        ...(sourceHandle ? { sourceHandle } : {}),
        ...(targetHandle ? { targetHandle } : {}),
        markerEnd: ARROW,
        focusable: false,
        className,
      },
    ];
  });

  return (
    <figure
      className="ycs-ask-flow page-scrollable mx-auto h-[min(100vh,1040px)] min-h-[800px] w-full"
      aria-label="YCS Ask LangGraph: prepare and route the question through conversation, transcript retrieval, online source search, or deep research. Drag the canvas to pan; scroll or pinch to zoom, or use the zoom controls."
    >
      <ReactFlow
        nodes={flowNodes}
        edges={edges}
        nodeTypes={NODE_TYPES}
        edgeTypes={EDGE_TYPES}
        fitView
        fitViewOptions={{ padding: 0.08, maxZoom: 0.9 }}
        minZoom={0.18}
        maxZoom={2.25}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
        nodesFocusable={false}
        edgesFocusable={false}
        panOnDrag
        zoomOnScroll
        zoomOnPinch
        zoomOnDoubleClick={false}
        preventScrolling
        proOptions={{ hideAttribution: false }}
      >
        <ReactFlowNodeInternals nodeIds={flowNodes.map((node) => node.id)} revision={flowNodes} />
        <Controls showInteractive={false} position="bottom-right" />
      </ReactFlow>
    </figure>
  );
}
