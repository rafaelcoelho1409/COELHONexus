"use client";

import { X } from "lucide-react";
import Image from "next/image";
import { type ReactNode, useId, useState } from "react";
import { Markdown } from "@/shared/markdown";
import { readerFont } from "@/shared/markdown/reader-font";
import { ReaderPageFrame } from "../../components/reader-page-frame";
import { useModalDialog } from "../../hooks/use-modal-dialog";
import { bookPagesHref } from "../../params";
import { sourceFigureUrl } from "../api";
import type {
  ChapterCoverageReview as ChapterCoverageReviewData,
  LearningGuide,
  LearningObjective,
  ReportSection,
  ResearchFinding,
  ResearchSource,
  SourceFigure,
} from "../entities";
import {
  Attribution,
  CitationList,
  ExternalCitationList,
  GuideFact,
  Lesson,
  SourcePageReference,
} from "./learning-guide-elements";
import type { ChapterVisualReference, GuideQuality, StudyPage } from "./learning-guide-reader-domain";
import {
  chapterVisualPlacements,
  guideMetrics,
  needsReview,
  pageAnchor,
  pageFacts,
  visualGroups,
} from "./learning-guide-reader-domain";
import { ReportChart as ReportChartView } from "./report-chart";
import { ReportDiagram as ReportDiagramView } from "./report-diagram";
import { ReportMapView } from "./report-map";

function objectiveStatement(objective: LearningObjective): string | undefined {
  const placeholder = /^objective\s*\d+$/i;
  return [
    objective.outcome,
    objective.learning_objective,
    objective.statement,
    objective.objective,
    objective.description,
    objective.title,
  ]
    .find((value) => value?.trim() && !placeholder.test(value.trim()))
    ?.trim();
}

function learningObjectiveTitle(objective: LearningObjective, index: number): string {
  return objectiveStatement(objective) ?? `Objective ${index + 1}`;
}

function learningObjectiveHeading(objective: LearningObjective, statement: string): string | undefined {
  const title = objective.title?.trim();
  if (!title || /^objective\s*\d+$/i.test(title) || title === statement) return undefined;
  return title;
}

function practiceObjectiveTitle(objectiveId: string, objectives: readonly LearningObjective[]): string {
  const index = objectives.findIndex((objective) => objective.objective_id === objectiveId);
  const objective = objectives[index];
  return objective ? learningObjectiveTitle(objective, index) : "This chapter’s learning objectives";
}

function ResearchVisualMap({
  chapterTitle,
  findings,
  sources,
}: {
  chapterTitle: string;
  findings: readonly ResearchFinding[];
  sources: readonly ResearchSource[];
}) {
  if (!findings.length) return null;
  return (
    <figure className="space-y-3 rounded-sm border border-border p-4">
      <figcaption>
        <h5 className="font-medium">Current research map</h5>
        <p className="mt-1 text-xs text-muted-foreground">
          Verified external findings connected to this book chapter; these do not serve as evidence for book
          claims.
        </p>
      </figcaption>
      <ol className="space-y-3">
        {findings.map((finding) => (
          <li
            key={`${finding.title}-${finding.source_ids.join("-")}`}
            className="grid gap-2 border-t border-border pt-3 md:grid-cols-[minmax(8rem,1fr)_auto_minmax(14rem,2fr)] md:items-center"
          >
            <span className="font-medium">{chapterTitle}</span>
            <span className="text-sm text-muted-foreground">
              {finding.relation_to_book ?? "contextualizes"} →
            </span>
            <article>
              <h6 className="font-medium">{finding.title}</h6>
              <p className="mt-1 text-sm">{finding.summary}</p>
              <ExternalCitationList sourceIds={finding.source_ids} sources={sources} />
            </article>
          </li>
        ))}
      </ol>
    </figure>
  );
}

export function StudyPageArticle({
  report,
  quality,
  page,
  index,
  total,
  toolbar,
  scrollable = false,
  onPreviewPage,
}: {
  report: LearningGuide;
  quality: GuideQuality;
  page: StudyPage;
  index: number;
  total: number;
  toolbar?: ReactNode;
  scrollable?: boolean;
  onPreviewPage?: (page: number, quote?: string) => void;
}) {
  const anchor = pageAnchor(page);
  const facts = pageFacts(page, report);
  const reviewRequired = needsReview(page, report);

  return (
    <ReaderPageFrame
      ariaLabel={`Study page ${index + 1}: ${page.title}`}
      label={`Study page ${index + 1} of ${total}`}
      title={page.title}
      subtitle={`Learning Guide · ${page.group}`}
      toolbar={toolbar}
      scrollable={scrollable}
      headerContent={
        <ul aria-label="Study section details" className="mt-3 flex flex-wrap gap-2">
          {reviewRequired ? <StudyTag tone="warning">Review needed</StudyTag> : null}
          {facts.map((fact) => (
            <StudyTag key={fact}>{fact}</StudyTag>
          ))}
        </ul>
      }
    >
      <div className={`${readerFont.className} reader-prose min-w-0`}>
        <StudyPageContent
          report={report}
          quality={quality}
          page={page}
          anchor={anchor}
          onPreviewPage={onPreviewPage}
        />
      </div>
    </ReaderPageFrame>
  );
}

