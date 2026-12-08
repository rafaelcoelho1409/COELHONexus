/** YouTube Content Search — every Source-stage call, through the generated client. Responses are parsed
 * with their zod schema; command endpoints throw so the mutation layer can show `apiErrorMessage`. */

import {
  client,
  deleteYcsSourceVideosVideoId,
  deleteYcsAskThreadsThreadId,
  deleteYcsQueryHistoryEntryId,
  getYcsSourceIngestedChannels,
  getYcsAskHistoryThreadId,
  getYcsAskThreads,
  getYcsAskUsageThreadId,
  getYcsSourceChannelVideos,
  getYcsSourcePlaylistVideos,
  getYcsIngestionVideosPipelineExtractIdState,
  getYcsSourceVideosPreview,
  getYcsQueryHistory,
  getYcsQueryNamespaces,
  getYcsQuerySchemaBackend,
  postYcsSourceVideosBulkDelete,
  postYcsAskTurnsTurnIdCancel,
  postYcsIngestionChannelPipeline,
  postYcsIngestionPlaylistPipeline,
  postYcsSourceSearch,
  postYcsIngestionVideosPipeline,
  postYcsIngestionVideosPipelineExtractIdRerun,
  postYcsIngestionVideosPipelineExtractIdStop,
  postYcsIngestionVideosPipelineExtractIdWipe,
  postYcsQueryRawElasticsearch,
  postYcsQueryRawNeo4J,
  postYcsQueryRawQdrant,
} from "@/shared/api";

import type {
  AskUsage,
  ChannelInfo,
  Enumeration,
  HistoryRow,
  PipelinePhases,
  PipelineWipe,
  QueryHistoryEntry,
  RawQueryResult,
  SearchRequestPayload,
  SearchResponse,
  ThreadSummary,
} from "./entities";
import {
  branchResponseSchema,
  channelsResponseSchema,
  enumerationSchema,
  historyResponseSchema,
  llmCountersSchema,
  namespaceMapSchema,
  pipelineSavedStateSchema,
  pipelineStartSchema,
  pipelineWipeSchema,
  queryHistoryResponseSchema,
  querySchemaResponseSchema,
  rawQueryResponseSchema,
  searchResponseSchema,
  threadsResponseSchema,
} from "./entities";
import { QUERY_BACKENDS, QUERY_HISTORY_LIMIT, type QueryBackend } from "./params";

/** yt-dlp metadata search. Throws on failure so the caller surfaces a readable line. */
export async function searchVideos(req: SearchRequestPayload): Promise<SearchResponse> {
  const result = await postYcsSourceSearch({ body: req, throwOnError: true });
  return searchResponseSchema.parse(result.data);
}

/** One page of a channel's videos (~3–6 s per page on yt-dlp). */
export async function enumerateChannelVideos(
  id: string,
  offset: number,
  limit: number,
): Promise<Enumeration> {
  const result = await getYcsSourceChannelVideos({ query: { id, offset, limit }, throwOnError: true });
  return enumerationSchema.parse(result.data);
}

/** One page of a playlist's videos. */
export async function enumeratePlaylistVideos(
  id: string,
  offset: number,
  limit: number,
): Promise<Enumeration> {
  const result = await getYcsSourcePlaylistVideos({ query: { id, offset, limit }, throwOnError: true });
  return enumerationSchema.parse(result.data);
}

/** One page of metadata for a pasted batch of video ids. */
export async function previewVideos(
  ids: ReadonlyArray<string>,
  offset: number,
  limit: number,
): Promise<Enumeration> {
  const result = await getYcsSourceVideosPreview({
    query: { ids: ids.join(","), offset, limit },
    throwOnError: true,
  });
  return enumerationSchema.parse(result.data);
}

/** The three phase ids a successful pipeline dispatch returns, for the ingestion redirect. */
export type PipelineQueued = { phases: PipelinePhases; videoIds: string[] };

/** Videos-tab dispatch: a picked subset (or the whole pasted batch) through the 3-phase pipeline. */
export async function queueVideosPipeline(body: {
  video_ids: string[];
  include_transcription: boolean;
  transcription_languages: string[] | null;
}): Promise<PipelineQueued | null> {
  const result = await postYcsIngestionVideosPipeline({ body, throwOnError: true });
  return parsePipelineStart(result.data);
}

/** Ingest-all dispatch for a channel: the server walks the entire channel in one yt-dlp call. */
export async function queueChannelPipeline(body: {
  channel_id: string;
  include_transcription: boolean;
  transcription_languages: string[] | null;
}): Promise<PipelineQueued | null> {
  const result = await postYcsIngestionChannelPipeline({ body, throwOnError: true });
  return parsePipelineStart(result.data);
}

