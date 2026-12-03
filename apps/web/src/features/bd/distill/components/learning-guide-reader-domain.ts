import type { TocEntry } from "@/shared/markdown";
import type {
  DistillRun,
  LearningGuide,
  ReportChart,
  ReportDiagram,
  ReportMap,
  ReportSection,
  ReportTimeline,
} from "../entities";

export type ChapterVisualReference = {
  kind: "diagram" | "equation" | "chart" | "timeline" | "map" | "source_figure";
  index: number;
};

export function chapterVisualPlacements(chapter: ReportSection): {
  byLesson: Map<number, ChapterVisualReference[]>;
  unplaced: ChapterVisualReference[];
} {
  const visuals: { reference: ChapterVisualReference; unitIds: Set<string> }[] = [];
  chapter.diagrams.forEach((diagram, index) => {
    visuals.push({
      reference: { kind: "diagram", index },
      unitIds: new Set([
        ...diagram.nodes.flatMap((node) => node.learning_unit_ids),
        ...diagram.edges.flatMap((edge) => edge.learning_unit_ids),
      ]),
    });
  });
  chapter.equations.forEach((equation, index) => {
    visuals.push({ reference: { kind: "equation", index }, unitIds: new Set(equation.learning_unit_ids) });
  });
  chapter.charts.forEach((chart, index) => {
    visuals.push({ reference: { kind: "chart", index }, unitIds: new Set(chart.learning_unit_ids) });
  });
  chapter.timelines.forEach((timeline, index) => {
    visuals.push({
      reference: { kind: "timeline", index },
      unitIds: new Set(timeline.events.flatMap((event) => event.learning_unit_ids)),
    });
  });
  chapter.maps.forEach((map, index) => {
    visuals.push({
      reference: { kind: "map", index },
      unitIds: new Set(map.geojson.features.flatMap((feature) => feature.properties.learning_unit_ids)),
    });
  });
  chapter.source_figures.forEach((figure, index) => {
    visuals.push({ reference: { kind: "source_figure", index }, unitIds: new Set(figure.learning_unit_ids) });
  });

  const lessonIds = chapter.lessons.map((lesson) => new Set(lesson.learning_unit_ids));
  const byLesson = new Map<number, ChapterVisualReference[]>();
  const unplaced: ChapterVisualReference[] = [];
  for (const visual of visuals) {
    let target = -1;
    let bestScore = 0;
    lessonIds.forEach((unitIds, lessonIndex) => {
      const overlap = [...visual.unitIds].filter((unitId) => unitIds.has(unitId)).length;
      if (overlap >= bestScore && overlap > 0) {
        target = lessonIndex;
        bestScore = overlap;
      }
    });
    if (target < 0) {
      unplaced.push(visual.reference);
      continue;
    }
    byLesson.set(target, [...(byLesson.get(target) ?? []), visual.reference]);
  }
  return { byLesson, unplaced };
}

export type StudyPage = {
  id: string;
  title: string;
  group: string;
  kind:
    | "overview"
    | "thesis"
    | "takeaways"
    | "connections"
    | "decision-brief"
    | "research-context"
    | "chapter"
    | "glossary"
    | "limitations"
    | "visuals";
  chapterIndex?: number;
};

