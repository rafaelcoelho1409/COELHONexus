import type { AgenticNodeStatus, AgenticNodeView } from "../../domain/agentic-progress";
import { distillGraphEdgeLabel, distillGraphNodeViews } from "./distill-progress";
import type { DistillGraphLevel, DistillGraphManifest, DistillRun } from "../entities";

const NODE_WIDTH = 216;
const NODE_HEIGHT = 136;
const NODE_GAP = 48;
const LAYOUT_PADDING = 24;
const GROUP_PADDING_X = 20;
const GROUP_HEADER_HEIGHT = 44;
const GROUP_PADDING_BOTTOM = 20;

type FlowDirection = "horizontal" | "vertical";

export type DistillGraphGroup = {
  id: string;
  label: string;
  x: number;
  y: number;
  width: number;
  height: number;
  status: AgenticNodeStatus;
};

export type DistillGraphConnection = {
  source: string;
  target: string;
  label?: string;
  sourceHandle: string;
  targetHandle: string;
};

export type DistillGraphCanvas = {
  views: AgenticNodeView[];
  positions: Record<string, { x: number; y: number }>;
  groups: DistillGraphGroup[];
  connections: DistillGraphConnection[];
};

type LayoutUnit = {
  id: string;
  label: string;
  width: number;
  height: number;
  view: AgenticNodeView | undefined;
  child: GraphLayout | null;
};

type GraphLayout = DistillGraphCanvas & {
  width: number;
  height: number;
};

/** Flatten nested Distill graph levels into one canvas, using labeled groups as subgraph containers. */
export function distillGraphCanvas(
  manifest: DistillGraphManifest,
  status: DistillRun["status"] | null,
  progress: DistillRun["progress"] | null,
): DistillGraphCanvas {
  const graphById = new Map(manifest.graphs.map((graph) => [graph.id, graph]));
  const root = graphById.get(manifest.root_graph_id);
  if (!root) return { views: [], positions: {}, groups: [], connections: [] };

  const { views, positions, groups, connections } = layoutGraph(
    root,
    "horizontal",
    new Set(),
    graphById,
    manifest,
    status,
    progress,
  );
  return { views, positions, groups, connections };
}

