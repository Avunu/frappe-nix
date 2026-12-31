---
title: Listing
description: "The listing file, the tagline, the README blocks, the icons, screenshots and demo that go with them, and the keys that no longer do anything."
order: 7
tags: [app-standards, marketplace]
updated: 2026-12-31
---

The `listing` module holds an app's public description: the `marketplace/listing.toml` file, the tagline, the README blocks, and the icons, screenshots and demo that go with them. The directory keeps its old name, `marketplace/`; it has not been renamed, so every path on this page still says `marketplace/`. The `readme`, `icons`, `screenshots` and `demo` modules are separate, and each one applies to the parts it names. They are off in the built-in profiles: an app or an organisation profile turns them on. Everything an organisation decides, such as the publisher, the e-mail, the licence and the URL patterns, comes from the profile's `[org]` table, never from frappe-nix.

```toml
# pyproject.toml, or an org profile's profile.toml
[tool.frappe-nix.listing]
enable = true
approved = false         # app-only; true once the listing is approved: the README links it
```

`listing` needs `metadata`. The README blocks are rendered only when `marketplace/listing.toml` exists.

`approved` is set in the app's own `pyproject.toml`, and a profile cannot set it. An app sets it once Frappe has approved its listing on Frappe Cloud; only then does the README tell readers to install it from the Frappe marketplace.

## The files

| File | Owner | What |
|---|---|---|
| `marketplace/listing.toml` | the app | The listing: title, tagline, type, category, URLs. `frappe-init --sync --init-listing` seeds it once from the profile's URL templates. |
| `README.md` | the app, except six blocks | The `readme` module renders the blocks between `<!-- frappe-nix:begin <name> -->` and `<!-- frappe-nix:end <name> -->`. |
| `marketplace/screenshots.ts` | the app | The screenshot spec ([Screenshots](screenshots.md)). |
| `marketplace/shots.d.ts` | sync | The spec's types, kept in step with frappe-nix. |
| `<app>/public/images/<app>-symbolic.svg`, `<app>-logo.svg` | the app | The icon pair ([Icons](icons.md)). |

`listing.toml`:

```toml
schema = 1
title = "Example Board for Frappe"         # at most 40 characters; marks only as "… for X" or "… via X"
tagline = "Kanban boards for any Frappe doctype, with swimlanes and WIP limits"   # 40 to 80, no final period
type = "extension"                         # application | extension | integration | utility
category = "Extensions"                    # Applications | Compliance | Developer Tools | Extensions | Integrations | Utilities
categories = ["Productivity"]
website = "https://example.org/apps/example_board/"
documentation = "https://example-board.docs.example.org/"
apps_screen = false                        # true needs [apps_screen_entry] route and has_permission
```

## The tagline

While `listing` is on, the tagline is the app's one-line description everywhere it appears. `[project].description` in `pyproject.toml` is the tagline: sync writes it, and `sync --check` reports drift when they differ. The same text goes into `package.json`'s `description`, `hooks.py`'s `app_description`, the README header, and the GitHub About text. `repo apply` sets the About text, and the A3 audit compares it.

## The README blocks

With `readme` on (it needs `listing`), sync renders six blocks into `README.md`, in this order: `header` (logo, title, tagline, badges, the hero screenshot), `compatibility`, `installation`, `support`, `development` and `license`. Your own sections go between them. A missing or out-of-order marker is exit 2, and `frappe-nix listing readme --check` (or `frappe-init --check`) reports an edited block as drift. The blocks are written in the form the markdown formatter leaves alone, so oxfmt and sync never fight over them.

The values come from the profile: `org.license` and `org.copyright-holder` (required), `org.email`, `org.support-url`, `org.docs-url`, `org.dev-docs-url`, `org.repo-url` (a template with `{repo}`, for an organisation off GitHub), `org.readme.badges` and `org.readme.links`, `readme.install-ref`, and the app's `listing.approved`. The installation block starts with "On Frappe Cloud, install it from the Frappe marketplace" and the listing's link only when `listing.approved` is true; otherwise it gives only the `bench get-app` commands. When `org.docs-url` is set, the header gets a documentation badge after the Frappe badge and the support block's first line links the documentation site, the same URL the listing's `documentation` names; with it empty, as in `recommended` and `minimal`, neither appears. Under `releases.branching = "main+tags"` the installation line names the released tag inside release-please's version markers, and `README.md` is a release-please extra file, so the release pull request moves it.

An organisation replaces a block's template with `templates/readme/<block>.md.j2` in its profile; the template gets the same context, plus `readme` with the values above already worked out.

## Icons, screenshots and demo

The icon files are described on [Icons](icons.md). The screenshot spec and the demo site that feeds it are described on [Screenshots](screenshots.md). `frappe-nix listing readme` renders the README blocks, and `frappe-init --sync --init-listing` seeds `listing.toml`.

## Deprecated keys

These profile and app keys are still accepted, with a warning, and do nothing. A later release refuses them.

- `listing.publish`
- `listing.registry-upstream`
- `listing.registry-fork`
- `listing.getapp-check`

Remove them from `pyproject.toml` and from any org profile.