export type GuideQuality = DistillRun["structural_quality"];
type VisualGroup = {
  id: string;
  title: string;
  diagrams: readonly ReportDiagram[];
  research_visual_findings: readonly LearningGuide["chapters"][number]["research_visual_findings"][number][];
  equations: readonly LearningGuide["equations"][number][];
  charts: readonly ReportChart[];
  timelines: readonly ReportTimeline[];
  maps: readonly ReportMap[];
};
export function createStudyPages(report: LearningGuide): StudyPage[] {
  const pages: StudyPage[] = [
    { id: "guide-overview", title: "Guide overview", group: "Guide", kind: "overview" },
    { id: "central-thesis", title: "Central thesis", group: "Core lessons", kind: "thesis" },
  ];
  if (report.key_takeaways.length)
    pages.push({ id: "key-takeaways", title: "Key takeaways", group: "Core lessons", kind: "takeaways" });
  if (report.cross_chapter_connections.length)
    pages.push({
      id: "chapter-connections",
      title: "Chapter connections",
      group: "Core lessons",
      kind: "connections",
    });
  if (report.decision_brief)
    pages.push({
      id: "decision-brief",
      title: "Decision brief",
      group: "Decision support",
      kind: "decision-brief",
    });
  if (report.research_context.status !== "disabled") {
    pages.push({
      id: "research-context",
      title: "Current context",
      group: "Further reading",
      kind: "research-context",
    });
  }
  report.chapters.forEach((chapter, chapterIndex) => {
    pages.push({
      id: `chapter-${chapterIndex + 1}`,
      title: chapter.title,
      group: "Chapters",
      kind: "chapter",
      chapterIndex,
    });
  });
  if (report.glossary.length)
    pages.push({ id: "glossary", title: "Glossary", group: "Reference", kind: "glossary" });
  if (report.limitation_notes.length)
    pages.push({
      id: "limitations",
      title: "Limitations and caveats",
      group: "Reference",
      kind: "limitations",
    });
  if (visualGroups(report).length)
    pages.push({
      id: "visual-library",
      title: "Visuals and data structures",
      group: "Visuals",
      kind: "visuals",
    });
  return pages;
}

const SEARCH_OMIT_KEYS = new Set([
  "accessed_at",
  "book_id",
  "chapter_id",
  "chunk_id",
  "confidence",
  "content",
  "dataset_id",
  "extraction_run_id",
  "figure_id",
  "full_text",
  "image_sha256",
  "ingestion_ai_run_id",
  "learning_unit_ids",
  "page_number",
  "practice_id",
  "provider_id",
  "query",
  "run_id",
  "sha256",
  "source_id",
  "source_key",
  "source_sha256",
  "url",
]);

function collectSearchableText(value: unknown, output: string[], parentKey?: string): void {
  if (parentKey && SEARCH_OMIT_KEYS.has(parentKey)) return;
  if (typeof value === "string") {
    if (value.trim()) output.push(value.trim());
    return;
  }
  if (Array.isArray(value)) {
    for (const item of value) collectSearchableText(item, output);
    return;
  }
  if (value && typeof value === "object") {
    for (const [key, item] of Object.entries(value)) collectSearchableText(item, output, key);
  }
}

/** Text corpus for client-side Study search; excludes opaque ids and long raw web payloads. */
export function studyPageSearchText(page: StudyPage, report: LearningGuide): string {
  let content: unknown;
  if (page.kind === "overview") {
    content = {
      central_thesis: report.central_thesis,
      key_takeaways: report.key_takeaways,
      chapters: report.chapters.map(({ title, overview }) => ({ title, overview })),
      review_notes: report.review_notes,
    };
  } else if (page.kind === "thesis") {
    content = { central_thesis: report.central_thesis, source_refs: report.central_thesis_source_refs };
  } else if (page.kind === "takeaways") {
    content = report.key_takeaways;
  } else if (page.kind === "connections") {
    content = report.cross_chapter_connections;
  } else if (page.kind === "decision-brief") {
    content = report.decision_brief;
  } else if (page.kind === "research-context") {
    content = {
      findings: report.research_context.findings,
      sources: report.research_context.sources.map(({ title, snippet, passages, publisher }) => ({
        title,
        snippet,
        passages,
        publisher,
      })),
      chapters: report.research_context.chapter_results.map(({ title, status, error_type }) => ({
        title,
        status,
        error_type,
      })),
    };
  } else if (page.kind === "chapter") {
    content = report.chapters[page.chapterIndex ?? -1];
  } else if (page.kind === "glossary") {
    content = report.glossary;
  } else if (page.kind === "limitations") {
    content = report.limitation_notes;
  } else {
    content = {
      diagrams: report.diagrams,
      equations: report.equations,
      charts: report.charts,
      maps: report.maps,
      chapters: report.chapters.map(
        ({ title, diagrams, equations, charts, timelines, maps, source_figures }) => ({
          title,
          diagrams,
          equations,
          charts,
          timelines,
          maps,
          source_figures,
        }),
      ),
    };
  }
  const output: string[] = [page.group, page.title];
  collectSearchableText(content, output);
  return output.join(" ").replaceAll(/\s+/g, " ");
}