/** Ingest-all dispatch for a playlist. */
export async function queuePlaylistPipeline(body: {
  playlist_id: string;
  include_transcription: boolean;
  transcription_languages: string[] | null;
}): Promise<PipelineQueued | null> {
  const result = await postYcsIngestionPlaylistPipeline({ body, throwOnError: true });
  return parsePipelineStart(result.data);
}

function parsePipelineStart(data: unknown): PipelineQueued | null {
  const body = pipelineStartSchema.parse(data);
  return body.phases ? { phases: body.phases, videoIds: body.video_ids } : null;
}

// ============================================================
// Ingestion stage — state, wipe/rerun, library actions
// ============================================================

/** The dispatch's video-id ordering, persisted server-side. */
export async function pipelineVideoIds(extractId: string): Promise<string[]> {
  const result = await getYcsIngestionVideosPipelineExtractIdState({
    path: { extract_id: extractId },
    throwOnError: true,
  });
  return pipelineSavedStateSchema.parse(result.data).video_ids;
}

/** Stop: active tasks cancel cooperatively at safe checkpoints, queued tasks are revoked, and completed writes stay available.
 */
export async function stopPipeline(extractId: string): Promise<void> {
  await postYcsIngestionVideosPipelineExtractIdStop({ path: { extract_id: extractId }, throwOnError: true });
}

/** Wipe: deletes ES, Qdrant, and Neo4j outputs for the dispatch's videos, then revokes in-flight tasks. */
export async function wipePipeline(extractId: string): Promise<PipelineWipe> {
  const result = await postYcsIngestionVideosPipelineExtractIdWipe({
    path: { extract_id: extractId },
    throwOnError: true,
  });
  return pipelineWipeSchema.parse(result.data);
}

/** Rerun the saved video selection and return fresh phase ids for the ingestion redirect. */
export async function rerunPipeline(extractId: string): Promise<PipelineQueued | null> {
  const result = await postYcsIngestionVideosPipelineExtractIdRerun({
    path: { extract_id: extractId },
    throwOnError: true,
  });
  return parsePipelineStart(result.data);
}

/** Replay one saved graph stage and its descendants from durable per-chunk LangGraph state. */
export async function replayPipelineNode(extractId: string, nodeId: string): Promise<PipelineQueued | null> {
  const result = await client.request({
    method: "POST",
    url: "/api/v1/ycs/ingestion/videos/pipeline/{extract_id}/replay/{node_id}",
    path: { extract_id: extractId, node_id: nodeId },
    throwOnError: true,
  });
  return parsePipelineStart(result.data);
}

/** Wipes ES + Qdrant + Neo4j for one video (entity nodes are left intact). */
export async function deleteLibraryVideo(videoId: string): Promise<void> {
  await deleteYcsSourceVideosVideoId({ path: { video_id: videoId }, throwOnError: true });
}

/** Bulk wipe for the selected rows. */
export async function bulkDeleteLibraryVideos(videoIds: readonly string[]): Promise<void> {
  await postYcsSourceVideosBulkDelete({ body: { video_ids: [...videoIds] }, throwOnError: true });
}

// ============================================================
// Ask stage — channels, threads, history, stream URL, usage
// ============================================================

/** Absolute URL for the ask SSE stream (the shared sse reader does its own fetch, bypassing the client). */
export function askStreamUrl(): string {
  return client.buildUrl({ url: "/api/v1/ycs/ask/search/stream" });
}

/** Absolute URL for resuming one interrupted, checkpointed Ask turn. */
export function resumeAskTurnUrl(turnId: number): string {
  return client.buildUrl({
    url: "/api/v1/ycs/ask/turns/{turn_id}/resume",
    path: { turn_id: turnId },
  });
}

/** Channels available for the scope picker; de-ingested ids fall back to "Unknown channel" in the UI. */
export async function fetchChannels(): Promise<ChannelInfo[]> {
  const result = await getYcsSourceIngestedChannels({ throwOnError: true });
  return channelsResponseSchema.parse(result.data).items.filter((item) => item.channel_id);
}

/** Saved threads, most recent first. */
export async function fetchThreadList(): Promise<ThreadSummary[]> {
  const result = await getYcsAskThreads({ throwOnError: true });
  return threadsResponseSchema.parse(result.data).items.filter((item) => item.thread_id);
}

/** Persisted turns of a thread, oldest first. */
export async function fetchHistory(threadId: string): Promise<HistoryRow[]> {
  const result = await getYcsAskHistoryThreadId({
    path: { thread_id: threadId },
    throwOnError: true,
  });
  return historyResponseSchema.parse(result.data).items;
}

