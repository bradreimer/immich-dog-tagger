import { IconSquareCheck } from "@tabler/icons-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ImmichPhotoLink } from "@/features/review/components/ImmichPhotoLink";
import { PhotoLookupLink } from "@/features/review/components/PhotoLookupLink";
import { formatDate } from "@/lib/utils";
import type { Dog } from "@/types/dogs";
import type { LibraryEntry } from "@/types/library";
import { PetButtons } from "./PetButtons";

function speciesLabel(species: string): string {
  return species === "cat" ? "Cat" : "Dog";
}

interface Props {
  entry: LibraryEntry;
  immichUrl: string | null;
  /** Only worth showing when more than one Immich account is configured
   * (issue #346) -- see LibraryPage's `showAccount` derivation. */
  showAccount?: boolean;
  dogs: Dog[];
  applying: boolean;
  /** `null` sets this photo to Unknown. */
  onSetPet: (pet: Dog | null) => void;
  /** Start selecting several photos, with this one already selected. */
  onSelectMore: () => void;
}

export function LibraryDetailsPanel({
  entry,
  immichUrl,
  showAccount = false,
  dogs,
  applying,
  onSetPet,
  onSelectMore,
}: Props) {
  const { item } = entry;
  const name = item.not_animal ? "Not a dog or cat" : (item.prediction.identity ?? "Unknown");

  return (
    <Card>
      <CardHeader>
        <CardTitle>{name}</CardTitle>
      </CardHeader>

      <CardContent className="space-y-3 text-sm">
        <div className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-2">
          <span className="text-muted-foreground">Species</span>
          <span>{speciesLabel(item.species)}</span>

          <span className="text-muted-foreground">Confidence</span>
          <span>{(item.prediction.similarity * 100).toFixed(1)}%</span>

          <span className="text-muted-foreground">Captured</span>
          <span>{formatDate(item.captured_at)}</span>

          <span className="text-muted-foreground">Location</span>
          <span>{item.location ?? "Unknown"}</span>

          {showAccount && item.account && (
            <>
              <span className="text-muted-foreground">Account</span>
              <span>{item.account}</span>
            </>
          )}

          <span className="text-muted-foreground">Review status</span>
          <span>
            <Badge variant={entry.reviewed ? "default" : "secondary"}>
              {entry.reviewed ? `Reviewed ${formatDate(entry.reviewed_at)}` : "Not yet reviewed"}
            </Badge>
          </span>
        </div>

        <div className="space-y-3 border-t border-border pt-3">
          {!item.not_animal && (
            <div className="space-y-2">
              <span className="block font-medium">{applying ? "Applying…" : "Set pet to"}</span>
              <PetButtons
                label="Set this photo to"
                dogs={dogs.filter((dog) => dog.species === item.species)}
                disabled={applying}
                current={entry.reviewed ? { identity: item.prediction.identity } : undefined}
                onChoose={onSetPet}
              />
            </div>
          )}

          <Button size="sm" variant="outline" onClick={onSelectMore} disabled={applying}>
            <IconSquareCheck className="h-4 w-4" aria-hidden="true" />
            Select more
          </Button>
        </div>

        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-border pt-3">
          <ImmichPhotoLink immichUrl={immichUrl} assetId={item.immich_asset_id} />
          <PhotoLookupLink assetId={item.immich_asset_id} />
        </div>
      </CardContent>
    </Card>
  );
}
