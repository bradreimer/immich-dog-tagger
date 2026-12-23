# Security policy

## Supported versions

Security fixes ship in the next release. Only the newest release is supported, so upgrade before
you report a problem that a later version may have fixed.

## Report a vulnerability

Don't open a public issue. Instead,
[report it privately](https://github.com/bradreimer/immich-dog-tagger/security/advisories/new)
through GitHub, and include:

- The version, from the sidebar or the image tag
- What an attacker could do, and what access they'd need
- Steps to reproduce it

Don't include real photos, API keys, or passwords.

One person maintains this project in their spare time, so expect a first reply within a week or
two.

## What to expect from the app

- The app is designed for a trusted network. Don't expose it directly to the internet.
- Without `APP_PASSWORD`, anyone who can reach the app can use it. That's documented behavior, not
  a vulnerability. Getting past a configured password is one.
- `state.db`, its backups, and `config.json` aren't encrypted. Protect them with file permissions.

To check that an image was built by this repository, see
[Choosing a version](docs/deployment.md#choosing-a-version).
