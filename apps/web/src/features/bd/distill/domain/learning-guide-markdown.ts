import { bookPagesHref } from "../../params";
import type { LearningGuide } from "../entities";
import { diagramMermaidSource } from "./visualization";

type Evidence = { page_number: number; quote: string };
type Lesson = LearningGuide["key_takeaways"][number];
type ChapterCoverageReview = LearningGuide["chapters"][number]["coverage_review"];

export function learningGuideMarkdown(
  report: LearningGuide,
  visualAssets: ReadonlyMap<object, string> = new Map(),
): string {
  const sections = [
    `# ${report.title}`,
    "",
    `- Generated: ${new Date(report.generated_at * 1000).toISOString()}`,
    `- Pages used: ${report.selected_page_count} of ${report.source_page_count}`,
    `- Distill run: \`${report.distill_run_id}\``,
    "",
  ];
  if (report.review_required) {
    sections.push(
      "> **Editorial review:** Verify this AI-generated guide before treating it as complete.",
      "",
    );
  }
  sections.push(
    "## Central thesis",
    "",
    report.central_thesis,
    "",
    sourceList(report.central_thesis_source_refs, report.book_id),
  );

  if (report.decision_brief) {
    const brief = report.decision_brief;
    sections.push("## Decision brief", "", `**Question:** ${brief.decision_question}`, "");
    sections.push(renderLesson(brief.recommendation));
    for (const option of brief.options) {
      sections.push(
        `### ${option.title}`,
        "",
        option.expected_outcome,
        "",
        `Attribution: ${option.attribution}.`,
        "",
      );
      if (option.tradeoffs.length) sections.push(`Trade-offs: ${option.tradeoffs.join("; ")}`, "");
      if (option.risks.length) sections.push(`Risks: ${option.risks.join("; ")}`, "");
      sections.push(sourceList(option.source_refs, report.book_id));
    }
    if (brief.assumptions.length) {
      sections.push("### Assumptions", "", ...brief.assumptions.map((item) => `- ${item}`), "");
    }
    if (brief.risks.length) {
      sections.push("### Risks", "", ...brief.risks.map((item) => `- ${item}`), "");
    }
    if (brief.action_plan.length) {
      sections.push(
        "### Action plan",
        "",
        ...brief.action_plan.map(
          (step) =>
            `${step.sequence}. **${step.action}** — ${step.rationale} Success measure: ${step.success_measure}${evidenceInline(step.source_refs, report.book_id)}`,
        ),
        "",
      );
    }
  }

  if (report.research_context.status !== "disabled") {
    sections.push("## Current context and further reading", "");
    if (report.research_context.chapters_considered > 0) {
      sections.push(
        `Chapter-scoped searches: ${report.research_context.chapters_searched} of ${report.research_context.chapters_considered} chapters` +
          (report.research_context.chapters_skipped_by_budget > 0
            ? `; ${report.research_context.chapters_skipped_by_budget} skipped by the search budget.`
            : "."),
        "",
      );
    }
    for (const finding of report.research_context.findings.filter((item) => item.chapter_ids.length === 0)) {
      sections.push(
        `### ${finding.title}`,
        "",
        finding.summary,
        "",
        `Relation to the book: ${finding.relevance_to_book}`,
        "",
      );
      const sources = finding.source_ids
        .map((id) => report.research_context.sources.find((source) => source.source_id === id))
        .filter((source) => source !== undefined);
      sections.push(...sources.map((source) => `- [${source.title}](${source.url}) — ${source.snippet}`), "");
    }
  }

  sections.push(
    "## Key takeaways",
    "",
    ...report.key_takeaways.map((lesson) => renderLesson(lesson)),
    "",
  );
  sections.push(
    "## Connections across chapters",
    "",
    ...report.cross_chapter_connections.map((lesson) => renderLesson(lesson)),
    "",
  );

  for (const chapter of report.chapters) {
    const coverageNotice = chapterCoverageNotice(chapter.coverage_review);
    sections.push(
      `## ${chapter.title}`,
      "",
      ...chapterOverviewParagraphs(chapter.overview),
      ...(coverageNotice ? ["", `> **${coverageNotice}**`] : []),
      "",
    );
    if (chapter.lessons.length) {
      sections.push(
        "### Key lessons",
        "",
        ...chapter.lessons.map((lesson) => renderLesson(lesson)),
        "",
      );
    }
    if (chapter.external_findings.length) {
      sections.push("### Current context for this chapter", "");
      for (const finding of chapter.external_findings) {
        sections.push(
          `#### ${finding.title}`,
          "",
          finding.summary,
          "",
          `Relation to the book: ${finding.relation_to_book ?? "contextualizes"} — ${finding.relevance_to_book}`,
          "",
        );
        for (const quote of finding.evidence_quotes) {
          const source = report.research_context.sources.find((item) => item.source_id === quote.source_id);
          if (source) sections.push(`> “${quote.quote}” — [${source.title}](${source.url})`, "");
        }
      }
    }
    if (chapter.research_visual_findings.length) {
      sections.push(
        "### Current research map",
        "",
        "Verified external findings are linked to this chapter; they provide current context, not evidence for book claims.",
        "",
        "| Book chapter | Relationship | Current finding | Verified sources |",
        "| --- | --- | --- | --- |",
        ...chapter.research_visual_findings.map((finding) => {
          const sources = finding.source_ids
            .map((id) => report.research_context.sources.find((source) => source.source_id === id))
            .filter((source) => source !== undefined)
            .map((source) => `[${source.title}](${source.url})`)
            .join("<br>");
          return `| ${escapeTableCell(chapter.title)} | ${escapeTableCell(finding.relation_to_book ?? "contextualizes")} | **${escapeTableCell(finding.title)}**: ${escapeTableCell(finding.summary)} | ${sources} |`;
        }),
        "",
      );
    }
    const chapterId = chapter.chapter_id;
    const chapterSearchSources = chapterId
      ? report.research_context.sources.filter((source) => source.chapter_ids.includes(chapterId))
      : [];
    if (chapterSearchSources.length) {
      sections.push(
        "### Search results to explore",
        "",
        "Search snippets are leads; their content has not been source-verified.",
        "",
        ...chapterSearchSources.map(
          (source) =>
            `- [${source.title}](${source.url}) — ${source.snippet}` +
            ` (${source.publisher ?? source.provider_id}${source.published_at ? `; published ${source.published_at}` : ""})`,
        ),
        "",
      );
    }
    sections.push(
      ...diagramSections(chapter.diagrams, report.book_id, visualAssets),
      ...equationSections(chapter.equations, report.book_id),
      ...chartSections(chapter.charts, report.book_id, visualAssets),
      ...timelineSections(chapter.timelines, report.book_id),
      ...mapSections(chapter.maps, report.book_id, visualAssets),
    );
    if (chapter.source_figures.length) {
      sections.push("### Figures from the book", "");
      for (const figure of chapter.source_figures) {
        const path = visualAssets.get(figure);
        const caption = figure.caption ?? figure.alt_text ?? figure.figure_name ?? "Figure from the book";
        sections.push(
          `#### Figure from page ${figure.page_number}`,
          "",
          caption,
          "",
          ...(path ? [`![${caption}](${path})`, ""] : []),
        );
      }
    }
    if (chapter.open_questions.length) {
      sections.push(
        "### Open questions",
        "",
        ...chapter.open_questions.map((lesson) => renderLesson(lesson)),
        "",
      );
    }
  }

  if (report.glossary.length) {
    sections.push("## Glossary", "");
    for (const item of report.glossary) {
      sections.push(
        `### ${item.term}`,
        "",
        item.definition,
        "",
        sourceList(item.source_refs, report.book_id),
      );
    }
  }
  if (report.limitation_notes.length) {
    sections.push(
      "## Limitations and caveats",
      "",
      ...report.limitation_notes.map((lesson) => renderLesson(lesson)),
      "",
    );
  }
  if (report.diagrams.length) sections.push(...diagramSections(report.diagrams, report.book_id, visualAssets));
  if (report.equations.length) sections.push(...equationSections(report.equations, report.book_id));
  if (report.charts.length) sections.push(...chartSections(report.charts, report.book_id, visualAssets));
  if (report.maps.length) sections.push(...mapSections(report.maps, report.book_id, visualAssets));
  return removeBookPageChapterBullets(
    `${sections
      .filter((section) => section.length > 0)
      .join("\n")
      .trim()}\n`,
  );
}

