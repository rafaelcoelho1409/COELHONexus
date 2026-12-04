import { z } from "zod";

const evidenceQuoteSchema = z.looseObject({
  page_number: z.number().int().positive(),
  quote: z.string(),
});

const sourceRefSchema = z.looseObject({
  source_type: z.enum(["book", "agent_inference"]),
  book_id: z.string(),
  extraction_run_id: z.string(),
  ingestion_ai_run_id: z.string(),
  chunk_id: z.string(),
  source_key: z.string(),
  page_number: z.number().int().positive(),
  section_path: z.array(z.string()).catch([]),
  source_sha256: z.string(),
  quote: z.string(),
});
export type SourceRef = z.infer<typeof sourceRefSchema>;

const reportLessonSchema = z.looseObject({
  title: z.string(),
  explanation: z.string(),
  learning_unit_ids: z.array(z.string()).catch([]),
  source_refs: z.array(sourceRefSchema),
  external_source_ids: z.array(z.string()).catch([]),
  attribution: z.enum(["book", "agent_inference"]).catch("book"),
  verification_status: z.enum(["verified", "unverified"]).catch("unverified"),
  confidence: z.number().min(0).max(1).catch(0),
});
export type ReportLesson = z.infer<typeof reportLessonSchema>;

const learningObjectiveSchema = z.looseObject({
  objective_id: z.string().optional(),
  outcome: z.string().optional(),
  learning_objective: z.string().optional(),
  title: z.string().optional(),
  objective: z.string().optional(),
  statement: z.string().optional(),
  description: z.string().optional(),
  learning_unit_ids: z.array(z.string()).catch([]),
  source_refs: z.array(sourceRefSchema).catch([]),
});
export type LearningObjective = z.infer<typeof learningObjectiveSchema>;

const practiceItemSchema = z.looseObject({
  practice_id: z.string().optional(),
  title: z.string().optional(),
  question: z.string().optional(),
  prompt: z.string().optional(),
  task: z.string().optional(),
  expected_answer: z.string().optional(),
  model_answer: z.string().optional(),
  answer: z.string().optional(),
  correct_answer: z.string().optional(),
  expected_response: z.string().optional(),
  feedback: z.string().optional(),
  explanation: z.string().optional(),
  objective_id: z.string().optional(),
  learning_unit_ids: z.array(z.string()).catch([]),
  assessment_criteria: z.array(z.string()).catch([]),
  source_refs: z.array(sourceRefSchema).catch([]),
});
export type PracticeItem = z.infer<typeof practiceItemSchema>;

const chapterCoverageReviewSchema = z.looseObject({
  status: z.string().optional(),
  summary: z.string().optional(),
  passed: z.boolean().optional(),
  complete: z.boolean().optional(),
  review_required: z.boolean().optional(),
  coverage_rate: z.number().min(0).max(1).optional(),
  covered_objective_ids: z.array(z.string()).catch([]),
  uncovered_objective_ids: z.array(z.string()).catch([]),
  uncovered_learning_unit_ids: z.array(z.string()).catch([]),
  covered_learning_unit_ids: z.array(z.string()).catch([]),
  covered_unit_count: z.number().int().nonnegative().optional(),
  total_unit_count: z.number().int().nonnegative().optional(),
  review_notes: z.array(z.string()).catch([]),
  source_refs: z.array(sourceRefSchema).catch([]),
});
export type ChapterCoverageReview = z.infer<typeof chapterCoverageReviewSchema>;

const sourceFigureSchema = z.looseObject({
  figure_id: z.string().optional(),
  name: z.string().optional(),
  filename: z.string().optional(),
  file_name: z.string().optional(),
  figure_name: z.string().optional(),
  page_number: z.number().int().positive().optional(),
  caption: z.string().optional(),
  alt_text: z.string().optional(),
  source_sha256: z.string().optional(),
  sha256: z.string().optional(),
  image_sha256: z.string().optional(),
  extraction_run_id: z.string().optional(),
  learning_unit_ids: z.array(z.string()).catch([]),
  source_refs: z.array(sourceRefSchema).catch([]),
});
export type SourceFigure = z.infer<typeof sourceFigureSchema>;

