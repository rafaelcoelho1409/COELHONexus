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

const FLOW_RIGHT_GUTTER = 1_080;
const NODE_GAP = 24;
const NODE_WIDTH = 216;
const NODE_HEIGHT = 136;
const END_WIDTH = 56;
const END_HEIGHT = 32;

const POSITIONS: Readonly<Record<string, { x: number; y: number; width?: number }>> = {
  prepare: { x: 280, y: 16, width: 448 },
  direct_answer: { x: 8, y: 184 },
  retrieve: { x: 280, y: 184 },
  plan_research: { x: 816, y: 184 },
  grade_documents: { x: 280, y: 328 },
  run_subagents: { x: 816, y: 328 },
  rewrite_query: { x: 552, y: 472 },
  generate: { x: 280, y: 472 },
  synthesize: { x: 816, y: 472 },
  fallback_answer: { x: 552, y: 616 },
  check_hallucination: { x: 280, y: 616 },
  critic: { x: 816, y: 616 },
  corroborate: { x: 552, y: 760 },
  format_citations: { x: 280, y: 760 },
};

const END_POSITIONS = {
  end_conversation: { x: 88, y: 336, label: "END · conversation" },
  end_fallback: { x: 632, y: 776, label: "END · limited evidence" },
  end_standard: { x: 360, y: 912, label: "END · standard" },
  end_deep: { x: 916, y: 768, label: "END · deep research" },
} as const;

const FLOW_LABELS: Readonly<Record<string, string>> = {
  prepare: "Prepare and route question",
  direct_answer: "Conversation reply",
  retrieve: "Retrieve transcript evidence",
  grade_documents: "Grade transcript evidence",
  rewrite_query: "Refine the retrieval query",
  fallback_answer: "Answer with limited evidence",
  generate: "Generate a grounded answer",
  check_hallucination: "Verify transcript support",
  corroborate: "Corroborate an uncertain answer",
  format_citations: "Format video citations",
  plan_research: "Plan focused research",
  run_subagents: "Research sub-questions",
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
type AskFlowEndData = { label: string };
type AskFlowEndNode = Node<AskFlowEndData, "ask-agentic-end">;
type AskFlowGroupData = { label: string };
type AskFlowGroupNode = Node<AskFlowGroupData, "ask-agentic-group">;
type AskFlowGraphNode = AskFlowNode | AskFlowEndNode | AskFlowGroupNode;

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
            <span className="mt-1 w-full truncate font-mono text-xs text-muted-foreground">{data.activity}</span>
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

function AskFlowEndCard({ data }: NodeProps<AskFlowEndNode>) {
  return (
    <>
      <Handle type="target" position={Position.Top} isConnectable={false} />
      <div
        role="img"
        aria-label={data.label}
        style={{ width: END_WIDTH, height: END_HEIGHT }}
        className="flex items-center justify-center rounded-full border border-dashed border-border bg-muted text-xs font-medium text-muted-foreground"
      >
        END
      </div>
    </>
  );
}

function AskFlowGroupCard({ data }: NodeProps<AskFlowGroupNode>) {
  return (
    <div
      role="group"
      aria-label={data.label}
      className="pointer-events-none relative h-full w-full rounded-md border border-dashed border-border bg-muted/30"
    >
      <span className="absolute top-2 left-3 font-mono text-xs text-muted-foreground">{data.label}</span>
    </div>
  );
}

function DeepRouteEdge({ id, sourceX, sourceY, targetX, targetY, markerEnd, style }: EdgeProps) {
  const gutter = -16;
  const path = `M ${sourceX},${sourceY} H ${gutter} V ${targetY} H ${targetX}`;
  return <BaseEdge id={id} path={path} markerEnd={markerEnd} style={style} />;
}

function FeedbackEdge({ id, sourceX, sourceY, targetX, targetY, markerEnd, style }: EdgeProps) {
  const outsideX = 0;
  const bypassY = targetY + NODE_GAP / 2;
  const path = `M ${sourceX},${sourceY} H ${outsideX} V ${bypassY} H ${targetX} V ${targetY}`;
  return <BaseEdge id={id} path={path} markerEnd={markerEnd} style={style} />;
}

function HallucinationRetryEdge({ id, sourceX, sourceY, targetX, targetY, markerEnd, style }: EdgeProps) {
  const outsideX = FLOW_RIGHT_GUTTER;
  const bypassY = targetY - NODE_GAP / 2;
  const path = `M ${sourceX},${sourceY} H ${outsideX} V ${bypassY} H ${targetX} V ${targetY}`;
  return <BaseEdge id={id} path={path} markerEnd={markerEnd} style={style} />;
}

const NODE_TYPES = {
  "ask-agentic": AskFlowNodeCard,
  "ask-agentic-end": AskFlowEndCard,
  "ask-agentic-group": AskFlowGroupCard,
};
const EDGE_TYPES = {
  "deep-route": DeepRouteEdge,
  feedback: FeedbackEdge,
  "feedback-right": HallucinationRetryEdge,
};
const ARROW = { type: MarkerType.ArrowClosed, width: 12, height: 12 } as const;

const LINKS: ReadonlyArray<{
  source: string;
  target: string;
  kind: "route" | "flow" | "fallback" | "deep-route" | "feedback" | "feedback-right" | "end";
  sourceHandle?: string;
  targetHandle?: string;
}> = [
  {
    source: "prepare",
    target: "direct_answer",
    kind: "route",
    sourceHandle: "source-bottom-left",
    targetHandle: "target-top",
  },
  {
    source: "prepare",
    target: "retrieve",
    kind: "route",
    sourceHandle: "source-bottom-right",
    targetHandle: "target-top",
  },
  {
    source: "prepare",
    target: "plan_research",
    kind: "deep-route",
    sourceHandle: "source-left",
    targetHandle: "target-left",
  },
  {
    source: "direct_answer",
    target: "retrieve",
    kind: "fallback",
    sourceHandle: "source-right",
    targetHandle: "target-left",
  },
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
    source: "rewrite_query",
    target: "retrieve",
    kind: "feedback",
    sourceHandle: "source-left",
    targetHandle: "target-bottom-left",
  },
  { source: "generate", target: "check_hallucination", kind: "flow" },
  {
    source: "check_hallucination",
    target: "rewrite_query",
    kind: "feedback-right",
    sourceHandle: "source-right",
    targetHandle: "target-top",
  },
  {
    source: "check_hallucination",
    target: "corroborate",
    kind: "fallback",
    sourceHandle: "source-left",
    targetHandle: "target-right",
  },
  { source: "check_hallucination", target: "format_citations", kind: "flow" },
  {
    source: "corroborate",
    target: "format_citations",
    kind: "flow",
    sourceHandle: "source-right",
    targetHandle: "target-left",
  },
  { source: "plan_research", target: "run_subagents", kind: "flow" },
  { source: "run_subagents", target: "synthesize", kind: "flow" },
  { source: "synthesize", target: "critic", kind: "flow" },
  { source: "direct_answer", target: "end_conversation", kind: "end" },
  { source: "fallback_answer", target: "end_fallback", kind: "end" },
  { source: "format_citations", target: "end_standard", kind: "end" },
  { source: "critic", target: "end_deep", kind: "end" },
];

