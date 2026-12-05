import type { BookRow } from "@/shared/api";

import { MAX_UPLOAD_BYTES, MAX_UPLOAD_LABEL } from "../params";

export type BookStatus = "ready" | "queued" | "extracting" | "done" | "failed" | "cancelled" | "unknown";
export type BookUnits = { singular: "page"; plural: "pages" };
export type BookFormat = "PDF" | "Unknown";

const PDF_UNITS: BookUnits = { singular: "page", plural: "pages" };

export function bookUnits(): BookUnits {
  return PDF_UNITS;
}

export function bookFormat(filename: string): BookFormat {
  if (/\.pdf$/i.test(filename)) return "PDF";
  return "Unknown";
}

/** The server's manifest status (`queued|extracting|done|failed|cancelled`) and its run progress status
 * (`queued|running|…`) folded into one vocabulary. Anything unrecognised is shown as such, never as a guess. */
export function toBookStatus(raw: string | null | undefined): BookStatus {
  switch (raw) {
    case "queued":
    case "ready":
    case "done":
    case "failed":
    case "cancelled":
    case "extracting":
      return raw;
    case "running":
    case "cancelling":
      return "extracting";
    default:
      return "unknown";
  }
}

export const STATUS_LABEL: Record<BookStatus, string> = {
  ready: "ready",
  queued: "queued",
  extracting: "extracting",
  done: "done",
  failed: "failed",
  cancelled: "cancelled",
  unknown: "unknown",
};

/** A run is in flight (or about to be): there is something to follow and to cancel. */
export function isLive(status: BookStatus): boolean {
  return status === "queued" || status === "extracting";
}

/** The library, newest upload first. */
export function newestFirst(rows: readonly BookRow[]): BookRow[] {
  return [...rows].sort((a, b) => b.created_at - a.created_at);
}

export function libraryHasLiveBook(rows: readonly BookRow[] | undefined): boolean {
  return rows?.some((row) => isLive(toBookStatus(row.status))) ?? false;
}

export function fmtBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value < 10 ? 1 : 0)} ${units[unit]}`;
}

/** Why a file cannot be sent, or null. The server checks the content too; this only saves a round trip. */
export function bookFileProblem(file: { name: string; size: number; type: string }): string | null {
  const isPdf = /\.pdf$/i.test(file.name) || file.type === "application/pdf";
  if (!isPdf) return "Only PDF files can be uploaded.";
  if (file.size === 0) return "That file is empty.";
  if (file.size > MAX_UPLOAD_BYTES) return `That file is over ${MAX_UPLOAD_LABEL} (${fmtBytes(file.size)}).`;
  return null;
}

/** 0–100, or null when the total is not known yet. */
export function percent(done: number, total: number): number | null {
  if (total <= 0) return null;
  return Math.max(0, Math.min(100, Math.round((done / total) * 100)));
}
