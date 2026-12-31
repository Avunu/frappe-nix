---
title: Operate a deployed site
description: Create or restore a site on a services.frappe-nix host, deploy upgrades with snapshot-protected migrations, tune the runtime and find where things live.
order: 4
tags: [operations, migrations, backups, runtime-tuning]
updated: 2026-10-16
---

This page covers the operational side of a [`services.frappe-nix`](nixos-service.md) host: getting a site installed, upgrading it safely, tuning the runtime and knowing where the state is.

## Create or restore the site

The module deploys code and configuration. It does not install a site. On the first deploy the database exists but has no tables, so the migrate unit logs that the site is not installed and exits cleanly. Other sites on the host are unaffected.

The module installs a `bench` wrapper on the system `PATH`. With exactly one enabled site it selects that site automatically. With several, set `FRAPPE_SITE` yourself:

```bash
sudo env FRAPPE_SITE=site1.example.com bench migrate
```

From a root shell the wrapper does not run as root. It runs the command as a transient systemd unit, as the service user (`frappe`) and with the units' `PATH`, so whatever it writes (the site's files, backups, the runtime bench tree) stays owned by `frappe`. On a terminal it gets one, so `bench console` and `bench mariadb` stay interactive. Otherwise stdin and stdout pass through, so `bench mariadb < dump.sql` works, and the wrapper exits with the command's status. Of the caller's environment only `FRAPPE_SITE` is carried across. The service user itself, and any other user, runs the wrapper in place. For `restore`, `migrate`, `console` and `clear-cache` it passes `--site` for you.

To load an existing database, restore an SQL backup:

```bash
sudo env FRAPPE_SITE=site1.example.com bench restore <SQL_FILE_PATH>
```

The command runs as `frappe`, so the file must be readable by `frappe`: not under `/root`, for example.

To create a brand-new site, run `bench new-site` on the host, as the module's own migrate message instructs:

```bash
sudo env FRAPPE_SITE=site1.example.com bench new-site site1.example.com --force --admin-password <ADMIN_PASSWORD>
```

`FRAPPE_SITE` tells the wrapper which site directory to use, so set it even though it repeats the site name. Two things differ from a stock bench:

- The wrapper adds `--no-setup-db`, and says so on stderr. The site's database and its user already exist: the module creates them for `database.createLocally`, and for an external database they are yours, named by the `database.*` options. Frappe's default would create them again over a MariaDB root login. A local MariaDB lets only OS root log in as root, through `unix_socket`, and the wrapper runs as `frappe`. The wrapper adds the flag only for a site declared in `services.frappe-nix` whose `site_config.json` has a database name and password. It adds nothing when you pass any of Frappe's database flags yourself (`--db-root-username`, `--db-root-password`, `--db-host`, `--setup-db` and the rest), and then the command runs exactly as you typed it.
- `--force` is required, and the wrapper never adds it. `frappe-init-<SITE>` has already created the site directory and its `site_config.json`. Without the flag, Frappe stops with `Site … already exists`. Frappe keeps that `site_config.json`. Do not pass `--force` for a site that is already installed: it drops and recreates Frappe's core tables in the existing database.

If a `bench new-site` fails, Frappe removes the whole site directory, `site_config.json` included. Run `sudo systemctl restart frappe-init-<SITE>.service` to recreate them before you try again.

After either route, run `nixos-rebuild switch` again, or restart the migrate unit:

```bash
sudo systemctl restart frappe-migrate-site1.example.com.service
```

The migrate unit records a build marker only after a successful migration, so it runs again even if the build has not changed.

## Safe migrations on deploy

To upgrade apps, update the bench input and rebuild:

```bash
nix flake update bench
sudo nixos-rebuild switch --flake .#<HOST_NAME>
```

Whenever a new build is deployed, the `frappe-migrate-<SITE>` oneshot runs `bench migrate` for each site. It re-runs only when the build actually changes. The last migrated build's store path is recorded in `<siteDir>/.frappe-migrate-build`, and re-migration is skipped when it is unchanged. Either way, the unit first drops the cached map of asset file names (`assets_json`) from Redis, so a Redis started from an older dump cannot make pages ask for files this build does not have.

