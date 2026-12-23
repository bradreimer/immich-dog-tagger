import { Button } from "@/components/ui/button";
import type { Dog } from "@/types/dogs";

interface Props {
  /** Accessible name for the whole set, such as "Set selected photos to". */
  label: string;
  dogs: Dog[];
  disabled?: boolean;
  /** The reviewed pet of the one photo being set: choosing it again would change nothing. */
  current?: { identity: string | null };
  /** `null` means Unknown. */
  onChoose: (pet: Dog | null) => void;
}

/** One button per pet, each applying right away. */
export function PetButtons({ label, dogs, disabled = false, current, onChoose }: Props) {
  const groups = [
    { label: "Dogs", pets: dogs.filter((dog) => dog.species === "dog") },
    { label: "Cats", pets: dogs.filter((dog) => dog.species === "cat") },
  ].filter((group) => group.pets.length > 0);

  return (
    <div
      role="group"
      aria-label={label}
      className="-m-1 max-h-48 space-y-2 overflow-y-auto p-1 lg:max-h-[45vh]"
    >
      {groups.map((group) => (
        <div key={group.label} className="space-y-1">
          {groups.length > 1 && (
            <span className="block text-xs text-muted-foreground">{group.label}</span>
          )}

          <div className="flex flex-wrap gap-2">
            {group.pets.map((pet) => (
              <Button
                key={pet.id}
                size="sm"
                variant="outline"
                onClick={() => onChoose(pet)}
                disabled={disabled || current?.identity === pet.name}
              >
                {pet.name}
              </Button>
            ))}
          </div>
        </div>
      ))}

      <Button
        size="sm"
        variant="outline"
        onClick={() => onChoose(null)}
        disabled={disabled || current?.identity === null}
      >
        Unknown (remove pet)
      </Button>
    </div>
  );
}