export function pageAnchor(page: StudyPage): string {
  return `study-${page.id}-content`;
}

export function pageOutline(page: StudyPage, report: LearningGuide): TocEntry[] {
  const anchor = pageAnchor(page);
  const entry = (id: string, text: string): TocEntry => ({ id, text, level: 3 });
  if (page.kind === "overview")
    return [entry(`${anchor}-title`, "Guide at a glance"), entry(`${anchor}-review`, "Coverage and review")];
  if (page.kind === "thesis") {
    return [
      entry(`${anchor}-title`, "Central thesis"),
      ...(report.central_thesis_source_refs.length ? [entry(`${anchor}-sources`, "Source references")] : []),
    ];
  }
  if (page.kind === "takeaways" || page.kind === "connections") {
    const lessons = page.kind === "takeaways" ? report.key_takeaways : report.cross_chapter_connections;
    return [
      entry(`${anchor}-title`, page.title),
      ...lessons.map((lesson, index) => entry(`${anchor}-lesson-${index + 1}`, lesson.title)),
    ];
  }
  if (page.kind === "decision-brief") {
    const brief = report.decision_brief;
    if (!brief) return [];
    return [
      entry(`${anchor}-title`, "Decision brief"),
      entry(`${anchor}-recommendation`, "Recommended approach"),
      ...brief.options.map((option, index) => entry(`${anchor}-option-${index + 1}`, option.title)),
      ...(brief.action_plan.length ? [entry(`${anchor}-actions`, "Action plan")] : []),
    ];
  }
  if (page.kind === "research-context") {
    return [
      entry(`${anchor}-title`, "Current context and further reading"),
      ...report.research_context.findings.map((finding, index) =>
        entry(`${anchor}-finding-${index + 1}`, finding.title),
      ),
      ...(report.research_context.sources.length ? [entry(`${anchor}-sources`, "Retrieved sources")] : []),
    ];
  }
  if (page.kind === "chapter") {
    const chapter = report.chapters[page.chapterIndex ?? -1];
    if (!chapter) return [];
    const chapterId = chapter.chapter_id;
    const chapterSearchSources = chapterId
      ? report.research_context.sources.filter((source) => source.chapter_ids.includes(chapterId))
      : [];
    return [
      entry(`${anchor}-title`, chapter.title),
      entry(`${anchor}-overview`, "Overview"),
      ...(chapter.learning_objectives.length ? [entry(`${anchor}-objectives`, "Learning objectives")] : []),
      ...(chapter.lessons.length ? [entry(`${anchor}-lessons`, "Key lessons")] : []),
      ...(chapter.external_findings.length
        ? [entry(`${anchor}-external-context`, "Current context for this chapter")]
        : []),
      ...(chapter.research_visual_findings.length && !chapter.external_findings.length
        ? [entry(`${anchor}-research-map`, "Current research map")]
        : []),
      ...(chapterSearchSources.length
        ? [entry(`${anchor}-search-results`, "Search results to explore")]
        : []),
      ...(chapter.practice_items.length ? [entry(`${anchor}-practice`, "Practice and feedback")] : []),
      ...(chapter.open_questions.length ? [entry(`${anchor}-questions`, "Open questions")] : []),
      ...(chapter.coverage_review ? [entry(`${anchor}-coverage`, "Chapter coverage review")] : []),
      ...(chapter.source_figures.length ? [entry(`${anchor}-source-figures`, "Figures from the book")] : []),
      ...(chapter.diagrams.length +
      chapter.equations.length +
      chapter.charts.length +
      chapter.timelines.length +
      chapter.maps.length
        ? [entry(`${anchor}-visuals`, "Visuals and data structures")]
        : []),
    ];
  }
  if (page.kind === "glossary") {
    return [
      entry(`${anchor}-title`, "Glossary"),
      ...report.glossary.map((term, index) => entry(`${anchor}-term-${index + 1}`, term.term)),
    ];
  }
  if (page.kind === "limitations") {
    return [
      entry(`${anchor}-title`, "Limitations and caveats"),
      ...report.limitation_notes.map((lesson, index) => entry(`${anchor}-lesson-${index + 1}`, lesson.title)),
    ];
  }
  const groups = visualGroups(report);
  return [
    entry(`${anchor}-title`, "Visuals and data structures"),
    ...groups.map((group, groupIndex) => entry(`${anchor}-group-${groupIndex + 1}`, group.title)),
  ];
}