function layoutGraph(
  graph: DistillGraphLevel,
  direction: FlowDirection,
  ancestors: ReadonlySet<string>,
  graphById: ReadonlyMap<string, DistillGraphLevel>,
  manifest: DistillGraphManifest,
  status: DistillRun["status"] | null,
  progress: DistillRun["progress"] | null,
): GraphLayout {
  if (ancestors.has(graph.id)) {
    return { width: NODE_WIDTH, height: NODE_HEIGHT, views: [], positions: {}, groups: [], connections: [] };
  }

  const nextAncestors = new Set(ancestors);
  nextAncestors.add(graph.id);
  const graphViews = new Map(
    distillGraphNodeViews(graph, manifest, status, progress).map((view) => [view.id, view]),
  );
  const units = graph.nodes.flatMap((node): LayoutUnit[] => {
    if (node.kind === "boundary") return [];

    const view = graphViews.get(node.id);
    if (node.kind !== "subgraph") {
      return [{ id: node.id, label: node.label, width: NODE_WIDTH, height: NODE_HEIGHT, view, child: null }];
    }

    const childGraph = graphById.get(node.id);
    const child = childGraph
      ? layoutGraph(childGraph, "vertical", nextAncestors, graphById, manifest, status, progress)
      : { width: NODE_WIDTH, height: NODE_HEIGHT, views: [], positions: {}, groups: [], connections: [] };
    const childWidth = child?.width ?? NODE_WIDTH;
    const childHeight = child?.height ?? NODE_HEIGHT;
    return [
      {
        id: node.id,
        label: node.label,
        width: childWidth + GROUP_PADDING_X * 2,
        height: childHeight + GROUP_HEADER_HEIGHT + GROUP_PADDING_BOTTOM,
        view,
        child,
      },
    ];
  });

  const unitsById = new Map(units.map((unit) => [unit.id, unit]));
  const ranks = new Map(units.map((unit) => [unit.id, 0]));
  for (let pass = 0; pass < units.length; pass += 1) {
    let changed = false;
    for (const edge of graph.edges) {
      if (!unitsById.has(edge.source) || !unitsById.has(edge.target)) continue;
      const nextRank = (ranks.get(edge.source) ?? 0) + 1;
      if ((ranks.get(edge.target) ?? 0) < nextRank) {
        ranks.set(edge.target, nextRank);
        changed = true;
      }
    }
    if (!changed) break;
  }

  const unitsByRank = new Map<number, LayoutUnit[]>();
  for (const unit of units) {
    const rank = ranks.get(unit.id) ?? 0;
    const rankUnits = unitsByRank.get(rank) ?? [];
    rankUnits.push(unit);
    unitsByRank.set(rank, rankUnits);
  }

  const views: AgenticNodeView[] = [];
  const positions: Record<string, { x: number; y: number }> = {};
  const groups: DistillGraphGroup[] = [];
  const connections: DistillGraphConnection[] = [];

  const placeUnit = (unit: LayoutUnit, x: number, y: number) => {
    if (!unit.child) {
      if (unit.view) {
        views.push(unit.view);
        positions[unit.id] = { x, y };
      }
      return;
    }

    groups.push({
      id: unit.id,
      label: unit.label,
      x,
      y,
      width: unit.width,
      height: unit.height,
      status: unit.view?.status ?? "pending",
    });
    views.push(...unit.child.views);
    for (const [nodeId, position] of Object.entries(unit.child.positions)) {
      positions[nodeId] = {
        x: x + GROUP_PADDING_X + position.x,
        y: y + GROUP_HEADER_HEIGHT + position.y,
      };
    }
    groups.push(
      ...unit.child.groups.map((group) => ({
        ...group,
        x: x + GROUP_PADDING_X + group.x,
        y: y + GROUP_HEADER_HEIGHT + group.y,
      })),
    );
    connections.push(...unit.child.connections);
  };

  const rankNumbers = [...unitsByRank.keys()].sort((left, right) => left - right);
  let width = LAYOUT_PADDING;
  let height = LAYOUT_PADDING;
  if (direction === "horizontal") {
    let x = LAYOUT_PADDING;
    let maxHeight = 0;
    for (const rank of rankNumbers) {
      const rankUnits = unitsByRank.get(rank) ?? [];
      const columnWidth = Math.max(NODE_WIDTH, ...rankUnits.map((unit) => unit.width));
      let y = LAYOUT_PADDING;
      for (const unit of rankUnits) {
        placeUnit(unit, x, y);
        y += unit.height + NODE_GAP;
      }
      maxHeight = Math.max(maxHeight, y - NODE_GAP + LAYOUT_PADDING);
      x += columnWidth + NODE_GAP;
    }
    width = Math.max(LAYOUT_PADDING * 2, x - NODE_GAP + LAYOUT_PADDING);
    height = Math.max(LAYOUT_PADDING * 2, maxHeight);
  } else {
    let y = LAYOUT_PADDING;
    let maxWidth = 0;
    for (const rank of rankNumbers) {
      const rankUnits = unitsByRank.get(rank) ?? [];
      const rowHeight = Math.max(NODE_HEIGHT, ...rankUnits.map((unit) => unit.height));
      let x = LAYOUT_PADDING;
      for (const unit of rankUnits) {
        placeUnit(unit, x, y);
        x += unit.width + NODE_GAP;
      }
      maxWidth = Math.max(maxWidth, x - NODE_GAP + LAYOUT_PADDING);
      y += rowHeight + NODE_GAP;
    }
    width = Math.max(LAYOUT_PADDING * 2, maxWidth);
    height = Math.max(LAYOUT_PADDING * 2, y - NODE_GAP + LAYOUT_PADDING);
  }

  const sourceHandle = direction === "horizontal" ? "source-right" : "source-bottom";
  const targetHandle = direction === "horizontal" ? "target-left" : "target-top";
  for (const edge of graph.edges) {
    if (!unitsById.has(edge.source) || !unitsById.has(edge.target)) continue;
    connections.push({
      source: edge.source,
      target: edge.target,
      ...(edge.kind === "direct" ? {} : { label: distillGraphEdgeLabel(edge) }),
      sourceHandle,
      targetHandle,
    });
  }

  return { width, height, views, positions, groups, connections };
}
