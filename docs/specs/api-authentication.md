# API and web UI authentication

Tracking issue: [#444](https://github.com/bradreimer/immich-dog-tagger/issues/444).

## Purpose

Let an operator require a password, so that being on the same network isn't enough to read or
change photo data.

## User story

As an operator, I want to require a password for the app, so that other people and devices on my
network can't use it.

## Goals

- One setting turns on protection for the whole API and web UI.
- A new API route is protected unless someone deliberately makes it public.
- Existing deployments keep working without changes.

## Non-goals

- Multiple users, roles, or per-user review history.
- OAuth or OIDC. A reverse proxy can provide these in front of the app.
- Encrypting traffic. Use a reverse proxy with TLS.
- Tokens for scripts. A script can sign in and keep the cookie, or use the CLI.

## Requirements

- `APP_PASSWORD`, or the file that `APP_PASSWORD_FILE` names, sets the password. Setting both, or
  naming an empty or unreadable file, stops the server from starting.
- With no password set, behavior doesn't change, and the server logs a warning on startup.
- With a password set, every route returns 401 without a valid session, except `/health`,
  `/auth/status`, `/auth/login`, and `/auth/logout`. Without a session, `/health` returns only
  its status.
- Signing in sets a signed session cookie that lasts 30 days. Scripts on the page can't read it,
  other sites can't send it, and it's HTTPS-only when the request arrived over HTTPS.
- Requests that change data are refused when the browser reports that they came from another
  origin.
- After 10 failed attempts in a minute, further attempts are refused until the minute passes.
- The password check and the session signing key use scrypt, so a leaked `session.key` and cookie
  don't make the password easy to guess.
- Changing the password, or deleting `session.key` from the state directory, signs everyone out.
- The web UI shows a sign-in page when the server requires one, including when a session ends
  partway through, and it offers **Sign out** in the sidebar.

## Acceptance criteria

- Given a password, every route that isn't listed above returns 401 without a session.
- Given the right password, the UI opens, and it stays signed in after the server restarts.
- Given the wrong password, the sign-in page says so and no cookie is set.
- Given no password, no sign-in page or **Sign out** button appears.

## Open questions

- Whether to require a password by default. That would be a breaking change, so it would need a
  major version.
