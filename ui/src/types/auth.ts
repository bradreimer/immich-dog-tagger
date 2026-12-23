export interface AuthStatus {
  /** False when the server has no password, in which case everyone counts as signed in. */
  required: boolean;
  signed_in: boolean;
}