const diagramNodeSchema = z.looseObject({
  node_id: z.string(),
  label: z.string(),
  kind: z.enum(["concept", "process", "decision", "start", "end", "category", "example"]).catch("concept"),
  attribution: z.enum(["book", "agent_inference"]).catch("book"),
  learning_unit_ids: z.array(z.string()).catch([]),
  evidence: z.array(evidenceQuoteSchema).catch([]),
});

const diagramEdgeSchema = z.looseObject({
  source_id: z.string(),
  target_id: z.string(),
  relation: z.enum([
    "supports",
    "requires",
    "defines",
    "contrasts",
    "sequence",
    "example_of",
    "causes",
    "leads_to",
    "part_of",
    "precedes",
    "feedback",
    "enables",
    "inhibits",
    "increases",
    "decreases",
    "yes",
    "no",
    "includes",
  ]),
  attribution: z.enum(["book", "agent_inference"]).catch("book"),
  learning_unit_ids: z.array(z.string()).catch([]),
  evidence: z.array(evidenceQuoteSchema).catch([]),
});

const diagramSchema = z.looseObject({
  title: z.string(),
  accessible_description: z.string(),
  diagram_type: z
    .enum(["concept_map", "process_flow", "decision_tree", "causal_chain", "feedback_loop", "classification"])
    .catch("concept_map"),
  nodes: z.array(diagramNodeSchema),
  edges: z.array(diagramEdgeSchema),
});
export type ReportDiagram = z.infer<typeof diagramSchema>;

const equationSchema = z.looseObject({
  title: z.string(),
  latex: z.string(),
  explanation: z.string(),
  attribution: z.enum(["book", "agent_inference"]).catch("book"),
  assumptions: z.array(z.string()).catch([]),
  learning_unit_ids: z.array(z.string()).catch([]),
  evidence: z.array(evidenceQuoteSchema).catch([]),
});

const dataColumnSchema = z.looseObject({
  name: z.string(),
  value_type: z.enum(["number", "text"]),
  unit: z.string().nullable().optional(),
});

const datasetRowSchema = z.looseObject({
  values: z.record(z.string(), z.union([z.string(), z.number().finite(), z.null()])),
  learning_unit_ids: z.array(z.string()).catch([]),
  evidence: z.array(evidenceQuoteSchema).catch([]),
});

const datasetSchema = z.looseObject({
  dataset_id: z.string(),
  title: z.string(),
  columns: z.array(dataColumnSchema),
  rows: z.array(datasetRowSchema),
  transformations: z.array(z.string()).catch([]),
  assumptions: z.array(z.string()).catch([]),
  learning_unit_ids: z.array(z.string()).catch([]),
});

const chartSchema = z.looseObject({
  title: z.string(),
  chart_type: z.enum(["bar", "line", "scatter", "table"]),
  x_field: z.string(),
  y_fields: z.array(z.string()),
  caption: z.string(),
  accessible_description: z.string(),
  learning_unit_ids: z.array(z.string()).catch([]),
  dataset: datasetSchema,
});
export type ReportChart = z.infer<typeof chartSchema>;

const reportTimelineEventSchema = z.looseObject({
  label: z.string(),
  description: z.string(),
  date_or_order: z.string(),
  attribution: z.enum(["book", "agent_inference"]).catch("book"),
  learning_unit_ids: z.array(z.string()).catch([]),
  source_refs: z.array(sourceRefSchema).catch([]),
});

const reportTimelineSchema = z.looseObject({
  title: z.string(),
  accessible_description: z.string(),
  events: z.array(reportTimelineEventSchema).catch([]),
});
export type ReportTimeline = z.infer<typeof reportTimelineSchema>;

const httpsUrlSchema = z
  .string()
  .url()
  .refine((value) => {
    try {
      return new URL(value).protocol === "https:";
    } catch {
      return false;
    }
  });

const geoPositionSchema = z.tuple([
  z.number().finite().min(-180).max(180),
  z.number().finite().min(-90).max(90),
]);
const lineCoordinatesSchema = z.array(geoPositionSchema).min(2).max(2_000);
const linearRingSchema = z
  .array(geoPositionSchema)
  .min(4)
  .max(2_000)
  .refine((ring) => {
    const first = ring[0];
    const last = ring[ring.length - 1];
    return first !== undefined && last !== undefined && first[0] === last[0] && first[1] === last[1];
  });

