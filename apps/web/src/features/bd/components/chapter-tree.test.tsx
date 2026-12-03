import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ChapterTree } from "./chapter-tree";

describe("ChapterTree outline quality", () => {
  it("explains when a long book outline collapsed to a single chapter boundary", () => {
    render(
      <ChapterTree
        tree={[]}
        activePage={1}
        unitLabel="page"
        isExtracted={() => true}
        onOpenPage={() => undefined}
        outlineProvenance={{
          source: "pdf_bookmarks",
          selected_source: "pdf_bookmarks",
          status: "collapsed",
          source_entry_count: 1,
          mapped_entry_count: 1,
          distinct_page_boundaries: 1,
          reader_unit_count: 80,
          chapter_count: 1,
          issues: ["outline_collapsed_to_one_or_fewer_chapters"],
          fallback_reason: null,
        }}
      />,
    );

    expect(screen.getByRole("status")).toHaveTextContent(
      "The PDF bookmark outline has 1 distinct chapter start page across 80 reader units",
    );
    expect(screen.getByRole("status")).toHaveTextContent("only when headings on source pages support it");
  });

  it("does not warn when the extracted outline is usable", () => {
    render(
      <ChapterTree
        tree={[]}
        activePage={1}
        unitLabel="page"
        isExtracted={() => true}
        onOpenPage={() => undefined}
        outlineProvenance={{
          source: "epub3_nav",
          selected_source: "epub3_nav",
          status: "usable",
          source_entry_count: 12,
          mapped_entry_count: 12,
          distinct_page_boundaries: 12,
          reader_unit_count: 24,
          chapter_count: 12,
          issues: [],
          fallback_reason: null,
        }}
      />,
    );

    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });
});