export function pageFacts(page: StudyPage, report: LearningGuide): string[] {
  if (page.kind === "overview")
    return [
      `${report.chapters.length} distilled sections`,
      `${report.selected_page_count.toLocaleString()} source pages used`,
    ];
  if (page.kind === "thesis")
    return [
      `${new Set(report.central_thesis_source_refs.map((source) => source.page_number)).size} cited pages`,
    ];
  if (page.kind === "takeaways") {
    const pending = reviewCount(report.key_takeaways);
    return [`${report.key_takeaways.length} takeaways`, ...(pending ? [`${pending} need review`] : [])];
  }
  if (page.kind === "connections") {
    const pending = reviewCount(report.cross_chapter_connections);
    return [
      `${report.cross_chapter_connections.length} connections`,
      ...(pending ? [`${pending} need review`] : []),
    ];
  }
  if (page.kind === "decision-brief") {
    const brief = report.decision_brief;
    return brief
      ? [
          `${brief.options.length} options`,
          `${brief.action_plan.length} action steps`,
          ...(brief.recommendation.verification_status === "unverified"
            ? ["Recommendation needs review"]
            : []),
        ]
      : [];
  }
  if (page.kind === "research-context") {
    return [
      `${report.research_context.findings.length} findings`,
      `${report.research_context.sources.length} sources`,
    ];
  }
  if (page.kind === "chapter") {
    const chapter = report.chapters[page.chapterIndex ?? -1];
    if (!chapter) return [];
    const visuals =
      chapter.diagrams.length +
      chapter.equations.length +
      chapter.charts.length +
      chapter.timelines.length +
      chapter.maps.length +
      chapter.research_visual_findings.length;
    const sources = new Set([
      ...chapter.overview_source_refs.map((source) => source.page_number),
      ...chapter.lessons.flatMap((lesson) => lesson.source_refs.map((source) => source.page_number)),
    ]).size;
    return [
      `${chapter.lessons.length} lessons`,
      ...(chapter.learning_objectives.length ? [`${chapter.learning_objectives.length} objectives`] : []),
      ...(chapter.practice_items.length ? [`${chapter.practice_items.length} practice prompts`] : []),
      `${sources} cited pages`,
      ...(visuals || chapter.source_figures.length
        ? [`${visuals + chapter.source_figures.length} visual artifacts`]
        : []),
    ];
  }
  if (page.kind === "glossary") {
    const pending = report.glossary.filter((term) => term.verification_status === "unverified").length;
    return [`${report.glossary.length} terms`, ...(pending ? [`${pending} need review`] : [])];
  }
  if (page.kind === "limitations") return [`${report.limitation_notes.length} caveats`];
  return [
    `${visualGroups(report).reduce(
      (total, group) =>
        total +
        group.diagrams.length +
        group.research_visual_findings.length +
        group.equations.length +
        group.charts.length +
        group.timelines.length +
        group.maps.length,
      0,
    )} visual artifacts`,
  ];
}

export function needsReview(page: StudyPage, report: LearningGuide | undefined): boolean {
  if (!report) return false;
  if (page.kind === "overview") return report.review_required || report.uncovered_pages.length > 0;
  if (page.kind === "thesis") return report.central_thesis_attribution === "agent_inference";
  if (page.kind === "takeaways")
    return report.key_takeaways.some((lesson) => lesson.verification_status === "unverified");
  if (page.kind === "connections")
    return report.cross_chapter_connections.some((lesson) => lesson.verification_status === "unverified");
  if (page.kind === "decision-brief")
    return report.decision_brief?.recommendation.verification_status === "unverified";
  if (page.kind === "chapter") {
    const chapter = report.chapters[page.chapterIndex ?? -1];
    return (
      chapter !== undefined &&
      (chapter.open_questions.length > 0 ||
        chapter.lessons.some((lesson) => lesson.verification_status === "unverified") ||
        chapter.coverage_review?.review_required === true ||
        chapter.coverage_review?.passed === false ||
        chapter.coverage_review?.complete === false ||
        ["failed", "incomplete", "needs_review", "partial", "uncovered"].includes(
          chapter.coverage_review?.status?.toLocaleLowerCase() ?? "",
        ) ||
        (chapter.coverage_review !== null &&
          chapter.coverage_review !== undefined &&
          (chapter.coverage_review.uncovered_objective_ids.length > 0 ||
            chapter.coverage_review.uncovered_learning_unit_ids.length > 0)))
    );
  }
  if (page.kind === "glossary")
    return report.glossary.some((term) => term.verification_status === "unverified");
  if (page.kind === "limitations")
    return report.limitation_notes.some((lesson) => lesson.verification_status === "unverified");
  return false;
}

