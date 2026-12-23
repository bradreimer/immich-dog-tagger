import { useMemo, useState } from "react";
import { IconCheck, IconX } from "@tabler/icons-react";

import { Button } from "@/components/ui/button";
import type { Dog } from "@/types/dogs";

const UNKNOWN = "unknown";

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

/** Actions for the photos selected in the Library grid (issue #437). */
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
  const [choice, setChoice] = useState("");

  const groups = useMemo(
    () =>
      [
        { label: "Dogs", pets: dogs.filter((dog) => dog.species === "dog") },
        { label: "Cats", pets: dogs.filter((dog) => dog.species === "cat") },
      ].filter((group) => group.pets.length > 0),
    [dogs],
  );

  const apply = () =>
    onApply(choice === UNKNOWN ? null : (dogs.find((dog) => String(dog.id) === choice) ?? null));

  return (
    <div
      role="toolbar"
      aria-label="Selected photos"
      className="sticky top-2 z-10 flex flex-wrap items-center gap-3 rounded-lg border border-border bg-card p-3 text-sm shadow-sm"
    >
      <span className="font-medium" aria-live="polite">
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

      <Button size="sm" variant="outline" onClick={onClear} disabled={applying || selectedCount === 0}>
        Clear
      </Button>

      <div className="ml-auto flex flex-wrap items-center gap-2">
        <select
          aria-label="Set selected photos to"
          value={choice}
          onChange={(event) => setChoice(event.target.value)}
          disabled={applying}
          className="h-9 rounded-md border border-input bg-background px-2 text-sm"
        >
          <option value="">Set pet to…</option>
          {groups.map((group) => (
            <optgroup key={group.label} label={group.label}>
              {group.pets.map((pet) => (
                <option key={pet.id} value={String(pet.id)}>
                  {pet.name}
                </option>
              ))}
            </optgroup>
          ))}
          <option value={UNKNOWN}>Unknown (remove pet)</option>
        </select>

        <Button size="sm" onClick={apply} disabled={applying || selectedCount === 0 || choice === ""}>
          <IconCheck className="h-4 w-4" aria-hidden="true" />
          {applying ? "Applying…" : "Apply"}
        </Button>

        <Button size="sm" variant="outline" onClick={onDone} disabled={applying}>
          <IconX className="h-4 w-4" aria-hidden="true" />
          Done
        </Button>
      </div>
    </div>
  );
}
