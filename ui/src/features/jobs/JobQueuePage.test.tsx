import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import { JobQueuePage } from "./JobQueuePage";
import * as api from "@/lib/api";
import type { PipelineJob } from "@/types/jobs";
import type { Diagnostics } from "@/types/diagnostics";

vi.mock("@/lib/api", () => ({
  getJobs: vi.fn(),
  getDiagnostics: vi.fn(),
  clearJobHistory: vi.fn(),
  cancelJob: vi.fn(),
}));

function buildJob(overrides: Partial<PipelineJob> = {}): PipelineJob {
  return {
    id: 1,
    operation: "scan",
    status: "completed",
    progress_current: 10,
    progress_total: 10,
    progress_message: null,
    error_message: null,
    cancel_requested: false,
    created_at: "2026-01-01T00:00:00Z",
    started_at: "2026-01-01T00:00:00Z",
    completed_at: "2026-01-01T00:01:00Z",
    ...overrides,
  };
}

function buildDiagnostics(overrides: Partial<Diagnostics> = {}): Diagnostics {
  return {
    db: { healthy: true },
    scheduler: null,
    jobs: {
      counts: {},
      stuck_threshold_seconds: 300,
      stuck: [],
      recent_failures: [],
    },
    backup: { last_backup_at: null, backup_count: 0, has_backup: false },
    derived_data: {
      healthy: true,
      missing_downloads: 0,
      missing_crops: 0,
      missing_embedding_sources: 0,
      total_missing: 0,
      reviewed_at_risk: 0,
      orphaned_examples: 0,
    },
    stale_detections: { healthy: true, flagged: 0, reviewed_at_risk: 0 },
    ...overrides,
  };
}

