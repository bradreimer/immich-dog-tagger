import { useCallback, useEffect, useMemo, useState } from "react";

import { createJob, getDiagnostics, getJobs, getReviewStats } from "../../lib/api";
import { formatDuration, formatRelativeTime } from "../../lib/utils";
import { usePolling } from "../../lib/usePolling";
import type { JobOperation } from "../../types/jobs";
import type { PipelineJob } from "../../types/jobs";
import type { ReviewQueueStats } from "../../types/review";
import type { Diagnostics } from "../../types/diagnostics";
import {
  IconActivity,
  IconAlertTriangle,
  IconArrowRight,
  IconCircleCheck,
  IconClipboardList,
  IconCloudUpload,
  IconListDetails,
  IconPhotoScan,
  IconRefresh,
  IconRefreshDot,
  IconRocket,
  IconSparkles,
  IconVectorBezier2,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { StatTile } from "@/components/ui/stat-tile";
import { DerivedDataRepairAction } from "./components/DerivedDataRepairAction";
import { StaleDetectionRepairAction } from "./components/StaleDetectionRepairAction";

function formatOperation(operation: string): string {
  return operation
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function OverviewPage() {
  const [jobs, setJobs] = useState<PipelineJob[]>([]);
  const [stats, setStats] = useState<ReviewQueueStats | null>(null);
  const [diagnostics, setDiagnostics] = useState<Diagnostics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [launching, setLaunching] = useState<JobOperation | null>(null);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);

  const operations: Array<{
    operation: JobOperation;
    headline: string;
    actionLabel: string;
    description: string;
    icon: typeof IconRocket;
    ariaLabel: string;
    // A second, less common way to run the same operation (issue #440's
    // full sync), shown under the description.
    secondary?: {
      label: string;
      ariaLabel: string;
      icon: typeof IconRocket;
      fullScan: boolean;
    };
  }> = [
    {
      operation: "full_pipeline",
      headline: "Process new photos",
      actionLabel: "Run",
      description:
        "Picks up photos added or changed in Immich since the last run, then detects, crops, embeds, and classifies them. Use Full sync to recheck every photo and clear out ones deleted in Immich.",
      icon: IconRocket,
      ariaLabel: "Process photos added or changed since the last run",
      secondary: {
        label: "Full sync",
        ariaLabel: "Process every photo with a full sync",
        icon: IconPhotoScan,
        fullScan: true,
      },
    },
    {
      operation: "reclassify",
      headline: "Reclassify with reviewed examples",
      actionLabel: "Reclassify",
      description:
        "Recompute predictions for existing photos using everything you've reviewed so far. It never rescans, redownloads, or redetects, and it never changes a label you've already confirmed.",
      icon: IconRefreshDot,
      ariaLabel: "Reclassify existing photos with reviewed examples",
    },
    {
      operation: "sync",
      headline: "Publish labels back to Immich",
      actionLabel: "Sync",
      description:
        "Use this when the current classifications look good and you want to write those identities into Immich albums and tags.",
      icon: IconCloudUpload,
      ariaLabel: "Synchronize albums and tags to Immich",
    },
    {
      operation: "reembed",
      headline: "Recompute embeddings",
      actionLabel: "Re-embed",
      description:
        "Use this once after the embedding model changes, to recompute every stored crop vector under the current model and reclassify from it. It never changes a label you've already confirmed.",
      icon: IconVectorBezier2,
      ariaLabel: "Recompute embeddings and reclassify",
    },
  ];

  const load = useCallback(async (options?: { silent?: boolean }) => {
    const silent = options?.silent ?? false;
    if (!silent) {
      setLoading(true);
    }
    setError(null);
    try {
      const [jobItems, reviewStats, diagData] = await Promise.all([
        getJobs(25),
        getReviewStats(),
        getDiagnostics().catch(() => null),
      ]);

      setJobs(jobItems);
      setStats(reviewStats);
      setDiagnostics(diagData);
      setLastUpdated(new Date());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load mission control");
    } finally {
      if (!silent) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const launchOperation = useCallback(
    async (operation: JobOperation, options: { fullScan?: boolean } = {}) => {
      setActionError(null);
      setActionMessage(null);
      setLaunching(operation);

      try {
        const job = await createJob(operation, options);
        const mode = job.full_scan ? ", full sync" : "";
        setActionMessage(`Queued job #${job.id} (${formatOperation(job.operation)}${mode}).`);
        await load();
      } catch (err) {
        setActionError(err instanceof Error ? err.message : "Failed to start operation");
      } finally {
        setLaunching(null);
      }
    },
    [load],
  );

  const jobSummary = useMemo(() => {
    return jobs.reduce(
      (summary, job) => {
        summary.total += 1;
        summary[job.status] = (summary[job.status] ?? 0) + 1;
        return summary;
      },
      {
        total: 0,
        pending: 0,
        running: 0,
        completed: 0,
        failed: 0,
        canceled: 0,
      },
    );
  }, [jobs]);

  const hasActiveJobs = jobSummary.pending + jobSummary.running > 0;

  usePolling(() => load({ silent: true }), 3000, hasActiveJobs);

  // Forces a re-render every 30s so the relative "last updated" text stays accurate
  // even when nothing else on the page is refreshing.
  const [, forceRelativeTimeUpdate] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => forceRelativeTimeUpdate((n) => n + 1), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <section className="space-y-6">
      <header className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="space-y-2">
          <h1 className="text-3xl font-semibold tracking-tight">Overview</h1>
          <p className="text-muted-foreground">
            Pipeline health and classification progress at a glance.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <span title={lastUpdated?.toLocaleTimeString()}>
              {lastUpdated ? `Last updated: ${formatRelativeTime(lastUpdated)}` : "Loading…"}
            </span>
            <button
              type="button"
              aria-label="Refresh dashboard"
              title="Refresh dashboard"
              className="rounded-md p-1 text-muted-foreground hover:bg-accent hover:text-foreground disabled:pointer-events-none disabled:opacity-50"
              onClick={() => load()}
              disabled={loading}
            >
              <IconRefresh className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      </header>

      {error && (
        <Card>
          <CardHeader>
            <CardTitle>Overview Error</CardTitle>
            <CardDescription>{error}</CardDescription>
          </CardHeader>
          <CardContent>
            <Button onClick={() => load()}>
              <IconRefresh className="h-4 w-4" aria-hidden="true" />
              Retry
            </Button>
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile
          icon={IconActivity}
          tone="info"
          label="Active Jobs"
          value={jobSummary.pending + jobSummary.running}
          subtext={`${jobSummary.running} running, ${jobSummary.pending} pending`}
        />
        <StatTile
          icon={IconCircleCheck}
          tone="good"
          label="Completed"
          value={jobSummary.completed}
          subtext={`of ${jobSummary.total} tracked jobs`}
        />
        <StatTile
          icon={IconAlertTriangle}
          tone="critical"
          label="Failed"
          value={jobSummary.failed}
          subtext={jobSummary.failed > 0 ? "may need attention" : "none right now"}
        />
        <StatTile
          icon={IconClipboardList}
          tone="warning"
          label="Review Remaining"
          value={stats?.remaining ?? 0}
          subtext={stats ? `${stats.reviewed} of ${stats.total} reviewed` : undefined}
        />
      </div>

      {stats && (
        <div
          className={
            stats.remaining > 0
              ? "flex flex-wrap items-center justify-between gap-3 rounded-lg border border-status-warning/30 bg-status-warning/5 p-4"
              : "flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-muted/40 p-4"
          }
        >
          <div className="flex items-center gap-3">
            <IconSparkles
              className={stats.remaining > 0 ? "h-5 w-5 shrink-0 text-status-warning" : "h-5 w-5 shrink-0 text-muted-foreground"}
              aria-hidden="true"
            />
            <p className="text-sm">
              {stats.remaining > 0 ? (
                <>
                  <span className="font-medium">{stats.remaining} image{stats.remaining === 1 ? "" : "s"}</span>{" "}
                  need review. Reviewing them teaches the classifier and shrinks the queue.
                </>
              ) : (
                "All caught up -- no images need review right now."
              )}
            </p>
          </div>

          {stats.remaining > 0 && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                window.history.pushState({}, "", "/review");
                window.dispatchEvent(new PopStateEvent("popstate"));
              }}
            >
              Go to Review
              <IconArrowRight className="h-4 w-4" aria-hidden="true" />
            </Button>
          )}
        </div>
      )}

      {diagnostics && (
        <Card>
          <CardHeader>
            <CardTitle>System Diagnostics</CardTitle>
            <CardDescription>Operational health at a glance.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <div className="rounded-md border p-3">
                <p className="text-xs text-muted-foreground">Database</p>
                <p className={`mt-1 font-medium ${diagnostics.db.healthy ? "text-status-good" : "text-status-critical"}`}>
                  {diagnostics.db.healthy ? "Healthy" : "Unhealthy"}
                </p>
              </div>
              <div className="rounded-md border p-3">
                <p className="text-xs text-muted-foreground">Scheduler</p>
                {diagnostics.scheduler ? (
                  <p className={`mt-1 font-medium ${diagnostics.scheduler.healthy ? "text-status-good" : "text-status-critical"}`}>
                    {diagnostics.scheduler.healthy ? `Healthy · ${diagnostics.scheduler.ticks} tick(s)` : `Unhealthy · ${diagnostics.scheduler.errors} error(s)`}
                  </p>
                ) : (
                  <p className="mt-1 font-medium text-muted-foreground">Not running</p>
                )}
              </div>
              <div className="rounded-md border p-3">
                <p className="text-xs text-muted-foreground">Last Backup</p>
                <p className={`mt-1 font-medium ${diagnostics.backup.has_backup ? "text-foreground" : "text-status-warning"}`}>
                  {diagnostics.backup.last_backup_at
                    ? new Date(diagnostics.backup.last_backup_at).toLocaleString()
                    : "No backup found"}
                </p>
              </div>
              <div className="rounded-md border p-3">
                <p className="text-xs text-muted-foreground">Derived Data</p>
                <p className={`mt-1 font-medium ${diagnostics.derived_data.healthy ? "text-status-good" : "text-status-warning"}`}>
                  {diagnostics.derived_data.healthy
                    ? "All present"
                    : `${diagnostics.derived_data.total_missing} missing`}
                </p>
              </div>
              <div className="rounded-md border p-3">
                <p className="text-xs text-muted-foreground">Stale Detections</p>
                <p className={`mt-1 font-medium ${diagnostics.stale_detections.healthy ? "text-status-good" : "text-status-warning"}`}>
                  {diagnostics.stale_detections.healthy
                    ? "None found"
                    : `${diagnostics.stale_detections.flagged} flagged`}
                </p>
              </div>
            </div>

            <DerivedDataRepairAction
              status={diagnostics.derived_data}
              onRepaired={() => void load({ silent: true })}
            />

            <StaleDetectionRepairAction
              status={diagnostics.stale_detections}
              onRepaired={() => void load({ silent: true })}
            />

            {diagnostics.jobs.stuck.length > 0 && (
              <div className="rounded-md border border-status-warning/40 bg-status-warning/5 p-3">
                <p className="text-sm font-medium text-status-warning">
                  {diagnostics.jobs.stuck.length} job(s) with no progress for over{" "}
                  {formatDuration(diagnostics.jobs.stuck_threshold_seconds)} — manual recovery may be required.
                </p>
                {diagnostics.jobs.stuck.map((j) => (
                  <p key={j.id} className="mt-1 text-xs text-muted-foreground">
                    #{j.id} {j.operation} ({j.status}) — idle {formatDuration(j.idle_seconds)}
                  </p>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-3">
          <div>
            <CardTitle>Manual Operations</CardTitle>
            <CardDescription>
              Choose the job that matches what you are trying to accomplish.
            </CardDescription>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              window.history.pushState({}, "", "/jobs");
              window.dispatchEvent(new PopStateEvent("popstate"));
            }}
          >
            <IconListDetails className="h-4 w-4" aria-hidden="true" />
            View all jobs
          </Button>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {operations.map((item) => (
              <div key={item.operation} className="rounded-md border p-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="font-medium">{item.headline}</div>
                  </div>

                  <Button
                    aria-label={item.ariaLabel}
                    title={item.ariaLabel}
                    variant={item.operation === "full_pipeline" ? "default" : "outline"}
                    className="h-11 shrink-0 px-4"
                    disabled={launching !== null}
                    onClick={() => launchOperation(item.operation)}
                  >
                    <item.icon className="h-5 w-5" aria-hidden="true" />
                    {item.actionLabel}
                  </Button>
                </div>

                <p className="mt-3 text-sm text-muted-foreground">{item.description}</p>

                {item.secondary && (
                  <Button
                    aria-label={item.secondary.ariaLabel}
                    title={item.secondary.ariaLabel}
                    variant="outline"
                    size="sm"
                    className="mt-3"
                    disabled={launching !== null}
                    onClick={() =>
                      launchOperation(item.operation, { fullScan: item.secondary?.fullScan })
                    }
                  >
                    <item.secondary.icon className="h-4 w-4" aria-hidden="true" />
                    {item.secondary.label}
                  </Button>
                )}
              </div>
            ))}
          </div>

          {actionMessage && <p className="text-sm text-status-good">{actionMessage}</p>}
          {actionError && <p className="text-sm text-destructive">{actionError}</p>}
        </CardContent>
      </Card>
    </section>
  );
}
