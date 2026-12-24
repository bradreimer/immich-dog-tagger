import type { ComponentProps } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { LibraryDetailsPanel } from "./LibraryDetailsPanel";
import type { Dog } from "@/types/dogs";
import type { LibraryEntry } from "@/types/library";

const ENTRY: LibraryEntry = {
  reviewed: false,
  reviewed_at: null,
  item: {
    classification_id: 1,
    crop_id: 1,
    path: "/photos/1.jpg",
    filename: "1.jpg",
    species: "dog",
    reason: "review",
    captured_at: "2026-01-05T12:00:00Z",
    immich_asset_id: "asset-1",
    location: "Portland, Oregon, USA",
    account: null,
    not_animal: false,
    prediction: {
      identity: "Hermann",
      similarity: 0.9,
      candidates: [],
    },
    suggestion: null,
  },
};

const FIBS: Dog = { id: 3, name: "Fibs", species: "dog", active: true };
const DOGS: Dog[] = [
  { id: 1, name: "Hermann", species: "dog", active: true },
  { id: 2, name: "Mina", species: "cat", active: true },
  FIBS,
];

function renderPanel(
  props: Partial<ComponentProps<typeof LibraryDetailsPanel>> & { entry: LibraryEntry },
) {
  render(
    <LibraryDetailsPanel
      immichUrl={null}
      dogs={DOGS}
      applying={false}
      onSetPet={vi.fn()}
      onSelectMore={vi.fn()}
      {...props}
    />,
  );
}

describe("LibraryDetailsPanel", () => {
  it("offers only pets of the photo's species, and not the one already reviewed", async () => {
    const onSetPet = vi.fn();
    renderPanel({ entry: { ...ENTRY, reviewed: true }, onSetPet });

    fireEvent.click(screen.getByRole("button", { name: "Set this photo to" }));

    expect(await screen.findByRole("menuitem", { name: "Hermann" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    expect(screen.queryByRole("menuitem", { name: "Mina" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("menuitem", { name: "Fibs" }));
    expect(onSetPet).toHaveBeenCalledWith(FIBS);
  });

  it("lets the owner confirm an unreviewed prediction", async () => {
    renderPanel({ entry: ENTRY });

    fireEvent.click(screen.getByRole("button", { name: "Set this photo to" }));

    expect(await screen.findByRole("menuitem", { name: "Hermann" })).not.toHaveAttribute(
      "aria-disabled",
      "true",
    );
  });

  it("leaves out the pets for a photo marked as not a dog or cat", () => {
    renderPanel({ entry: { ...ENTRY, item: { ...ENTRY.item, not_animal: true } } });

    expect(screen.queryByRole("button", { name: "Set this photo to" })).not.toBeInTheDocument();
  });

  it("shows the account name alongside capture date when more than one account is configured", () => {
    const entry: LibraryEntry = {
      ...ENTRY,
      item: { ...ENTRY.item, account: "alice" },
    };

    renderPanel({ entry, showAccount: true });

    expect(screen.getByText("Account")).toBeInTheDocument();
    expect(screen.getByText("alice")).toBeInTheDocument();
  });

  it("omits the account row for a single-account install", () => {
    const entry: LibraryEntry = {
      ...ENTRY,
      item: { ...ENTRY.item, account: "default" },
    };

    renderPanel({ entry, showAccount: false });

    expect(screen.queryByText("Account")).not.toBeInTheDocument();
  });
});