A site whose database holds **no tables** has never been installed. It is a fresh deploy waiting on `bench new-site`, or a host that lost its local database state while the site directory, on shared storage, survived. `bench migrate` cannot run there. It dies on its first query, `Table '<db>.tabDefaultValue' doesn't exist`. Installing or restoring a site is an operational step, so the unit says what is missing and exits 0 rather than failing activation, because one uninstalled site must not block every other site's deploy, on every deploy. No build marker is recorded, so the first deploy after the restore migrates even if the build has not changed.

Frappe migrations perform DDL (`CREATE` and `ALTER TABLE`), which auto-commits in MariaDB and cannot be rolled back in a transaction. The unit therefore wraps the migration in a physical snapshot instead:

1. **Snapshot.** `mysqldump --single-transaction` of the site database, gzipped, to `<siteDir>/snapshots/premigrate-<SITE>-<TIMESTAMP>.sql.gz`, readable only by its owner: the file is created with mode 0600, in a 0700 directory. Nothing else the migrate writes is made private. Files it writes for nginx to serve, such as the Website Theme CSS that `bench migrate` regenerates under `public/files`, stay readable by the service group. If the snapshot cannot be taken, the migration is aborted. It never migrates without a safety net.
2. **Verify.** The snapshot is read back before anything relies on it: gzip's own check, and mysqldump's closing `-- Dump completed` line, which a dump cut short by a lost connection or a full disk does not have. A snapshot that fails is removed and the migration is aborted, as in step 1.
3. **Migrate.** `bench --site <SITE> migrate`, with the site in maintenance mode.
4. **On success.** Clear maintenance mode, record the build and prune old snapshots.
5. **On failure.** Restore the snapshot by dropping all current tables and re-importing the dump, **leave the site in maintenance mode**, log `MIGRATION FAILED` to the journal, and exit non-zero, so the unit shows `failed`. The database is returned to its pre-migrate state. A failed migration keeps its snapshot; only a success prunes.

With `migrate.offline.enable`, step 3 is preceded by an online alteration of the large tables the migrate is about to alter, under the same snapshot and maintenance mode. A failure there takes the failure path in step 5. See [Migrate large tables online](../development/online-migrations.md).

