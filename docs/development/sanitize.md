---
title: Sanitize a copy of production
description: Take the people out of a restored site with bench sanitize, so that a copy can go to someone who may not see the original.
order: 5
tags: [sanitize, restore, privacy, mariadb]
updated: 2026-12-31
---

`bench restore` [neutralizes](restore-from-production.md#neutralizing) a copy of production: it stops acting. It still holds every name, address and message. `bench sanitize` replaces those, in place, so that the copy can go to a contractor, a test server or an AI agent.

```bash
bench restore            # a neutralized copy of production
bench sanitize --plan    # what each column gets; changes nothing
bench sanitize           # do it
bench backup             # hand on its *-database.sql.gz, and nothing else
```

To *get* a copy that was sanitized on the server, without production's data on your machine at all, see [`bench pull`](restore-from-production.md#pull-a-sanitized-copy).

> [!CAUTION]
> It destroys data and cannot be undone. It refuses a site that is not neutralized (the scheduler on, or an Email Account that sends or receives), because that may be production.

| Flag            | Effect                                                              |
| --------------- | ------------------------------------------------------------------- |
| `--site <SITE>` | The site, instead of `$FRAPPE_SITE`.                                |
| `--plan`        | Print what each column gets, and change nothing. It prints no data. |
| `--strict`      | Also refuse when a single word of a name is left (see below).       |

## What it does

Text is blanked unless a rule keeps it or replaces it, so a field nobody has thought about loses its contents instead of leaking them. That includes custom fields, custom DocTypes and columns a removed field left behind.

| Data                                                    | What happens                                                                   |
| ------------------------------------------------------- | ------------------------------------------------------------------------------ |
| Numbers, dates, choices and check boxes                 | Stay, except for birth dates, blood groups and locations.                      |
| Names, emails, phone numbers, addresses                 | Replaced with made-up ones. The same value gets the same replacement everywhere. |
| Other text: notes, descriptions, tax numbers            | Blanked.                                                                       |
| Settings: roles, print formats, accounts, items, reports | Stay.                                                                          |
| Messages, logs, versions, sessions, tokens, webhooks    | Every row goes.                                                                |
| Uploaded files                                          | Their records and folders go. The files themselves stay on disk.                |

A Frappe record is often named after a person, and the name is its key: the customer `Ada Birch`, or a user's email address. Those records are renamed, together with every link, dynamic link and child row that points at them. Records with a numbered name, such as `ACC-SINV-2026-00001`, keep it.

Afterwards every user signs in with the password `admin`. A user's address is a made-up one: `bench --site $FRAPPE_SITE mariadb -e "select name from tabUser"` lists them, and `Administrator` stays.

It all happens in one transaction. Before it is committed, the text that was kept is searched for the values that were replaced. A full name, an email address or a phone number that is still there undoes the whole of it, and the report names the column, never the value:

```text
bench sanitize: real values are still in what the rules keep. Nothing was changed.
  tabReport.query: name or address (1 value(s))
```

A single word of a name, as in a report called "Sales to Birch", is only a warning, because it is as often an ordinary word. Look at each one, or use `--strict`.

## Rules for an app

frappe-nix ships rules for Frappe, ERPNext and HRMS ([`lib/sanitize/sanitize.toml`](../../lib/sanitize/sanitize.toml)). An app adds its own in `<app>/<app>/sanitize.toml`, beside its `hooks.py`. The apps are read in the order they are installed, and the later one wins.

```toml
config = ["Parking Zone"]                  # record types that are settings: their text stays
numbered = ["Parking Event"]               # named by a number or a random id: their names stay
empty = ["Parking Chat"]                   # record types whose rows go
keep = ["Parking Ticket.reason_code"]      # fields whose text stays
clear = ["Parking Ticket.issued_near"]     # fields that go, numbers and dates included
allow = ["Test Customer"]                  # made-up values that may be left

[fake]                                     # fields that get a made-up value
"Parking Ticket.driver" = "name"

[shipped]                                  # which rows of a settings type came with an app, as SQL
"Parking Zone" = "is_standard = 1"
```

Patterns are `DocType.fieldname` with `*` and `?`. A site-wide default is `DefaultValue.<key>`: `clear` drops it, and `keep` keeps one that would have gone. The kinds of `[fake]` are `name`, `first`, `last`, `email`, `phone`, `street`, `city`, `zip`, `code` and `blank`. Text in `[shipped]` rows is nobody's name, so it is not searched, and the same phrase elsewhere is not reported.

## On a server

`bench sanitize` needs a bench. Where a server makes the copy, [`lib.sanitizeCopy`](../reference/README.md#libsanitizecopy) builds `frappe-sanitize-copy`, which needs only a MariaDB server that has one:

```bash
frappe-sanitize-copy erp_example_com --socket /run/copy/db.sock --user copier --yes
```

It follows the same rules, those of the bench's apps included, and refuses for the same reasons. Two things differ:

- It neutralizes the copy too, in the same transaction, since nothing has done so yet. So it cannot tell a copy from production: give it a throwaway server on a copy of the files, never the site's own. It does not run without `--yes`.
- What it prints is fit for a log. A database error is given by its number, because MariaDB's own words can quote a row.

## What it does not promise

- The company itself is not hidden: its name, products, price lists, accounts and departments are settings, and stay.
- Dates, amounts and who bought what stay. Somebody who knows that one customer ordered one unusual item on one day can still recognize them.
- The search finds what it knows: names, addresses, emails and phone numbers that were in a field for them. A person who appears only inside a kept setting is not found.
- Only the database is sanitized. Hand on the `*-database.sql.gz` of a new backup. The `*-site_config_backup.json` beside it can hold [production's encryption key](restore-from-production.md), and the uploads and older backups in `sites/` and MariaDB's data directory still hold real data.