const geoJsonGeometrySchema = z.discriminatedUnion("type", [
  z.looseObject({ type: z.literal("Point"), coordinates: geoPositionSchema }),
  z.looseObject({ type: z.literal("MultiPoint"), coordinates: z.array(geoPositionSchema).min(1).max(500) }),
  z.looseObject({ type: z.literal("LineString"), coordinates: lineCoordinatesSchema }),
  z.looseObject({
    type: z.literal("MultiLineString"),
    coordinates: z.array(lineCoordinatesSchema).min(1).max(100),
  }),
  z.looseObject({ type: z.literal("Polygon"), coordinates: z.array(linearRingSchema).min(1).max(50) }),
  z.looseObject({
    type: z.literal("MultiPolygon"),
    coordinates: z.array(z.array(linearRingSchema).min(1).max(50)).min(1).max(100),
  }),
]);

const geoMapSchema = z
  .looseObject({
    title: z.string(),
    accessible_description: z.string(),
    geojson: z.looseObject({
      type: z.literal("FeatureCollection"),
      features: z
        .array(
          z.looseObject({
            type: z.literal("Feature").catch("Feature"),
            id: z.string(),
            properties: z.looseObject({
              label: z.string(),
              description: z.string().catch(""),
              attribution: z.enum(["book", "agent_inference"]).catch("book"),
              learning_unit_ids: z.array(z.string()).catch([]),
              evidence: z.array(evidenceQuoteSchema).catch([]),
            }),
            geometry: geoJsonGeometrySchema,
          }),
        )
        .max(100)
        .catch([]),
    }),
  })
  .superRefine((map, context) => {
    const ids = map.geojson.features.map((feature) => feature.id);
    if (new Set(ids).size !== ids.length) {
      context.addIssue({
        code: "custom",
        path: ["geojson", "features"],
        message: "Feature IDs must be unique",
      });
    }
    const coordinateCount = map.geojson.features.reduce(
      (total, feature) => total + countCoordinates(feature.geometry.coordinates),
      0,
    );
    if (coordinateCount > 10_000) {
      context.addIssue({
        code: "custom",
        path: ["geojson", "features"],
        message: "Map exceeds its coordinate limit",
      });
    }
  });
export type ReportMap = z.infer<typeof geoMapSchema>;

function countCoordinates(value: unknown): number {
  if (!Array.isArray(value)) return 0;
  if (value.length === 2 && value.every((item) => typeof item === "number")) return 1;
  return value.reduce<number>((total, item) => total + countCoordinates(item), 0);
}

const decisionBriefSchema = z.looseObject({
  decision_question: z.string(),
  recommendation: reportLessonSchema,
  external_source_ids: z.array(z.string()).catch([]),
  options: z
    .array(
      z.looseObject({
        title: z.string(),
        expected_outcome: z.string(),
        tradeoffs: z.array(z.string()).catch([]),
        risks: z.array(z.string()).catch([]),
        attribution: z.enum(["book", "agent_inference"]).catch("agent_inference"),
        source_refs: z.array(sourceRefSchema).catch([]),
        external_source_ids: z.array(z.string()).catch([]),
      }),
    )
    .catch([]),
  assumptions: z.array(z.string()).catch([]),
  risks: z.array(z.string()).catch([]),
  action_plan: z
    .array(
      z.looseObject({
        sequence: z.number().int().positive(),
        action: z.string(),
        rationale: z.string(),
        attribution: z.enum(["book", "agent_inference"]).catch("agent_inference"),
        prerequisites: z.array(z.string()).catch([]),
        success_measure: z.string(),
        source_refs: z.array(sourceRefSchema).catch([]),
        external_source_ids: z.array(z.string()).catch([]),
      }),
    )
    .catch([]),
});