describe("JobQueuePage", () => {
  beforeEach(() => {
    vi.mocked(api.getDiagnostics).mockRejectedValue(new Error("unavailable"));
  });

  it("shows a loading indicator during the initial load and hides it once jobs arrive", async () => {
    let resolveJobs: (jobs: PipelineJob[]) => void = () => {};
    vi.mocked(api.getJobs).mockReturnValue(
      new Promise<PipelineJob[]>((resolve) => {
        resolveJobs = resolve;
      }),
    );

    render(<JobQueuePage />);

    expect(screen.getByText("Loading job queue…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Refreshing…" })).toBeInTheDocument();
    expect(screen.queryByText("No running jobs.")).not.toBeInTheDocument();

    resolveJobs([buildJob()]);

    await waitFor(() => expect(screen.getByText("Job queue loaded")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Refresh" })).toBeInTheDocument();
  });

  it("shows job times in the viewer's local time", async () => {
    const createdAt = "2026-01-01T12:00:00Z";
    vi.mocked(api.getJobs).mockResolvedValue([
      buildJob({ created_at: createdAt, started_at: null, completed_at: null }),
    ]);

    render(<JobQueuePage />);

    const localCreated = new Date(createdAt).toLocaleString();
    expect(
      await screen.findByText(`Created: ${localCreated} | Started: - | Completed: -`),
    ).toBeInTheDocument();
  });

  it("labels a full-sync run", async () => {
    vi.mocked(api.getJobs).mockResolvedValue([
      buildJob({ id: 3, operation: "full_pipeline", full_scan: true }),
      buildJob({ id: 4, operation: "full_pipeline" }),
    ]);

    render(<JobQueuePage />);

    expect(await screen.findByText("#3 Full Pipeline · full sync")).toBeInTheDocument();
    expect(screen.getByText("#4 Full Pipeline")).toBeInTheDocument();
  });

  it("places Clear list in the page header, left of Refresh", async () => {
    vi.mocked(api.getJobs).mockResolvedValue([buildJob()]);

    render(<JobQueuePage />);

    const clearButton = await screen.findByRole("button", { name: "Clear list" });
    const refreshButton = screen.getByRole("button", { name: /Refresh/ });

    expect(clearButton.closest("header")).not.toBeNull();
    expect(
      clearButton.compareDocumentPosition(refreshButton) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("offers Cancel on a running Reclassify and calls the cancel endpoint", async () => {
    vi.mocked(api.getJobs).mockResolvedValue([
      buildJob({ id: 7, operation: "reclassify", status: "running", completed_at: null }),
    ]);
    vi.mocked(api.cancelJob).mockResolvedValue(
      buildJob({ id: 7, operation: "reclassify", status: "running", cancel_requested: true }),
    );

    render(<JobQueuePage />);

    fireEvent.click(await screen.findByRole("button", { name: "Cancel job #7" }));

    await waitFor(() => expect(api.cancelJob).toHaveBeenCalledWith(7));
  });

  it("does not offer Cancel on a running job that cannot be canceled mid-run", async () => {
    vi.mocked(api.getJobs).mockResolvedValue([
      buildJob({ id: 8, operation: "sync", status: "running", completed_at: null }),
    ]);

    render(<JobQueuePage />);

    await screen.findByText(/sync/i);
    expect(screen.queryByRole("button", { name: "Cancel job #8" })).not.toBeInTheDocument();
  });

  it("asks for confirmation before clearing job history", async () => {
    vi.mocked(api.getJobs).mockResolvedValue([buildJob()]);

    render(<JobQueuePage />);

    const clearButton = await screen.findByRole("button", { name: "Clear list" });
    fireEvent.click(clearButton);

    expect(screen.getByRole("button", { name: "Yes, clear list" })).toBeInTheDocument();
    expect(api.clearJobHistory).not.toHaveBeenCalled();
  });

  it("cancels back to the plain button without clearing", async () => {
    vi.mocked(api.getJobs).mockResolvedValue([buildJob()]);

    render(<JobQueuePage />);

    fireEvent.click(await screen.findByRole("button", { name: "Clear list" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    expect(screen.getByRole("button", { name: "Clear list" })).toBeInTheDocument();
    expect(api.clearJobHistory).not.toHaveBeenCalled();
  });

  it("clears job history once confirmed", async () => {
    vi.mocked(api.getJobs).mockResolvedValue([buildJob()]);
    vi.mocked(api.clearJobHistory).mockResolvedValue({ cleared: 1 });

    render(<JobQueuePage />);

    fireEvent.click(await screen.findByRole("button", { name: "Clear list" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, clear list" }));

    await waitFor(() => expect(api.clearJobHistory).toHaveBeenCalled());
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Clear list" })).toBeInTheDocument(),
    );
  });

  it("renders a URL in a job's error_message as a clickable link", async () => {
    vi.mocked(api.getJobs).mockResolvedValue([
      buildJob({
        status: "failed",
        error_message:
          "No permission. See https://github.com/bradreimer/immich-dog-tagger/docs/immich-api-key-permissions.md for details.",
      }),
    ]);

    render(<JobQueuePage />);

    const link = await screen.findByRole("link", {
      name: "https://github.com/bradreimer/immich-dog-tagger/docs/immich-api-key-permissions.md",
    });
    expect(link).toHaveAttribute(
      "href",
      "https://github.com/bradreimer/immich-dog-tagger/docs/immich-api-key-permissions.md",
    );
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noreferrer");
    expect(screen.getByText(/No permission\. See/)).toBeInTheDocument();
  });

  it("renders a job's error_message unchanged when it has no URL", async () => {
    vi.mocked(api.getJobs).mockResolvedValue([
      buildJob({ status: "failed", error_message: "Something went wrong." }),
    ]);

    render(<JobQueuePage />);

    expect(await screen.findByText("Error: Something went wrong.")).toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("renders a URL in the Recent Failures card as a clickable link", async () => {
    vi.mocked(api.getJobs).mockResolvedValue([]);
    vi.mocked(api.getDiagnostics).mockResolvedValue(
      buildDiagnostics({
        jobs: {
          counts: {},
          stuck_threshold_seconds: 300,
          stuck: [],
          recent_failures: [
            {
              id: 5,
              operation: "sync",
              error_message: "Failed. See https://example.com/docs for help.",
              completed_at: "2026-01-01T00:00:00Z",
            },
          ],
        },
      }),
    );

    render(<JobQueuePage />);

    const link = await screen.findByRole("link", { name: "https://example.com/docs" });
    expect(link).toHaveAttribute("href", "https://example.com/docs");
  });
});
