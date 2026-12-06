import { Check, Circle, CircleDot, Info, X } from "lucide-react";
import type { AskAgenticNode, AskAgenticNodeStatus } from "./ask-agentic-types";

const STATUS_LABEL: Record<AskAgenticNodeStatus, string> = {
  queued: "Queued",
  active: "Running",
  done: "Done",
  failed: "Failed",
  cancelled: "Cancelled",
  skipped: "Not selected",
};

function NodeStatusGlyph({ status }: { status: AskAgenticNodeStatus }) {
  if (status === "active") {
    return <CircleDot aria-hidden className="size-3 shrink-0 animate-pulse text-running-text" />;
  }
  if (status === "done") return <Check aria-hidden className="size-3 shrink-0 text-success-text" />;
  if (status === "failed") return <X aria-hidden className="size-3 shrink-0 text-destructive-text" />;
  if (status === "cancelled") return <Circle aria-hidden className="size-3 shrink-0 text-warning-text" />;
  return <Circle aria-hidden className="size-3 shrink-0 text-muted-foreground" />;
}

export function AskAgenticNodeList({
  nodes,
  onOpen,
}: {
  nodes: readonly AskAgenticNode[];
  onOpen: (nodeId: string) => void;
}) {
  return (
    <ol aria-label="YCS Ask workflow nodes" className="flex flex-col gap-1.5">
      {nodes.map((node) => (
        <li key={node.id} data-status={node.status} data-node={node.id}>
          <div
            className={`flex min-w-0 items-stretch gap-1.5 rounded-sm border bg-card p-1.5 ${
              node.status === "active"
                ? "border-running"
                : node.status === "failed"
                  ? "border-destructive"
                  : "border-border"
            }`}
          >
            <button
              type="button"
              onClick={() => onOpen(node.id)}
              aria-haspopup="dialog"
              aria-label={`Open ${node.label} node details`}
              className="min-h-9 min-w-0 flex-1 rounded-sm px-1.5 py-1 text-left hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring"
            >
              <span className="flex items-center justify-between gap-3">
                <span className="flex min-w-0 items-center gap-1.5">
                  <NodeStatusGlyph status={node.status} />
                  <span className="text-sm">{node.label}</span>
                  <span className="sr-only">— {STATUS_LABEL[node.status]}</span>
                </span>
                <Info aria-hidden className="size-3.5 shrink-0 text-muted-foreground" />
              </span>
              <span className="mt-0.5 block font-mono text-xs text-muted-foreground">{node.id}</span>
              {node.activity ? (
                <span className="mt-1 block font-mono text-xs break-all text-muted-foreground">
                  {node.activity}
                </span>
              ) : null}
            </button>
          </div>
        </li>
      ))}
    </ol>
  );
}
