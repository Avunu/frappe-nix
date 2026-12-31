"""``frappe-nix listing``: the app's listing file and the README blocks (spec §2.19).

- ``readme``: the README generated blocks, rendered by the sync engine (``handler: readme``);
- ``target``: the app a command looks at, resolved once;
- ``output``: GitHub workflow command escaping, used by ``icon``.

The listing file (``marketplace/listing.toml``) supplies the tagline, which sets the package's
description, the hooks' ``app_description``, the README header and the GitHub About text.
Every organisation value (publisher, e-mail, licence, URL templates) comes from the app's
resolved configuration (S37), never from a constant here.
"""