const researchSourceSchema = z.looseObject({
  source_id: z.string(),
  provider_id: z.enum(["coelho_search", "parallel"]),
  title: z.string(),
  url: httpsUrlSchema,
  snippet: z.string(),
  query: z.string(),
  chapter_ids: z.array(z.string()).catch([]),
  publisher: z.string().nullable().catch(null),
  published_at: z.string().nullable().catch(null),
  accessed_at: z.number().positive(),
  full_text: z.string().optional(),
  content: z.string().optional(),
  passages: z
    .array(
      z.looseObject({
        text: z.string().optional(),
        quote: z.string().optional(),
        page_number: z.number().int().positive().optional(),
      }),
    )
    .catch([]),
});
export type ResearchSource = z.infer<typeof researchSourceSchema>;

const researchFindingSchema = z.looseObject({
  title: z.string(),
  summary: z.string(),
  relevance_to_book: z.string(),
  source_ids: z.array(z.string()).catch([]),
  chapter_ids: z.array(z.string()).catch([]),
  relation_to_book: z.string().optional(),
  evidence_quotes: z
    .array(
      z.looseObject({
        source_id: z.string(),
        quote: z.string(),
        locator: z.string().nullable().optional(),
      }),
    )
    .catch([]),
  source_refs: z.array(sourceRefSchema).catch([]),
});
export type ResearchFinding = z.infer<typeof researchFindingSchema>;

const researchChapterResultSchema = z.looseObject({
  chapter_id: z.string(),
  title: z.string(),
  query: z.string().catch(""),
  status: z.string(),
  source_ids: z.array(z.string()).catch([]),
  error_type: z.string().nullable().catch(null),
  candidate_source_count: z.number().int().nonnegative().catch(0),
  filtered_source_count: z.number().int().nonnegative().catch(0),
  filter_status: z.enum(["complete", "not_needed", "unavailable"]).catch("not_needed"),
  filter_rejections: z
    .array(z.looseObject({
      source_id: z.string(),
      title: z.string(),
      reason: z.string(),
    }))
    .catch([]),
});

const researchContextSchema = z.looseObject({
  status: z
    .enum(["disabled", "unavailable", "unsupported_provider", "no_results", "complete"])
    .catch("disabled"),
  provider_id: z.string().nullable().catch(null),
  queries: z.array(z.string()).catch([]),
  sources: z.array(researchSourceSchema).catch([]),
  findings: z.array(researchFindingSchema).catch([]),
  chapters_considered: z.number().int().nonnegative().catch(0),
  chapters_searched: z.number().int().nonnegative().catch(0),
  chapters_with_sources: z.number().int().nonnegative().catch(0),
  candidate_source_count: z.number().int().nonnegative().catch(0),
  filtered_source_count: z.number().int().nonnegative().catch(0),
  chapters_skipped_by_budget: z.number().int().nonnegative().catch(0),
  chapter_results: z.array(researchChapterResultSchema).catch([]),
  error_type: z.string().nullable().catch(null),
});

const reportSectionSchema = z.looseObject({
  chapter_id: z.string().optional(),
  title: z.string(),
  overview: z.string(),
  overview_attribution: z.enum(["book", "agent_inference"]).catch("book"),
  overview_source_refs: z.array(sourceRefSchema),
  lessons: z.array(reportLessonSchema).catch([]),
  open_questions: z.array(reportLessonSchema).catch([]),
  learning_objectives: z.array(learningObjectiveSchema).catch([]),
  practice_items: z.array(practiceItemSchema).catch([]),
  external_findings: z.array(researchFindingSchema).catch([]),
  research_visual_findings: z.array(researchFindingSchema).max(4).catch([]),
  coverage_review: chapterCoverageReviewSchema.nullable().optional(),
  source_figures: z.array(sourceFigureSchema).catch([]),
  diagrams: z.array(diagramSchema).catch([]),
  equations: z.array(equationSchema).catch([]),
  charts: z.array(chartSchema).catch([]),
  timelines: z.array(reportTimelineSchema).catch([]),
  maps: z.array(geoMapSchema).max(4).catch([]),
});
export type ReportSection = z.infer<typeof reportSectionSchema>;