The flow is [nix-devops](https://github.com/Avunu/nix-devops)'s, the one odoo-nix runs too (its `lib.nixos.migrate`); the steps in it are this module's. Its messages read `frappe-migrate(<SITE>): …`, and the errors are at priority `err`.

The unit runs as the `frappe` user with the site's own database credentials, so it needs no database root and works for both locally created and externally managed databases.

> [!NOTE]
> Writes that land between the snapshot and the moment maintenance mode turns on are not in the snapshot. The site's runtime unit is ordered after the migrate unit but does not require it, so a failed migration does not stop the site from starting. Maintenance mode is what keeps visitors off the old schema.

If a migration fails, read the error, fix the problem and deploy again. Recover with a fixed forward deploy, or return to the previous system generation with `nixos-rebuild switch --rollback`.

```bash
journalctl -u frappe-migrate-site1.example.com -p err
```

### Install new apps on deploy

`bench migrate` upgrades the apps a site already has. An app added to the bench is in the package after the next deploy, but not on the site, until someone runs `bench install-app`. To have the deploy do it:

```nix
services.frappe-nix.sites."site1.example.com".installApps = {
  enable = true;
  except = [ "insights" ];   # in the bench, but not wanted on this site
};
```

After `bench migrate`, the unit then runs `bench install-app` for every app in `sites/apps.txt` that the site lacks. This is the production counterpart of the dev shell's [`appsReconcile.enable`](../development/apps.md#installed-app-drift).

- **The first deploy catches up.** It installs everything the site lacks, not only apps added later. Compare `bench list-apps` with `sites/apps.txt` first, and name the ones you do not want in `except`. It runs even if the build has not changed.
- **A failed install is a failed migration.** The snapshot comes back and the site stays in maintenance mode, as in step 5 above. Try a new app on a copy of the site first.
- **It never uninstalls.** Uninstalling deletes the app's data, so run `bench uninstall-app` yourself, before the app leaves the bench.

### Tune or disable migration

| Option                         | Default  | Effect                                                                           |
| ------------------------------ | -------- | -------------------------------------------------------------------------------- |
| `migrate.enable`               | `true`   | Run `bench migrate` on each new build.                                           |
| `migrate.snapshot`             | `true`   | Take the pre-migrate dump.                                                       |
| `migrate.rollbackOnFailure`    | `true`   | Restore the dump on failure. Needs `snapshot`.                                   |
| `migrate.maintenanceMode`      | `true`   | Use maintenance mode around the migration. It is left on if the migration fails. |
| `migrate.snapshotRetention`    | `3`      | Snapshots kept per site under `<siteDir>/snapshots`.                             |
| `migrate.offline.enable`       | `false`  | Alter large tables online before `bench migrate`. Needs the `TRIGGER` privilege. |
| `migrate.offline.rowThreshold` | `100000` | Rows at which a table is altered online.                                         |

> [!TIP]
> A snapshot of a very large database on every deploy is expensive in time and disk. Weigh that against losing the safety net before you set `migrate.snapshot = false`. If you set `migrate.enable = false`, run `bench migrate` yourself after each deploy.

## Tune the runtime

The unified runtime exposes its limits as options. The defaults are:

| Option                         | Default | Meaning                                                                                          |
| ------------------------------ | ------- | ------------------------------------------------------------------------------------------------ |
| `runtime.jobThreads`           | `4`     | Concurrent background jobs inside the runtime process.                                           |
| `runtime.webThreads`           | `0`     | Concurrent web requests. `0` keeps the runtime's own default. Size the database pool against it. |
| `runtime.restartAfterRequests` | `5000`  | Graceful restart after this many web requests. `0` disables it.                                  |
| `runtime.restartAfterJobs`     | `500`   | Graceful restart after this many background jobs. `0` disables it.                               |
| `runtime.restartIdleSeconds`   | `300`   | Graceful restart after this much idle time. `0` disables it.                                     |
| `runtime.requestDrainSeconds`  | `60`    | How long a stop waits for in-flight web requests.                                                |
| `runtime.jobDrainSeconds`      | `600`   | How long a stop waits for a job in progress.                                                     |
| `runtime.extraArgs`            | `[ ]`   | Extra arguments appended to the `frappe-runtime` command line.                                   |

A restart the runtime does by itself (after the requests, jobs or idle time above, or on `SIGHUP`) loses no request. The site keeps serving until the jobs in progress are done; then the process replaces itself with its listening socket still open, and requests that arrive meanwhile wait until it is back. Stopping or restarting the unit, as a deploy does, still takes the site down.

The unit's stop timeout is derived from the two drain values plus 30 seconds, 690 seconds with the defaults, so systemd outlasts the drain and does not `SIGKILL` partway through. A restart during a deploy can therefore wait that long for a running job.

To go back to separate units, set `runtime.enable = false`. You then get `frappe-web-<SITE>` (gunicorn), `frappe-scheduler-<SITE>`, `frappe-socketio-<SITE>` and one `frappe-worker-<QUEUE>-<SITE>` per queue. In that mode `web.workers` (default `4`) sets the number of gunicorn workers, and `workers` chooses the queues. With the runtime, `workers` is passed as `--queue`.

## Where things live

| Path                               | Contents                                                                       |
| ---------------------------------- | ------------------------------------------------------------------------------ |
| `/var/lib/frappe/<SITE>/sites`     | The site's `sites` directory, including `site_config.json` and uploaded files. |
| `/var/lib/frappe/<SITE>/bench`     | The runtime bench tree, linked to the store package.                           |
| `/var/lib/frappe/<SITE>/snapshots` | Pre-migrate database dumps.                                                    |

That is the default `siteDir`. Back up the site directory and the database. The service `PATH` already includes `git`, `gzip`, `tar`, `bash` and the MariaDB client tools that Frappe's own backup code needs. Add anything else your custom apps call through `extraPath`, such as `pkgs.gnupg` if you enable backup encryption.

For the journal, see [Logging](logging.md).
