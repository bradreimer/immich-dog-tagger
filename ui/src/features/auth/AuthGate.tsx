import { useCallback, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { getAuthStatus, signOut, SIGNED_OUT_EVENT } from "@/lib/api";
import type { AuthStatus } from "@/types/auth";
import { AuthContext } from "./authContext";
import { SignInPage } from "./SignInPage";

// If the check itself fails, show the app: the server still enforces sign-in, and each page
// already explains when it can't reach the server.
const UNKNOWN_STATUS: AuthStatus = { required: false, signed_in: true };

/** Shows the sign-in page in place of the app when the server requires it. */
export function AuthGate({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus | null>(null);

  useEffect(() => {
    getAuthStatus()
      .then(setStatus)
      .catch(() => setStatus(UNKNOWN_STATUS));
  }, []);

  const showSignIn = useCallback(
    () => setStatus({ required: true, signed_in: false }),
    [],
  );

  useEffect(() => {
    window.addEventListener(SIGNED_OUT_EVENT, showSignIn);

    return () => window.removeEventListener(SIGNED_OUT_EVENT, showSignIn);
  }, [showSignIn]);

  const auth = useMemo(
    () => ({
      required: status?.required ?? false,
      // Stay in the app if this fails, because the browser is still signed in.
      signOut: () => void signOut().then(showSignIn, () => {}),
    }),
    [status, showSignIn],
  );

  if (status === null) {
    return null;
  }

  if (!status.signed_in) {
    return <SignInPage onSignedIn={() => setStatus({ required: true, signed_in: true })} />;
  }

  return <AuthContext.Provider value={auth}>{children}</AuthContext.Provider>;
}
