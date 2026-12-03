import type { LearningGuide, LearningObjective, ReportLesson, SourceRef } from "../entities";

function citations(sources: readonly SourceRef[]): string {
  const pages = [...new Set(sources.map((source) => source.page_number))].sort((a, b) => a - b);
  return pages.length ? `\n\nSources: ${pages.map((page) => `Book page ${page}`).join(", ")}.` : "";
}

function attribution(value: "book" | "agent_inference"): string {
  return value === "book" ? "From the book." : "AI inference.";
}

function objectiveStatement(objective: LearningObjective, index: number): string {
  const placeholder = /^objective\s*\d+$/i;
  return (
    [
      objective.outcome,
      objective.learning_objective,
      objective.statement,
      objective.objective,
      objective.description,
      objective.title,
    ]
      .find((value) => value?.trim() && !placeholder.test(value.trim()))
      ?.trim() ?? `Objective ${index + 1}`
  );
}

function objectiveMarkdown(objective: LearningObjective, index: number): string {
  const statement = objectiveStatement(objective, index);
  const title = objective.title?.trim();
  const heading = title && !/^objective\s*\d+$/i.test(title) && title !== statement ? `**${title}** — ` : "";
  const pages = [...new Set(objective.source_refs.map((source) => source.page_number))].sort((a, b) => a - b);
  return `- ${heading}${statement}${pages.length ? ` (Book pages ${pages.join(", ")})` : ""}`;
}

function lessonMarkdown(lesson: ReportLesson): string {
  return [
    `#### ${lesson.title}`,
    attribution(lesson.attribution),
    lesson.explanation,
    `${lesson.verification_status === "verified" ? "Evidence checked" : "Evidence needs review"} · confidence ${Math.round(lesson.confidence * 100)}%.`,
    citations(lesson.source_refs),
  ]
    .filter(Boolean)
    .join("\n\n");
}

function evidenceMarkdown(items: readonly { page_number: number; quote: string }[]): string {
  return items.map((item) => `> ${item.quote}\n>\n> — Book page ${item.page_number}`).join("\n\n");
}

function cell(value: string | number | null | undefined): string {
  return String(value ?? "—")
    .replaceAll("|", "\\|")
    .replaceAll("\n", " ");
}

function chartMarkdown(chart: LearningGuide["chapters"][number]["charts"][number]): string {
  const headings = [
    ...chart.dataset.columns.map((column) => `${column.name}${column.unit ? ` (${column.unit})` : ""}`),
    "Evidence",
  ];
  const rows = chart.dataset.rows.map((row) => [
    ...chart.dataset.columns.map((column) => cell(row.values[column.name])),
    evidenceMarkdown(row.evidence).replaceAll("\n", " "),
  ]);
  return [
    `##### ${chart.title}`,
    chart.accessible_description,
    `${chart.caption} · ${chart.chart_type} data`,
    `| ${headings.map(cell).join(" | ")} |`,
    `| ${headings.map(() => "---").join(" | ")} |`,
    ...rows.map((row) => `| ${row.join(" | ")} |`),
    chart.dataset.transformations.length
      ? `Transformations: ${chart.dataset.transformations.join("; ")}`
      : "",
    chart.dataset.assumptions.length ? `Assumptions: ${chart.dataset.assumptions.join("; ")}` : "",
  ]
    .filter(Boolean)
    .join("\n\n");
}

function diagramMarkdown(diagram: LearningGuide["chapters"][number]["diagrams"][number]): string {
  const nodes = diagram.nodes.map(
    (node) =>
      `- **${node.label}** — ${attribution(node.attribution)}${node.evidence.length ? `\n${evidenceMarkdown(node.evidence)}` : ""}`,
  );
  const edges = diagram.edges.map((edge) => {
    const source = diagram.nodes.find((node) => node.node_id === edge.source_id)?.label ?? edge.source_id;
    const target = diagram.nodes.find((node) => node.node_id === edge.target_id)?.label ?? edge.target_id;
    return `- ${source} — ${edge.relation.replaceAll("_", " ")} → ${target}`;
  });
  return [
    `##### ${diagram.title}`,
    diagram.accessible_description,
    ...nodes,
    edges.length ? `Relationships:\n${edges.join("\n")}` : "",
  ]
    .filter(Boolean)
    .join("\n\n");
}

