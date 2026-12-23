/** Where the source of this app is published. If you change the app and host it, point this at your source. */
const SOURCE_URL = "https://github.com/bradreimer/immich-dog-tagger";

/**
 * The source of the running version, which AGPL-3.0 section 13 requires a hosted app to offer.
 * Versions are `1.58.0` for a release, or `1.58.0+a1b2c3d` for an unreleased commit.
 */
export function sourceUrl(version: string | null): string {
  if (version === null) {
    return SOURCE_URL;
  }

  const [release, commit] = version.split("+");
  return `${SOURCE_URL}/tree/${commit ?? `v${release}`}`;
}
