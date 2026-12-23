import { IconX } from "@tabler/icons-react";

import { Button } from "@/components/ui/button";
import type { Dog } from "@/types/dogs";
import { PetButtons } from "./PetButtons";

interface Props {
  selectedCount: number;
  pageCount: number;
  dogs: Dog[];
  applying: boolean;
  onSelectAll: () => void;
  onClear: () => void;
  /** `null` sets the selected photos to Unknown. */
  onApply: (pet: Dog | null) => void;
  onDone: () => void;
}

/** Actions for the photos selected in the Library grid (issues #437 and #463). */
export function LibraryBatchBar({
  selectedCount,
  pageCount,
  dogs,
  applying,
  onSelectAll,
  onClear,
  onApply,
  onDone,
}: Props) {
  return (
    <div
      role="region"
      aria-label="Selected photos"
      className="space-y-3 rounded-lg border border-border bg-card p-3 text-sm shadow-sm"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="mr-auto font-medium" aria-live="polite">
          {selectedCount} selected
        </span>

        <Button
          size="sm"
          variant="outline"
          onClick={onSelectAll}
          disabled={applying || selectedCount === pageCount}
        >
          Select page
        </Button>

        <Button
          size="sm"
          variant="outline"
          onClick={onClear}
          disabled={applying || selectedCount === 0}
        >
          Clear
        </Button>
      </div>

      <div className="space-y-2">
        <span className="block font-medium">{applying ? "Applying…" : "Set pet to"}</span>
        <PetButtons
          label="Set selected photos to"
          dogs={dogs}
          disabled={applying || selectedCount === 0}
          onChoose={onApply}
        />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
        <span className="hidden text-xs text-muted-foreground lg:inline">Shift+click selects a range.</span>

        <Button size="sm" variant="outline" onClick={onDone} disabled={applying}>
          <IconX className="h-4 w-4" aria-hidden="true" />
          Done
        </Button>
      </div>
    </div>
  );
}
