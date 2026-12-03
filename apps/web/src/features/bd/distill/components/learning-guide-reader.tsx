"use client";

import {
  ChevronLeft,
  ChevronRight,
  Maximize2,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Search,
  TriangleAlert,
} from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { type RefObject, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { flushSync } from "react-dom";
import { useScrollSpy } from "@/shared/lib/use-scroll-spy";
import { ActionButton } from "../../components/action-button";
import { BookReadingMode } from "../../components/book-reading-mode";
import { BookReadingProgress } from "../../components/book-reading-progress";
import { PageOutline } from "../../components/page-outline";
import { useReaderLayout } from "../../hooks/use-reader-layout";
import { SideSheet } from "../../rag/components/side-sheet";
import type { LearningGuide } from "../entities";
import { STUDY_LAST_SECTION_STORAGE_PREFIX, STUDY_SECTION_PARAM } from "../params";
import { StudyPageArticle } from "./learning-guide-page";
import type { GuideQuality, StudyPage } from "./learning-guide-reader-domain";
import {
  createStudyPages,
  needsReview,
  pageOutline,
  studyPageSearchText,
} from "./learning-guide-reader-domain";
import { SourcePagePreview } from "./source-page-preview";

const COLUMNS = {
  both: "lg:grid-cols-[16rem_minmax(0,1fr)_14rem]",
  contentsOnly: "lg:grid-cols-[16rem_minmax(0,1fr)]",
  outlineOnly: "lg:grid-cols-[minmax(0,1fr)_14rem]",
  neither: "lg:grid-cols-[minmax(0,1fr)]",
} as const;
const STICKY_COLUMN =
  "lg:sticky lg:top-[calc(var(--chrome-top)+1.5rem)] lg:max-h-[calc(100dvh-var(--chrome-top)-2.5rem)] lg:self-start lg:overflow-y-auto";
const EMPTY_STUDY_PAGE: StudyPage = {
  id: "guide-overview",
  title: "Guide overview",
  group: "Guide",
  kind: "overview",
};

function subscribeToStudySectionStorage(onChange: () => void) {
  window.addEventListener("storage", onChange);
  return () => window.removeEventListener("storage", onChange);
}

function storedStudySection(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function noStoredStudySection(): null {
  return null;
}

/** Reads Distill's report as a section-by-section book, keeping its source citations connected to BD Pages. */
export function LearningGuideReader({ report, quality }: { report: LearningGuide; quality: GuideQuality }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const pages = useMemo(() => createStudyPages(report), [report]);
  const requestedSection = searchParams.get(STUDY_SECTION_PARAM);
  const urlSection = pages.some((candidate) => candidate.id === requestedSection) ? requestedSection : null;
  const storageKey = `${STUDY_LAST_SECTION_STORAGE_PREFIX}${report.book_id}:${report.distill_run_id}`;
  const rememberedSection = useSyncExternalStore(
    subscribeToStudySectionStorage,
    () => storedStudySection(storageKey),
    noStoredStudySection,
  );
  const [sectionSelection, setSectionSelection] = useState<{
    runId: string;
    sectionId: string;
  } | null>(null);
  const rememberedPage = pages.some((candidate) => candidate.id === rememberedSection)
    ? rememberedSection
    : null;
  const currentId =
    sectionSelection?.runId === report.distill_run_id
      ? sectionSelection.sectionId
      : (rememberedPage ?? pages[0]?.id ?? "guide-overview");
  const [search, setSearch] = useState("");
  const [reading, setReading] = useState<{ startId: string | null } | null>(null);
  const [mobileContentsOpen, setMobileContentsOpen] = useState(false);
  const [sourcePreview, setSourcePreview] = useState<{ page: number; quote: string | null } | null>(null);
  const searchInput = useRef<HTMLInputElement | null>(null);
  const mobileSearchInput = useRef<HTMLInputElement | null>(null);
  const { layout, update: updateLayout } = useReaderLayout();
  const updateLayoutRef = useRef(updateLayout);
  updateLayoutRef.current = updateLayout;

  useEffect(() => {
    const nextSection =
      requestedSection === null ? rememberedPage : urlSection === null ? null : requestedSection;
    if (nextSection === requestedSection) return;
    const next = new URLSearchParams(searchParams.toString());
    if (nextSection) next.set(STUDY_SECTION_PARAM, nextSection);
    else next.delete(STUDY_SECTION_PARAM);
    const query = next.toString();
    router.replace(query ? `/bd/study?${query}` : "/bd/study", { scroll: false });
  }, [rememberedPage, requestedSection, router, searchParams, urlSection]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (reading) {
          updateLayoutRef.current({ readingContents: true });
          window.requestAnimationFrame(() => searchInput.current?.focus());
        } else if (window.innerWidth < 1024) {
          setMobileContentsOpen(true);
          window.setTimeout(() => mobileSearchInput.current?.focus(), 0);
        } else {
          updateLayoutRef.current({ contents: true });
          window.requestAnimationFrame(() => searchInput.current?.focus());
        }
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [reading]);

  const activePageId = urlSection ?? currentId;
  const currentIndex = Math.max(
    0,
    pages.findIndex((page) => page.id === activePageId),
  );
  const page = pages[currentIndex] ?? EMPTY_STUDY_PAGE;

  const outline = useMemo(() => pageOutline(page, report), [page, report]);
  const outlineIds = useMemo(() => outline.map((entry) => entry.id), [outline]);
  const activeHeading = useScrollSpy(outlineIds, `${page.id}:${reading !== null}`);
  const hasOutline = outline.length >= 2;
  const showOutline = layout.outline && hasOutline;
  const columns = layout.contents
    ? showOutline
      ? COLUMNS.both
      : COLUMNS.contentsOnly
    : showOutline
      ? COLUMNS.outlineOnly
      : COLUMNS.neither;
  const position = `${currentIndex + 1} / ${pages.length}`;
  const previousPage = currentIndex > 0 ? currentIndex : null;
  const nextPage = currentIndex < pages.length - 1 ? currentIndex + 2 : null;
  const reviewPages = pages.flatMap((candidate, index) => (needsReview(candidate, report) ? [index] : []));
  const nextReviewIndex =
    reviewPages.find((index) => index > currentIndex) ??
    (needsReview(page, report) ? null : (reviewPages[0] ?? null));
  const searchIndex = useMemo(
    () =>
      pages.map((studyPage, index) => ({
        page: studyPage,
        index,
        text: studyPageSearchText(studyPage, report),
      })),
    [pages, report],
  );
  const searchResults = useMemo(() => {
    const terms = search.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
    if (!terms.length) return searchIndex.map(({ page, index }) => ({ page, index, snippet: "" }));
    return searchIndex.flatMap(({ page: studyPage, index, text }) => {
      const normalized = text.toLocaleLowerCase();
      if (!terms.every((term) => normalized.includes(term))) return [];
      return [{ page: studyPage, index, snippet: studySearchSnippet(text, terms[0] ?? "") }];
    });
  }, [search, searchIndex]);
  const navigation = (
    <StudyContents
      pages={pages}
      currentId={page.id}
      search={search}
      searchInput={searchInput}
      searchInputId="study-section-search"
      results={searchResults}
      onSearch={setSearch}
      onChoose={choosePage}
    />
  );
  const mobileNavigation = (
    <StudyContents
      pages={pages}
      currentId={page.id}
      search={search}
      searchInput={mobileSearchInput}
      searchInputId="study-section-search-mobile"
      results={searchResults}
      onSearch={setSearch}
      onChoose={(index) => {
        choosePage(index);
        setMobileContentsOpen(false);
      }}
    />
  );
  const outlineView = hasOutline ? <PageOutline entries={outline} activeId={activeHeading} /> : null;
  const toolbar = (
    <div className="flex shrink-0 flex-wrap items-center justify-end gap-1">
      <ActionButton
        iconOnly
        aria-label="Previous Study section"
        title="Previous Study section"
        disabled={previousPage === null}
        onClick={() => previousPage !== null && choosePage(previousPage - 1)}
      >
        <ChevronLeft aria-hidden />
      </ActionButton>
      <ActionButton
        iconOnly
        aria-label="Next Study section"
        title="Next Study section"
        disabled={nextPage === null}
        onClick={() => nextPage !== null && choosePage(nextPage - 1)}
      >
        <ChevronRight aria-hidden />
      </ActionButton>
      {reviewPages.length > 0 ? (
        <ActionButton
          aria-label="Next section that needs review"
          title="Jump to the next section that needs review"
          disabled={nextReviewIndex === null}
          onClick={() => nextReviewIndex !== null && choosePage(nextReviewIndex)}
        >
          <TriangleAlert aria-hidden />
          <span className="hidden sm:inline">Next to review</span>
        </ActionButton>
      ) : null}
      <ActionButton
        className="lg:hidden"
        aria-haspopup="dialog"
        aria-expanded={mobileContentsOpen}
        onClick={() => setMobileContentsOpen(true)}
      >
        <PanelLeftOpen aria-hidden />
        Contents
      </ActionButton>
      {!layout.contents ? (
        <ActionButton
          iconOnly
          className="hidden lg:inline-flex"
          aria-label="Search Study contents"
          title="Search Study contents"
          onClick={() => {
            updateLayout({ contents: true });
            window.requestAnimationFrame(() => searchInput.current?.focus());
          }}
        >
          <Search aria-hidden />
        </ActionButton>
      ) : null}
      <ActionButton
        iconOnly
        className="hidden lg:inline-flex"
        aria-expanded={layout.contents}
        aria-label={layout.contents ? "Hide contents" : "Show contents"}
        title={layout.contents ? "Hide contents" : "Show contents"}
        onClick={() => updateLayout({ contents: !layout.contents })}
      >
        {layout.contents ? <PanelLeftClose aria-hidden /> : <PanelLeftOpen aria-hidden />}
      </ActionButton>
      {hasOutline ? (
        <ActionButton
          iconOnly
          className="hidden lg:inline-flex"
          aria-expanded={layout.outline}
          aria-label={layout.outline ? "Hide outline" : "Show outline"}
          title={layout.outline ? "Hide outline" : "Show outline"}
          onClick={() => updateLayout({ outline: !layout.outline })}
        >
          {layout.outline ? <PanelRightClose aria-hidden /> : <PanelRightOpen aria-hidden />}
        </ActionButton>
      ) : null}
      <ActionButton
        aria-haspopup="dialog"
        title="Read this Study section on the whole screen"
        onClick={() => setReading({ startId: activeHeading })}
      >
        <Maximize2 aria-hidden />
        Reading mode
      </ActionButton>
    </div>
  );

  function choosePage(index: number) {
    const target = pages[index];
    if (!target) return;
    setSectionSelection({ runId: report.distill_run_id, sectionId: target.id });
    try {
      window.localStorage.setItem(storageKey, target.id);
    } catch {
      // The shareable section URL still preserves this choice if storage is unavailable.
    }
    const next = new URLSearchParams(searchParams.toString());
    next.set(STUDY_SECTION_PARAM, target.id);
    router.push(`/bd/study?${next.toString()}`, { scroll: false });
  }

  function exitReading() {
    flushSync(() => setReading(null));
    if (activeHeading) document.getElementById(activeHeading)?.scrollIntoView?.({ block: "start" });
  }

  return (
    <section aria-label="Learning Guide reader" className="flex min-h-0 min-w-0 flex-1 flex-col">
      <BookReadingProgress />
      {reading ? (
        <BookReadingMode
          title={`Learning Guide · ${report.title}`}
          position={position}
          positionKey={`study:${page.id}`}
          hasPrevious={previousPage !== null}
          hasNext={nextPage !== null}
          navigation={navigation}
          outline={outlineView}
          layout={layout}
          onLayout={updateLayout}
          startId={reading.startId}
          onPrevious={() => previousPage !== null && choosePage(previousPage - 1)}
          onNext={() => nextPage !== null && choosePage(nextPage - 1)}
          onSearch={() => {
            updateLayout({ readingContents: true });
            window.requestAnimationFrame(() => searchInput.current?.focus());
          }}
          onExit={exitReading}
        >
          <StudyPageArticle
            report={report}
            quality={quality}
            page={page}
            index={currentIndex}
            total={pages.length}
            onPreviewPage={(sourcePage, quote) =>
              setSourcePreview({ page: sourcePage, quote: quote ?? null })
            }
          />
        </BookReadingMode>
      ) : (
        <div
          className={`flex min-h-0 min-w-0 flex-1 flex-col gap-4 lg:grid lg:grid-rows-[minmax(0,1fr)] ${columns}`}
        >
          {layout.contents ? (
            <aside className={`hidden min-w-0 flex-col gap-3 lg:flex ${STICKY_COLUMN}`}>{navigation}</aside>
          ) : null}
          {mobileContentsOpen ? (
            <SideSheet
              title="Learning Guide contents"
              subtitle="Search the guide and jump to a section."
              closeLabel="Close Learning Guide contents"
              side="left"
              onClose={() => setMobileContentsOpen(false)}
            >
              {mobileNavigation}
            </SideSheet>
          ) : null}
          <StudyPageArticle
            report={report}
            quality={quality}
            page={page}
            index={currentIndex}
            total={pages.length}
            scrollable
            toolbar={toolbar}
            onPreviewPage={(sourcePage, quote) =>
              setSourcePreview({ page: sourcePage, quote: quote ?? null })
            }
          />
          {showOutline ? (
            <div className="hidden lg:block">
              <div className={STICKY_COLUMN}>{outlineView}</div>
            </div>
          ) : null}
        </div>
      )}
      <SourcePagePreview
        bookId={report.book_id}
        ingestionAiRunId={report.ingestion_ai_run_id}
        page={sourcePreview?.page ?? null}
        quote={sourcePreview?.quote ?? null}
        onClose={() => setSourcePreview(null)}
      />
    </section>
  );
}

function StudyContents({
  pages,
  currentId,
  search,
  searchInput,
  searchInputId,
  results,
  onSearch,
  onChoose,
}: {
  pages: readonly StudyPage[];
  currentId: string;
  search: string;
  searchInput: RefObject<HTMLInputElement | null>;
  searchInputId: string;
  results: readonly { page: StudyPage; index: number; snippet: string }[];
  onSearch: (value: string) => void;
  onChoose: (index: number) => void;
}) {
  const groups = useMemo(() => {
    return [...new Set(results.map(({ page }) => page.group))].map((group) => ({
      group,
      pages: results.filter((entry) => entry.page.group === group),
    }));
  }, [results]);

  return (
    <section className="rounded-md border border-border bg-card p-3" aria-label="Learning Guide contents">
      <div className="flex items-center justify-between gap-2">
        <h3 className="mono-label">Guide contents · {pages.length} sections</h3>
        <span role="status" aria-live="polite" className="tabular text-xs text-muted-foreground">
          {results.length} shown
        </span>
      </div>
      <label htmlFor={searchInputId} className="mt-2 block text-xs font-medium text-muted-foreground">
        Search the Learning Guide
      </label>
      <input
        ref={searchInput}
        id={searchInputId}
        type="search"
        aria-label="Search Learning Guide sections and content"
        placeholder="Search lessons, chapters, and evidence"
        value={search}
        onChange={(event) => onSearch(event.currentTarget.value)}
        className="mt-1 h-9 w-full min-w-0 rounded-sm border border-border bg-background px-2 text-sm"
      />
      <nav aria-label="Learning Guide sections" className="mt-3 max-h-[min(65dvh,48rem)] overflow-auto">
        {groups.length === 0 ? (
          <p role="status" className="py-3 text-sm text-muted-foreground">
            No Study sections match that search.
          </p>
        ) : (
          groups.map(({ group, pages: groupPages }) => (
            <section key={group} className="mb-3 last:mb-0">
              <h4 className="mb-1 px-2 text-xs font-medium text-muted-foreground">{group}</h4>
              <ol>
                {groupPages.map(({ page, index, snippet }) => (
                  <li key={page.id}>
                    <button
                      type="button"
                      aria-current={page.id === currentId ? "page" : undefined}
                      onClick={() => onChoose(index)}
                      className={`flex min-h-10 w-full items-center gap-2 border-l-2 px-2 text-left text-sm ${
                        page.id === currentId
                          ? "border-primary bg-muted font-medium text-foreground"
                          : "border-transparent text-muted-foreground hover:bg-muted hover:text-foreground"
                      }`}
                    >
                      <span className="min-w-0 flex-1 truncate" title={page.title}>
                        {page.title}
                      </span>
                      <span className="tabular shrink-0 text-xs">{index + 1}</span>
                    </button>
                    {search.trim() && snippet ? (
                      <p className="px-3 pb-2 text-xs leading-relaxed text-muted-foreground">{snippet}</p>
                    ) : null}
                  </li>
                ))}
              </ol>
            </section>
          ))
        )}
      </nav>
    </section>
  );
}

function studySearchSnippet(text: string, term: string): string {
  const index = text.toLocaleLowerCase().indexOf(term);
  if (index < 0) return text.slice(0, 180);
  const start = Math.max(0, index - 70);
  const end = Math.min(text.length, index + term.length + 110);
  return `${start > 0 ? "…" : ""}${text.slice(start, end).trim()}${end < text.length ? "…" : ""}`;
}
