import { activeChapterIndex, activeEntryIndex, type ChapterNode } from "../domain/outline";
import type { OutlineProvenance } from "../entities";

const OUTLINE_SOURCE_LABELS: Record<string, string> = {
  pdf_bookmarks: "PDF bookmark outline",
  epub3_nav: "EPUB table of contents",
  epub2_ncx: "EPUB navigation map",
  docling_headings: "extracted page headings",
  missing: "source outline",
};

function outlineNotice(provenance: OutlineProvenance): string | null {
  const source = OUTLINE_SOURCE_LABELS[provenance.source] ?? "source outline";
  const selected = OUTLINE_SOURCE_LABELS[provenance.selected_source] ?? "extracted headings";
  if (
    provenance.selected_source === "docling_headings" &&
    provenance.source !== "docling_headings" &&
    provenance.fallback_reason
  ) {
    return `Using ${selected} because the ${source} did not provide enough reliable chapter boundaries.`;
  }
  if (provenance.status === "collapsed" || provenance.status === "sparse") {
    const units = provenance.reader_unit_count;
    const boundary = provenance.distinct_page_boundaries === 1 ? "chapter start page" : "chapter start pages";
    return `The ${source} has ${provenance.distinct_page_boundaries} distinct ${boundary} across ${units} ${units === 1 ? "reader unit" : "reader units"}. Distill will use a different structure only when headings on source pages support it.`;
  }
  if (provenance.status === "partial") {
    return `Some entries from the ${source} could not be matched to extracted headings (${provenance.mapped_entry_count} of ${provenance.source_entry_count} matched). Review the chapter boundaries as you read.`;
  }
  if (provenance.status === "unusable") {
    return `The ${source} has chapter entries out of page order. Review its chapter boundaries as you read.`;
  }
  if (provenance.status === "unmapped") {
    return `The ${source} could not be matched to extracted headings. Distill will rely on headings found on source pages if it needs to recover chapter boundaries.`;
  }
  if (provenance.status === "missing") {
    return "No source outline was found. Any recovered chapter boundaries must come from headings on source pages.";
  }
  return null;
}

/** The chapters with their outline entries, from the `started` event. The chapter being read is marked (and says so
 * to a screen reader); an entry can be opened once its page has been extracted. */
export function ChapterTree({
  tree,
  activePage,
  unitLabel,
  isExtracted,
  onOpenPage,
  pageLabels,
  outlineProvenance,
  heading = "Chapters",
  emptyMessage = "This book has no outline.",
}: {
  tree: readonly ChapterNode[];
  activePage: number | null;
  unitLabel: "page" | "section";
  isExtracted: (page: number) => boolean;
  onOpenPage: (page: number) => void;
  pageLabels?: ReadonlyMap<number, number>;
  outlineProvenance?: OutlineProvenance | null;
  heading?: string;
  emptyMessage?: string;
}) {
  const activeChapter = activeChapterIndex(tree, activePage);
  const notice = outlineProvenance ? outlineNotice(outlineProvenance) : null;
  return (
    <section aria-labelledby="chapters-title">
      <h3 id="chapters-title" className="mono-label">
        {heading}
      </h3>
      {notice ? (
        <p
          role="status"
          aria-live="polite"
          className="mt-2 rounded border border-border bg-muted/40 px-2 py-1.5 text-xs text-muted-foreground"
        >
          {notice}
        </p>
      ) : null}
      {tree.length === 0 ? (
        <p className="mt-2 text-sm text-muted-foreground">{emptyMessage}</p>
      ) : (
        <ol className="mt-2 max-h-64 overflow-auto">
          {tree.map((chapter, index) => {
            const current = index === activeChapter;
            const activeEntry = current ? activeEntryIndex(chapter, activePage) : -1;
            return (
              <li key={`${chapter.firstPage}-${chapter.title}`} className="mb-1">
                <button
                  type="button"
                  disabled={!isExtracted(chapter.firstPage)}
                  aria-current={current ? "true" : undefined}
                  onClick={() => onOpenPage(chapter.firstPage)}
                  className={`flex min-h-9 w-full items-baseline gap-2 border-l-2 px-2 text-left text-sm disabled:text-muted-foreground ${
                    current ? "border-primary bg-muted font-medium" : "border-transparent hover:bg-muted"
                  }`}
                >
                  <span className="min-w-0 flex-1 truncate">{chapter.title}</span>{" "}
                  <span className="tabular shrink-0 text-xs text-muted-foreground">
                    {unitLabel === "page"
                      ? `p. ${pageLabels?.get(chapter.firstPage) ?? chapter.firstPage}`
                      : `Section ${chapter.firstPage}`}
                  </span>
                </button>
                {chapter.entries.length > 0 ? (
                  <ul>
                    {chapter.entries.map((entry, entryIndex) => (
                      <li key={`${entry.page}-${entry.level}-${entry.title}`}>
                        <button
                          type="button"
                          disabled={!isExtracted(entry.page)}
                          aria-current={entryIndex === activeEntry ? "location" : undefined}
                          onClick={() => onOpenPage(entry.page)}
                          style={{ paddingInlineStart: `${0.5 + Math.max(entry.level - 1, 0) * 0.75}rem` }}
                          className={`flex min-h-9 w-full items-baseline gap-2 pr-2 text-left text-xs disabled:text-muted-foreground ${
                            entryIndex === activeEntry
                              ? "font-medium text-foreground"
                              : "text-muted-foreground hover:text-foreground"
                          }`}
                        >
                          <span className="min-w-0 flex-1 truncate">{entry.title}</span>{" "}
                          <span className="tabular shrink-0">
                            {unitLabel === "page"
                              ? `p. ${pageLabels?.get(entry.page) ?? entry.page}`
                              : `Section ${entry.page}`}
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : null}
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
