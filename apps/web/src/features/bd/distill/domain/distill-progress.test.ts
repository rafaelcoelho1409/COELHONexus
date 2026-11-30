import { describe, expect, it } from "vitest";

import { distillGraphManifestSchema } from "../entities";
import {
  DISTILL_NODES,
  distillBoardCaption,
  distillGraphConnections,
  distillGraphNodeViews,
  distillGraphPositions,
  distillNodeStatus,
  distillNodeViews,
} from "./distill-progress";

const progress = {
  current_node: "synthesize_chapter",
  current_task: null,
  active_tasks: {},
  node_status: {
    prepare_units: "done",
    extract_unit: "done",
    prepare_chapters: "done",
    synthesize_chapter: "running",
  },
  completed_extractions: 12,
  completed_units: 12,
  total_units: 12,
  completed_chapter_guides: 3,
  completed_chapter_visuals: 0,
  completed_chapters: 3,
  total_chapters: 8,
};

describe("Distill pipeline progress", () => {
  it("keeps all Distill nodes in workflow order before a run exists", () => {
    const views = distillNodeViews(null, null);
    expect(views.map((view) => view.id)).toEqual(DISTILL_NODES.map((node) => node.id));
    expect(views.every((view) => view.status === "pending")).toBe(true);
    expect(distillBoardCaption(null, null)).toBe("Select a stage to inspect its inputs and outputs.");
  });

  it("shows committed stages, the active stage, and its available progress", () => {
    const views = distillNodeViews("running", progress);
    expect(views.find((view) => view.id === "prepare_units")?.status).toBe("done");
    expect(views.find((view) => view.id === "synthesize_chapter")).toMatchObject({
      status: "running",
      liveLine: "3/8 chapter guides",
    });
    expect(distillBoardCaption("running", progress)).toBe("Working on synthesize chapter parts.");
  });

  it("does not treat unknown node statuses as completed", () => {
    const incomplete = {
      ...progress,
      current_node: null,
      node_status: { prepare_units: "unknown" },
    };
    expect(distillNodeStatus("prepare_units", "running", incomplete)).toBe("pending");
  });

  it("keeps a currently active node running when its saved status still says done", () => {
    const staleCompletion = {
      ...progress,
      current_node: "synthesize_chapter",
      node_status: {
        ...progress.node_status,
        synthesize_chapter: "done",
        review_chapter_coverage: "done",
      },
    };
    expect(distillNodeStatus("synthesize_chapter", "running", staleCompletion)).toBe("running");
  });

  it("renders the backend graph hierarchy and uses its replay permissions", () => {
    const manifest = distillGraphManifestSchema.parse({
      workflow_version: "1.45",
      root_graph_id: "book_distillation",
      graphs: [
        {
          id: "book_distillation",
          label: "Book distillation",
          nodes: [
            { id: "__start__", label: "Start", kind: "boundary", replayable: false },
            { id: "chapter_guides", label: "Chapter guides", kind: "subgraph", replayable: false },
            { id: "dispatch_parallel_stages", label: "Dispatch", kind: "control", replayable: false },
            { id: "publish_report", label: "Publish report", kind: "stage", replayable: true },
            { id: "__end__", label: "End", kind: "boundary", replayable: false },
          ],
          edges: [
            { source: "__start__", target: "chapter_guides", kind: "conditional", conditional: true },
            {
              source: "chapter_guides",
              target: "dispatch_parallel_stages",
              kind: "direct",
              conditional: false,
            },
            {
              source: "dispatch_parallel_stages",
              target: "publish_report",
              kind: "fanout",
              conditional: true,
            },
            { source: "publish_report", target: "__end__", kind: "direct", conditional: false },
          ],
        },
        {
          id: "chapter_guides",
          label: "Chapter guides",
          nodes: [
            { id: "__start__", label: "Start", kind: "boundary", replayable: false },
            {
              id: "dispatch_chapter_synthesis",
              label: "Dispatch chapter synthesis",
              kind: "control",
              replayable: true,
            },
            { id: "synthesize_chapter", label: "Synthesize chapter parts", kind: "stage", replayable: true },
            { id: "__end__", label: "End", kind: "boundary", replayable: false },
          ],
          edges: [
            { source: "__start__", target: "dispatch_chapter_synthesis", kind: "direct", conditional: false },
            {
              source: "dispatch_chapter_synthesis",
              target: "synthesize_chapter",
              kind: "fanout",
              conditional: true,
            },
            { source: "synthesize_chapter", target: "__end__", kind: "direct", conditional: false },
          ],
        },
      ],
    });
    const rootGraph = manifest.graphs.find((level) => level.id === manifest.root_graph_id);
    expect(rootGraph).toBeDefined();
    if (!rootGraph) return;

    const views = distillGraphNodeViews(rootGraph, manifest, "running", {
      ...progress,
      current_node: "synthesize_chapter",
      node_status: { ...progress.node_status, synthesize_chapter: "done" },
    });
    expect(views.find((view) => view.id === "chapter_guides")).toMatchObject({
      kind: "subgraph",
      status: "running",
      replayable: false,
    });
    expect(views.find((view) => view.id === "dispatch_parallel_stages")).toMatchObject({
      kind: "control",
      status: "running",
      replayable: false,
    });
    expect(views.find((view) => view.id === "publish_report")?.replayable).toBe(true);
    const childGraph = manifest.graphs.find((level) => level.id === "chapter_guides");
    expect(childGraph).toBeDefined();
    if (childGraph) {
      const childViews = distillGraphNodeViews(childGraph, manifest, "running", {
        ...progress,
        current_node: "synthesize_chapter",
        node_status: { ...progress.node_status, dispatch_chapter_synthesis: "done" },
      });
      expect(childViews.find((view) => view.id === "dispatch_chapter_synthesis")).toMatchObject({
        kind: "control",
        status: "done",
        replayable: true,
      });
    }
    expect(distillGraphConnections(rootGraph)).toContainEqual({
      source: "dispatch_parallel_stages",
      target: "publish_report",
      label: "fan-out",
    });
    expect(Object.keys(distillGraphPositions(rootGraph)).sort()).toEqual(
      rootGraph.nodes.map((node) => node.id).sort(),
    );
  });

  it("uses terminal status to distinguish complete, failed, and stopped runs", () => {
    expect(distillNodeStatus("publish_report", "done", null)).toBe("done");
    expect(distillNodeStatus("synthesize_chapter", "failed", { ...progress, node_status: {} })).toBe(
      "failed",
    );
    expect(distillNodeStatus("synthesize_chapter", "cancelled", progress)).toBe("pending");
    expect(distillBoardCaption("cancelled", progress)).toBe(
      "Run stopped before the Learning Guide was published.",
    );
  });
});