const BOOK_PAGE_CHAPTER_BULLET_START =
  /^\s*(?:(?:[-*+•‣▪◦]|\d+[.)])\s*)?Book\s+page\s+\d+\s*[-–—·]\s*Chapter\s+\d+\s*:/i;

function removeBookPageChapterBullets(value: string): string {
  return value
    .split("\n")
    .map((line) => {
      const parts = line.split(/([•‣▪◦])/g);
      if (parts.length === 1) {
        return BOOK_PAGE_CHAPTER_BULLET_START.test(line) ? "" : line;
      }
      const retained = [parts[0] ?? ""];
      for (let index = 1; index < parts.length; index += 2) {
        const marker = parts[index] ?? "";
        const part = parts[index + 1] ?? "";
        if (!BOOK_PAGE_CHAPTER_BULLET_START.test(part)) retained.push(marker, part);
      }
      return retained.join("");
    })
    .join("\n")
    .replace(/\n{3,}/g, "\n\n");
}

function chapterOverviewParagraphs(value: string): string[] {
  return value
    .split(/\n\s*\n/)
    .map((paragraph) => paragraph.trim())
    .filter(
      (paragraph) =>
        paragraph.length > 0 &&
        !/^verified lessons in this section\s*:/i.test(paragraph) &&
        !/^this section is summarized by the verified lessons below\.?$/i.test(paragraph),
    );
}

