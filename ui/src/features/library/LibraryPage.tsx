import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { IconArrowLeft, IconArrowRight, IconRefresh, IconSquareCheck } from "@tabler/icons-react";
import { getDogs, getLibrary, getSettings, tagPhotos } from "@/lib/api";
import type { LibraryQuery } from "@/lib/api";
import type { Dog } from "@/types/dogs";
import type { LibraryEntry, LibrarySort } from "@/types/library";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { describeBatchResult } from "./batchSummary";
import { LibraryBatchBar } from "./components/LibraryBatchBar";
import { LibraryDetailsPanel } from "./components/LibraryDetailsPanel";
import {
  LibraryFilters,
  type LibraryReviewedFilter,
  type LibrarySpeciesFilter,
} from "./components/LibraryFilters";
import { LibraryThumbnail } from "./components/LibraryThumbnail";
import { parseLibraryUrlState, writeLibraryUrlState } from "./libraryUrlState";

const PAGE_SIZE = 50;

interface Props {
  onNavigate: (path: string) => void;
}

export function LibraryPage({ onNavigate }: Props) {
  const [initialUrlState] = useState(() => parseLibraryUrlState(window.location.search));

  const [species, setSpecies] = useState<LibrarySpeciesFilter>(initialUrlState.species);
  const [identity, setIdentity] = useState(initialUrlState.identity);
  const [alsoIdentities, setAlsoIdentities] = useState(initialUrlState.alsoIdentities);
  const [reviewedFilter, setReviewedFilter] = useState<LibraryReviewedFilter>(
    initialUrlState.reviewedFilter,
  );
  const [capturedAfter, setCapturedAfter] = useState(initialUrlState.capturedAfter);
  const [capturedBefore, setCapturedBefore] = useState(initialUrlState.capturedBefore);
  const [sort, setSort] = useState<LibrarySort>(initialUrlState.sort);

  const [dogs, setDogs] = useState<Dog[]>([]);
  const [immichUrl, setImmichUrl] = useState<string | null>(null);
  const [showAccount, setShowAccount] = useState(false);
  const [entries, setEntries] = useState<LibraryEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(initialUrlState.offset);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);

  // Batch tagging (issue #437): choosing several photos replaces opening one.
  const [selecting, setSelecting] = useState(false);
  const [batchIds, setBatchIds] = useState<ReadonlySet<number>>(new Set());
  const [applying, setApplying] = useState(false);
  const [batchMessage, setBatchMessage] = useState<string | null>(null);
  const [batchError, setBatchError] = useState<string | null>(null);
  /** The photo a Shift+click extends from. An id, because a reload can move photos. */
  const rangeAnchor = useRef<number | null>(null);

  useEffect(() => {
    getDogs({ includeInactive: false })
      .then(setDogs)
      .catch(() => setDogs([]));

    // The Immich deep link on the details panel is a convenience; failing
    // to read the configured URL must not take the grid down with it.
    getSettings()
      .then((settings) => {
        setImmichUrl(settings.immich_external_url || null);
        setShowAccount(settings.accounts.length > 1);
      })
      .catch(() => setImmichUrl(null));
  }, []);

  const speciesIdentities = useMemo(
    () => (species === "all" ? dogs : dogs.filter((dog) => dog.species === species)),
    [dogs, species],
  );

  // #289: only species/identity/date-range carry over to Review -- reviewed
  // status and sort have no Review-side equivalent. Carrying nothing over
  // (no species, no pet) isn't a meaningful bridge, so the action is hidden
  // rather than opening an unscoped Review queue.
  const reviewThese = useMemo(() => {
    // Review has no AND filter, so a pair view can't carry over faithfully.
    if (alsoIdentities.length > 0 || (species === "all" && !identity)) {
      return null;
    }

    const params = new URLSearchParams();

    if (species !== "all") {
      params.set("species", species);
    }

    if (identity) {
      params.set("identity", identity);
    }

    if (capturedAfter) {
      params.set("captured_after", capturedAfter);
    }

    if (capturedBefore) {
      params.set("captured_before", capturedBefore);
    }

    return `/review?${params.toString()}`;
  }, [species, identity, alsoIdentities, capturedAfter, capturedBefore]);

  // A pet selected under one species no longer applies once the species
  // changes to something that doesn't include it. Skipped while dogs
  // haven't loaded yet -- an identity restored from the URL shouldn't be
  // cleared just because the reference list is still empty.
  useEffect(() => {
    if (dogs.length === 0) {
      return;
    }

    if (identity && !speciesIdentities.some((dog) => dog.name === identity)) {
      setIdentity("");
    }
  }, [identity, speciesIdentities, dogs]);

  // `keepGrid` leaves the photos up during the reload, so the scroll position survives.
  const load = useCallback(async ({ keepGrid = false } = {}) => {
    if (!keepGrid) {
      setLoading(true);
    }
    setError(null);

    const query: LibraryQuery = {
      limit: PAGE_SIZE,
      offset,
      sort,
    };

    if (identity) {
      query.identity = identity;
      query.alsoIdentities = alsoIdentities;
    }

    if (species !== "all") {
      query.species = species;
    }

    if (reviewedFilter !== "all") {
      query.reviewed = reviewedFilter === "reviewed";
    }

    if (capturedAfter) {
      query.captured_after = `${capturedAfter}T00:00:00`;
    }

    if (capturedBefore) {
      query.captured_before = `${capturedBefore}T23:59:59`;
    }

    try {
      const page = await getLibrary(query);

      // Batch tagging can move every photo on the last page out of the current filter.
      if (page.items.length === 0 && page.total > 0 && offset > 0) {
        setOffset(Math.floor((page.total - 1) / PAGE_SIZE) * PAGE_SIZE);
        return;
      }

      setEntries(page.items);
      setTotal(page.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load library");
    } finally {
      setLoading(false);
    }
  }, [identity, alsoIdentities, species, reviewedFilter, capturedAfter, capturedBefore, sort, offset]);

  // The page or filters can change while a pet is being applied, and the
  // reload that follows has to use the current ones.
  const currentLoad = useRef(load);
  useEffect(() => {
    currentLoad.current = load;
    load();
  }, [load]);

  // Any filter or sort change resets pagination -- a stale offset into a
  // differently-scoped or differently-ordered result set would otherwise
  // show an empty or misleading page. Skipped on the initial mount so an
  // offset restored from the URL isn't immediately clobbered back to 0.
  const skipOffsetReset = useRef(true);
  useEffect(() => {
    if (skipOffsetReset.current) {
      skipOffsetReset.current = false;
      return;
    }

    setOffset(0);
  }, [identity, alsoIdentities, species, reviewedFilter, capturedAfter, capturedBefore, sort]);

  // The selected photo only means something against the page it was
  // selected from -- clear it whenever that page changes. Also skipped on
  // mount, for the same reason as above.
  const skipSelectionReset = useRef(true);
  useEffect(() => {
    if (skipSelectionReset.current) {
      skipSelectionReset.current = false;
      return;
    }

    setSelectedId(null);
    setBatchIds(new Set());
    rangeAnchor.current = null;
  }, [identity, alsoIdentities, species, reviewedFilter, capturedAfter, capturedBefore, sort, offset]);

  // Keep the URL in sync with the current filters so a refresh (or a
  // shared/bookmarked link) returns to the same view. `replaceState` avoids
  // filling browser history with every filter tweak.
  useEffect(() => {
    writeLibraryUrlState({
      species,
      identity,
      alsoIdentities,
      reviewedFilter,
      capturedAfter,
      capturedBefore,
      sort,
      offset,
    });
  }, [species, identity, alsoIdentities, reviewedFilter, capturedAfter, capturedBefore, sort, offset]);

  const clearBatchResult = () => {
    setBatchMessage(null);
    setBatchError(null);
  };

  const startSelecting = (first?: LibraryEntry) => {
    setSelecting(true);
    setSelectedId(null);
    clearBatchResult();

    if (first) {
      setBatchIds(new Set([first.item.classification_id]));
      rangeAnchor.current = first.item.classification_id;
    }
  };

  const openPhoto = (id: number) => {
    setSelectedId(id);
    clearBatchResult();
  };

  const stopSelecting = useCallback(() => {
    setSelecting(false);
    setBatchIds(new Set());
    rangeAnchor.current = null;
  }, []);

  useEffect(() => {
    if (!selecting || applying) {
      return;
    }

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        stopSelecting();
      }
    };
    window.addEventListener("keydown", onKeyDown);

    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selecting, applying, stopSelecting]);

  // Shift+click extends from the last photo clicked, as in most photo libraries.
  const toggleBatch = (index: number, extend: boolean) => {
    const ids = entries.map((entry) => entry.item.classification_id);
    const anchor = extend ? ids.findIndex((id) => id === rangeAnchor.current) : -1;

    setBatchIds((current) => {
      const next = new Set(current);

      if (anchor !== -1) {
        for (const id of ids.slice(Math.min(anchor, index), Math.max(anchor, index) + 1)) {
          next.add(id);
        }
      } else if (!next.delete(ids[index])) {
        next.add(ids[index]);
      }

      return next;
    });
    rangeAnchor.current = ids[index];
  };

  const applyPet = async (pet: Dog | null, ids: number[]) => {
    setApplying(true);
    clearBatchResult();

    try {
      const result = await tagPhotos(pet, ids);
      setBatchMessage(describeBatchResult(result));
      setBatchIds(new Set());
      rangeAnchor.current = null;
    } catch (err) {
      setBatchError(err instanceof Error ? err.message : "Couldn't update the selected photos");
    } finally {
      setApplying(false);
    }

    // Also after a failure, because photos are saved in groups and some may have changed.
    await currentLoad.current({ keepGrid: true });
  };

  // Only photos still shown: a reload can take a selected one out of the current filter.
  const selectedIds = entries
    .map((entry) => entry.item.classification_id)
    .filter((id) => batchIds.has(id));

  const selectedEntry =
    entries.find((entry) => entry.item.classification_id === selectedId) ?? null;

  const gridShown = !error && !loading && entries.length > 0;
  const openEntry = gridShown ? selectedEntry : null;
  const showSidePanel =
    selecting || openEntry !== null || batchMessage !== null || batchError !== null;

  const rangeStart = total === 0 ? 0 : offset + 1;
  const rangeEnd = Math.min(offset + PAGE_SIZE, total);

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-2">
          <h1 className="text-3xl font-semibold tracking-tight">Library</h1>
          <p className="text-muted-foreground">
            Every classified photo, reviewed and unreviewed alike. Select one to see its
            details and fix it, or select several to change their pet together.
          </p>
        </div>

        {!selecting && (
          <Button variant="outline" onClick={() => startSelecting()} disabled={entries.length === 0}>
            <IconSquareCheck className="h-4 w-4" aria-hidden="true" />
            Select photos
          </Button>
        )}
      </header>

      <LibraryFilters
        species={species}
        onSpeciesChange={setSpecies}
        identity={identity}
        onIdentityChange={(value) => {
          setIdentity(value);
          setAlsoIdentities([]);
        }}
        alsoIdentities={alsoIdentities}
        onClearAlsoIdentities={() => setAlsoIdentities([])}
        identities={speciesIdentities}
        reviewedFilter={reviewedFilter}
        onReviewedFilterChange={setReviewedFilter}
        capturedAfter={capturedAfter}
        onCapturedAfterChange={setCapturedAfter}
        capturedBefore={capturedBefore}
        onCapturedBeforeChange={setCapturedBefore}
        sort={sort}
        onSortChange={setSort}
        onReviewThese={reviewThese ? () => onNavigate(reviewThese) : undefined}
      />

      <div className="flex flex-col gap-6 lg:grid lg:grid-cols-[1fr_320px]">
        {showSidePanel && (
          <aside
            aria-label="Photo actions"
            className={cn(
              "h-fit space-y-3 lg:sticky lg:top-6 lg:z-auto lg:order-none lg:col-start-2 lg:row-start-1",
              // Narrow screens: selection controls stay at the top of the
              // window, and details go below the grid.
              selecting ? "sticky top-2 z-10" : "order-last",
            )}
          >
            {selecting && (
              <LibraryBatchBar
                selectedCount={selectedIds.length}
                pageCount={entries.length}
                dogs={dogs}
                applying={applying}
                onSelectAll={() =>
                  setBatchIds(new Set(entries.map((entry) => entry.item.classification_id)))
                }
                onClear={() => setBatchIds(new Set())}
                onApply={(pet) => applyPet(pet, selectedIds)}
                onDone={stopSelecting}
              />
            )}

            {openEntry && (
              <LibraryDetailsPanel
                entry={openEntry}
                immichUrl={immichUrl}
                showAccount={showAccount}
                dogs={dogs}
                applying={applying}
                onSetPet={(pet) => applyPet(pet, [openEntry.item.classification_id])}
                onSelectMore={() => startSelecting(openEntry)}
              />
            )}

            {batchMessage && (
              <p role="status" className="rounded-lg border border-border bg-card p-3 text-sm">
                {batchMessage}
              </p>
            )}

            {batchError && (
              <p
                role="alert"
                className="rounded-lg border border-border bg-card p-3 text-sm text-destructive"
              >
                {batchError}
              </p>
            )}
          </aside>
        )}

        <div className="min-w-0 space-y-4 lg:col-start-1 lg:row-start-1">
          {error && (
            <div className="space-y-3">
              <p className="text-sm text-destructive">{error}</p>
              <Button onClick={() => load()}>
                <IconRefresh className="h-4 w-4" aria-hidden="true" />
                Retry
              </Button>
            </div>
          )}

          {!error && loading && (
            <p className="text-sm text-muted-foreground">Loading library…</p>
          )}

          {!error && !loading && entries.length === 0 && (
            <p className="text-sm text-muted-foreground">
              No classified photos match these filters yet.
            </p>
          )}

          {gridShown && (
            <>
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
                {entries.map((entry, index) => {
                  const id = entry.item.classification_id;

                  return (
                    <LibraryThumbnail
                      key={id}
                      entry={entry}
                      selecting={selecting}
                      selected={selecting ? batchIds.has(id) : id === selectedId}
                      onSelect={(event) =>
                        selecting ? toggleBatch(index, event.shiftKey) : openPhoto(id)
                      }
                    />
                  );
                })}
              </div>

              <div className="flex items-center justify-between text-sm text-muted-foreground">
                <span>
                  {rangeStart}-{rangeEnd} of {total}
                </span>

                <div className="flex gap-2">
                  <Button
                    variant="outline"
                    onClick={() => setOffset((current) => Math.max(0, current - PAGE_SIZE))}
                    disabled={offset === 0}
                  >
                    <IconArrowLeft className="h-4 w-4" aria-hidden="true" />
                    Previous
                  </Button>

                  <Button
                    variant="outline"
                    onClick={() => setOffset((current) => current + PAGE_SIZE)}
                    disabled={offset + PAGE_SIZE >= total}
                  >
                    <IconArrowRight className="h-4 w-4" aria-hidden="true" />
                    Next
                  </Button>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default LibraryPage;