function reviewCount(lessons: readonly { verification_status: "verified" | "unverified" }[]): number {
  return lessons.filter((lesson) => lesson.verification_status === "unverified").length;
}

export function guideMetrics(report: LearningGuide, quality: GuideQuality) {
  const reportPages = new Set([...report.covered_pages, ...report.uncovered_pages]);
  const coveredPages = quality?.covered_substantive_pages ?? report.covered_pages.length;
  const expectedPages = quality?.substantive_page_count ?? reportPages.size;
  const selectedPages =
    report.schema_version === "1.1" && report.source_page_count > 0
      ? report.selected_page_count
      : reportPages.size;
  const visuals = visualGroups(report).reduce(
    (total, group) =>
      total +
      group.diagrams.length +
      group.research_visual_findings.length +
      group.equations.length +
      group.charts.length +
      group.timelines.length +
      group.maps.length,
    0,
  );
  const objectives = report.chapters.reduce(
    (total, chapter) => total + chapter.learning_objectives.length,
    0,
  );
  const practiceItems = report.chapters.reduce((total, chapter) => total + chapter.practice_items.length, 0);
  const figures = report.chapters.reduce((total, chapter) => total + chapter.source_figures.length, 0);
  const coverageRate =
    quality?.page_coverage_rate ?? (expectedPages > 0 ? coveredPages / expectedPages : null);
  return [
    {
      label: quality ? "Included-page coverage" : "Report page coverage",
      value: coverageRate === null ? "Not reported" : `${Math.round(coverageRate * 100)}%`,
      detail: expectedPages > 0 ? `${coveredPages} of ${expectedPages} included pages` : undefined,
    },
    {
      label: "Pages used",
      value: selectedPages.toLocaleString(),
      detail:
        report.schema_version === "1.1" ? `${report.excluded_page_count} excluded from Distill` : undefined,
    },
    { label: "Key takeaways", value: report.key_takeaways.length.toLocaleString() },
    { label: "Distilled sections", value: report.chapters.length.toLocaleString() },
    { label: "Learning objectives", value: objectives.toLocaleString() },
    { label: "Practice prompts", value: practiceItems.toLocaleString() },
    { label: "External research sources", value: report.research_context.sources.length.toLocaleString() },
    { label: "External findings", value: report.research_context.findings.length.toLocaleString() },
    { label: "Visual artifacts", value: (visuals + figures).toLocaleString() },
  ];
}

export function visualGroups(report: LearningGuide): VisualGroup[] {
  const groups: VisualGroup[] = [];
  if (report.diagrams.length || report.equations.length || report.charts.length || report.maps.length) {
    groups.push({
      id: "guide-visuals",
      title: "Learning Guide overview",
      diagrams: report.diagrams,
      research_visual_findings: [],
      equations: report.equations,
      charts: report.charts,
      timelines: [],
      maps: report.maps,
    });
  }
  report.chapters.forEach((chapter, index) => {
    if (
      chapter.diagrams.length ||
      chapter.equations.length ||
      chapter.charts.length ||
      chapter.timelines.length ||
      chapter.maps.length ||
      chapter.research_visual_findings.length
    ) {
      groups.push({
        id: `chapter-${index + 1}`,
        title: chapter.title,
        diagrams: chapter.diagrams,
        research_visual_findings: chapter.research_visual_findings,
        equations: chapter.equations,
        charts: chapter.charts,
        timelines: chapter.timelines,
        maps: chapter.maps,
      });
    }
  });
  return groups;
}