export function AskAgenticFlow({
  nodes,
  onOpen,
}: {
  nodes: readonly AskAgenticNode[];
  onOpen: (nodeId: string) => void;
}) {
  const nodeById = new Map(nodes.map((node) => [node.id, node]));
  const flowNodes: AskFlowGraphNode[] = [
    {
      id: "standard-subgraph",
      type: "ask-agentic-group",
      position: { x: 264, y: 136 },
      width: 504,
      height: 808,
      zIndex: -1,
      draggable: false,
      selectable: false,
      focusable: false,
      style: { width: 504, height: 808 },
      data: { label: "Standard transcript RAG" },
    },
    {
      id: "deep-subgraph",
      type: "ask-agentic-group",
      position: { x: 800, y: 136 },
      width: 256,
      height: 664,
      zIndex: -1,
      draggable: false,
      selectable: false,
      focusable: false,
      style: { width: 256, height: 664 },
      data: { label: "Deep research" },
    },
  ];

  for (const node of nodes) {
    const position = POSITIONS[node.id] ?? { x: 8, y: 16, width: NODE_WIDTH };
    const width = position.width ?? NODE_WIDTH;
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

  for (const [id, position] of Object.entries(END_POSITIONS)) {
    flowNodes.push({
      id,
      type: "ask-agentic-end",
      position: { x: position.x, y: position.y },
      width: END_WIDTH,
      height: END_HEIGHT,
      data: { label: position.label },
    });
  }

  const edges: Edge[] = LINKS.flatMap(({ source, target, kind, sourceHandle, targetHandle }) => {
    const sourceNode = nodeById.get(source);
    const targetNode = nodeById.get(target);
    if (!sourceNode || (!targetNode && kind !== "end")) return [];

    const active = sourceNode.status === "done" && targetNode?.status === "active";
    const className = active
      ? "ask-agentic-edge-active"
      : kind === "route" || kind === "deep-route"
        ? "ask-agentic-edge-branch"
        : kind === "fallback"
          ? "ask-agentic-edge-fallback"
          : kind === "feedback" || kind === "feedback-right"
            ? "ask-agentic-edge-feedback"
            : kind === "end"
              ? "ask-agentic-edge-terminal"
              : "";

    return [
      {
        id: `${source}->${target}`,
        source,
        target,
        type:
          kind === "deep-route"
            ? "deep-route"
            : kind === "feedback-right"
              ? "feedback-right"
              : kind === "feedback"
                ? "feedback"
                : "smoothstep",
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
      className="ycs-ask-flow mx-auto h-[min(100vh,1040px)] min-h-[800px] w-full"
      aria-label="YCS Ask LangGraph: prepare and route the question, then run conversation, transcript retrieval and verification, or deep research. Terminal paths end at END."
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
        panOnDrag={false}
        zoomOnScroll={false}
        zoomOnPinch={false}
        zoomOnDoubleClick={false}
        preventScrolling={false}
        proOptions={{ hideAttribution: false }}
      >
        <ReactFlowNodeInternals nodeIds={flowNodes.map((node) => node.id)} revision={flowNodes} />
        <Controls showInteractive={false} position="bottom-right" />
      </ReactFlow>
    </figure>
  );
}