function chapterCoverageNotice(review: ChapterCoverageReview): string | null {
  if (!review) return null;
  const status = review.status?.toLowerCase();
  if (status === "unavailable") {
    return "Coverage check unavailable; verify this chapter before relying on it.";
  }
  if (
    review.review_required === true ||
    review.passed === false ||
    review.complete === false ||
    ["failed", "incomplete", "needs_review", "partial", "review_required", "uncovered"].includes(status ?? "") ||
    review.uncovered_objective_ids.length > 0 ||
    review.uncovered_learning_unit_ids.length > 0
  ) {
    return "Editorial review is needed for this chapter.";
  }
  return null;
}

export function learningGuideMarkdownFilename(report: LearningGuide): string {
  const readableTitle = report.title
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^A-Za-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")
    .toLowerCase();
  return `${readableTitle || "learning-guide"}.md`;
}

function renderLesson(lesson: Lesson): string {
  return `### ${lesson.title}\n\n${lesson.explanation}`;
}

function sourceList(items: readonly Evidence[], bookId: string): string {
  const pages = [...new Set(items.map((item) => item.page_number))].sort((left, right) => left - right);
  return pages.length ? `Sources: ${pages.map((page) => pageLink(bookId, page)).join(", ")}` : "";
}

function evidenceInline(items: readonly Evidence[], bookId: string): string {
  return items.length
    ? ` Sources: ${items.map((item) => pageLink(bookId, item.page_number)).join(", ")}.`
    : "";
}

function pageLink(bookId: string, page: number): string {
  return `[p. ${page}](${bookPagesHref(bookId, page)})`;
}

