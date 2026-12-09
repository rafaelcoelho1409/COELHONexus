import {
  client,
  deleteBdDistillBookIdRunsRunId,
  getBdIngestionBookIdAgenticRunsAgenticRunIdContentSelection,
  postBdDistillBookIdRuns,
  postBdDistillBookIdRunsRunIdCancel,
  postBdDistillBookIdRunsRunIdResume,
} from "@/shared/api";
import { apiErrorMessage } from "@/shared/lib/api-error";
import {
  contentSelectionSchema,
  distillCancelSchema,
  distillRunStartSchema,
  distillWipeSchema,
} from "./entities";

export function distillEventsUrl(bookId: string, runId: string): string {
  return client.buildUrl({
    url: "/api/v1/bd/distill/{book_id}/runs/{run_id}/events",
    path: { book_id: bookId, run_id: runId },
  });
}

export function learningGuideHtmlUrl(bookId: string, runId: string): string {
  return client.buildUrl({
    url: "/api/v1/bd/distill/{book_id}/runs/{run_id}/report.html",
    path: { book_id: bookId, run_id: runId },
  });
}

export type LearningGuidePdfResult = { kind: "pdf"; blob: Blob } | { kind: "error"; message: string };

export async function fetchLearningGuidePdf(bookId: string, runId: string): Promise<LearningGuidePdfResult> {
  const result = await client.request<Blob, unknown, true>({
    method: "GET",
    url: "/api/v1/bd/distill/{book_id}/runs/{run_id}/report.pdf",
    path: { book_id: bookId, run_id: runId },
    parseAs: "blob",
    throwOnError: true,
  });
  if ((await result.data.slice(0, 5).text()) === "%PDF-") {
    return { kind: "pdf", blob: new Blob([result.data], { type: "application/pdf" }) };
  }

  let message = "The server did not return a valid PDF.";
  try {
    const body: unknown = JSON.parse(await result.data.text());
    message = apiErrorMessage(body);
  } catch {
    // Keep the clear PDF-specific message when the response is not a JSON error.
  }
  return { kind: "error", message };
}

export type LearningGuideEpubResult = { kind: "epub"; blob: Blob } | { kind: "error"; message: string };

export async function fetchLearningGuideEpub(
  bookId: string,
  runId: string,
): Promise<LearningGuideEpubResult> {
  const result = await client.request<Blob, unknown, true>({
    method: "GET",
    url: "/api/v1/bd/distill/{book_id}/runs/{run_id}/report.epub",
    path: { book_id: bookId, run_id: runId },
    parseAs: "blob",
    throwOnError: true,
  });
  const signature = new Uint8Array(await result.data.slice(0, 4).arrayBuffer());
  if (signature[0] === 0x50 && signature[1] === 0x4b && signature[2] === 0x03 && signature[3] === 0x04) {
    return {
      kind: "epub",
      blob: new Blob([result.data], { type: "application/epub+zip" }),
    };
  }

  let message = "The server did not return a valid EPUB.";
  try {
    const body: unknown = JSON.parse(await result.data.text());
    message = apiErrorMessage(body);
  } catch {
    // Keep the clear EPUB-specific message when the response is not a JSON error.
  }
  return { kind: "error", message };
}

export function sourceFigureUrl(
  bookId: string,
  name: string,
  extractionRunId: string,
  sha256: string,
): string {
  const base = client.buildUrl({
    url: "/api/v1/bd/ingestion/{book_id}/figures/{name}",
    path: { book_id: bookId, name },
  });
  const query = new URLSearchParams({ extraction_id: extractionRunId, sha256 });
  return `${base}?${query.toString()}`;
}

export async function startDistillRun(bookId: string, ingestionAiRunId: string) {
  const result = await postBdDistillBookIdRuns({
    path: { book_id: bookId },
    body: { ingestion_ai_run_id: ingestionAiRunId },
    throwOnError: true,
  });
  return distillRunStartSchema.parse(result.data);
}

export async function resumeDistillRun(bookId: string, runId: string) {
  const result = await postBdDistillBookIdRunsRunIdResume({
    path: { book_id: bookId, run_id: runId },
    throwOnError: true,
  });
  return distillRunStartSchema.parse(result.data);
}

export async function replayDistillRunNode(bookId: string, runId: string, nodeId: string) {
  const result = await client.request({
    method: "POST",
    url: "/api/v1/bd/distill/{book_id}/runs/{run_id}/replay/{node_id}",
    path: { book_id: bookId, run_id: runId, node_id: nodeId },
    throwOnError: true,
  });
  return distillRunStartSchema.parse(result.data);
}

export async function cancelDistillRun(bookId: string, runId: string) {
  const result = await postBdDistillBookIdRunsRunIdCancel({
    path: { book_id: bookId, run_id: runId },
    throwOnError: true,
  });
  return distillCancelSchema.parse(result.data);
}

export async function wipeDistillRun(bookId: string, runId: string) {
  const result = await deleteBdDistillBookIdRunsRunId({
    path: { book_id: bookId, run_id: runId },
    throwOnError: true,
  });
  return distillWipeSchema.parse(result.data);
}

export async function getContentSelection(bookId: string, agenticRunId: string) {
  const result = await getBdIngestionBookIdAgenticRunsAgenticRunIdContentSelection({
    path: { book_id: bookId, agentic_run_id: agenticRunId },
    throwOnError: true,
  });
  return contentSelectionSchema.parse(result.data);
}