function timelineMarkdown(timeline: LearningGuide["chapters"][number]["timelines"][number]): string {
  return [
    `##### ${timeline.title}`,
    timeline.accessible_description,
    ...timeline.events.map(
      (event) =>
        `- **${event.date_or_order} · ${event.label}** — ${event.description} ${attribution(event.attribution)}${citations(event.source_refs)}`,
    ),
  ].join("\n\n");
}

function equationMarkdown(equation: LearningGuide["equations"][number]): string {
  return [
    `##### ${equation.title}`,
    `$$\n${equation.latex}\n$$`,
    equation.explanation,
    equation.assumptions.length ? `Assumptions: ${equation.assumptions.join("; ")}` : "",
    attribution(equation.attribution),
    evidenceMarkdown(equation.evidence),
  ]
    .filter(Boolean)
    .join("\n\n");
}

function mapMarkdown(map: LearningGuide["chapters"][number]["maps"][number]): string {
  return [
    `##### ${map.title}`,
    map.accessible_description,
    ...map.geojson.features.map(
      (feature) =>
        `- **${feature.properties.label}** — ${feature.properties.description} ${attribution(feature.properties.attribution)}${feature.properties.evidence.length ? `\n${evidenceMarkdown(feature.properties.evidence)}` : ""}`,
    ),
  ].join("\n\n");
}

function visualsMarkdown(report: LearningGuide): string[] {
  const sections: string[] = [];
  const guideVisuals = [
    ...report.diagrams.map(diagramMarkdown),
    ...report.equations.map(equationMarkdown),
    ...report.charts.map(chartMarkdown),
    ...report.maps.map(mapMarkdown),
  ];
  if (guideVisuals.length) sections.push(`### Learning Guide overview\n\n${guideVisuals.join("\n\n")}`);

  for (const chapter of report.chapters) {
    const visuals = [
      ...chapter.diagrams.map(diagramMarkdown),
      ...chapter.equations.map(equationMarkdown),
      ...chapter.charts.map(chartMarkdown),
      ...chapter.timelines.map(timelineMarkdown),
      ...chapter.maps.map(mapMarkdown),
      ...chapter.source_figures.map((figure) =>
        [
          `##### ${figure.caption ?? figure.name ?? "Figure from the book"}`,
          figure.alt_text ?? "",
          figure.page_number ? `Book page ${figure.page_number}.` : "",
          citations(figure.source_refs),
        ]
          .filter(Boolean)
          .join("\n\n"),
      ),
    ].filter(Boolean);
    if (visuals.length) sections.push(`### ${chapter.title}\n\n${visuals.join("\n\n")}`);
  }
  return sections;
}

