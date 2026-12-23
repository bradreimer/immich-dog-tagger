# Development workflow

## Flow

Idea → spec → ticket → implementation → tests → documentation update → commit → release

## Before starting work

- Check [docs/specs/](specs/) for a spec covering the change. Write one first if it affects
  user-facing behavior, workflow, or cross-cutting architecture.
- Check GitHub Issues for a matching ticket, or open one with the template that fits: "User
  Story" (`.github/ISSUE_TEMPLATE/user_story.md`), "Bug Report"
  (`.github/ISSUE_TEMPLATE/bug_report.md`), or "Feature Request"
  (`.github/ISSUE_TEMPLATE/feature_request.md`) for an idea that isn't scoped yet.
- Update [docs/status.md](status.md) if this changes work in progress or a known issue.

## Commits

Small, focused, one logical change per commit:

```text
feat(review): add review queue statistics
fix(api): handle missing crop image
```

## Testing

Before committing:

```bash
uv run ruff check --fix .
uv run ruff format
uv run pytest -q
```

For UI changes:

```bash
npm run build
npm run lint
```

## Releases

Releases follow [Semantic Versioning](https://semver.org/) and are automated with release-please.
See [specs/release-and-image-publishing.md](specs/release-and-image-publishing.md) for the rules.

1. Merge pull requests with Conventional Commit titles. Each merge publishes the `edge` images.
2. release-please keeps a pull request titled `chore: release X.Y.Z` up to date with the version
   and changelog.
3. When you're ready, review and merge that pull request. This creates the tag and GitHub Release,
   then publishes the versioned images and `latest`.

If publishing fails after the GitHub Release exists, open the failed **Release** run in GitHub
Actions and select **Re-run failed jobs**.

To choose a different version, merge a commit with a `Release-As: X.Y.Z` footer.

### One-time setup

- Settings > Actions > General: allow GitHub Actions to create and approve pull requests.
- Settings > General: allow squash merging only, and use the pull request title for the commit.
- Settings > Advanced Security: turn on private vulnerability reporting, which
  [SECURITY.md](../SECURITY.md) links to, and Dependabot alerts and security updates.
- Settings > Rules: require the `PR title` and `Image build` checks on `main`, along with
  `Python checks`, `Upgrade check`, and `UI checks`.
- Recommended: create a GitHub App with read and write access to contents, issues, and pull
  requests. Install it on this repository, then save its client ID as the `RELEASE_APP_CLIENT_ID`
  variable and its private key as the `RELEASE_APP_PRIVATE_KEY` secret. Without it, CI doesn't
  start on the release pull request until you close and reopen it.
