import { IconChevronDown } from "@tabler/icons-react";

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import type { Dog } from "@/types/dogs";

interface Props {
  /** Accessible name, such as "Set selected photos to". */
  label: string;
  dogs: Dog[];
  applying: boolean;
  disabled?: boolean;
  /** The reviewed pet of the one photo being set: choosing it again would change nothing. */
  current?: { identity: string | null };
  /** `null` means Unknown. */
  onChoose: (pet: Dog | null) => void;
}

/** One dropdown of pets that applies the chosen one right away. */
export function PetMenu({
  label,
  dogs,
  applying,
  disabled = false,
  current,
  onChoose,
}: Props) {
  const groups = [
    { label: "Dogs", pets: dogs.filter((dog) => dog.species === "dog") },
    { label: "Cats", pets: dogs.filter((dog) => dog.species === "cat") },
  ].filter((group) => group.pets.length > 0);

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={label}
        disabled={disabled || applying}
        className="h-9 w-full justify-between border-input bg-background px-3 text-sm text-foreground hover:bg-background"
      >
        {applying ? "Applying…" : "Set pet to…"}
        <IconChevronDown className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
      </DropdownMenuTrigger>

      <DropdownMenuContent className="max-h-(--available-height) w-(--anchor-width) overflow-y-auto">
        {groups.map((group) => (
          <div key={group.label} role="group" aria-label={group.label}>
            {groups.length > 1 && (
              <span className="block px-2 pt-1.5 text-xs text-muted-foreground" aria-hidden="true">
                {group.label}
              </span>
            )}

            {group.pets.map((pet) => (
              <DropdownMenuItem
                key={pet.id}
                onClick={() => onChoose(pet)}
                disabled={current?.identity === pet.name}
              >
                {pet.name}
              </DropdownMenuItem>
            ))}
          </div>
        ))}

        <div className="mt-1 border-t border-border pt-1">
          <DropdownMenuItem onClick={() => onChoose(null)} disabled={current?.identity === null}>
            Unknown (remove pet)
          </DropdownMenuItem>
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
