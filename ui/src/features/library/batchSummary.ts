import type { ClusterApprovalResult } from "@/types/clusters";

const SKIP_REASONS: Record<string, string> = {
  "species-mismatch": "a different species",
  "not-an-animal": "marked as not a dog or cat",
  unchanged: "already set",
  "not-found": "no longer available",
};

function photos(count: number): string {
  return count === 1 ? "1 photo" : `${count} photos`;
}

/** One sentence on what a batch tag changed, and one on what it left alone and why. */
export function describeBatchResult(result: ClusterApprovalResult): string {
  const outcome = `Set ${photos(result.applied)} to ${result.identity ?? "Unknown"}.`;

  if (result.skipped === 0) {
    return outcome;
  }

  const counts = new Map<string, number>();
  for (const { reason } of result.skips) {
    const label = SKIP_REASONS[reason] ?? reason;
    counts.set(label, (counts.get(label) ?? 0) + 1);
  }

  const reasons = [...counts].map(([label, count]) => `${count} ${label}`).join(", ");
  return `${outcome} Skipped ${photos(result.skipped)}: ${reasons}.`;
}
