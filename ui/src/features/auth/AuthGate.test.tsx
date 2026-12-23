import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getDogs } from "@/lib/api";
import { AuthGate } from "./AuthGate";
import { useAuth } from "./authContext";

function App() {
  const { required, signOut } = useAuth();
  return (
    <>
      <p>The app</p>
      {required && <button onClick={signOut}>Sign out</button>}
    </>
  );
}

function reply(status: number, body: unknown = null) {
  return { ok: status < 400, status, json: () => Promise.resolve(body) } as Response;
}

const server = vi.fn<(url: string) => Promise<Response>>();

function renderWith(responses: Record<string, Response | Error>) {
  server.mockImplementation(async (url) => {
    const response = responses[url];
    if (response instanceof Error) throw response;
    return response;
  });
  render(
    <AuthGate>
      <App />
    </AuthGate>,
  );
}

const SIGNED_OUT = reply(200, { required: true, signed_in: false });
const SIGNED_IN = reply(200, { required: true, signed_in: true });

describe("AuthGate", () => {
  beforeEach(() => {
    server.mockReset();
    vi.stubGlobal("fetch", server);
  });

  it("shows the app with no sign-out when the server has no password", async () => {
    renderWith({ "/api/auth/status": reply(200, { required: false, signed_in: true }) });

    expect(await screen.findByText("The app")).toBeInTheDocument();
    expect(screen.queryByText("Sign out")).not.toBeInTheDocument();
  });

  it("asks for the password, then shows the app", async () => {
    renderWith({
      "/api/auth/status": SIGNED_OUT,
      "/api/auth/login": reply(200, { required: true, signed_in: true }),
    });

    fireEvent.change(await screen.findByLabelText("Password"), { target: { value: "pw" } });
    expect(screen.queryByText("The app")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("The app")).toBeInTheDocument();
  });

  it("shows the server's reason when sign-in fails", async () => {
    renderWith({
      "/api/auth/status": SIGNED_OUT,
      "/api/auth/login": reply(401, { detail: "That password isn't right." }),
    });

    fireEvent.change(await screen.findByLabelText("Password"), { target: { value: "no" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("That password isn't right.");
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
  });

  it("returns to sign-in when a request finds the session has ended", async () => {
    renderWith({ "/api/auth/status": SIGNED_IN, "/api/dogs": reply(401) });
    await screen.findByText("The app");

    await act(async () => {
      await getDogs().catch(() => {});
    });

    expect(screen.getByLabelText("Password")).toBeInTheDocument();
  });

  it("signs out", async () => {
    renderWith({ "/api/auth/status": SIGNED_IN, "/api/auth/logout": reply(204) });

    fireEvent.click(await screen.findByText("Sign out"));

    await waitFor(() => expect(screen.getByLabelText("Password")).toBeInTheDocument());
  });

  it("shows the app when the status check fails", async () => {
    renderWith({ "/api/auth/status": new Error("offline") });

    expect(await screen.findByText("The app")).toBeInTheDocument();
  });
});
