import type { MouseEvent } from "react";
import { IconCheck } from "@tabler/icons-react";

import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { LibraryEntry } from "@/types/library";

interface Props {
  entry: LibraryEntry;
  selected: boolean;
  onSelect: (event: MouseEvent) => void;
  /** True while choosing photos for a batch change, rather than opening one. */
  selecting?: boolean;
}

export function LibraryThumbnail({ entry, selected, onSelect, selecting = false }: Props) {
  const { item } = entry;
  const name = item.not_animal ? "Not a dog or cat" : (item.prediction.identity ?? "Unknown");

  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      aria-label={selecting ? `Select ${name}` : `View details for ${name}`}
      className={cn(
        "relative overflow-hidden rounded-lg border text-left transition-colors",
        selected ? "border-primary ring-2 ring-primary" : "border-border",
      )}
    >
      {selecting && (
        <span
          className={cn(
            "absolute top-2 left-2 flex size-6 items-center justify-center rounded-full border-2",
            selected
              ? "border-primary bg-primary text-primary-foreground"
              : "border-white bg-black/40",
          )}
        >
          {selected && <IconCheck className="h-4 w-4" aria-hidden="true" />}
        </span>
      )}

      <img
        src={`/api/crops/${item.crop_id}`}
        alt={name}
        loading="lazy"
        decoding="async"
        className="aspect-square w-full object-cover"
      />

      <div className="space-y-1 p-2">
        <span className="block truncate text-sm font-medium">{name}</span>

        <Badge variant={entry.reviewed ? "default" : "secondary"} className="text-xs">
          {entry.reviewed ? "Reviewed" : "Unreviewed"}
        </Badge>
      </div>
    </button>
  );
}
