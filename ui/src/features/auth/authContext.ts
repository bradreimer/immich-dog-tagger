import { createContext, useContext } from "react";

export interface Auth {
  /** Whether this server has a password, and so whether signing out means anything. */
  required: boolean;
  signOut: () => void;
}

export const AuthContext = createContext<Auth>({ required: false, signOut: () => {} });

export function useAuth(): Auth {
  return useContext(AuthContext);
}