export function learningGuideMarkdown(report: LearningGuide): string {
  const visualSections = visualsMarkdown(report);
  const sections = [
    `# ${report.title}`,
    `Generated ${new Date(report.generated_at * 1000).toLocaleString()}.`,
    `Run ${report.distill_run_id} · ${report.selected_page_count.toLocaleString()} pages used · ${report.chapters.length.toLocaleString()} chapters.`,
    "## Central thesis",
    attribution(report.central_thesis_attribution),
    report.central_thesis,
    citations(report.central_thesis_source_refs),
    report.key_takeaways.length
      ? `## Key takeaways\n\n${report.key_takeaways.map(lessonMarkdown).join("\n\n")}`
      : "",
    report.cross_chapter_connections.length
      ? `## Connections across chapters\n\n${report.cross_chapter_connections.map(lessonMarkdown).join("\n\n")}`
      : "",
    report.decision_brief
      ? [
          "## Decision brief",
          `Decision question: ${report.decision_brief.decision_question}`,
          lessonMarkdown(report.decision_brief.recommendation),
          ...report.decision_brief.options.map(
            (option) =>
              `### ${option.title}\n\n${option.expected_outcome}\n\nTrade-offs: ${option.tradeoffs.join("; ")}\n\nRisks: ${option.risks.join("; ")}${citations(option.source_refs)}`,
          ),
          report.decision_brief.assumptions.length
            ? `Assumptions: ${report.decision_brief.assumptions.join("; ")}`
            : "",
          report.decision_brief.risks.length ? `Risks: ${report.decision_brief.risks.join("; ")}` : "",
          ...report.decision_brief.action_plan.map(
            (step) =>
              `### ${step.sequence}. ${step.action}\n\n${step.rationale}\n\nSuccess measure: ${step.success_measure}${citations(step.source_refs)}`,
          ),
        ]
          .filter(Boolean)
          .join("\n\n")
      : "",
    ...report.chapters.map((chapter) =>
      [
        `## ${chapter.title}`,
        chapter.overview
          ? `### Chapter overview\n\n${chapter.overview}${citations(chapter.overview_source_refs)}`
          : "",
        chapter.learning_objectives.length
          ? `### Learning objectives\n\n${chapter.learning_objectives.map(objectiveMarkdown).join("\n")}`
          : "",
        chapter.lessons.length
          ? `### Key lessons\n\n${chapter.lessons.map(lessonMarkdown).join("\n\n")}`
          : "",
        chapter.external_findings.length
          ? `### Current context\n\n${chapter.external_findings.map((finding) => `#### ${finding.title}\n\n${finding.summary}\n\n${finding.relation_to_book ?? "Context"}: ${finding.relevance_to_book}`).join("\n\n")}`
          : "",
        chapter.practice_items.length
          ? `### Practice and feedback\n\n${chapter.practice_items
              .map((item, index) =>
                [
                  `#### ${item.title ?? `Practice ${index + 1}`}`,
                  item.question ?? item.prompt ?? item.task ?? "",
                  item.assessment_criteria.length
                    ? `Check your response for:\n${item.assessment_criteria.map((criterion) => `- ${criterion}`).join("\n")}`
                    : "",
                  (item.expected_answer ??
                  item.expected_response ??
                  item.model_answer ??
                  item.correct_answer ??
                  item.answer)
                    ? `Model answer:\n\n${item.expected_answer ?? item.expected_response ?? item.model_answer ?? item.correct_answer ?? item.answer}`
                    : "",
                  item.feedback ?? item.explanation ?? "",
                  citations(item.source_refs),
                ]
                  .filter(Boolean)
                  .join("\n\n"),
              )
              .join("\n\n")}`
          : "",
        chapter.open_questions.length
          ? `### Open questions\n\n${chapter.open_questions.map(lessonMarkdown).join("\n\n")}`
          : "",
        chapter.coverage_review
          ? `### Coverage review\n\n${chapter.coverage_review.summary ?? ""}\n\n${chapter.coverage_review.review_notes.map((note) => `- ${note}`).join("\n")}`
          : "",
      ]
        .filter(Boolean)
        .join("\n\n"),
    ),
    report.research_context.findings.length
      ? `## Further reading\n\n${report.research_context.findings.map((finding) => `### ${finding.title}\n\n${finding.summary}\n\n${finding.relevance_to_book}`).join("\n\n")}`
      : "",
    report.research_context.sources.length
      ? `### External sources\n\n${report.research_context.sources.map((source) => `- [${source.title}](${source.url}) — ${source.snippet}${source.publisher ? ` (${source.publisher})` : ""}`).join("\n")}`
      : "",
    report.glossary.length
      ? `## Glossary\n\n${report.glossary.map((entry) => `### ${entry.term}\n\n${entry.definition}\n\n${attribution(entry.attribution)}${citations(entry.source_refs)}`).join("\n\n")}`
      : "",
    report.limitation_notes.length
      ? `## Limitations and caveats\n\n${report.limitation_notes.map(lessonMarkdown).join("\n\n")}`
      : "",
    report.review_notes.length
      ? `## Review notes\n\n${report.review_notes.map((note) => `- ${note}`).join("\n")}`
      : "",
    visualSections.length ? `## Visuals and data structures\n\n${visualSections.join("\n\n")}` : "",
  ].filter(Boolean);

  return `${sections.join("\n\n").replaceAll(/\n{3,}/g, "\n\n")}\n`;
}

export function learningGuideMarkdownFilename(title: string): string {
  const safeTitle = title
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^A-Za-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")
    .toLowerCase();
  return `${safeTitle || "learning-guide"}.md`;
}
