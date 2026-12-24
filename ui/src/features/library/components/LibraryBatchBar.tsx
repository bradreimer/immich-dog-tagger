import { IconX } from "@tabler/icons-react";

import type { Dog } from "@/types/dogs";
import { PetMenu } from "./PetMenu";
import { QuietAction } from "./QuietAction";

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
      <div className="flex flex-wrap items-center gap-3">
        <span className="mr-auto font-medium" aria-live="polite">
          {selectedCount} selected
        </span>

        <QuietAction onClick={onSelectAll} disabled={applying || selectedCount === pageCount}>
          Select page
        </QuietAction>

        <QuietAction onClick={onClear} disabled={applying || selectedCount === 0}>
          Clear
        </QuietAction>

        <QuietAction onClick={onDone} disabled={applying}>
          <IconX className="h-4 w-4" aria-hidden="true" />
          Done
        </QuietAction>
      </div>

      <PetMenu
        label="Set selected photos to"
        dogs={dogs}
        applying={applying}
        disabled={selectedCount === 0}
        onChoose={onApply}
      />
    </div>
  );
}