const structuralQualitySchema = z.looseObject({
  expected_page_count: z.number().int().nonnegative().catch(0),
  selected_page_count: z.number().int().nonnegative().catch(0),
  excluded_page_count: z.number().int().nonnegative().catch(0),
  substantive_page_count: z.number().int().nonnegative().catch(0),
  covered_substantive_pages: z.number().int().nonnegative().catch(0),
  page_coverage_rate: z.number().min(0).max(1).catch(0),
  source_reference_count: z.number().int().nonnegative().catch(0),
  valid_source_reference_count: z.number().int().nonnegative().catch(0),
  evidence_quote_count: z.number().int().nonnegative().catch(0),
  supported_evidence_quote_count: z.number().int().nonnegative().catch(0),
  unverified_lesson_count: z.number().int().nonnegative().catch(0),
  uncovered_substantive_pages: z.array(z.number().int().positive()).catch([]),
  citation_integrity_passed: z.boolean().catch(false),
  quote_support_passed: z.boolean().catch(false),
  errors: z.array(z.string()).catch([]),
});

const progressSchema = z.looseObject({
  current_node: z.string().nullable().catch(null),
  current_task: z.string().nullable().catch(null),
  active_tasks: z.record(z.string(), z.string()).catch({}),
  node_status: z.record(z.string(), z.string()).catch({}),
  node_progress: z
    .record(
      z.string(),
      z.object({
        completed_count: z.number().int().nonnegative(),
        total_count: z.number().int().nonnegative(),
        active_count: z.number().int().nonnegative(),
      }),
    )
    .optional(),
  completed_extractions: z.number().int().nonnegative().catch(0),
  completed_units: z.number().int().nonnegative().catch(0),
  total_units: z.number().int().nonnegative().catch(0),
  completed_chapter_guides: z.number().int().nonnegative().catch(0),
  completed_chapter_visuals: z.number().int().nonnegative().catch(0),
  completed_chapters: z.number().int().nonnegative().catch(0),
  total_chapters: z.number().int().nonnegative().catch(0),
});

export const distillRunSchema = z.looseObject({
  schema_version: z.string().optional(),
  workflow_version: z.string().optional(),
  prompt_version: z.string().optional(),
  renderer_version: z.string().optional(),
  run_id: z.string().min(1),
  book_id: z.string().min(1),
  extraction_run_id: z.string().min(1),
  ingestion_ai_run_id: z.string().min(1),
  expected_page_count: z.number().int().positive().catch(0),
  selected_page_count: z.number().int().nonnegative().optional(),
  content_selection_revision: z.number().int().positive().optional(),
  status: z.enum(["queued", "running", "done", "failed", "cancelled"]),
  progress: progressSchema,
  structural_quality: structuralQualitySchema.nullable().catch(null),
  covered_page_count: z.number().int().nonnegative().catch(0),
  uncovered_pages: z.array(z.number().int().positive()).catch([]),
  review_required: z.boolean().catch(true),
  created_at: z.number().catch(0),
  updated_at: z.number().catch(0),
  finished_at: z.number().nullable().catch(null),
  error: z.string().nullable().catch(null),
});
export type DistillRun = z.infer<typeof distillRunSchema>;

export const distillRunListSchema = z.array(distillRunSchema);

export const distillRunStartSchema = z.object({
  status: z.literal("queued"),
  book_id: z.string(),
  extraction_run_id: z.string(),
  ingestion_ai_run_id: z.string(),
  run_id: z.string(),
});
export type DistillRunStart = z.infer<typeof distillRunStartSchema>;

export const distillCancelSchema = z.looseObject({
  book_id: z.string(),
  run_id: z.string(),
  status: z.enum(["queued", "running", "done", "failed", "cancelled"]),
});

export const distillGraphNodeSchema = z.object({
  id: z.string(),
  label: z.string(),
  kind: z.enum(["stage", "control", "subgraph", "boundary"]),
  replayable: z.boolean(),
});
export type DistillGraphNode = z.infer<typeof distillGraphNodeSchema>;

export const distillGraphEdgeSchema = z.object({
  source: z.string(),
  target: z.string(),
  kind: z.enum(["direct", "conditional", "fanout", "join"]),
  conditional: z.boolean(),
});
export type DistillGraphEdge = z.infer<typeof distillGraphEdgeSchema>;

export const distillGraphLevelSchema = z.object({
  id: z.string(),
  label: z.string(),
  nodes: z.array(distillGraphNodeSchema),
  edges: z.array(distillGraphEdgeSchema),
});
export type DistillGraphLevel = z.infer<typeof distillGraphLevelSchema>;