function diagramSections(
  diagrams: LearningGuide["diagrams"],
  bookId: string,
  visualAssets: ReadonlyMap<object, string>,
): string[] {
  return diagrams.map((diagram) => {
    const nodes = diagram.nodes.map((node) => `- **${node.label}**\n${sourceList(node.evidence, bookId)}`);
    const edges = diagram.edges.map(
      (edge) =>
        `- ${edge.source_id} — ${edge.relation} → ${edge.target_id}\n${sourceList(edge.evidence, bookId)}`,
    );
    return [
      `### ${diagram.title}`,
      "",
      diagram.accessible_description,
      "",
      ...(visualAssets.has(diagram) ? [`![${diagram.title}](${visualAssets.get(diagram)})`, ""] : []),
      "```mermaid",
      diagramMermaidSource(diagram),
      "```",
      "",
      ...nodes,
      ...(edges.length ? ["", ...edges] : []),
      "",
    ].join("\n");
  });
}

function equationSections(equations: LearningGuide["equations"], bookId: string): string[] {
  return equations.map(
    (equation) =>
      `### ${equation.title}\n\n$$\n${equation.latex}\n$$\n\n${equation.explanation}\n\nAttribution: ${equation.attribution}.\n\n${equation.assumptions.map((assumption) => `- Assumption: ${assumption}`).join("\n")}\n\n${sourceList(equation.evidence, bookId)}`,
  );
}

function chartSections(
  charts: LearningGuide["chapters"][number]["charts"],
  bookId: string,
  visualAssets: ReadonlyMap<object, string>,
): string[] {
  return charts.map((chart) => {
    const columns = chart.dataset.columns.map(
      (column) => `${column.name}${column.unit ? ` (${column.unit})` : ""}`,
    );
    const rows = chart.dataset.rows.map(
      (row) =>
        `| ${chart.dataset.columns.map((column) => escapeTableCell(row.values[column.name] ?? "—")).join(" | ")} | ${escapeTableCell(
          row.evidence.map((item) => `${item.quote} (${pageLink(bookId, item.page_number)})`).join("; ") ||
            "—",
        )} |`,
    );
    return [
      `### ${chart.title}`,
      "",
      chart.caption,
      "",
      chart.accessible_description,
      "",
      ...(visualAssets.has(chart) ? [`![${chart.title}](${visualAssets.get(chart)})`, ""] : []),
      `| ${columns.map(escapeTableCell).join(" | ")} | Evidence |`,
      `| ${columns.map(() => "---").join(" | ")} | --- |`,
      ...rows,
      "",
      ...(chart.dataset.transformations.length
        ? [`Transformations: ${chart.dataset.transformations.join("; ")}`, ""]
        : []),
      ...(chart.dataset.assumptions.length
        ? [`Assumptions: ${chart.dataset.assumptions.join("; ")}`, ""]
        : []),
    ].join("\n");
  });
}

function timelineSections(
  timelines: LearningGuide["chapters"][number]["timelines"],
  bookId: string,
): string[] {
  return timelines.map((timeline) =>
    [
      `### ${timeline.title}`,
      "",
      timeline.accessible_description,
      "",
      ...timeline.events.map(
        (event) =>
          `- **${event.date_or_order} · ${event.label}** — ${event.description} (${event.attribution})\n${sourceList(event.source_refs, bookId)}`,
      ),
      "",
    ].join("\n"),
  );
}

function mapSections(
  maps: LearningGuide["chapters"][number]["maps"],
  bookId: string,
  visualAssets: ReadonlyMap<object, string>,
): string[] {
  return maps.map((map) =>
    [
      `### ${map.title}`,
      "",
      map.accessible_description,
      "",
      ...(visualAssets.has(map) ? [`![${map.title}](${visualAssets.get(map)})`, ""] : []),
      "```geojson",
      JSON.stringify(map.geojson, null, 2),
      "```",
      "",
      ...map.geojson.features.map(
        (feature) =>
          `- **${feature.properties.label}** (${feature.properties.attribution})\n${sourceList(feature.properties.evidence, bookId)}`,
      ),
      "",
    ].join("\n"),
  );
}

function escapeTableCell(value: unknown): string {
  return String(value)
    .replaceAll("|", "\\|")
    .replace(/[\r\n]+/g, " ");
}