function StudyPageContent({
  report,
  quality,
  page,
  anchor,
  onPreviewPage,
}: {
  report: LearningGuide;
  quality: GuideQuality;
  page: StudyPage;
  anchor: string;
  onPreviewPage?: (page: number, quote?: string) => void;
}) {
  const pageHref = (number: number) => bookPagesHref(report.book_id, number);

  if (page.kind === "overview") {
    const metrics = guideMetrics(report, quality);
    return (
      <section aria-labelledby={`${anchor}-title`}>
        <h3 id={`${anchor}-title`} className="text-lg font-semibold">
          Guide at a glance
        </h3>
        <p className="mt-1 text-xs text-muted-foreground">
          Generated{" "}
          <time dateTime={new Date(report.generated_at * 1000).toISOString()}>
            {new Date(report.generated_at * 1000).toLocaleString()}
          </time>
          {" · "}Run <span className="break-all font-mono">{report.distill_run_id}</span>
        </p>
        <dl id={`${anchor}-facts`} className="mt-4 grid grid-cols-2 gap-2 xl:grid-cols-4">
          {metrics.map((fact) => (
            <GuideFact key={fact.label} {...fact} />
          ))}
        </dl>
        <aside
          id={`${anchor}-review`}
          aria-label="Learning Guide review status"
          className="mt-5 rounded-sm border border-border bg-background p-3"
        >
          <h4
            className={`font-medium ${report.review_required || report.uncovered_pages.length ? "text-warning-text" : "text-success-text"}`}
          >
            {report.review_required || report.uncovered_pages.length ? "Review needed" : "Coverage complete"}
          </h4>
          <p className="mt-1 text-sm text-muted-foreground">
            {report.covered_pages.length.toLocaleString()} source pages covered ·{" "}
            {report.uncovered_pages.length.toLocaleString()} not covered.
          </p>
          {report.uncovered_pages.length ? (
            <div className="mt-2">
              <p className="text-xs text-muted-foreground">Pages to inspect:</p>
              <ul className="mt-1 flex flex-wrap gap-x-3 gap-y-1">
                {report.uncovered_pages.map((sourcePage) => (
                  <li key={sourcePage}>
                    <SourcePageReference
                      page={sourcePage}
                      pageHref={pageHref}
                      onPreviewPage={onPreviewPage}
                    />
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {report.review_notes.length ? (
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-muted-foreground">
              {report.review_notes.map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          ) : null}
        </aside>
      </section>
    );
  }

  if (page.kind === "thesis") {
    return (
      <section aria-labelledby={`${anchor}-title`}>
        <h3 id={`${anchor}-title`} className="text-lg font-semibold">
          Central thesis
        </h3>
        <Attribution value={report.central_thesis_attribution} />
        <div className="mt-2">
          <Markdown text={report.central_thesis} />
        </div>
        {report.central_thesis_source_refs.length ? (
          <section id={`${anchor}-sources`} className="mt-4 border-t border-border pt-3">
            <h4 className="font-medium">Source references</h4>
            <CitationList
              sources={report.central_thesis_source_refs}
              pageHref={pageHref}
              onPreviewPage={onPreviewPage}
            />
          </section>
        ) : null}
      </section>
    );
  }

  if (page.kind === "takeaways" || page.kind === "connections") {
    const lessons = page.kind === "takeaways" ? report.key_takeaways : report.cross_chapter_connections;
    const title = page.kind === "takeaways" ? "Key takeaways" : "Connections across chapters";
    return (
      <section id={anchor} aria-labelledby={`${anchor}-title`}>
        <h3 id={`${anchor}-title`} className="text-lg font-semibold">
          {title}
        </h3>
        <div className="mt-3 space-y-4">
          {lessons.map((lesson, lessonIndex) => (
            <Lesson
              key={`${lesson.title}-${lesson.source_refs.map((source) => source.chunk_id).join("-")}`}
              id={`${anchor}-lesson-${lessonIndex + 1}`}
              lesson={lesson}
              pageHref={pageHref}
              onPreviewPage={onPreviewPage}
              externalSources={report.research_context.sources}
            />
          ))}
        </div>
      </section>
    );
  }

  if (page.kind === "decision-brief") {
    const brief = report.decision_brief;
    if (!brief) return null;
    return (
      <section id={anchor} aria-labelledby={`${anchor}-title`} className="space-y-5">
        <h3 id={`${anchor}-title`} className="text-lg font-semibold">
          Decision brief
        </h3>
        <section>
          <h4 className="font-medium">Decision question</h4>
          <p className="mt-1">{brief.decision_question}</p>
        </section>
        <section>
          <h4 id={`${anchor}-recommendation`} className="font-medium">
            Recommended approach
          </h4>
          <Lesson
            lesson={brief.recommendation}
            id={`${anchor}-recommendation-lesson`}
            pageHref={pageHref}
            onPreviewPage={onPreviewPage}
            externalSources={report.research_context.sources}
          />
          <ExternalCitationList
            sourceIds={brief.external_source_ids}
            sources={report.research_context.sources}
          />
        </section>
        {brief.options.length ? (
          <section>
            <h4 className="font-medium">Options</h4>
            <div className="mt-3 space-y-4">
              {brief.options.map((option, optionIndex) => (
                <article
                  id={`${anchor}-option-${optionIndex + 1}`}
                  key={`${option.title}-${option.expected_outcome}`}
                  className="border-t border-border pt-3"
                >
                  <h5 className="font-medium">{option.title}</h5>
                  <p className="mt-1 text-sm">{option.expected_outcome}</p>
                  <Attribution value={option.attribution} />
                  {option.tradeoffs.length ? (
                    <p className="mt-2 text-sm text-muted-foreground">
                      Trade-offs: {option.tradeoffs.join(" · ")}
                    </p>
                  ) : null}
                  {option.risks.length ? (
                    <p className="mt-1 text-sm text-muted-foreground">Risks: {option.risks.join(" · ")}</p>
                  ) : null}
                  <CitationList
                    sources={option.source_refs}
                    pageHref={pageHref}
                    onPreviewPage={onPreviewPage}
                  />
                  <ExternalCitationList
                    sourceIds={option.external_source_ids}
                    sources={report.research_context.sources}
                  />
                </article>
              ))}
            </div>
          </section>
        ) : null}
        {brief.assumptions.length ? (
          <section>
            <h4 className="font-medium">Assumptions</h4>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
              {brief.assumptions.map((assumption) => (
                <li key={assumption}>{assumption}</li>
              ))}
            </ul>
          </section>
        ) : null}
        {brief.risks.length ? (
          <section>
            <h4 className="font-medium">Risks</h4>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
              {brief.risks.map((risk) => (
                <li key={risk}>{risk}</li>
              ))}
            </ul>
          </section>
        ) : null}
        {brief.action_plan.length ? (
          <section id={`${anchor}-actions`}>
            <h4 className="font-medium">Action plan</h4>
            <ol className="mt-3 space-y-4">
              {brief.action_plan.map((step) => (
                <li key={step.sequence} className="border-l border-border pl-3">
                  <h5 className="font-medium tabular-nums">
                    {step.sequence}. {step.action}
                  </h5>
                  <p className="mt-1 text-sm">{step.rationale}</p>
                  <Attribution value={step.attribution} />
                  {step.prerequisites.length ? (
                    <p className="mt-1 text-sm text-muted-foreground">
                      Prerequisites: {step.prerequisites.join(" · ")}
                    </p>
                  ) : null}
                  <p className="mt-1 text-sm text-muted-foreground">
                    Success measure: {step.success_measure}
                  </p>
                  <CitationList
                    sources={step.source_refs}
                    pageHref={pageHref}
                    onPreviewPage={onPreviewPage}
                  />
                  <ExternalCitationList
                    sourceIds={step.external_source_ids}
                    sources={report.research_context.sources}
                  />
                </li>
              ))}
            </ol>
          </section>
        ) : null}
      </section>
    );
  }

  if (page.kind === "research-context") {
    const research = report.research_context;
    return (
      <section id={anchor} aria-labelledby={`${anchor}-title`} className="space-y-5">
        <h3 id={`${anchor}-title`} className="text-lg font-semibold">
          Current context and further reading
        </h3>
        {research.status !== "complete" ? (
          <p className="text-sm text-muted-foreground">
            {research.status === "unavailable"
              ? research.sources.length > 0
                ? "External research was incomplete. Returned sources are retained; the book-grounded report remains unchanged."
                : "External research was unavailable for this run. The book-grounded report remains unchanged."
              : research.status === "no_results"
                ? "No usable external sources were found."
                : "The selected research connection is not supported by this Distill adapter."}
          </p>
        ) : null}
        {research.error_type === "SearchReadToolUnavailable" ? (
          <p className="text-sm text-muted-foreground">
            Search returned leads, but the configured Search MCP has no compatible full-text reader. No research findings were generated from snippets.
          </p>
        ) : null}
        {research.chapters_considered > 0 ? (
          <p className="text-xs text-muted-foreground">
            {`Chapter-scoped searches: ${research.chapters_searched} of ${research.chapters_considered} chapters; usable sources in ${research.chapters_with_sources} chapters`}
            {research.chapters_skipped_by_budget > 0
              ? `; ${research.chapters_skipped_by_budget} skipped by the search budget.`
              : "."}
          </p>
        ) : null}
        {research.candidate_source_count > 0 ? (
          <p className="text-xs text-muted-foreground">
            {`Search-result filter rejected ${research.filtered_source_count} of ${research.candidate_source_count} candidate results; ${research.sources.length} unique source(s) retained.`}
          </p>
        ) : null}
        {research.chapter_results.length > 0 ? (
          <details className="rounded-md border border-border px-3 py-2">
            <summary className="min-h-9 cursor-pointer py-2 text-sm font-medium">
              Chapter-by-chapter search outcomes
            </summary>
            <ol className="list-decimal space-y-2 pb-2 pl-6 text-sm">
              {research.chapter_results.map((item) => (
                <li key={item.chapter_id}>
                  <span className="font-medium">{item.title}</span>
                  <span className="text-muted-foreground">
                    {` — ${item.status.replaceAll("_", " ")}; ${item.source_ids.length} source(s)`}
                    {item.candidate_source_count > 0
                      ? `; filtered ${item.filtered_source_count} of ${item.candidate_source_count} candidate(s)`
                      : ""}
                    {item.filter_status === "unavailable"
                      ? "; unreviewed candidates withheld"
                      : ""}
                    {item.error_type ? `; ${item.error_type}` : ""}
                  </span>
                  {item.query ? (
                    <p className="mt-1 text-xs text-muted-foreground">Query: {item.query}</p>
                  ) : (
                    <p className="mt-1 text-xs text-muted-foreground">No search query was generated.</p>
                  )}
                  {item.filter_rejections.map((rejection) => (
                    <p key={rejection.source_id} className="mt-1 text-xs text-muted-foreground">
                      {`Filtered: ${rejection.title} — ${rejection.reason}`}
                    </p>
                  ))}
                </li>
              ))}
            </ol>
          </details>
        ) : null}
        {research.findings
          .filter((finding) => finding.chapter_ids.length === 0)
          .map((finding, findingIndex) => {
            const sources = finding.source_ids
              .map((sourceId) => research.sources.find((source) => source.source_id === sourceId))
              .filter((source) => source !== undefined);
            return (
              <article
                id={`${anchor}-finding-${findingIndex + 1}`}
                key={`${finding.title}-${finding.summary}`}
                className="border-t border-border pt-3"
              >
                <h4 className="font-medium">{finding.title}</h4>
                <p className="mt-1 text-sm">{finding.summary}</p>
                <p className="mt-2 text-sm text-muted-foreground">
                  Relation to this book: {finding.relevance_to_book}
                </p>
                <CitationList
                  sources={finding.source_refs}
                  pageHref={pageHref}
                  onPreviewPage={onPreviewPage}
                />
                <ul className="mt-3 space-y-3">
                  {sources.map((source) => (
                    <li key={source.source_id} className="border-l border-border pl-3">
                      <a
                        href={source.url}
                        target="_blank"
                        rel="noreferrer noopener"
                        className="inline-flex min-h-9 items-center font-medium text-primary-text underline underline-offset-2"
                      >
                        {source.title}
                      </a>
                      <p className="mt-1 text-sm text-muted-foreground">{source.snippet}</p>
                      <ResearchSourceDetails source={source} />
                      <p className="mt-1 text-xs text-muted-foreground">
                        {source.publisher ?? source.provider_id}
                        {source.published_at ? ` · Published ${source.published_at}` : ""}
                      </p>
                    </li>
                  ))}
                </ul>
              </article>
            );
          })}
        {research.sources.length ? (
          <section id={`${anchor}-sources`}>
            <h4 className="font-medium">Retrieved sources</h4>
            <p className="mt-1 text-xs text-muted-foreground">
              External material adds context; it does not count as evidence for claims attributed to the book.
            </p>
            <ul className="mt-3 space-y-3">
              {research.sources.map((source) => (
                <li key={source.source_id} className="border-l border-border pl-3">
                  <a
                    href={source.url}
                    target="_blank"
                    rel="noreferrer noopener"
                    className="inline-flex min-h-9 items-center font-medium text-primary-text underline underline-offset-2"
                  >
                    {source.title}
                  </a>
                  <p className="mt-1 text-sm text-muted-foreground">{source.snippet}</p>
                  <ResearchSourceDetails source={source} />
                </li>
              ))}
            </ul>
          </section>
        ) : null}
      </section>
    );
  }

  if (page.kind === "chapter") {
    const chapter = report.chapters[page.chapterIndex ?? -1];
    if (!chapter) return null;
    return (
      <StudyChapter
        report={report}
        chapter={chapter}
        pageHref={pageHref}
        anchor={anchor}
        onPreviewPage={onPreviewPage}
      />
    );
  }

  if (page.kind === "limitations") {
    return (
      <section id={anchor} aria-labelledby={`${anchor}-title`}>
        <h3 id={`${anchor}-title`} className="text-lg font-semibold">
          Limitations and caveats
        </h3>
        <div className="mt-3 space-y-4">
          {report.limitation_notes.map((lesson, lessonIndex) => (
            <Lesson
              key={`${lesson.title}-${lesson.source_refs.map((source) => source.chunk_id).join("-")}`}
              id={`${anchor}-lesson-${lessonIndex + 1}`}
              lesson={lesson}
              pageHref={pageHref}
              onPreviewPage={onPreviewPage}
              externalSources={report.research_context.sources}
            />
          ))}
        </div>
      </section>
    );
  }

  return <VisualLibrary report={report} anchor={anchor} pageHref={pageHref} onPreviewPage={onPreviewPage} />;
}

function ResearchSourceDetails({ source }: { source: ResearchSource }) {
  const fullText = source.full_text ?? source.content;
  if (!fullText && source.passages.length === 0) return null;
  return (
    <details className="mt-2 rounded-sm border border-border">
      <summary className="flex min-h-9 cursor-pointer items-center px-3 py-1.5 text-sm font-medium">
        Read retrieved text and passages
      </summary>
      <div className="space-y-3 border-t border-border px-3 py-3">
        {source.passages.map((passage) => {
          const text = passage.quote ?? passage.text;
          if (!text) return null;
          return (
            <blockquote
              key={`${passage.page_number ?? "passage"}-${text}`}
              className="border-l border-border pl-3 text-sm text-muted-foreground"
            >
              <Markdown text={text} />
              {passage.page_number ? <p className="mt-1 text-xs">Source page {passage.page_number}</p> : null}
            </blockquote>
          );
        })}
        {fullText ? (
          <div className="max-h-[36rem] overflow-y-auto border-t border-border pt-3 text-sm">
            <Markdown text={fullText} />
          </div>
        ) : null}
      </div>
    </details>
  );
}

function ChapterCoverageReview({
  review,
  objectives,
  pageHref,
  anchor,
  onPreviewPage,
}: {
  review: ChapterCoverageReviewData;
  objectives: readonly LearningObjective[];
  pageHref: (page: number) => string;
  anchor: string;
  onPreviewPage?: (page: number, quote?: string) => void;
}) {
  const reviewNeeded =
    review.review_required === true ||
    review.passed === false ||
    review.complete === false ||
    ["failed", "incomplete", "needs_review", "partial", "uncovered"].includes(
      review.status?.toLocaleLowerCase() ?? "",
    ) ||
    review.uncovered_objective_ids.length > 0 ||
    review.uncovered_learning_unit_ids.length > 0;
  const reviewPassed =
    review.passed === true ||
    review.complete === true ||
    ["complete", "covered", "passed", "success", "verified"].includes(
      review.status?.toLocaleLowerCase() ?? "",
    );
  const coveredUnits = review.covered_unit_count ?? review.covered_learning_unit_ids.length;
  const totalUnits = review.total_unit_count ?? coveredUnits + review.uncovered_learning_unit_ids.length;
  const coverageRate = review.coverage_rate ?? (totalUnits > 0 ? coveredUnits / totalUnits : null);
  const uncoveredObjectives = review.uncovered_objective_ids
    .map((objectiveId) => objectives.find((objective) => objective.objective_id === objectiveId))
    .filter((objective) => objective !== undefined)
    .map((objective) => learningObjectiveTitle(objective, objectives.indexOf(objective)));
  return (
    <section id={`${anchor}-coverage`} aria-label="Chapter coverage review">
      <h4 className="font-medium">Chapter coverage review</h4>
      <p
        className={`mt-1 text-sm ${reviewNeeded ? "text-warning-text" : reviewPassed ? "text-success-text" : "text-muted-foreground"}`}
      >
        {reviewNeeded
          ? "Review needed"
          : reviewPassed
            ? "Coverage review passed"
            : "Coverage status unavailable"}
        {review.status ? ` · ${review.status.replaceAll("_", " ")}` : ""}
      </p>
      {review.summary ? <p className="mt-2 text-sm">{review.summary}</p> : null}
      <dl className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
        {coverageRate !== null ? (
          <GuideFact label="Objective coverage" value={`${Math.round(coverageRate * 100)}%`} />
        ) : null}
        {totalUnits > 0 || review.covered_unit_count !== undefined ? (
          <GuideFact
            label="Learning units"
            value={`${coveredUnits.toLocaleString()}${totalUnits > 0 ? ` / ${totalUnits.toLocaleString()}` : ""}`}
          />
        ) : null}
        {review.covered_objective_ids.length ? (
          <GuideFact
            label="Objectives covered"
            value={review.covered_objective_ids.length.toLocaleString()}
          />
        ) : null}
      </dl>
      {review.uncovered_objective_ids.length ? (
        <p className="mt-3 break-words text-sm text-warning-text">
          {uncoveredObjectives.length
            ? `Objectives to revisit: ${uncoveredObjectives.join(" · ")}`
            : `${review.uncovered_objective_ids.length} objectives need review.`}
        </p>
      ) : null}
      {review.covered_objective_ids.length ? (
        <p className="mt-2 break-words text-sm text-muted-foreground">
          {review.covered_objective_ids.length.toLocaleString()} objectives covered.
        </p>
      ) : null}
      {review.uncovered_learning_unit_ids.length ? (
        <p className="mt-2 break-words text-sm text-warning-text">
          {review.uncovered_learning_unit_ids.length.toLocaleString()} learning units need coverage review.
        </p>
      ) : null}
      {review.review_notes.length ? (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          {review.review_notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      ) : null}
      <CitationList sources={review.source_refs} pageHref={pageHref} onPreviewPage={onPreviewPage} />
    </section>
  );
}

function SourceFigureView({
  figure,
  report,
  pageHref,
  onPreviewPage,
}: {
  figure: SourceFigure;
  report: LearningGuide;
  pageHref: (page: number) => string;
  onPreviewPage?: (page: number, quote?: string) => void;
}) {
  const [imageFailed, setImageFailed] = useState(false);
  const [zoomOpen, setZoomOpen] = useState(false);
  const zoomDialog = useModalDialog();
  const zoomDialogId = useId();
  const zoomTitleId = useId();
  const name = figure.name ?? figure.filename ?? figure.file_name ?? figure.figure_name ?? figure.figure_id;
  const sourceRef = figure.source_refs[0];
  const sha256 = figure.sha256 ?? figure.source_sha256 ?? figure.image_sha256;
  const pageNumber = figure.page_number ?? sourceRef?.page_number;
  const altText = figure.alt_text ?? figure.caption ?? `Source figure from page ${pageNumber ?? "unknown"}`;
  const imageUrl =
    name && sha256 && /^[a-f\d]{64}$/i.test(sha256)
      ? sourceFigureUrl(report.book_id, name, figure.extraction_run_id ?? report.extraction_run_id, sha256)
      : null;

  return (
    <figure className="min-w-0 border-t border-border pt-3">
      {imageUrl && !imageFailed ? (
        <button
          type="button"
          aria-label={`View larger figure: ${altText}`}
          aria-haspopup="dialog"
          aria-expanded={zoomOpen}
          aria-controls={zoomDialogId}
          onClick={() => setZoomOpen(true)}
          className="mx-auto block min-h-9 max-w-full rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          <Image
            src={imageUrl}
            alt={altText}
            width={640}
            height={480}
            unoptimized
            sizes="(max-width: 768px) 100vw, 50vw"
            onError={() => setImageFailed(true)}
            className="mx-auto h-auto max-h-[32rem] max-w-full object-contain"
          />
        </button>
      ) : (
        <p className="rounded-sm border border-border p-3 text-sm text-muted-foreground">
          {imageFailed
            ? "The source figure could not be loaded. Its report text and page reference remain available."
            : "The source figure image is unavailable because its integrity reference is incomplete."}
        </p>
      )}
      <figcaption className="mt-2 text-sm">
        <span>{figure.caption ?? `Figure from page ${pageNumber ?? "not specified"}`}</span>
        {pageNumber ? (
          <span>
            {" · "}
            <SourcePageReference page={pageNumber} pageHref={pageHref} onPreviewPage={onPreviewPage} />
          </span>
        ) : null}
      </figcaption>
      {figure.source_refs.length ? (
        <CitationList sources={figure.source_refs} pageHref={pageHref} onPreviewPage={onPreviewPage} />
      ) : null}
      {zoomOpen && imageUrl && !imageFailed ? (
        <dialog
          id={zoomDialogId}
          ref={zoomDialog}
          aria-labelledby={zoomTitleId}
          onCancel={(event) => {
            event.preventDefault();
            setZoomOpen(false);
          }}
          className="fixed inset-0 m-auto max-h-[94dvh] w-[min(96vw,80rem)] max-w-none overflow-auto border border-border bg-background p-0 text-foreground backdrop:bg-background/80"
        >
          <header className="sticky top-0 z-10 flex items-center gap-3 border-b border-border bg-background px-4 py-3">
            <h4 id={zoomTitleId} className="min-w-0 flex-1 truncate text-sm font-medium">
              {figure.caption ?? name ?? "Source figure"}
            </h4>
            <button
              type="button"
              onClick={() => setZoomOpen(false)}
              aria-label="Close enlarged figure"
              className="inline-flex size-9 shrink-0 items-center justify-center rounded-sm border border-border hover:bg-muted"
            >
              <X aria-hidden className="size-4" />
            </button>
          </header>
          <figure className="p-4">
            <Image
              src={imageUrl}
              alt={altText}
              width={1280}
              height={960}
              unoptimized
              sizes="96vw"
              onError={() => setImageFailed(true)}
              className="mx-auto h-auto max-h-[78dvh] max-w-full object-contain"
            />
            <figcaption className="mt-3 text-sm text-muted-foreground">
              {figure.caption ?? altText}
              {pageNumber ? ` · Book page ${pageNumber}` : ""}
            </figcaption>
          </figure>
        </dialog>
      ) : null}
    </figure>
  );
}

function StudyChapter({
  report,
  chapter,
  pageHref,
  anchor,
  onPreviewPage,
}: {
  report: LearningGuide;
  chapter: ReportSection;
  pageHref: (page: number) => string;
  anchor: string;
  onPreviewPage?: (page: number, quote?: string) => void;
}) {
  const { byLesson: visualPlacements, unplaced: unplacedVisuals } = chapterVisualPlacements(chapter);
  const chapterId = chapter.chapter_id;
  const chapterSearchSources = chapterId
    ? report.research_context.sources.filter((source) => source.chapter_ids.includes(chapterId))
    : [];
  const renderChapterVisual = (visual: ChapterVisualReference) => {
    const visualId = `${anchor}-visual-${visual.kind}-${visual.index + 1}`;
    switch (visual.kind) {
      case "diagram": {
        const diagram = chapter.diagrams[visual.index];
        return diagram ? (
          <div id={visualId} key={visualId}>
            <ReportDiagramView diagram={diagram} pageHref={pageHref} onPreviewPage={onPreviewPage} />
          </div>
        ) : null;
      }
      case "equation": {
        const equation = chapter.equations[visual.index];
        return equation ? (
          <EquationView
            key={visualId}
            equation={equation}
            pageHref={pageHref}
            onPreviewPage={onPreviewPage}
          />
        ) : null;
      }
      case "chart": {
        const chart = chapter.charts[visual.index];
        return chart ? (
          <div id={visualId} key={visualId}>
            <ReportChartView chart={chart} pageHref={pageHref} onPreviewPage={onPreviewPage} />
          </div>
        ) : null;
      }
      case "timeline": {
        const timeline = chapter.timelines[visual.index];
        return timeline ? (
          <div id={visualId} key={visualId}>
            <TimelineView timeline={timeline} pageHref={pageHref} onPreviewPage={onPreviewPage} />
          </div>
        ) : null;
      }
      case "map": {
        const map = chapter.maps[visual.index];
        return map ? (
          <div id={visualId} key={visualId}>
            <ReportMapView map={map} pageHref={pageHref} onPreviewPage={onPreviewPage} />
          </div>
        ) : null;
      }
      case "source_figure": {
        const figure = chapter.source_figures[visual.index];
        return figure ? (
          <div id={visualId} key={visualId}>
            <SourceFigureView
              figure={figure}
              report={report}
              pageHref={pageHref}
              onPreviewPage={onPreviewPage}
            />
          </div>
        ) : null;
      }
    }
  };
  return (
    <section id={anchor} aria-labelledby={`${anchor}-title`} className="space-y-5">
      <h3 id={`${anchor}-title`} className="text-lg font-semibold">
        {chapter.title}
      </h3>
      <section id={`${anchor}-overview`}>
        <h4 className="font-medium">Overview</h4>
        <Attribution value={chapter.overview_attribution} />
        <div className="mt-2">
          <Markdown text={chapter.overview} />
        </div>
        <CitationList
          sources={chapter.overview_source_refs}
          pageHref={pageHref}
          onPreviewPage={onPreviewPage}
        />
      </section>
      {chapter.learning_objectives.length ? (
        <section id={`${anchor}-objectives`}>
          <h4 className="font-medium">Learning objectives</h4>
          <ol className="mt-3 list-decimal space-y-3 pl-5">
            {chapter.learning_objectives.map((objective, objectiveIndex) => {
              const statement =
                objectiveStatement(objective) ?? learningObjectiveTitle(objective, objectiveIndex);
              const heading = learningObjectiveHeading(objective, statement);
              return (
                <li key={objective.objective_id ?? `${statement}-${objectiveIndex}`}>
                  {heading ? <h5 className="font-medium">{heading}</h5> : null}
                  <div className={`${heading ? "mt-1 " : ""}text-sm`}>
                    <Markdown text={statement} />
                  </div>
                  <CitationList
                    sources={objective.source_refs}
                    pageHref={pageHref}
                    onPreviewPage={onPreviewPage}
                  />
                </li>
              );
            })}
          </ol>
        </section>
      ) : null}
      {chapter.lessons.length ? (
        <section id={`${anchor}-lessons`}>
          <h4 className="font-medium">Key lessons</h4>
          <div className="mt-3 space-y-6">
            {chapter.lessons.map((lesson, lessonIndex) => (
              <div
                key={`${lesson.title}-${lesson.source_refs.map((source) => source.chunk_id).join("-")}`}
                className="space-y-4"
              >
                <Lesson
                  id={`${anchor}-lesson-${lessonIndex + 1}`}
                  lesson={lesson}
                  pageHref={pageHref}
                  onPreviewPage={onPreviewPage}
                  externalSources={report.research_context.sources}
                />
                {visualPlacements.get(lessonIndex)?.map(renderChapterVisual)}
              </div>
            ))}
          </div>
        </section>
      ) : null}
      {unplacedVisuals.length ? (
        <section id={`${anchor}-additional-visuals`} className="space-y-4">
          <h4 className="font-medium">Additional chapter visuals</h4>
          {unplacedVisuals.map(renderChapterVisual)}
        </section>
      ) : null}
      {chapter.external_findings.length ? (
        <section id={`${anchor}-external-context`}>
          <h4 className="font-medium">Current context for this chapter</h4>
          <p className="mt-1 text-xs text-muted-foreground">
            External sources add context and do not count as evidence for claims attributed to the book.
          </p>
          <ResearchVisualMap
            chapterTitle={chapter.title}
            findings={chapter.research_visual_findings}
            sources={report.research_context.sources}
          />
          <div className="mt-3 space-y-4">
            {chapter.external_findings.map((finding) => (
              <article key={`${finding.title}-${finding.summary}`} className="border-t border-border pt-3">
                <h5 className="font-medium">{finding.title}</h5>
                <p className="mt-1 text-sm">{finding.summary}</p>
                <p className="mt-2 text-sm text-muted-foreground">
                  {finding.relation_to_book ?? "contextualizes"}: {finding.relevance_to_book}
                </p>
                {finding.evidence_quotes.map((quote) => (
                  <blockquote
                    key={`${quote.source_id}-${quote.quote}`}
                    className="mt-2 border-l border-border pl-3 text-sm text-muted-foreground"
                  >
                    <Markdown text={`“${quote.quote}”`} />
                  </blockquote>
                ))}
                <ExternalCitationList
                  sourceIds={finding.source_ids}
                  sources={report.research_context.sources}
                />
              </article>
            ))}
          </div>
        </section>
      ) : null}
      {!chapter.external_findings.length ? (
        <ResearchVisualMap
          chapterTitle={chapter.title}
          findings={chapter.research_visual_findings}
          sources={report.research_context.sources}
        />
      ) : null}
      {chapterSearchSources.length ? (
        <section id={`${anchor}-search-results`}>
          <h4 className="font-medium">Search results to explore</h4>
          <p className="mt-1 text-xs text-muted-foreground">
            Search snippets are leads; their content has not been source-verified.
          </p>
          <ul className="mt-3 space-y-3">
            {chapterSearchSources.map((source) => (
              <li key={source.source_id} className="border-l border-border pl-3">
                <a
                  href={source.url}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="inline-flex min-h-9 items-center font-medium text-primary-text underline underline-offset-2"
                >
                  {source.title}
                </a>
                <p className="mt-1 text-sm text-muted-foreground">{source.snippet}</p>
                <ResearchSourceDetails source={source} />
                <p className="mt-1 text-xs text-muted-foreground">
                  {source.publisher ?? source.provider_id}
                  {source.published_at ? ` · Published ${source.published_at}` : ""}
                </p>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {chapter.practice_items.length ? (
        <section id={`${anchor}-practice`}>
          <h4 className="font-medium">Practice and feedback</h4>
          <ol className="mt-3 space-y-4">
            {chapter.practice_items.map((item, itemIndex) => (
              <li
                key={
                  item.practice_id ??
                  `${item.title ?? item.question ?? item.prompt ?? "practice"}-${itemIndex}`
                }
                className="border-t border-border pt-3"
              >
                <h5 className="font-medium">{item.title ?? `Practice ${itemIndex + 1}`}</h5>
                <div className="mt-2 text-sm">
                  <Markdown
                    text={
                      item.question ?? item.prompt ?? item.task ?? item.title ?? "Reflect on this chapter."
                    }
                  />
                </div>
                {item.objective_id ? (
                  <p className="mt-1 text-xs text-muted-foreground">
                    Objective: {practiceObjectiveTitle(item.objective_id, chapter.learning_objectives)}
                  </p>
                ) : null}
                {item.assessment_criteria.length ? (
                  <div className="mt-2">
                    <p className="text-xs font-medium text-muted-foreground">Check your response for</p>
                    <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-muted-foreground">
                      {item.assessment_criteria.map((criterion) => (
                        <li key={criterion}>{criterion}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                {(item.expected_answer ??
                item.expected_response ??
                item.model_answer ??
                item.correct_answer ??
                item.answer) ? (
                  <details className="mt-3 rounded-sm border border-border">
                    <summary className="flex min-h-9 cursor-pointer items-center px-3 py-1.5 text-sm font-medium">
                      Reveal model answer and feedback
                    </summary>
                    <div className="border-t border-border px-3 py-3">
                      <h6 className="text-xs font-medium text-muted-foreground">Model answer</h6>
                      <div className="mt-1 text-sm">
                        <Markdown
                          text={
                            item.expected_answer ??
                            item.expected_response ??
                            item.model_answer ??
                            item.correct_answer ??
                            item.answer ??
                            ""
                          }
                        />
                      </div>
                      {(item.feedback ?? item.explanation) ? (
                        <div className="mt-3">
                          <h6 className="text-xs font-medium text-muted-foreground">Feedback</h6>
                          <div className="mt-1 text-sm">
                            <Markdown text={item.feedback ?? item.explanation ?? ""} />
                          </div>
                        </div>
                      ) : null}
                    </div>
                  </details>
                ) : (item.feedback ?? item.explanation) ? (
                  <div className="mt-3 border-l border-border pl-3">
                    <p className="text-xs font-medium text-muted-foreground">Feedback</p>
                    <div className="mt-1 text-sm">
                      <Markdown text={item.feedback ?? item.explanation ?? ""} />
                    </div>
                  </div>
                ) : null}
                <CitationList sources={item.source_refs} pageHref={pageHref} onPreviewPage={onPreviewPage} />
              </li>
            ))}
          </ol>
        </section>
      ) : null}
      {chapter.open_questions.length ? (
        <section id={`${anchor}-questions`}>
          <h4 className="font-medium">Open questions</h4>
          <div className="mt-3 space-y-4">
            {chapter.open_questions.map((lesson, lessonIndex) => (
              <Lesson
                key={`${lesson.title}-${lesson.source_refs.map((source) => source.chunk_id).join("-")}`}
                id={`${anchor}-question-${lessonIndex + 1}`}
                lesson={lesson}
                pageHref={pageHref}
                onPreviewPage={onPreviewPage}
                externalSources={report.research_context.sources}
              />
            ))}
          </div>
        </section>
      ) : null}
      {chapter.coverage_review ? (
        <ChapterCoverageReview
          review={chapter.coverage_review}
          objectives={chapter.learning_objectives}
          pageHref={pageHref}
          anchor={anchor}
          onPreviewPage={onPreviewPage}
        />
      ) : null}
    </section>
  );
}

function VisualLibrary({
  report,
  anchor,
  pageHref,
  onPreviewPage,
}: {
  report: LearningGuide;
  anchor: string;
  pageHref: (page: number) => string;
  onPreviewPage?: (page: number, quote?: string) => void;
}) {
  const groups = visualGroups(report);
  return (
    <section id={anchor} aria-labelledby={`${anchor}-title`}>
      <h3 id={`${anchor}-title`} className="text-lg font-semibold">
        Visuals and data structures
      </h3>
      <p className="mt-1 text-sm text-muted-foreground">
        Diagrams, equations, charts, timelines, and maps, grouped by the section they explain.
      </p>
      <div className="mt-4 space-y-6">
        {groups.map((group, groupIndex) => (
          <section
            id={`${anchor}-group-${groupIndex + 1}`}
            key={group.id}
            className="space-y-4 border-t border-border pt-4"
          >
            {groups.length > 1 ? <h4 className="font-medium">{group.title}</h4> : null}
            <ResearchVisualMap
              chapterTitle={group.title}
              findings={group.research_visual_findings}
              sources={report.research_context.sources}
            />
            {group.diagrams.map((diagram, visualIndex) => (
              <div
                id={`${anchor}-diagram-${groupIndex + 1}-${visualIndex + 1}`}
                key={`diagram-${diagram.title}-${diagram.nodes.map((node) => node.node_id).join("-")}`}
              >
                <ReportDiagramView diagram={diagram} pageHref={pageHref} onPreviewPage={onPreviewPage} />
              </div>
            ))}
            {group.equations.map((equation, visualIndex) => (
              <div
                id={`${anchor}-equation-${groupIndex + 1}-${visualIndex + 1}`}
                key={`equation-${equation.title}-${equation.learning_unit_ids.join("-")}`}
              >
                <EquationView equation={equation} pageHref={pageHref} onPreviewPage={onPreviewPage} />
              </div>
            ))}
            {group.charts.map((chart, visualIndex) => (
              <div
                id={`${anchor}-chart-${groupIndex + 1}-${visualIndex + 1}`}
                key={`chart-${chart.title}-${chart.dataset.dataset_id}`}
              >
                <ReportChartView chart={chart} pageHref={pageHref} onPreviewPage={onPreviewPage} />
              </div>
            ))}
            {group.timelines.map((timeline, visualIndex) => (
              <div
                id={`${anchor}-timeline-${groupIndex + 1}-${visualIndex + 1}`}
                key={`timeline-${timeline.title}`}
              >
                <TimelineView timeline={timeline} pageHref={pageHref} onPreviewPage={onPreviewPage} />
              </div>
            ))}
            {group.maps.map((map, visualIndex) => (
              <div id={`${anchor}-map-${groupIndex + 1}-${visualIndex + 1}`} key={`map-${map.title}`}>
                <ReportMapView map={map} pageHref={pageHref} onPreviewPage={onPreviewPage} />
              </div>
            ))}
          </section>
        ))}
      </div>
    </section>
  );
}

function TimelineView({
  timeline,
  pageHref,
  onPreviewPage,
}: {
  timeline: LearningGuide["chapters"][number]["timelines"][number];
  pageHref: (page: number) => string;
  onPreviewPage?: (page: number, quote?: string) => void;
}) {
  return (
    <section aria-label={`Timeline: ${timeline.title}`} className="border-t border-border pt-4">
      <h4 className="font-medium">{timeline.title}</h4>
      <p className="mt-1 text-sm text-muted-foreground">{timeline.accessible_description}</p>
      <ol className="mt-3 space-y-4 border-l border-border pl-4">
        {timeline.events.map((event) => (
          <li key={`${event.date_or_order}-${event.label}`} className="relative">
            <h5 className="font-medium">
              <span className="tabular-nums">{event.date_or_order}</span> · {event.label}
            </h5>
            <p className="mt-1 text-sm">{event.description}</p>
            <Attribution value={event.attribution} />
            <CitationList sources={event.source_refs} pageHref={pageHref} onPreviewPage={onPreviewPage} />
          </li>
        ))}
      </ol>
    </section>
  );
}

function EquationView({
  equation,
  pageHref,
  onPreviewPage,
}: {
  equation: LearningGuide["equations"][number];
  pageHref: (page: number) => string;
  onPreviewPage?: (page: number, quote?: string) => void;
}) {
  return (
    <section className="border-t border-border pt-3">
      <h4 className="font-medium">{equation.title}</h4>
      <section
        className="mt-2 overflow-x-auto"
        // biome-ignore lint/a11y/noNoninteractiveTabindex: keyboard users need to focus a horizontally scrollable equation (WCAG 2.1.1)
        tabIndex={0}
        aria-label={`${equation.title} expression`}
      >
        <Markdown text={`$$\n${equation.latex}\n$$`} />
      </section>
      <div className="mt-2">
        <Markdown text={equation.explanation} />
      </div>
      {equation.assumptions.length ? (
        <ul className="mt-2 list-disc pl-5 text-sm text-muted-foreground">
          {equation.assumptions.map((assumption) => (
            <li key={assumption}>{assumption}</li>
          ))}
        </ul>
      ) : null}
      <Attribution value={equation.attribution} />
      {equation.evidence.length ? (
        <ul className="mt-2 space-y-1 text-xs text-muted-foreground">
          {equation.evidence.map((item) => (
            <li key={`${item.page_number}-${item.quote}`}>
              “{item.quote}” —{" "}
              <SourcePageReference
                page={item.page_number}
                quote={item.quote}
                pageHref={pageHref}
                onPreviewPage={onPreviewPage}
              />
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

function StudyTag({ children, tone }: { children: ReactNode; tone?: "warning" }) {
  return (
    <li
      className={`rounded-sm border border-border px-2 py-0.5 text-xs ${tone === "warning" ? "text-warning-text" : "text-muted-foreground"}`}
    >
      {children}
    </li>
  );
}