export const distillGraphManifestSchema = z.object({
  workflow_version: z.string(),
  root_graph_id: z.string(),
  graphs: z.array(distillGraphLevelSchema),
});
export type DistillGraphManifest = z.infer<typeof distillGraphManifestSchema>;

export const distillCapabilitiesSchema = z.object({
  execution_enabled: z.boolean(),
  graph: distillGraphManifestSchema,
});
export type DistillCapabilities = z.infer<typeof distillCapabilitiesSchema>;

export const distillWipeSchema = z.object({
  book_id: z.string(),
  run_id: z.string(),
  wiped: z.boolean(),
  objects_deleted: z.number().int().nonnegative(),
});

export const distillEventSchema = z.looseObject({
  kind: z.string(),
  status: z.string().optional(),
  node: z.string().optional(),
  error: z.string().nullable().optional(),
  progress: progressSchema.optional(),
});
export type DistillEvent = z.infer<typeof distillEventSchema>;

export const learningGuideSchema = z.looseObject({
  schema_version: z.string().catch("1.0"),
  title: z.string().min(1),
  book_id: z.string().min(1),
  extraction_run_id: z.string().min(1),
  ingestion_ai_run_id: z.string().min(1),
  distill_run_id: z.string().min(1),
  source_page_count: z.number().int().nonnegative().catch(0),
  selected_page_count: z.number().int().nonnegative().catch(0),
  excluded_page_count: z.number().int().nonnegative().catch(0),
  content_selection_revision: z.number().int().positive().catch(1),
  generated_at: z.number().positive(),
  report_scope: z.literal("book_only").catch("book_only"),
  central_thesis: z.string(),
  central_thesis_attribution: z.enum(["book", "agent_inference"]).catch("book"),
  central_thesis_source_refs: z.array(sourceRefSchema).min(1),
  key_takeaways: z.array(reportLessonSchema).catch([]),
  cross_chapter_connections: z.array(reportLessonSchema).catch([]),
  chapters: z.array(reportSectionSchema),
  limitation_notes: z.array(reportLessonSchema).catch([]),
  review_notes: z.array(z.string()).catch([]),
  diagrams: z.array(diagramSchema).catch([]),
  equations: z.array(equationSchema).catch([]),
  charts: z.array(chartSchema).catch([]),
  maps: z.array(geoMapSchema).max(4).catch([]),
  decision_brief: decisionBriefSchema.nullable().catch(null),
  research_context: researchContextSchema.catch({
    status: "disabled",
    provider_id: null,
    queries: [],
    sources: [],
    findings: [],
    chapters_considered: 0,
    chapters_searched: 0,
    chapters_with_sources: 0,
    candidate_source_count: 0,
    filtered_source_count: 0,
    chapters_skipped_by_budget: 0,
    chapter_results: [],
    error_type: null,
  }),
  covered_pages: z.array(z.number().int().positive()).catch([]),
  uncovered_pages: z.array(z.number().int().positive()).catch([]),
  review_required: z.boolean(),
});
export type LearningGuide = z.infer<typeof learningGuideSchema>;

export const contentSelectionPageSchema = z.object({
  page_number: z.number().int().positive(),
  role: z.enum(["core", "preface", "reference", "navigation", "legal", "noise", "unknown"]),
  confidence: z.number().min(0).max(1),
  rationale: z.string(),
  disposition: z.enum(["include", "exclude"]),
  decision_source: z.enum(["classifier", "content_policy", "conservative_fallback", "user"]),
});
export type ContentSelectionPage = z.infer<typeof contentSelectionPageSchema>;

export const contentSelectionSchema = z.object({
  book_id: z.string().min(1),
  extraction_run_id: z.string().min(1),
  agentic_run_id: z.string().min(1),
  classifier_version: z.string().min(1),
  revision: z.number().int().positive(),
  expected_page_count: z.number().int().positive(),
  included_page_count: z.number().int().nonnegative(),
  excluded_page_count: z.number().int().nonnegative(),
  sha256: z.string().regex(/^[0-9a-f]{64}$/),
  pages: z.array(contentSelectionPageSchema),
});
export type ContentSelection = z.infer<typeof contentSelectionSchema>;