/** Per-thread token totals — counts only; the per-model breakdown is deliberately left unparsed. */
export async function fetchAskUsage(threadId: string): Promise<AskUsage | null> {
  const result = await getYcsAskUsageThreadId({ path: { thread_id: threadId }, throwOnError: true });
  return llmCountersSchema.parse(result.data);
}

/** Cancel (or, for a finished turn, delete) one turn's row — Stop and Regenerate share it. Best-effort:
 * the callers proceed even when the row is already gone. */
export async function cancelAskTurn(turnId: number): Promise<boolean> {
  try {
    await postYcsAskTurnsTurnIdCancel({ path: { turn_id: turnId }, throwOnError: true });
    return true;
  } catch {
    return false;
  }
}

/** Fork the thread at (and including) `upToCreatedAt`; whole thread when null. */
export async function branchThread(
  threadId: string,
  upToCreatedAt: string | null,
): Promise<{ newThreadId: string; copied: number } | null> {
  // The branch endpoint reads the raw request body, so the generated spec types it as `never` — call
  // the generated client's method directly to pass `up_to_created_at`.
  const result = await client.post({
    url: "/api/v1/ycs/ask/threads/{thread_id}/branch",
    path: { thread_id: threadId },
    body: { up_to_created_at: upToCreatedAt },
    throwOnError: true,
  });
  const data = branchResponseSchema.parse(result.data);
  return data.new_thread_id ? { newThreadId: data.new_thread_id, copied: data.copied } : null;
}

/** Deletes a thread; returns false when the caller should show a failure notice. */
export async function deleteThread(threadId: string): Promise<boolean> {
  try {
    await deleteYcsAskThreadsThreadId({ path: { thread_id: threadId }, throwOnError: true });
    return true;
  } catch {
    return false;
  }
}

// ============================================================
// Query stage — raw backend queries, schema, history, AI stream URL
// ============================================================

/** Runs the editor's text against one backend. A rejected or failed query still answers 200 with `ok: false`
 * and a readable `error`; only transport failures throw. */
export async function runRawQuery(backend: QueryBackend, body: string): Promise<RawQueryResult> {
  const options = { body: { app: "ycs" as const, body }, throwOnError: true as const };
  const result =
    backend === "elasticsearch"
      ? await postYcsQueryRawElasticsearch(options)
      : backend === "qdrant"
        ? await postYcsQueryRawQdrant(options)
        : await postYcsQueryRawNeo4J(options);
  return rawQueryResponseSchema.parse(result.data);
}

/** The caption each backend carries for YCS ("YCS · metadata + transcripts"); empty where the server says none. */
export async function fetchQueryLabels(): Promise<Record<QueryBackend, string>> {
  const result = await getYcsQueryNamespaces({ throwOnError: true });
  const ycs = namespaceMapSchema.parse(result.data).matrix.ycs ?? {};
  return {
    elasticsearch: ycs.elasticsearch?.label ?? "",
    qdrant: ycs.qdrant?.label ?? "",
    neo4j: ycs.neo4j?.label ?? "",
  };
}

/** A backend's schema snapshot (cached server-side for a few minutes). */
export async function fetchQuerySchema(backend: QueryBackend): Promise<Record<string, unknown>> {
  const result = await getYcsQuerySchemaBackend({ path: { backend }, throwOnError: true });
  return querySchemaResponseSchema.parse(result.data).schema;
}

/** Saved queries for one backend, newest first. */
export async function fetchQueryHistory(backend: QueryBackend): Promise<QueryHistoryEntry[]> {
  const result = await getYcsQueryHistory({
    query: { backend, limit: QUERY_HISTORY_LIMIT },
    throwOnError: true,
  });
  return queryHistoryResponseSchema
    .parse(result.data)
    .items.filter((item) => item.id > 0 && QUERY_BACKENDS.some((b) => b.id === item.backend));
}

/** Records a query that ran. Best-effort: history is a convenience, so a failure is swallowed. The endpoint reads
 * the raw request body, so the generated spec types it as `never` — the generated client's method passes it. */
export async function saveQueryHistory(backend: QueryBackend, body: string, prompt: string): Promise<void> {
  try {
    await client.post({
      url: "/api/v1/ycs/query/history",
      body: { backend, app: "ycs", body, prompt },
      throwOnError: true,
    });
  } catch {
    // best-effort
  }
}

/** Deletes one saved query; false when the caller should show a failure notice. */
export async function deleteQueryHistory(entryId: number): Promise<boolean> {
  try {
    await deleteYcsQueryHistoryEntryId({ path: { entry_id: entryId }, throwOnError: true });
    return true;
  } catch {
    return false;
  }
}

/** Absolute URL for the AI text-to-query SSE (read through the shared sse reader). */
export function queryAiUrl(backend: QueryBackend): string {
  return client.buildUrl({ url: "/api/v1/ycs/query/ai/{backend}", path: { backend } });
}
