import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import { LibraryPage } from "./LibraryPage";
import * as api from "@/lib/api";
import type { Dog } from "@/types/dogs";
import type { LibraryEntry } from "@/types/library";

vi.mock("@/lib/api", () => ({
  getLibrary: vi.fn(),
  getDogs: vi.fn(),
  getSettings: vi.fn(),
  tagPhotos: vi.fn(),
}));

const HERMANN: Dog = { id: 1, name: "Hermann", species: "dog", active: true };
const MINA: Dog = { id: 2, name: "Mina", species: "cat", active: true };

function buildEntry(classificationId: number): LibraryEntry {
  return {
    reviewed: false,
    reviewed_at: null,
    item: {
      classification_id: classificationId,
      crop_id: classificationId,
      path: `/photos/${classificationId}.jpg`,
      filename: `${classificationId}.jpg`,
      species: "dog",
      reason: "review",
      captured_at: "2026-01-05T12:00:00Z",
      immich_asset_id: `asset-${classificationId}`,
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
}

function mockLibrary(total: number) {
  const items = Array.from({ length: Math.min(total, 50) }, (_, index) => buildEntry(index + 1));

  vi.mocked(api.getLibrary).mockImplementation(async (query = {}) =>
    Promise.resolve({
      items,
      total,
      limit: query.limit ?? 50,
      offset: query.offset ?? 0,
    }),
  );
}

function lastLibraryQuery() {
  const calls = vi.mocked(api.getLibrary).mock.calls;

  return calls[calls.length - 1]?.[0] ?? {};
}

describe("LibraryPage", () => {
  beforeEach(() => {
    window.history.replaceState({}, "", "/library");
    vi.clearAllMocks();
    vi.mocked(api.getDogs).mockResolvedValue([HERMANN, MINA]);
    vi.mocked(api.getSettings).mockResolvedValue({
      immich_url: "http://immich.local",
      immich_external_url: "http://immich.local",
      scanned_image_count: 0,
      version: "1.11.0",
      tagging_sensitivity: "balanced",
      accounts: [],
    });
    mockLibrary(0);
  });

  it("filters by species, pet, review status, and capture date -- combined", async () => {
    render(<LibraryPage onNavigate={vi.fn()} />);

    await waitFor(() => expect(api.getLibrary).toHaveBeenCalled());

    fireEvent.change(screen.getByLabelText("Species"), { target: { value: "dog" } });
    await waitFor(() => expect(lastLibraryQuery()).toMatchObject({ species: "dog" }));

    fireEvent.change(screen.getByLabelText("Pet"), { target: { value: "Hermann" } });
    await waitFor(() =>
      expect(lastLibraryQuery()).toMatchObject({ species: "dog", identity: "Hermann" }),
    );

    fireEvent.change(screen.getByLabelText("Review status"), {
      target: { value: "unreviewed" },
    });
    await waitFor(() =>
      expect(lastLibraryQuery()).toMatchObject({
        species: "dog",
        identity: "Hermann",
        reviewed: false,
      }),
    );

    fireEvent.change(screen.getByLabelText("Captured after"), {
      target: { value: "2026-01-01" },
    });
    fireEvent.change(screen.getByLabelText("Captured before"), {
      target: { value: "2026-01-31" },
    });

    await waitFor(() =>
      expect(lastLibraryQuery()).toMatchObject({
        species: "dog",
        identity: "Hermann",
        reviewed: false,
        captured_after: "2026-01-01T00:00:00",
        captured_before: "2026-01-31T23:59:59",
      }),
    );
  });

  it("clears a pet selection that no longer matches a changed species", async () => {
    render(<LibraryPage onNavigate={vi.fn()} />);

    fireEvent.change(await screen.findByLabelText("Pet"), {
      target: { value: "Hermann" },
    });

    await waitFor(() => expect(lastLibraryQuery().identity).toBe("Hermann"));

    fireEvent.change(screen.getByLabelText("Species"), { target: { value: "cat" } });

    await waitFor(() => expect(lastLibraryQuery().identity).toBeUndefined());
    expect(screen.getByLabelText("Pet")).toHaveValue("");
  });

  it("sends the selected sort order", async () => {
    render(<LibraryPage onNavigate={vi.fn()} />);

    await waitFor(() => expect(lastLibraryQuery().sort).toBe("captured_desc"));

    fireEvent.change(await screen.findByLabelText("Sort"), {
      target: { value: "confidence_desc" },
    });

    await waitFor(() => expect(lastLibraryQuery().sort).toBe("confidence_desc"));
  });

  it("sends the reviewed-date sort order (issue #225)", async () => {
    render(<LibraryPage onNavigate={vi.fn()} />);

    await waitFor(() => expect(lastLibraryQuery().sort).toBe("captured_desc"));

    fireEvent.change(await screen.findByLabelText("Sort"), {
      target: { value: "reviewed_desc" },
    });

    await waitFor(() => expect(lastLibraryQuery().sort).toBe("reviewed_desc"));

    fireEvent.change(screen.getByLabelText("Sort"), {
      target: { value: "reviewed_asc" },
    });

    await waitFor(() => expect(lastLibraryQuery().sort).toBe("reviewed_asc"));
  });

  it("resets pagination when a filter or the sort changes", async () => {
    mockLibrary(120);

    render(<LibraryPage onNavigate={vi.fn()} />);

    fireEvent.click(await screen.findByRole("button", { name: "Next" }));

    await waitFor(() => expect(lastLibraryQuery().offset).toBe(50));

    fireEvent.change(screen.getByLabelText("Review status"), {
      target: { value: "reviewed" },
    });

    await waitFor(() =>
      expect(lastLibraryQuery()).toMatchObject({ reviewed: true, offset: 0 }),
    );
  });

  it("never renders a photos-with-no-detected-pet section", async () => {
    render(<LibraryPage onNavigate={vi.fn()} />);

    await waitFor(() => expect(api.getLibrary).toHaveBeenCalled());

    expect(
      screen.queryByRole("region", { name: "Photos with no detected pet" }),
    ).not.toBeInTheDocument();
  });

  it("shows a details panel when a thumbnail is selected", async () => {
    mockLibrary(1);

    render(<LibraryPage onNavigate={vi.fn()} />);

    fireEvent.click(await screen.findByRole("button", { name: "View details for Hermann" }));

    expect(await screen.findByText("Portland, Oregon, USA")).toBeInTheDocument();
    expect(screen.getByText("90.0%")).toBeInTheDocument();
  });

  it("shows the account name in the details panel when more than one account is configured", async () => {
    vi.mocked(api.getSettings).mockResolvedValue({
      immich_url: "http://immich.local",
      immich_external_url: "http://immich.local",
      scanned_image_count: 0,
      version: "1.11.0",
      tagging_sensitivity: "balanced",
      accounts: [
        { id: 1, name: "alice" },
        { id: 2, name: "bob" },
      ],
    });

    const entry = buildEntry(1);
    vi.mocked(api.getLibrary).mockResolvedValue({
      items: [{ ...entry, item: { ...entry.item, account: "alice" } }],
      total: 1,
      limit: 50,
      offset: 0,
    });

    render(<LibraryPage onNavigate={vi.fn()} />);

    fireEvent.click(await screen.findByRole("button", { name: "View details for Hermann" }));

    expect(await screen.findByText("Account")).toBeInTheDocument();
    expect(screen.getByText("alice")).toBeInTheDocument();
  });

  it("reflects non-default filters in the URL", async () => {
    render(<LibraryPage onNavigate={vi.fn()} />);

    await waitFor(() => expect(api.getLibrary).toHaveBeenCalled());
    expect(window.location.search).toBe("");

    fireEvent.change(await screen.findByLabelText("Species"), { target: { value: "dog" } });
    await waitFor(() => expect(lastLibraryQuery()).toMatchObject({ species: "dog" }));

    fireEvent.change(screen.getByLabelText("Pet"), { target: { value: "Hermann" } });
    await waitFor(() =>
      expect(lastLibraryQuery()).toMatchObject({ species: "dog", identity: "Hermann" }),
    );

    const params = new URLSearchParams(window.location.search);

    expect(params.get("species")).toBe("dog");
    expect(params.get("identity")).toBe("Hermann");
    expect(params.has("sort")).toBe(false);
  });

  it("restores filters and sort from the URL on load", async () => {
    window.history.replaceState({}, "", "/library?species=dog&identity=Hermann&sort=reviewed_asc");

    render(<LibraryPage onNavigate={vi.fn()} />);

    await waitFor(() =>
      expect(lastLibraryQuery()).toMatchObject({
        species: "dog",
        identity: "Hermann",
        sort: "reviewed_asc",
      }),
    );
    expect(await screen.findByLabelText("Species")).toHaveValue("dog");
    expect(screen.getByLabelText("Pet")).toHaveValue("Hermann");
    expect(screen.getByLabelText("Sort")).toHaveValue("reviewed_asc");
  });

  it("restores the page offset from the URL without resetting it", async () => {
    mockLibrary(120);
    window.history.replaceState({}, "", "/library?offset=50");

    render(<LibraryPage onNavigate={vi.fn()} />);

    await waitFor(() => expect(lastLibraryQuery().offset).toBe(50));
  });

  it("clears the selection when a filter changes", async () => {
    mockLibrary(1);

    render(<LibraryPage onNavigate={vi.fn()} />);

    fireEvent.click(await screen.findByRole("button", { name: "View details for Hermann" }));
    expect(await screen.findByText("Portland, Oregon, USA")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Review status"), {
      target: { value: "unreviewed" },
    });

    await waitFor(() =>
      expect(screen.queryByText("Portland, Oregon, USA")).not.toBeInTheDocument(),
    );
  });
});

describe("LibraryPage Review bridge", () => {
  it("hides Review these when no species or pet is selected", async () => {
    mockLibrary(1);

    render(<LibraryPage onNavigate={vi.fn()} />);

    await screen.findByLabelText("Species");
    expect(screen.queryByRole("button", { name: "Review these" })).not.toBeInTheDocument();
  });

  it("navigates to a scoped Review queue for the current species/pet/date selection", async () => {
    mockLibrary(1);
    const onNavigate = vi.fn();
    window.history.replaceState({}, "", "/library");

    render(<LibraryPage onNavigate={onNavigate} />);

    fireEvent.change(await screen.findByLabelText("Species"), { target: { value: "dog" } });
    fireEvent.change(screen.getByLabelText("Pet"), { target: { value: "Hermann" } });
    fireEvent.change(screen.getByLabelText("Captured after"), {
      target: { value: "2026-01-01" },
    });

    const reviewThese = await screen.findByRole("button", { name: "Review these" });
    fireEvent.click(reviewThese);

    expect(onNavigate).toHaveBeenCalledTimes(1);
    const [path] = onNavigate.mock.calls[0];
    expect(path).toMatch(/^\/review\?/);
    const params = new URLSearchParams(path.split("?")[1]);
    expect(params.get("species")).toBe("dog");
    expect(params.get("identity")).toBe("Hermann");
    expect(params.get("captured_after")).toBe("2026-01-01");
  });

  it("restores an AND pet filter from repeated identity params and can remove it", async () => {
    window.history.replaceState({}, "", "/library?identity=Hermann&identity=Mina");
    render(<LibraryPage onNavigate={vi.fn()} />);

    await waitFor(() =>
      expect(lastLibraryQuery()).toMatchObject({
        identity: "Hermann",
        alsoIdentities: ["Mina"],
      }),
    );
    expect(new URLSearchParams(window.location.search).getAll("identity")).toEqual([
      "Hermann",
      "Mina",
    ]);
    expect(screen.queryByRole("button", { name: "Review these" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Remove Mina from filter" }));

    await waitFor(() => expect(lastLibraryQuery().alsoIdentities).toEqual([]));
    expect(new URLSearchParams(window.location.search).getAll("identity")).toEqual(["Hermann"]);
  });

  describe("batch tagging", () => {
    async function startSelecting() {
      mockLibrary(5);
      render(<LibraryPage onNavigate={vi.fn()} />);
      await screen.findAllByLabelText("View details for Hermann");
      fireEvent.click(screen.getByRole("button", { name: "Select photos" }));

      return screen.getAllByLabelText("Select Hermann");
    }

    async function choosePet(name: string, menu = "Set selected photos to") {
      fireEvent.click(screen.getByRole("button", { name: menu }));
      fireEvent.click(await screen.findByRole("menuitem", { name }));
    }

    it("tags the selected photos, reports what was skipped, and reloads", async () => {
      vi.mocked(api.tagPhotos).mockResolvedValue({
        identity: "Mina",
        applied: 1,
        skipped: 1,
        skips: [{ classification_id: 3, reason: "species-mismatch" }],
      });
      const photos = await startSelecting();
      const loads = vi.mocked(api.getLibrary).mock.calls.length;

      fireEvent.click(photos[0]);
      fireEvent.click(photos[1]);
      fireEvent.click(photos[2]);
      fireEvent.click(photos[1]);
      expect(screen.getByText("2 selected")).toBeInTheDocument();
      await choosePet("Mina");

      expect(await screen.findByRole("status")).toHaveTextContent(
        "Set 1 photo to Mina. Skipped 1 photo: 1 a different species.",
      );
      expect(api.tagPhotos).toHaveBeenCalledWith(MINA, [1, 3]);
      expect(vi.mocked(api.getLibrary).mock.calls.length).toBe(loads + 1);
      expect(screen.getByText("0 selected")).toBeInTheDocument();
    });

    it("can set photos to Unknown", async () => {
      vi.mocked(api.tagPhotos).mockResolvedValue({
        identity: null,
        applied: 5,
        skipped: 0,
        skips: [],
      });
      await startSelecting();

      fireEvent.click(screen.getByRole("button", { name: "Select page" }));
      await choosePet("Unknown (remove pet)");

      expect(await screen.findByRole("status")).toHaveTextContent("Set 5 photos to Unknown.");
      expect(api.tagPhotos).toHaveBeenCalledWith(null, [1, 2, 3, 4, 5]);
    });

    it("selects a range with Shift+click", async () => {
      const photos = await startSelecting();

      fireEvent.click(photos[3]);
      fireEvent.click(photos[1], { shiftKey: true });

      expect(photos.map((photo) => photo.getAttribute("aria-pressed"))).toEqual([
        "false",
        "true",
        "true",
        "true",
        "false",
      ]);
    });

    it("keeps the selection and explains when the change fails", async () => {
      vi.mocked(api.tagPhotos).mockRejectedValue(new Error("Couldn't update the selected photos"));
      const photos = await startSelecting();

      fireEvent.click(photos[0]);
      await choosePet("Hermann");

      expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't update");
      expect(screen.getByText("1 selected")).toBeInTheDocument();
    });

    it("leaves selection mode with Escape", async () => {
      const photos = await startSelecting();
      fireEvent.click(photos[0]);

      fireEvent.keyDown(window, { key: "Escape" });

      expect(screen.queryByRole("region", { name: "Selected photos" })).not.toBeInTheDocument();
      expect(screen.getAllByLabelText("View details for Hermann")).toHaveLength(5);
    });

    it("sets one open photo from the side panel, and keeps the grid while reloading", async () => {
      vi.mocked(api.tagPhotos).mockResolvedValue({
        identity: null,
        applied: 1,
        skipped: 0,
        skips: [],
      });
      mockLibrary(5);
      render(<LibraryPage onNavigate={vi.fn()} />);
      const photos = await screen.findAllByLabelText("View details for Hermann");
      fireEvent.click(photos[2]);

      // A reload that never finishes: the grid has to survive it to keep the scroll position.
      vi.mocked(api.getLibrary).mockReturnValue(new Promise(() => {}));
      const loads = vi.mocked(api.getLibrary).mock.calls.length;
      const panel = screen.getByRole("complementary", { name: "Photo actions" });
      await choosePet("Unknown (remove pet)", "Set this photo to");

      expect(await within(panel).findByRole("status")).toHaveTextContent("Set 1 photo to Unknown.");
      expect(api.tagPhotos).toHaveBeenCalledWith(null, [3]);
      await waitFor(() => expect(vi.mocked(api.getLibrary).mock.calls.length).toBe(loads + 1));
      expect(screen.getAllByLabelText("View details for Hermann")).toHaveLength(5);

      fireEvent.click(photos[0]);
      expect(screen.queryByRole("status")).not.toBeInTheDocument();
    });

    it("starts a range from the open photo with Select more", async () => {
      mockLibrary(5);
      render(<LibraryPage onNavigate={vi.fn()} />);
      fireEvent.click((await screen.findAllByLabelText("View details for Hermann"))[1]);

      fireEvent.click(screen.getByRole("button", { name: "Select more" }));
      expect(screen.getByText("1 selected")).toBeInTheDocument();

      fireEvent.click(screen.getAllByLabelText("Select Hermann")[3], { shiftKey: true });
      expect(screen.getByText("3 selected")).toBeInTheDocument();
    });

    it("drops selected photos that a reload takes out of view", async () => {
      vi.mocked(api.tagPhotos).mockResolvedValue({
        identity: "Mina",
        applied: 1,
        skipped: 0,
        skips: [],
      });
      const photos = await startSelecting();
      fireEvent.click(photos[0]);

      let finishReload = (_page: Awaited<ReturnType<typeof api.getLibrary>>) => {};
      vi.mocked(api.getLibrary).mockReturnValue(
        new Promise((resolve) => {
          finishReload = resolve;
        }),
      );
      await choosePet("Mina");
      await screen.findByRole("status");

      fireEvent.click(photos[0]);
      fireEvent.click(photos[1]);
      expect(screen.getByText("2 selected")).toBeInTheDocument();

      finishReload({ items: [buildEntry(2), buildEntry(3)], total: 2, limit: 50, offset: 0 });
      expect(await screen.findByText("1 selected")).toBeInTheDocument();
      await choosePet("Mina");
      await waitFor(() => expect(api.tagPhotos).toHaveBeenLastCalledWith(MINA, [2]));
    });

    it("reloads the page now shown when it changed while applying", async () => {
      let finishTagging = (_result: Awaited<ReturnType<typeof api.tagPhotos>>) => {};
      vi.mocked(api.tagPhotos).mockReturnValue(
        new Promise((resolve) => {
          finishTagging = resolve;
        }),
      );
      mockLibrary(120);
      render(<LibraryPage onNavigate={vi.fn()} />);
      fireEvent.click((await screen.findAllByLabelText("View details for Hermann"))[0]);
      await choosePet("Unknown (remove pet)", "Set this photo to");
      fireEvent.click(screen.getByRole("button", { name: "Next" }));
      await waitFor(() => expect(lastLibraryQuery().offset).toBe(50));
      const loads = vi.mocked(api.getLibrary).mock.calls.length;

      finishTagging({ identity: null, applied: 1, skipped: 0, skips: [] });

      await waitFor(() => expect(vi.mocked(api.getLibrary).mock.calls.length).toBe(loads + 1));
      expect(lastLibraryQuery().offset).toBe(50);
    });

    it("keeps the side panel in view while the page scrolls", async () => {
      await startSelecting();

      // Sticky at every width: beside the grid from `lg` up, and above it below that.
      expect(screen.getByRole("complementary", { name: "Photo actions" })).toHaveClass("sticky", "lg:sticky", "lg:top-6");
    });
  });
});
