<!--
Write the title as a Conventional Commit, such as "fix(sync): keep album order". It becomes the
commit message and decides the next version. See CONTRIBUTING.md.
-->

## Summary

<!-- What changes, and why. -->

Closes #

## Testing

<!-- How you checked it. For UI changes, include a screenshot without personal photos. -->

## Checklist

- [ ] Tests cover the change, and `./scripts/check.sh` passes
- [ ] Docs and the related spec are up to date
- [ ] If the database schema changed, there's a migration and `SCHEMA_VERSION` is increased
- [ ] If upgrading needs manual action, the title has `!` and the summary says what to do
