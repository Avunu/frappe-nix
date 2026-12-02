# devenv shell module for Frappe bench projects.
# Configures services, processes, environment, and scripts.
#
# `topLevel@` captures the flake-level module arguments so the perSystem body
# below can reach `topLevel.config.frappe-nix.secrets` — declared in
# ./secrets.nix, which has to be top-level because agenix-shell's own secret
# options are. The inner functions rebind `config` to the perSystem config, so
# the outer one needs a name of its own.
topLevel@{
  lib,
  flake-parts-lib,
  inputs,
  ...
}:
let
  inherit (lib)
    mkOption
    mkEnableOption
    types
    literalExpression
    ;
  inherit (flake-parts-lib) mkPerSystemOption;

  # A removed option, frappe-nix.<path>. Not lib.mkRemovedOptionModule: it
  # reports through `assertions`, which perSystem has none of. Defining one
  # puts its message on `removals`, and the config below fails the shell's
  # evaluation with all of them. The names 1.x renamed and kept as aliases
  # went in 2.0.0; each is refused naming its replacement
  # (docs/development/upgrading.md, "1.x to 2.0").
  removed =
    path: instead:
    { options, ... }:
    let
      full = [ "frappe-nix" ] ++ path;
      opt = lib.getAttrFromPath full options;
    in
    {
      options = lib.setAttrByPath full (mkOption {
        type = types.anything;
        visible = false;
        description = "Removed: ${instead}";
      });
      config.frappe-nix.removals = lib.optional opt.isDefined "The option `${lib.showOption full}' defined in ${lib.showFiles opt.files} has been removed. ${instead}";
    };

  # renamedApps/replacedApps: OLD = NEW, both app names. attrsOf checks only
  # the values; the names go into the migrate and reconcile scripts too.
  appPairs =
    let
      appName = "[a-z][a-z0-9_]*";
    in
    types.addCheck (types.attrsOf (types.strMatching appName)) (
      pairs: lib.all (old: builtins.match appName old != null) (lib.attrNames pairs)
    )
    // {
      description = "attribute set of app names (OLD = NEW), each matching [a-z][a-z0-9_]*";
    };

  # Per-bench port offset, 0..899, hashed from the bench name: python-devops-nix's
  # lib.ports, which every port below comes from.
  #
  # NOT from the project path, though that is the obvious choice and is what
  # devenv itself hashes for DEVENV_RUNTIME. In bench mode the web port has to be
  # written into sites/common_site_config.json — realtime/utils.js reads
  # webserver_port straight out of the JSON and no env var can reach it — and
  # that file is committed. A path-derived port would therefore differ in every
  # clone and dirty the worktree forever. `name` is committed in the bench's
  # own flake.nix, so every clone on every machine derives the same number.
  #
  # The port each service ends up with is decided at `devenv up`, not here:
  # devenv's port allocator is the identity under its flake integration, so
  # what this module evaluates is the *preferred* port, where the lease
  # (lib/port-lease.py, the frappe-ports process) starts looking. On a free
  # port that is the port. On a taken one an app-mode bench moves up to
  # ports.span ports along, and a bench-mode one, whose web port is committed,
  # refuses (ports.strict). App mode also salts a linked worktree's offset with
  # its path, and FRAPPE_NIX_PORT_OFFSET picks one by hand, so two checkouts
  # rarely want the same ports in the first place; see the `ports.offset` option.
  ports = inputs.python-devops-nix.lib.ports;
  portVariable = {
    label = "frappe-nix";
    variable = "FRAPPE_NIX_PORT_OFFSET";
  };
  # Parsed once, here, so a bad value warns once: lib.ports.options gets the
  # parsed value back as a string (never a bad one), and portOffsetOf the number.
  envPortOffset = ports.parseEnvOffset portVariable (builtins.getEnv portVariable.variable);
  # Each service's base; its port is the base plus the offset in force. `http`
  # is nginx's (or, with sockets off, the web server's); `db` names MariaDB's
  # allocated but unbound port under sockets; smtp, mailUi and pop3 are
  # Mailpit's, the mailpit.* defaults.
  portBases = {
    http = 8000;
    db = 3306;
    socketio = 9000;
    smtp = 19000;
    mailUi = 20000;
    pop3 = 21000;
  };
  # The offset a perSystem frappe-nix config resolves to. FRAPPE_NIX_PORT_OFFSET
  # is app mode's only (spec §5.12): bench mode writes the web port into its
  # committed sites/common_site_config.json, so it keeps `ports.offset`.
  portOffsetOf =
    fcfg:
    if fcfg.app.enable then
      ports.effectiveOffset envPortOffset fcfg.ports.offset
    else
      fcfg.ports.offset;

  # The same python/nodejs/requires-python/override-dependencies matrix
  # `frappe-init` scaffolds a bench from. App mode picks a row by name rather
  # than making the consumer restate all four.
  presets = builtins.fromJSON (builtins.readFile ../lib/frappe-presets.json);

  # PEP 503: a run of `-`, `_` or `.` collapses to a single `-`. Used for names
  # frappe-nix derives itself; the keys that land in [tool.uv.sources] are
  # written by lib/frappe-workspace.py, whose normaliser is the one uv's
  # resolution has to agree with.
  normalizeDist =
    n:
    lib.toLower (
      lib.concatStringsSep "-" (
        lib.filter (s: s != "") (lib.filter builtins.isString (builtins.split "[-_.]+" n))
      )
    );
in
{
  options.perSystem = mkPerSystemOption (
    {
      config,
      pkgs,
      ...
    }:
    {
      # The names 1.x renamed (python-devops-nix docs/conventions.md, Identity
      # options, Restore, devguard and the development shell option tree),
      # kept as aliases until 2.0.0 and refused since.
      imports = [
        (removed [ "benchName" ] "The project's identity is `name`.")
        (removed [ "siteName" ] "The default site is `defaultSite`.")
        (removed [ "restore" "withFiles" ] "It is restore.files.")
        (removed [ "devguard" "scheduler" ]
          "The job denylist is devguard.jobs.{enable,blockServerScripts,extraBlocked} (extraBlockedJobs is extraBlocked)."
        )
        # The development shell option tree: what the shell does on a change
        # is `watch`, the catcher is `mailpit`, and `devguard` is policy only.
        (removed [ "runtime" "dev" ] "It is watch.python.")
        (removed [ "assets" ] "assets.reassert.{hooks,debounceMs} is watch.reassert.{hooks,debounceMs}.")
        (removed [ "devguard" "mail" "smtpPort" ] "It is mailpit.port.")
        (removed [ "devguard" "mail" "pop3" ] "It is mailpit.pop3.{enable,port,user,password}.")
        # The container packages' old names (runtime, nginx, bench-cli, …)
        # went with the switch that kept them.
        (removed [ "containers" "aliases" ]
          "The packages are container-<role> only (container-runtime, container-nginx, container-bench, …); remove the option."
        )
      ]
      ++ map (name: removed [ "devguard" "mail" name ] "It is mailpit.${name}.") [
        "host"
        "port"
        "httpPort"
      ];

      options.frappe-nix = {
        enable = mkEnableOption "Frappe bench devenv shell";

        removals = mkOption {
          type = types.listOf types.str;
          default = [ ];
          internal = true;
          description = "Removed options in use: evaluating the shell's config fails with all of them.";
        };

        tui = mkOption {
          type = types.nullOr types.package;
          default = null;
          internal = true;
          description = "The program `bench ui` runs (python-devops-nix's lib.tui.script), for the checks.";
        };

        name = mkOption {
          type = types.str;
          default =
            if config.frappe-nix.app.enable then
              normalizeDist config.frappe-nix.app.name
            else
              throw "frappe-nix: `name` is required — it fixes this bench's port range and its container image prefix.";
          defaultText = lib.literalMD "the normalized `app.name` in app mode; required otherwise";
          description = ''
            The project's identity, a slug. It seeds the port range and names
            the container images, the systemd scope of the dev processes and
            the shell's messages, and devenv's own top-level `name` defaults to
            it. Was `benchName`.
          '';
          example = "mybench";
        };

        defaultSite = mkOption {
          type = types.str;
          default = "";
          description = ''
            Frappe's `default_site`, and the shell's `FRAPPE_SITE`. Empty for a
            multi-tenant bench, where each command picks its site (`--site`, or
            `FRAPPE_SITE` in .env). Was `siteName`.
          '';
          example = "erp.example.com";
        };

        workspaceRoot = mkOption {
          type = types.nullOr types.path;
          default = null;
          description = ''
            Path to the bench workspace root (where pyproject.toml and apps/ live).

            Required in bench mode, and must stay null in app mode — there the
            workspace root is a derivation frappe-nix assembles from `app.frappe`,
            `app.siblings` and `app.src`.
          '';
        };

        app = {
          enable = mkOption {
            type = types.bool;
            default = false;
            description = ''
              App mode: this flake is one Frappe app's repository, not a bench.

              A bench repo *is* a uv workspace — a committed pyproject.toml, a
              committed uv.lock, apps/* as git submodules — and `workspaceRoot`
              points at it. An app repo has none of that. It is one app, and the
              bench around it is an implementation detail of developing that app.

              So frappe-nix builds the bench instead: apps/frappe from
              `app.frappe`, apps/<sibling> from each `app.siblings` entry,
              apps/<app.name> from `app.src`, and a root pyproject.toml rendered
              from the same template and reconciled by the same tool
              `frappe-init` uses, so the two modes cannot drift. Everything past
              that point is the bench-mode code path: uv2nix, benchRoot,
              builtBench, the containers, the NixOS module.

              What the repo commits on frappe-nix's behalf lives under
              `app.lockDir`: uv.lock, and node-locks/ (a fallback yarn.lock for
              each app and nested frontend that ships none of its own), both
              written by `nix run .#relock`. The root pyproject.toml is not one
              of them — it is generated into the store and there is nothing
              there to edit.
            '';
          };

          src = mkOption {
            type = types.path;
            default = inputs.self;
            defaultText = literalExpression "inputs.self";
            description = ''
              The app's own source, which becomes apps/<name>.

              `inputs.self` essentially always: a flake's source tree is exactly
              its tracked files plus dirty working-tree edits, which is what
              belongs under apps/. Reachable as a default because `lib.mkFlake`
              merges the consumer's inputs over frappe-nix's own.

              Do not filter it. `app.lockDir` is read out of this path, and a
              filter that drops the lock directory takes uv.lock with it — which
              surfaces as "uv.lock is missing" for a file you can see on disk.
            '';
          };

          name = mkOption {
            type = types.str;
            default =
              (builtins.fromTOML (builtins.readFile (config.frappe-nix.app.src + "/pyproject.toml")))
              .project.name;
            defaultText = lib.literalMD "`[project].name` from `app.src`'s pyproject.toml";
            description = ''
              The app's *directory* name under apps/ — Frappe's own app name, the
              one in hooks.py's `app_name` and in sites/apps.txt.

              Not its distribution name. The two differ often enough to matter
              (print_designer lives at apps/print_designer and resolves as
              print-designer) and both spellings are needed: this one for the
              directory, PYTHONPATH and apps.txt, the normalized one for
              [tool.uv.sources]. The default reads [project].name because for a
              conforming Frappe app they are the same string.
            '';
            example = "carbon_frappe";
          };

          frappeVersion = mkOption {
            type = types.enum (builtins.attrNames presets);
            default = "version-16";
            description = ''
              Which row of lib/frappe-presets.json this app targets. Drives the
              defaults for `python` and `nodejs`, and the generated root
              pyproject.toml's requires-python and [tool.uv] override-dependencies.

              It does not pin frappe — `app.frappe` does, through flake.lock.
            '';
          };

          frappe = mkOption {
            type = types.path;
            description = ''
              The Frappe source, as a non-flake input:

                  inputs.frappe = { url = "github:frappe/frappe/version-16"; flake = false; };
                  ...
                  frappe-nix.app.frappe = inputs.frappe;

              An input rather than a submodule because an app repo has no business
              carrying the framework in its history, and because flake.lock is
              already the file that pins it, updates it (`nix flake update
              frappe`) and travels with the app.
            '';
          };

          siblings = mkOption {
            type = types.listOf (
              types.submodule {
                options = {
                  name = mkOption {
                    type = types.str;
                    description = "Directory name under apps/.";
                  };
                  src = mkOption {
                    type = types.path;
                    description = "A `flake = false` input.";
                  };
                };
              }
            );
            default = [ ];
            description = ''
              The other apps this one needs beside frappe — its hooks.py
              `required_apps`, and anything else the dev bench should carry.

              A list rather than an attrset because the order is load-bearing: it
              is the order of the workspace members, and therefore of
              sites/apps.txt, which is the order `bench provision` installs in —
              erpnext has to land before hrms. Nix sorts attribute names, which
              would silently reorder that. `frappe` is always first and
              `app.name` always last; these sit in between, in the order written.

              Registration follows membership: a sibling with no pyproject.toml
              cannot be a uv workspace member, so it lands in apps/ and on
              PYTHONPATH but not in sites/apps.txt.
            '';
            example = literalExpression ''
              [
                { name = "erpnext"; src = inputs.erpnext; }
                { name = "hrms"; src = inputs.hrms; }
              ]
            '';
          };

          excludeNodeTargets = mkOption {
            type = types.listOf types.str;
            default = [ ];
            description = ''
              Top-level directories of the app that are never node targets, even
              with a package.json: no node_modules is built for them, no fallback
              lock is generated, and the bench never builds them. The same as
              listing "<app.name>/<dir>" in nodeNestedFrontendExcludes, and
              honoured by both discoveries (lib/node-targets.nix and the
              node-locks tool).

              Empty by default, so a nested frontend named docs-site is built as
              it always was. An app that opted in to the app standards gets
              `[ "docs-site" ]` from its managed flake.nix while the docs-site
              module is on: a docs tool's site is built and published by its own
              workflow, never by the bench (docs/app-standards/spec.md §5.11).
            '';
            example = [ "docs-site" ];
          };

          lockDir = mkOption {
            type = types.str;
            default = "nix";
            description = ''
              Directory in the app repo, relative to its root, holding what is
              generated but committed: uv.lock, and node-locks/ (a fallback
              yarn.lock for each pinned app or nested frontend that ships no
              yarn.lock of its own; the ones that do build from it and commit
              nothing here). `nix run .#relock` writes and stages both.

              The staging is not a courtesy: a flake's source tree is only its
              tracked files, so an unstaged uv.lock is invisible to evaluation and
              reads as still missing.
            '';
          };

          benchDir = mkOption {
            type = types.str;
            default = ".frappe-nix/bench";
            description = ''
              Where the dev shell materialises a writable bench, relative to the
              repo root. Gitignore it.

              The assembled workspace is what Nix evaluates and builds from, and
              it is read-only. A bench is not: `bench build` writes into
              apps/*/*/public/dist, yarn writes node_modules, and sites/ holds the
              dev site's database credentials. So the shell lays a real bench down
              here on entry, with apps/<app.name> pointing back at the working
              tree so edits are live, and FRAPPE_BENCH_ROOT / SITES_PATH /
              PYTHONPATH all name it instead of the repo root.

              devenv's own root is deliberately left alone, so $DEVENV_STATE — and
              with it the MariaDB datadir — stays outside this directory: `rm -rf`
              here costs you a re-copy of the apps, not the database.
            '';
          };
        };

        python = mkOption {
          type = types.package;
          default =
            if config.frappe-nix.app.enable then
              pkgs.${presets.${config.frappe-nix.app.frappeVersion}.python}
            else
              pkgs.python312;
          defaultText = lib.literalMD "`pkgs.python312`, or the `app.frappeVersion` preset's interpreter in app mode";
          description = "Python interpreter package.";
        };

        # The unified Python runtime (github:Avunu/frappe-runtime): one process
        # serving the web app, realtime, the background jobs and the scheduler,
        # in place of `bench serve` + node socket.io + `bench worker` +
        # `bench schedule`.
        runtime = {
          enable = mkOption {
            type = types.bool;
            default = true;
            description = ''
              Run one frappe-runtime process instead of the separate web,
              socketio, worker and scheduler processes.

              Requires frappe-runtime in the bench's Python environment — a
              dependency in the bench pyproject.toml, locked. The dev shell
              adds and locks it on entry when a bench lacks it, running the
              split processes for that one session. Set false to keep the
              split processes and the Node realtime server.
            '';
          };

          jobThreads = mkOption {
            type = types.int;
            default = 2;
            description = "Concurrent background jobs inside the runtime process.";
          };

          src = mkOption {
            type = types.nullOr types.path;
            default = ../runtime;
            defaultText = lib.literalMD "`runtime/` in this repository";
            description = ''
              Source frappe-runtime is built from, overriding whatever revision
              the bench's uv.lock resolved.

              This is what keeps a frappe-runtime bump from being a relock in
              every bench: the lock entry stays put and the `runtime/` tree in
              this repository decides the code. `null` hands control back to
              uv.lock.

              Caveat: only the *source* is overridden. Dependency metadata still
              comes from uv.lock, so a frappe-runtime release that changes its
              dependencies does need `nix run .#relock -- --upgrade-package
              frappe-runtime` in the bench. `bench update` and `update-deps`
              pass that flag whenever they re-lock.
            '';
          };
        };

        nodejs = mkOption {
          type = types.package;
          default =
            if config.frappe-nix.app.enable then
              pkgs.${presets.${config.frappe-nix.app.frappeVersion}.nodejs}
            else
              pkgs.nodejs_22;
          defaultText = lib.literalMD "`pkgs.nodejs_22`, or the `app.frappeVersion` preset's Node in app mode";
          description = "Node.js package for frontend builds, socketio, and the production build of packages installed from a source tree (a web UI their build hook packages).";
        };

        esbuildTarget = mkOption {
          type = types.str;
          default = "es2022";
          example = "es2017";
          description = ''
            The target frappe's esbuild pipeline compiles bundles for, exported as
            `ESBUILD_TARGET` to `bench build` in the dev shell, the `watch`
            process (which, unlike stock `bench watch`, passes it on) and
            builtBench.
            Frappe's own default is es2017, which cannot lower async generators or
            BigInt literals — both common in current npm packages (frappe-react-sdk,
            temporal-polyfill) — so the build fails outright on them. Object rest
            and spread are still lowered as es2017 lowers them, whatever the
            target: code written against frappe's default relies on a rest-only
            parameter accepting `undefined` (see lib/js/esbuild-preload.js). Frappe reads
            `esbuild_target` in common_site_config.json ahead of this, but that file
            is the operator's and never reaches the Nix build.
          '';
        };

        watch = {
          python = mkOption {
            type = types.bool;
            default = true;
            description = ''
              Restart the server on a change to a Python source file: the
              runtime's `--dev` reloader, or `bench serve`'s own with
              `runtime.enable = false`. Was `runtime.dev`.

              `/assets` and `/files` are served either way (the runtime's
              `--serve-assets`), since the dev nginx proxies them to it.
            '';
          };

          reassert = {
            hooks = mkOption {
              type = types.listOf types.str;
              default = [ ];
              description = ''
                `bench execute` targets — dotted Python paths — run against
                `defaultSite` whenever `sites/assets/assets.json` names a bundle
                file that does not exist on disk.

                Empty by default, and this option names no app: some Frappe
                apps ship their own JS/CSS build tooling that overwrites
                Frappe's own bundle keys in `assets.json`, and Frappe's esbuild
                pipeline writes that file two different ways that can key the
                same bundle differently — one that runs on every `bench build`
                and `bench watch` rebuild, one that runs only on
                `bench build --using-cached`. An app relying on the second can
                go stale under `bench watch` alone, and Frappe's own
                resolution is a bare dict lookup with no existence check, so it
                404s with no server-side signal. See
                https://github.com/Avunu/frappe-nix/issues/32.

                Point this at whatever bench-execute-able function reruns your
                app's own asset-shadow fixup. Every hook runs, in order, each
                time the invariant check fails.

                Needs `defaultSite` set — `bench execute` needs one site to run
                in; an evaluation error if hooks are non-empty with
                `defaultSite = ""`. Was `assets.reassert.hooks`.
              '';
            };

            debounceMs = mkOption {
              type = types.int;
              default = 750;
              description = ''
                How long `sites/assets/assets.json` must sit unmodified
                (fswatch's `--latency`, coalescing a burst of writes from one
                rebuild into a single check) before the long-running watcher
                re-reads it.

                Independently of this, the check itself retries a failed JSON
                parse a few times before giving up: esbuild's `assets.json`
                writer is a plain truncate-and-write with no
                temp-file-and-rename, so even a debounced read can land
                mid-write and see a torn file. A parse failure is treated as
                "try again shortly," never as the invariant failing. Was
                `assets.reassert.debounceMs`.
              '';
            };
          };

          apps = mkOption {
            type = types.nullOr (types.listOf types.str);
            default = null;
            example = [
              "myapp"
              "my_theme"
            ];
            description = ''
              The apps whose bundles the `watch` process rebuilds as you edit
              them, or null to choose by publisher (`watch.excludePublishers`).

              The watcher keeps every watched app's whole dependency graph in
              memory for as long as it runs, so what it watches is most of what
              it costs: on one bench, frappe's own bundles were 1.4 GB of a
              2.5 GB watcher. An app left out is not unbuilt — it keeps the
              assets of the last `bench build`, and `bench update` builds after
              every pull — it just stops rebuilding on save. After editing one,
              run `bench build --app <name>`.
            '';
          };

          excludePublishers = mkOption {
            type = types.listOf types.str;
            default = [ "Frappe Technologies" ];
            example = [
              "Frappe Technologies"
              "AgriTheory"
            ];
            description = ''
              With `watch.apps` null, the watcher leaves out every app whose
              hooks.py `app_publisher` contains one of these, ignoring case.

              The default covers Frappe's own apps — frappe, erpnext, hrms,
              payments and the rest, which sign themselves "Frappe Technologies"
              or "Frappe Technologies Pvt. Ltd." — because a bench builds on
              them rather than editing them: their JS and CSS change when a pin
              moves, and `bench update` rebuilds then. Add the publishers of any
              other apps you vendor and never touch; set `[ ]` to watch
              everything, as `bench watch` does.
            '';
          };

          rtl = mkOption {
            type = types.bool;
            default = false;
            description = ''
              Rebuild right-to-left stylesheets on save as well.

              Frappe's esbuild compiles every stylesheet a second time, through
              rtlcss, which doubles the Sass work — the slowest part of a build.
              On one bench, skipping it halved the watcher's startup (50 s to
              23 s). Off, the RTL files keep the last `bench build`'s content;
              turn it on if you develop in an RTL language. `bench build` always
              builds both.
            '';
          };

          nativeSass = mkOption {
            type = types.bool;
            default = lib.meta.availableOn pkgs.stdenv.hostPlatform pkgs.dart-sass;
            defaultText = lib.literalMD "`true` where nixpkgs builds `dart-sass`";
            description = ''
              Compile stylesheets in the watcher with native Dart Sass
              (lib/sass-embedded.nix) instead of the JavaScript build of it
              frappe requires.

              Same API, same importers, 3–6x faster: on Carbon-based
              stylesheets, 9–10 s became 1.6 s. The compiler is newer than the
              one frappe pins (nixpkgs' against 1.69), so the CSS is not
              byte-identical to `bench build`'s: properties written after a
              nested rule are grouped in source order, as native CSS nesting
              does, and computed colors print as precise `rgb(%)` rather than
              rounded hex — identical renderings, to within 1/255 per channel,
              on the stylesheets compared. Newer deprecation notices (`@import`
              chiefly) may print in the watch log. `bench build` keeps
              frappe's compiler.
            '';
          };
        };

        mariadb = {
          package = mkOption {
            type = types.package;
            default = pkgs.mariadb;
            description = "MariaDB package.";
          };

          initialDatabases = mkOption {
            type = types.listOf (types.attrsOf types.str);
            default = [ ];
            description = "List of databases to create on first start.";
            example = [
              { name = "mysite_db"; }
            ];
          };

          durable = mkOption {
            type = types.bool;
            default = false;
            description = ''
              Flush InnoDB to disk at every commit, as production does.

              Off by default, because the dev database pays for it constantly
              and gets nothing back. Frappe commits often — every request, every
              background job, every document `bench migrate` touches — and with
              full durability each commit is an fsync of the redo log, on top of
              every page being written twice through the doublewrite buffer. Off,
              the log is flushed once a second (`innodb_flush_log_at_trx_commit
              = 2`) and the doublewrite buffer is skipped. What that risks is
              the last second of commits if the *machine* crashes — a crashed
              mariadbd alone loses nothing at setting 2 — and, without
              doublewrite, a torn page from a power cut mid-write. Both are
              repaired by `bench restore`, which a dev database can always fall
              back on.

              Each setting is a default, so either can still be changed on its
              own through `services.mysql.settings.mysqld`.
            '';
          };

          noCow = mkOption {
            type = types.bool;
            default = true;
            description = ''
              On btrfs, keep the datadir off copy-on-write (`chattr +C`).

              InnoDB rewrites pages in place; copy-on-write turns every such
              write into a new extent — compressed first, on the compressed
              mounts btrfs desktops usually have — and every fsync into a
              filesystem transaction that other programs' saves wait behind.
              See python-devops-nix's lib.dbNocow.

              The attribute only reaches files created after it is set, so
              shell entry sets it on a datadir that is missing or still empty.
              One that already holds a database is reported, not touched:
              stop `devenv up` and run `frappe-nix-db-nocow migrate
              "$MYSQL_HOME"` to copy it across once. A no-op on any other
              filesystem.
            '';
          };
        };

        processScope = {
          enable = mkOption {
            type = types.bool;
            default = true;
            description = ''
              Run `devenv up` in a systemd scope of its own, with a memory
              ceiling.

              Started from an editor's terminal, every process `devenv up`
              starts — MariaDB, the runtime, the asset watchers — is otherwise
              accounted to the editor. When that one cgroup runs short, the
              kernel reclaims from the editor and the dev stack alike, and
              systemd-oomd, which kills whole cgroups, takes the editor down
              with every window it has open. In a scope of its own the dev stack
              is reclaimed from, throttled and, if it comes to that, killed on
              its own, and the editor is left alone.

              Linux with a running systemd user manager only; anywhere else
              `devenv up` runs exactly as before. Needs the process-compose
              process manager — devenv's native manager has no hook to start
              under.
            '';
          };

          memoryHigh = mkOption {
            type = types.str;
            default = "40%";
            example = "4G";
            description = ''
              The scope's `MemoryHigh=`: past this, the dev stack is slowed and
              made to give memory back before anything else is asked to. A
              percentage is of physical RAM. Not a kill threshold — see
              `memoryMax` for that.
            '';
          };

          memoryMax = mkOption {
            type = types.nullOr types.str;
            default = null;
            example = "60%";
            description = ''
              The scope's `MemoryMax=`, or null for none. Past it the kernel's
              OOM killer acts inside the scope, picking off one process (often
              mariadbd, the largest) rather than the whole stack, so most
              machines are better served by `memoryHigh` alone.
            '';
          };
        };

        appsReconcile = {
          enable = mkOption {
            type = types.bool;
            default = config.frappe-nix.defaultSite != "";
            defaultText = lib.literalMD "`true` when `defaultSite` names one site, `false` in multi-tenant mode";
            description = ''
              Reconcile `sites/apps.txt` against `defaultSite`'s actually-installed
              apps on every `devenv up`, installing whatever is missing.

              `sites/apps.txt` is the candidate list frappe-nix regenerates from
              the flake's pinned apps — what `install_app()` validates a name
              against, not a queue anything drains. A site's real
              installed-apps state is `frappe.get_installed_apps()` (DB-backed),
              populated only by an explicit `bench install-app`, and it is what
              `bench migrate` walks — not `apps.txt`. Pin a new sibling into an
              already-provisioned bench and nothing installs it, silently,
              forever. See https://github.com/Avunu/frappe-nix/issues/32.

              Needs one concrete site, because the task runs unattended at
              `devenv up` and a multi-tenant bench (`defaultSite = ""`) has no
              single answer for which site to target — off there by default;
              run `reconcile-apps <site>` by hand instead.

              `install-app` is idempotent (a no-op, unless `--force`, which
              this never passes), so on an already-reconciled bench this costs
              one `bench list-apps` and nothing else.
            '';
          };
        };

        renamedApps = mkOption {
          type = appPairs;
          default = { };
          example = literalExpression ''{ esign = "esign_webforms"; }'';
          description = ''
            Apps renamed in place, `OLD = NEW` (`frappe-rename-app`, see
            docs/app-standards/rename.md). The bench carries NEW only; `defaultSite`'s
            database still names OLD, so `reconcile-apps` (which `devenv up` runs
            under `appsReconcile.enable`) first runs `frappe-rename-app --site`
            on it, before it installs anything: installing NEW beside the
            renamed OLD would fail on the Module Def they share. Run
            `bench migrate` afterwards. A no-op once the site names NEW.
            Also for an OLD that NEW has absorbed, both installed (Frappe's
            `flow = "frappe"`): the site then drops OLD and hands its modules
            to NEW.
          '';
        };

        replacedApps = mkOption {
          type = appPairs;
          default = { };
          example = literalExpression ''{ old_app = "new_app"; }'';
          description = ''
            Apps replaced by a new app rather than renamed, `OLD = NEW` (spec
            §5.10). Both are on the bench. On a site that has OLD installed,
            `reconcile-apps` installs NEW (if it is not yet) and then uninstalls
            OLD, whose hooks the uninstall still needs, so OLD leaves the bench
            only after every site has run this. A no-op where OLD is not
            installed. The production counterpart is
            `services.frappe-nix.sites.<site>.replacedApps`.
          '';
        };

        sockets = {
          enable = mkOption {
            type = types.bool;
            default = true;
            description = ''
              Put every backing service this bench can on a unix socket, so
              several benches can run at once without fighting over ports.

              MariaDB, Redis, the realtime server and the web server all move to
              sockets under $DEVENV_RUNTIME, which devenv already gives each
              project uniquely. An nginx in front on a single TCP port routes
              /socket.io to the realtime socket and everything else to the web
              socket — the same shape services.frappe-nix uses in production.

              That leaves one public TCP listener per bench, nginx's. MariaDB
              gets `skip-networking` and listens on nothing at all; FRAPPE_DB_HOST
              and FRAPPE_DB_PORT still name its allocated-but-unbound port, so an
              app that opens its own connection to conf.db_host:db_port fails
              against this bench rather than landing in a neighbouring bench's
              database. Mailpit's SMTP and UI ports stay on TCP for now: Mailpit
              can listen on unix sockets, but the mail guard's SMTP client
              (python-devops-nix's devguard) cannot connect to one yet.

              Set false to keep every service on TCP, with more ports and no
              nginx. Those ports are fixed: `devenv up` refuses one that is
              taken (ports.strict does not apply), because the processes that
              bind them take them from their command lines.

              Needs frappe >= 15.46 (or any v16), which is where the realtime
              server learned `socketio_uds` and the node redis client learned
              `unix://`.
            '';
          };
        };

        # python-devops-nix's lib.ports.options: worktreeSalt, offset, base and
        # one port per service (`ports.http` and the rest), each derived from
        # the offset in force for the rest of the module to read. Not readOnly:
        # that would refuse the rare fixed port for one service (`lib.mkForce`),
        # since the default counts as a definition. The salt and
        # FRAPPE_NIX_PORT_OFFSET are app mode's only (spec §5.12). frappe-nix's
        # own descriptions of the first three, which name the modes.
        ports =
          let
            tree = ports.options (
              portVariable
              // {
                cfg = config.frappe-nix.ports;
                inherit (config.frappe-nix) name;
                bases = portBases;
                baseService = "http";
                # No closing period: lib.ports adds its own ". Derived from …".
                descriptions = {
                  http = "The web port: nginx, or the server itself without sockets";
                  db = "MariaDB's port. Unbound in socket mode, but the bench's own number";
                  socketio = "The Node realtime server's, with `runtime.enable = false` and no sockets";
                  smtp = "Mailpit's SMTP port: `mailpit.port`'s default";
                  mailUi = "Mailpit's web UI: `mailpit.httpPort`'s default";
                  pop3 = "Mailpit's POP3 port: `mailpit.pop3.port`'s default";
                };
                saltDefault =
                  config.frappe-nix.app.enable
                  && (import ../lib/standards/shell.nix {
                    inherit pkgs;
                    inherit (inputs) python-devops-nix;
                    pyproject = config.frappe-nix.app.src + "/pyproject.toml";
                  }).optedIn;
                saltApplies = config.frappe-nix.app.enable;
                envApplies = config.frappe-nix.app.enable;
                # Already parsed (and warned about) once, above.
                envValue = if envPortOffset == null then "" else toString envPortOffset;
              }
            );
          in
          tree
          // {
            worktreeSalt = tree.worktreeSalt // {
              defaultText = lib.literalMD "whether the app opted in to the app standards (a `[tool.frappe-nix]` table in its pyproject.toml)";
              description = ''
                App mode: salt `ports.offset` with the checkout's path in a linked
                worktree (`git worktree add`, whose `.git` is a file), so a second
                worktree of the same app gets its own ports. The primary checkout
                keeps the `name` hash either way. Two checkouts that want the same
                port anyway (CI copies, a same-named clone) still both run:
                `devenv up` leases another (see `ports.strict`).

                On by default only for an app that opted in to the app standards
                (docs/app-standards/spec.md §5.12, S35), so the linked worktrees of
                an app that has not keep the ports they had. Any app may set it
                either way. Bench mode ignores it: its web port is committed.
              '';
            };
            offset = tree.offset // {
              defaultText = lib.literalMD "a hash of `name`, salted with the checkout's path in an app-mode linked worktree when `ports.worktreeSalt` is on";
              description = ''
                The offset every TCP port of this bench is derived from: the web
                port (nginx) is `8000 + offset`, MariaDB's unbound port `3306 +
                offset`, and Mailpit's SMTP, web UI and POP3 ports `19000`, `20000`
                and `21000 + offset`.

                By default it is a hash of `name`, so every bench lands
                somewhere different and every clone of one bench lands in the same
                place, which keeps the port out of a bench's committed
                sites/common_site_config.json. In app mode with
                `ports.worktreeSalt` on, a linked worktree (`git worktree add`,
                whose `.git` is a file) hashes `<name>@<path>` instead, so a
                second worktree of the same app gets its own ports; the primary
                checkout keeps the `name` hash.

                Each is the *preferred* port. `devenv up` leases the ports
                before anything binds them (the frappe-ports process): a free
                preferred port is the port, and a taken one is moved past, up to
                `ports.span` ports along, in app mode, or refused in bench mode
                (`ports.strict`). The ports in force are in
                $DEVENV_RUNTIME/frappe-nix/ports.json while the bench runs, which
                `frappe-nix-ports` prints. In app mode, `FRAPPE_NIX_PORT_OFFSET`
                (0 to 899) picks another offset for the shell and wins over this
                option; bench mode ignores it, because its web port is committed.
              '';
            };
            base = tree.base // {
              description = ''
                The web port, overriding `8000 + ports.offset`. Only the web port:
                Mailpit and MariaDB keep theirs from `ports.offset`.

                It is the port nginx binds, not a starting point: while
                `ports.strict` is unset, `devenv up` refuses it when it is taken
                rather than moving it.
              '';
            };

            strict = mkOption {
              type = types.nullOr types.bool;
              default = null;
              defaultText = lib.literalMD "`null`: strict in bench mode, not in app mode";
              description = ''
                Whether `devenv up` refuses a preferred port that is taken
                (true) or leases the next free one (false). Refused, it stops
                before starting anything and names the port and the bench or
                process that holds it, as `devenv up --strict-ports` does under
                the devenv CLI.

                Unset, it is strict in bench mode, whose web port is written into
                the committed sites/common_site_config.json, and moves in app
                mode, whose bench is generated (docs/app-standards/spec.md §5.12).
                `ports.base` is never moved while this is unset. Bench mode
                cannot be set false: its committed `webserver_port` and
                `socketio_port` have to be the port nginx is on.

                `FRAPPE_NIX_STRICT_PORTS=1` makes any `devenv up` strict, and
                `FRAPPE_NIX_STRICT_PORTS=0` lets an app-mode bench move; both are
                read when `devenv up` runs. With `sockets.enable = false` the
                ports are always strict.
              '';
            };

            span = mkOption {
              type = types.ints.between 1 1000;
              default = 100;
              description = ''
                How many ports, from the preferred one, `devenv up` tries for each
                service before it gives up: as many as devenv's own allocator.
              '';
            };
          };

        pythonOverrides = mkOption {
          type = types.functionTo (types.functionTo types.attrs);
          default = _final: _prev: { };
          description = "Python package set overlay for system-library overrides.";
        };

        newerMacosWheels = mkOption {
          type = types.bool;
          default = true;
          description = ''
            On a Mac, install a locked package from a wheel built for a newer
            macOS than nixpkgs' SDK (`stdenv.targetPlatform.darwinSdkVersion`)
            when the lock has no wheel for the SDK's, rather than building its
            sdist. Some packages publish their macOS wheels for recent releases
            only (`macosx_15_0_arm64`), and their sdists are native builds the
            sandbox cannot do. A Mac older than the wheel's tag fails when it
            imports such a package. `false` builds the sdist, as uv2nix does.
            Other platforms are not affected.
          '';
        };

        pythonBuildDependencies = mkOption {
          type = types.attrsOf (types.listOf types.str);
          default = { };
          example = {
            jsonata = [
              "setuptools"
              "pybind11"
            ];
            fuuid = [ "poetry-core" ];
          };
          description = ''
            This bench's own `[tool.uv.extra-build-dependencies]` entries:
            `{ <package> = [ <build dependency> ]; }`, for a package whose
            sdist needs more than setuptools to build.

            The rest are derived from `uv.lock` (every package it has no wheel
            for gets setuptools) and written between the
            `# >>> frappe-nix: sdist build deps (managed) >>>` markers in
            pyproject.toml after every relock. An entry here is listed whatever
            the lock says, in place of the derived one. It reaches
            pyproject.toml at the next relock (`nix run .#relock`).
          '';
        };

        mailpit = {
          enable = mkOption {
            type = types.bool;
            default = true;
            description = ''
              Run Mailpit, the mail catcher, with the bench's processes; every
              process that can send mail starts after it.

              On whether or not the mail guard is (`devguard.mail.enable`): a
              catcher that is up costs nothing, and testing mail with the guard
              off still wants one. With the guard on, every site's outgoing
              mail goes to it. With this off and the guard on, mail is
              redirected to a port nothing listens on, and sending fails.
            '';
          };

          host = mkOption {
            type = types.str;
            default = "127.0.0.1";
            description = "Interface Mailpit binds and the mail guard redirects to. Was `devguard.mail.host`.";
          };

          port = mkOption {
            type = types.port;
            default = config.frappe-nix.ports.smtp;
            defaultText = lib.literalMD "`ports.smtp`";
            description = ''
              Mailpit's SMTP port, and where the mail guard sends every site's
              mail. Was `devguard.mail.port` (`devguard.mail.smtpPort` before).

              Per-bench by default so several benches can catch mail at once.
              The preferred port: `devenv up` leases another when it is taken
              (see `ports.strict`), and $DEVENV_RUNTIME/devguard-runtime.json,
              which frappe_devguard prefers over the baked-in value, records the
              one Mailpit actually binds.
            '';
          };

          httpPort = mkOption {
            type = types.port;
            default = config.frappe-nix.ports.mailUi;
            defaultText = lib.literalMD "`ports.mailUi`";
            description = "Mailpit's web UI port. Was `devguard.mail.httpPort`.";
          };

          pop3 = {
            enable = mkOption {
              type = types.bool;
              default = false;
              description = ''
                Serve incoming mail from Mailpit's POP3 listener, and have the
                mail guard send Frappe's POP3 there instead of refusing it, so
                the receive loop can be exercised end to end. Was
                `devguard.mail.pop3.enable`.

                Off by default: Frappe's POP3 path issues DELE after fetching
                and Mailpit honours it, so every message pulled into a site
                disappears from the Mailpit UI.

                Off, the mail guard refuses IMAP/POP3 connections outright —
                which is the point, since a bench restored from production would
                otherwise poll real mailboxes every 10 minutes, mark messages
                seen, and fire auto-replies.
              '';
            };

            port = mkOption {
              type = types.port;
              default = config.frappe-nix.ports.pop3;
              defaultText = lib.literalMD "`ports.pop3`";
              description = "Mailpit's POP3 port. Was `devguard.mail.pop3.port`.";
            };

            user = mkOption {
              type = types.str;
              default = "dev";
              description = "POP3 username, substituted for whatever the Email Account carries. Was `devguard.mail.pop3.user`.";
            };

            password = mkOption {
              type = types.str;
              default = "dev";
              description = ''
                POP3 password. Written to a world-readable file in the Nix
                store, so treat it as a local development credential only. Was
                `devguard.mail.pop3.password`.
              '';
            };
          };
        };

        devguard = {
          enable = mkOption {
            type = types.bool;
            default = true;
            description = ''
              Guard rails that stop this development bench from reaching
              production services.

              A bench restored from a production backup carries working
              production credentials in its database and site_config.json.
              Left alone it will mail real customers, push its dev-mutated
              database over the production backup rotation, delete
              production files out of an object store, and call every payment
              gateway and API it holds a key for. Each guard closes one of
              those routes, and `egress` closes the ones nobody listed.

              The interception is grafted into the development virtualenv,
              below the Frappe app layer, so it needs no per-site app install
              and no site_config.json edits. Development only: it is never
              added to prodPythonEnv, the NixOS module, or the containers.

              Individual guards can be turned off for a single command with
              FRAPPE_DEVGUARD_DISABLE=mail,backups; FRAPPE_DEVGUARD_ENABLED=0
              disables all of them.
            '';
          };

          egress = {
            enable = mkOption {
              type = types.bool;
              default = true;
              description = ''
                Refuse every connection the bench's Python opens to anything
                but this machine, unless the destination is on `allowHosts`.

                The catch-all behind the other guards, which each know one
                integration. It sits on `socket.socket.connect`, where every
                Python client ends up (requests, httpx, aiohttp, urllib,
                botocore, smtplib), so it also refuses the SDKs nobody wrote a
                guard for: a payment gateway such as GoCardless creating real
                mandates and subscriptions, a bank or payout API. Unix
                sockets, loopback and the mail catcher always pass, so
                MariaDB, Redis, Socket.IO and Mailpit are unaffected.

                Python only: subprocesses (git, rclone, chromium, wkhtmltopdf,
                node) are outside it. `FRAPPE_DEVGUARD_DISABLE=egress` turns it
                off for a single command.
              '';
            };

            allowHosts = mkOption {
              type = types.listOf types.str;
              default = [ ];
              example = [
                "api-sandbox.gocardless.com"
                "*.example.com"
                "10.0.0.0/8"
              ];
              description = ''
                Destinations to let through: hostnames (`*.example.com` for a
                domain and its subdomains), IP addresses or CIDRs.

                A hostname is matched against the name a connection was
                resolved from, so it works for clients that resolve first and
                connect by address, which is nearly all of them. Shared with
                `integrations.allowHosts`: an entry in either list opens the
                host to both guards.

                `FRAPPE_DEVGUARD_EGRESS_ALLOW_HOSTS=a,b` replaces this list for
                a single command.
              '';
            };
          };

          mail = {
            enable = mkOption {
              type = types.bool;
              default = true;
              description = ''
                Route ALL outgoing mail from every site in this bench to
                Mailpit (`mailpit.host`:`mailpit.port`), and refuse incoming
                IMAP/POP3, or serve it from Mailpit with `mailpit.pop3.enable`.

                Transport-level, like `egress`: it patches
                smtplib/imaplib/poplib, which know nothing about Frappe and so
                hold across upgrades and third-party apps.
              '';
            };

            sender = mkOption {
              type = types.str;
              default = "notifications@example.com";
              description = ''
                From address for the synthesised account used on sites that have
                no outgoing Email Account at all. Mail sent by code that names its
                own sender keeps that sender.
              '';
            };

            unmute = mkOption {
              type = types.bool;
              default = true;
              description = ''
                Ignore `mute_emails` in site_config. A config restored from
                production often carries it, which would drop mail before it ever
                reached the catcher and read as "the mail guard is broken".
              '';
            };

          };

          backups = {
            enable = mkOption {
              type = types.bool;
              default = true;
              description = ''
                Refuse to upload site backups to Dropbox, Amazon S3, Google
                Drive or Frappe Cloud.

                Local backups keep working: `bench backup`, `bench restore`,
                `trim-database`, `drop-site` and the desk Backups page are all
                untouched. Only egress is blocked — a bench restored from
                production would otherwise push its dev-mutated database, and
                the site_config.json inside it, over the production backup
                rotation.

                App-layer, for a readable refusal: an unknown third-party
                uploader is refused by `egress` at the socket instead, unless
                it adds objects to S3 while `objectstore.mode` is `push`.
              '';
            };
          };

          objectstore = {
            conditionalWrites = mkOption {
              type = types.bool;
              default = true;
              description = ''
                Whether the object store honours `If-None-Match` on writes.

                In `push` mode every write carries `If-None-Match: *`, so the
                store itself refuses a key that appeared after the guard's
                `HeadObject` check. Backblaze B2 does not implement it and
                answers such a write with 501 Not Implemented (which botocore
                reports as "Connection was closed before we received a valid
                response", and `cloud_storage` only logs), so no push reaches
                a B2 bucket. Set this to `false` for B2: the header is left
                out, `HeadObject` is the only check, and a write whose key it
                cannot check (a write-only credential's 403) is refused rather
                than sent unguarded.

                `FRAPPE_DEVGUARD_OBJECTSTORE_CONDITIONAL_WRITES=false` switches
                a single command without a rebuild.
              '';
            };

            enable = mkOption {
              type = types.bool;
              default = true;
              description = ''
                Hold the configured S3-protocol object store to additive-only
                access: nothing is ever deleted from it or overwritten in it.

                Without it, a bench restored from production deletes real
                objects out of the production bucket — Frappe's own hourly
                `delete_old_exported_report_files` is enough to start that
                within an hour of `devenv up` — and overwrites others, since
                the keys carry no site prefix.

                Enforced on botocore's single API-call funnel, so it covers
                every S3 client in the bench, not only `cloud_storage`'s:
                deletes are dropped without reaching the network, bucket
                configuration (policy, lifecycle, ACLs, tagging) is refused,
                and presigned URLs are issued for reads only. Loopback
                endpoints, such as a local MinIO, are left alone.
              '';
            };

            mode = mkOption {
              type = types.enum [
                "local"
                "push"
              ];
              default = "local";
              description = ''
                Where `cloud_storage` puts new files.

                `local` forces the app's own `use_local` mode, so File writes
                and deletes go to local disk and the bucket is never written.
                Files inherited from the dump will 404 in dev, because their
                objects are not on local disk.

                `push` leaves `cloud_storage` on the configured bucket, so new
                attachments are uploaded to it — the usual way of moving
                attachments to production alongside documents sent as
                fixtures — and inherited files resolve. A write is refused if
                its key already exists (checked with `HeadObject`, and sent
                with `If-None-Match: *` so the store refuses a racing one
                too), and deletes are still dropped: removing a File in dev
                removes its row, never production's object. An upload whose
                key production already holds — the same file name on the same
                document — is refused rather than versioned, and a file pushed
                by mistake has to be removed from production.

                The egress guard refuses the bucket like any other
                destination. In `push` mode the S3 calls this guard admits are
                let through it; in `local` mode the bucket is not contacted at
                all.

                `FRAPPE_DEVGUARD_OBJECTSTORE_MODE=push` switches a single
                command without a rebuild.
              '';
            };
          };

          integrations = {
            enable = mkOption {
              type = types.bool;
              default = true;
              description = ''
                Refuse outbound HTTP made through
                `frappe.integrations.utils.make_request`, the funnel behind
                make_get_request and friends.

                Covers most gateways and third-party integrations in Frappe,
                ERPNext and the payments app — including
                `razorpay_settings.capture_payment`, which runs every minute
                with no enabled or sandbox check and can capture real money.
              '';
            };

            allowHosts = mkOption {
              type = types.listOf types.str;
              default = [ ];
              description = ''
                Hosts to permit anyway, for deliberate integration work.
                Loopback is always allowed.

                Shared with `egress.allowHosts`, which takes the same entries
                and more (wildcards, addresses, CIDRs): an entry in either list
                opens the host to both guards.
              '';
              example = [ "api.sandbox.example.com" ];
            };
          };

          google = {
            enable = mkOption {
              type = types.bool;
              default = true;
              description = ''
                Refuse Google API access (Calendar, Contacts, Drive) by
                blocking GoogleOAuth's service-object and token-refresh calls.

                Calendar and Contacts sync are not read-only: Frappe binds
                Event and Contact document events to write-back handlers, so a
                dev bench can create, mutate and delete real calendar entries.
              '';
            };
          };

          webhooks = {
            enable = mkOption {
              type = types.bool;
              default = true;
              description = ''
                Drop outbound Webhook requests. Any scheduled job that saves a
                document fires the matching webhooks, and on a restored bench
                those point at production integrations.
              '';
            };
          };

          plaid = {
            enable = mkOption {
              type = types.bool;
              default = true;
              description = ''
                Refuse Plaid bank synchronisation. Plaid uses its own SDK, so
                the integrations guard does not cover it.
              '';
            };
          };

          jobs = {
            enable = mkOption {
              type = types.bool;
              default = true;
              description = ''
                Refuse scheduled jobs that reach production services (the
                scheduler guard; its log lines read
                `frappe_devguard[scheduler]`).

                The backstop for what the named guards do not know about: a
                third-party app's backup job, and Server Script scheduler
                events, which are arbitrary production Python carried in the
                database dump.
              '';
            };

            blockServerScripts = mkOption {
              type = types.bool;
              default = true;
              description = ''
                Skip Scheduled Job Types backed by a Server Script. Their
                method is a scrubbed script name rather than a dotted path, so
                the denylist cannot match them.
              '';
            };

            extraBlocked = mkOption {
              type = types.listOf types.str;
              default = [ ];
              description = ''
                Additional `Scheduled Job Type.method` values to skip, matched
                exact-string and unioned with the built-in list.

                Never matched as a substring: `hourly_maintenance` also runs
                frappe.desk.page.backups.backups.delete_downloadable_backups,
                the purely local retention reaper.
              '';
              example = [ "myapp.tasks.push_backup_to_ftp" ];
            };
          };
        };

        # Editors and language servers (docs/development/editors.md). The same
        # tree as odoo-nix's `ide`; what it writes is lib/ide.nix.
        ide = {
          enable = mkOption {
            type = types.bool;
            default = true;
            description = ''
              Expose the bench's Python to editors and language servers.
              Neither file below is read by Frappe or bench; they exist so a
              static analyser resolves the same imports the interpreter does.
              Both are written on shell entry, at the workspace root (the
              bench root, or the app's repository in app mode):

              - `./.venv`, a symlink to the Nix-built dev virtualenv (the one
                `env` links to), at the one path every editor probes without
                configuration.
              - `./pyrightconfig.json`, a symlink to a generated file for
                Pylance, pyright and basedpyright: the `.venv` interpreter, and
                every app's root as an `extraPaths` entry. The virtualenv
                installs the apps editable, through `.pth` files a static
                analyser does not run, so without those entries `import frappe`
                is unresolved. It is refreshed on every entry, so an app added to
                the bench is picked up.

              A real file or directory already at either path is yours and is
              left alone. A link the repository does not already ignore is added
              to `.git/info/exclude`, so neither shows in `git status`.
            '';
          };

          pyrightSettings = mkOption {
            inherit (pkgs.formats.json { }) type;
            default = { };
            example = lib.literalExpression ''{ typeCheckingMode = "basic"; }'';
            description = ''
              Keys merged over the generated `pyrightconfig.json`, which sets
              `venvPath`, `venv`, `pythonVersion`, `extraPaths`, `exclude` and
              `typeCheckingMode = "off"` (as Pylance's own default).
            '';
          };

          vscodeSettings = mkOption {
            type = types.bool;
            # Off in app mode: an existing app repository sees no change on
            # shell entry (docs/app-standards/spec.md S35), and a new
            # untracked .vscode/ would be one. odoo-nix defaults it on.
            default = !config.frappe-nix.app.enable;
            defaultText = lib.literalExpression "!app.enable";
            description = ''
              Seed `.vscode/settings.json` (the `.venv` interpreter, and the
              watcher and search kept off `.devenv` and the generated bench) and
              `.vscode/extensions.json` (the Python and ruff extensions), each
              only when it does not exist yet. Never overwrites either. Only
              takes effect with `ide.enable`.

              On by default in bench mode and off in app mode, where an
              existing app repository must see no change on shell entry (an
              untracked `.vscode/` would be one). Set it to `true` in an app
              to have the files seeded.
            '';
          };

          languageServer = {
            enable = mkOption {
              type = types.bool;
              default = false;
              description = ''
                Put a Python language server on the dev shell's PATH, for an
                editor whose LSP client starts one from PATH (Neovim, Helix,
                Zed, Emacs). It reads the generated `pyrightconfig.json`, so it
                needs `ide.enable`. VS Code's Pylance bundles its own server and
                does not need this.

                Off by default, as devenv's TypeScript language server is
                (`languages.javascript.lsp.enable`): an editor's server should
                not be what keeps a shell from building.
              '';
            };

            package = mkOption {
              type = types.package;
              default = pkgs.basedpyright;
              defaultText = lib.literalExpression "pkgs.basedpyright";
              example = lib.literalExpression "pkgs.pyright";
              description = ''
                The language server. basedpyright (`basedpyright-langserver
                --stdio`) or pyright (`pyright-langserver --stdio`) read the
                generated `pyrightconfig.json`. For ty, add `pkgs.ty` to
                `extraDevPackages` instead: it finds `.venv` itself and reads
                the shell's PYTHONPATH, not pyrightconfig.json.
              '';
            };
          };
        };

        extraDevPackages = mkOption {
          type = types.listOf types.package;
          default = [ ];
          description = "Additional packages for the dev shell.";
        };

        extraContainerRuntimeDeps = mkOption {
          type = types.listOf types.package;
          default = [ ];
          description = "Additional runtime packages for production containers.";
        };

        extraPackages = mkOption {
          type = types.listOf types.package;
          default = [ ];
          description = "Additional packages installed in both the dev shell and any production deployment of this package (via builtBench's passthru.extraPackages — see services.frappe-nix.package in modules/nixos.nix).";
        };

        extraLibraryPaths = mkOption {
          type = types.listOf types.package;
          default = [ ];
          description = "Additional packages to add to LD_LIBRARY_PATH.";
        };

        restore = {
          enable = mkOption {
            type = types.bool;
            default = topLevel.config.frappe-nix.secrets.backupAccess.enable;
            defaultText = literalExpression "frappe-nix.secrets.backupAccess.enable";
            description = ''
              Let `bench restore` fetch the latest production backup when it is
              run with no file argument. Needs object-store credentials — by
              default, the bench's `backup-access` agenix secret.
            '';
          };

          prefix = mkOption {
            type = types.str;
            default = "";
            example = "Backups";
            description = ''
              Path inside the bucket that the backup folders sit under —
              Frappe's own `S3 Backup Settings.backup_path`.

              Normally left empty and carried in the `backup-access` secret as
              `BACKUPS_PREFIX` instead, alongside the bucket it belongs to:
              both are per-deployment facts that change together with the
              credentials, and keeping them together means a bench needs no Nix
              configuration to restore at all. `BACKUPS_PREFIX` wins over this.
            '';
          };

          files = mkOption {
            type = types.either types.bool (
              types.enum [
                "none"
                "private"
                "all"
              ]
            );
            default = "none";
            description = ''
              Which file archives to pull down alongside the database: `"none"`,
              `"private"` or `"all"`; `true` is `"all"` and `false` `"none"`.
              Formerly `restore.withFiles`.

              Off by default because they are routinely tens of gigabytes,
              while the database that makes a bench usable is a fraction of
              that. `bench restore --files` / `--private-files` override
              per-invocation.
            '';
          };

          carryConfigKeys = mkOption {
            type = types.listOf types.str;
            default = [
              "encryption_key"
              "backup_encryption_key"
            ];
            description = ''
              Keys copied from the backup's own `site_config_backup.json` into
              the restored dev site.

              This is an allowlist, not a denylist: a denylist loses to the
              next app that invents `foo_api_secret`. The two defaults are the
              ones that make a restore usable rather than merely present —
              without `encryption_key` every stored password and API secret in
              the dump decrypts to nothing, and `backup_encryption_key` is what
              opens the next encrypted dump. Everything else production had
              (`host_name`, `db_*`, `mail_*`, `cloud_storage_settings`,
              `maintenance_mode`) is deliberately dropped.
            '';
          };

          migrate = mkOption {
            type = types.bool;
            default = true;
            description = "Run `bench migrate` after a successful restore.";
          };

          neutralize = mkOption {
            type = types.bool;
            default = true;
            description = ''
              Neutralize a database restored from the object store: pause its
              scheduler (System Settings, as `bench disable-scheduler` does) and
              switch off sending and receiving on every Email Account in it.

              Defence in depth below devguard, which refuses the connections
              those would make: this keeps the restored database itself inert,
              so a bench that later runs without devguard does not start
              production's jobs or send production's queued mail. `bench
              enable-scheduler` turns the scheduler back on.

              `bench restore --neutralize` / `--no-neutralize` override
              per-invocation; a restore from an explicit file is neutralized
              only with `--neutralize`.
            '';
          };

          requireDevguard = mkOption {
            type = types.bool;
            default = true;
            description = ''
              Refuse to restore into a bench whose guard rails are switched
              off (`devguard.enable = false`), from a fetched backup or an
              explicit file alike. `FRAPPE_NIX_RESTORE_ALLOW_UNGUARDED=1
              bench restore` overrides it for one restore.

              A restored database carries production's customers, its queued
              mail and its scheduled jobs, and with its site config the key
              that decrypts every stored production credential. `devguard` is
              what keeps a bench holding those from mailing customers or
              deleting objects out of the production bucket — the README is
              explicit that it is a large reduction in blast radius, not an
              airgap. Failing closed here costs nothing and is the difference
              between a considered tradeoff and an accident.
            '';
          };
        };

        offlineMigrate = {
          enable = mkOption {
            type = types.bool;
            default = false;
            description = ''
              Alter large tables without locking them when `bench migrate` runs.

              A plain `ALTER TABLE` on a table of millions of rows holds a
              metadata lock for as long as the copy takes, and everything that
              touches the table queues behind it — which is how a migrate on a
              busy site ends in `Lock wait timeout exceeded`. With this on,
              `bench migrate` (and `bench update`, `bench restore`) first works
              out which tables of at least `rowThreshold` rows the migrate is
              about to alter, and applies those changes with
              `pt-online-schema-change`: a shadow copy is altered and filled in
              chunks while triggers keep it current, then swapped in with one
              rename. The migrate that follows finds the columns already there.

              Off by default: it adds percona-toolkit and its Perl closure, and
              reads every doctype's JSON once more before each migrate.
              `bench-offline-migrate --plan` reports what it would do without
              changing anything, and works whether or not this is on.
              `FRAPPE_NIX_OFFLINE_MIGRATE=0 bench migrate` skips it for one run.
            '';
          };

          rowThreshold = mkOption {
            type = types.ints.unsigned;
            default = 100000;
            description = ''
              Row count at which a table is altered online rather than by
              `bench migrate` itself. Below it a plain ALTER finishes before
              anything notices; `0` sends every table with a pending change
              through pt-online-schema-change.

              Overridable at runtime with `FRAPPE_NIX_OFFLINE_MIGRATE_ROW_THRESHOLD`
              or `bench-offline-migrate --threshold`.
            '';
          };
        };

        extraScripts = mkOption {
          type = types.attrsOf types.anything;
          default = { };
          description = "Additional devenv scripts to merge with the standard set.";
        };

        extraEnv = mkOption {
          type = types.attrsOf types.str;
          default = { };
          description = "Additional environment variables for the dev shell.";
        };

        nodeNestedFrontendExcludes = mkOption {
          type = types.listOf types.str;
          default = [ ];
          description = ''
            Nested frontends to leave out, keyed "app/subdir" (the same key
            node-locks/ uses): no node_modules is built, no fallback lock is
            generated, and their assets are not built.

            For a frontend the bench does not want -- one whose build is broken
            upstream, or that serves routes the deployment never uses -- and
            the blunt remedy for one whose upstream yarn.lock cannot resolve
            offline (a dependency bump that never regenerated the transitive
            entries; yarn says "Couldn't find any versions for … in our
            cache"). The finer remedy for that one is a forced fallback lock:
            `bench-update --node-locks app/subdir` resolves the gap from the
            registry with upstream's pins kept, and the frontend still builds.

            If the parent app's `build` or `postinstall` script is what builds
            the excluded frontend, that script is dropped from the app's
            package.json in the bench tree as well -- it could only fail, since
            the frontend's node_modules is never installed, and frappe's
            esbuild runs every app's `build` script with no opt-out. Anything
            else that script did goes with it; the build log names each one.
          '';
          example = [ "erpnext/banking" ];
        };

        nodeOverrides = mkOption {
          type = types.attrsOf types.attrs;
          default = { };
          description = ''
            Per node target -- an app name, or "app/subdir" for a nested
            frontend -- extra attributes for the stdenv derivation that runs
            its `yarn install --offline` (nixpkgs' yarnConfigHook over a mirror
            built from the target's yarn.lock). Anything stdenv takes:
            postPatch, nativeBuildInputs, preInstall, or a `yarnOfflineCache`
            of your own to change how the packages are fetched. The derivation
            sees only the target's package.json, yarn.lock, .yarnrc and .npmrc,
            not the app.

            The install flags are the hook's (--frozen-lockfile,
            --ignore-scripts, --ignore-engines, --ignore-platform) and are not
            configurable here; a `yarnFlags` attribute is ignored with a
            warning.
          '';
          example = literalExpression ''
            {
              "hrms/frontend".nativeBuildInputs = [ pkgs.python3 ];
            }
          '';
        };

        # Replaced by reading the yarn.lock itself. Kept as a hidden option so a
        # bench that still sets it gets a sentence instead of "unexpected argument".
        nodeOfflineHashes = mkOption {
          type = types.attrsOf types.str;
          default = { };
          visible = false;
          description = "Removed. node_modules are built from each app's yarn.lock directly; no hash is needed.";
        };

        containers = {
          enable = mkEnableOption "OCI container builds";
          registry = mkOption {
            type = types.str;
            default = "";
            example = "ghcr.io/avunu";
            description = "Registry prefix for the image names: \"ghcr.io/avunu\" names them ghcr.io/avunu/<name>/<role>. A trailing slash is dropped; empty leaves the names bare.";
          };
          labels = mkOption {
            type = types.attrsOf types.str;
            default = { };
            example = literalExpression ''
              {
                "org.opencontainers.image.source" = "https://github.com/acme/bench";
                "org.opencontainers.image.revision" = self.rev or "dirty";
              }
            '';
            description = "Image labels, over the org.opencontainers.image.* ones every image gets (title, source, version, licenses, and revision when the bench's flake has frappe-nix as the `frappe-nix` input). Those describe frappe-nix; set source, version and revision here to describe the bench instead.";
          };
          nonRoot = mkOption {
            type = types.bool;
            default = true;
            description = "Run every image as frappe (uid/gid 1000) instead of root, with the paths it writes (/bench/sites, /bench/logs, /bench/config, nginx's log, cache and temp directories) owned by it. The default since 2.0.0 (opt-in through 1.x). A sites volume a 1.x root image wrote is owned by root and needs a one-time chown first: see Running as non-root in docs/production/images.md. false runs the images as root.";
          };
        };
      };
    }
  );

  config = {
    perSystem =
      {
        config,
        pkgs,
        lib,
        ...
      }:
      let
        # Every read of cfg goes through the removed options' error first
        # (perSystem has no `assertions` option to collect them).
        cfg =
          if config.frappe-nix.removals != [ ] then
            throw ''
              frappe-nix: ${lib.concatStringsSep "\n" config.frappe-nix.removals}
              See frappe-nix's docs/development/upgrading.md, "1.x to 2.0".''
          else
            config.frappe-nix;

        appMode = cfg.app.enable;

        # nodeNestedFrontendExcludes plus the app's own excludeNodeTargets, as
        # "app/subdir" keys: what every node-target discovery leaves out.
        nodeExcludes =
          cfg.nodeNestedFrontendExcludes
          ++ lib.optionals appMode (
            (import ../lib/node-targets.nix { inherit lib; }).appExcludes {
              app = cfg.app.name;
              dirs = cfg.app.excludeNodeTargets;
            }
          );

        # frappe first (bench installs it first and every other app imports it),
        # then the declared siblings in declaration order, then the app under
        # development. This list *is* sites/apps.txt, so the order is the
        # install order.
        appList = [
          {
            name = "frappe";
            src = cfg.app.frappe;
          }
        ]
        ++ cfg.app.siblings
        ++ [
          {
            name = cfg.app.name;
            src = cfg.app.src;
          }
        ];

        # What sites/apps.json should say about where each app came from, for
        # the facts only the flake knows: a pinned input's commit, and the ref
        # it was pinned at. The tree alone cannot say either — the assembled
        # workspace has no .git, and a flake input carries its rev but not its
        # ref. The ref is in the app repo's own flake.lock, keyed by input name,
        # which a `{ name; src; }` entry does not carry; the narHash is on both
        # sides, so match on that. Anything still unknown is left null and the
        # tool fills it from the checkout where there is one (the dev bench's
        # apps/<app> symlink), or leaves it null (the package build).
        appLock =
          let
            path = cfg.app.src + "/flake.lock";
          in
          if appMode && builtins.pathExists path then
            (builtins.fromJSON (builtins.readFile path)).nodes or { }
          else
            { };
        refByNarHash =
          narHash:
          let
            hits = lib.filter (node: (node.locked.narHash or null) == narHash) (lib.attrValues appLock);
          in
          if hits == [ ] then null else (lib.head hits).original.ref or null;
        provenanceOf =
          a:
          let
            inherit (a) src;
            # A plain path (the app under development as `./.`) has no metadata.
            isInput = builtins.isAttrs src;
            rev =
              if !isInput then
                null
              else
                src.rev or (if src ? dirtyRev then lib.removeSuffix "-dirty" src.dirtyRev else null);
            ref = if isInput && src ? narHash then refByNarHash src.narHash else null;
            branch =
              if ref != null then
                ref
              # frappe is pinned by the preset, so the preset's branch is the
              # ref it was fetched at unless the lock says otherwise.
              else if a.name == "frappe" then
                presets.${cfg.app.frappeVersion}.branch
              else
                null;
          in
          {
            commit_hash = rev;
            inherit branch;
            is_repo = isInput && (src ? rev || src ? dirtyRev);
          };
        appProvenance = lib.optionalAttrs appMode (
          lib.listToAttrs (map (a: lib.nameValuePair a.name (provenanceOf a)) appList)
        );
        provenanceFile = pkgs.writeText "apps-provenance.json" (builtins.toJSON appProvenance);

        lockRel = "${cfg.app.lockDir}/uv.lock";
        locksRel = "${cfg.app.lockDir}/node-locks";
        lockPath = cfg.app.src + "/${lockRel}";
        # The fallback locks on their own, copied as a directory of just them. A
        # lock is an input of its target's node_modules, and `cfg.app.src +
        # "/…"` carries the whole app source as its context: every edit to the app
        # rebuilt every node_modules installed from a fallback lock (frappe/ui,
        # erpnext/banking, …), and with them benchRoot, builtBench and CI mode's
        # pinned assets, which are otherwise the pins' alone.
        locksPath =
          let
            dir = cfg.app.src + "/${locksRel}";
          in
          if builtins.pathExists dir then
            builtins.path {
              path = dir;
              name = "frappe-nix-node-locks";
            }
          else
            dir;
        lockPresent = appMode && builtins.pathExists lockPath;

        missingLockMessage = ''
          frappe-nix: ${lockRel} is missing, so the Python workspace for
          ${cfg.app.name} cannot be resolved.

          In app mode the bench root's pyproject.toml is generated by Nix — there
          is nothing there for you to edit — but the resolution it produces is a
          fact about this repository, so it is committed here. Generate it:

              nix run .#relock

          That assembles the same workspace this flake does, runs `uv lock` in it,
          writes ${lockRel} (and ${locksRel}/, for pins without a yarn.lock) back
          here, and stages them. The
          staging matters: a flake's source tree is exactly its tracked files, so
          an untracked lock is invisible to evaluation and you would see this
          message again.
        '';

        mkAppWorkspace =
          { withLock }:
          import ../lib/app-workspace.nix {
            inherit pkgs lib;
            apps = appList;
            projectName = "${normalizeDist cfg.app.name}-bench";
            preset = presets.${cfg.app.frappeVersion};
            lockFile = if withLock then lockPath else null;
            # Opted-in apps only: ruff, pre-commit and semgrep leave the root's
            # dev group where the app pins its own (S1, lib/app-workspace.nix).
            appTools = if standardsShell.optedIn then cfg.app.src + "/tools/pyproject.toml" else null;
            # Apps that have not opted in: coverage and unittest-xml-reporting
            # stay in the root's dev group only where the committed lock's own
            # root lists them, so such an app keeps main's root, dev env and
            # lock (S35, lib/app-workspace.nix). The same lock for both
            # workspaces: relock's must agree.
            testToolsLock = if standardsShell.optedIn then null else lockPath;
            buildDeps = buildDepsTools.command;
          };

        # Two of them, and the difference matters: `relock` exists precisely for
        # the case where there is no lock yet, so it cannot reach a workspace
        # that throws without one.
        appWorkspace = mkAppWorkspace { withLock = true; };
        appWorkspaceSkeleton = mkAppWorkspace { withLock = false; };

        workspaceTool = import ../lib/workspace-tool.nix { inherit pkgs; };

        # Lays a real, writable bench down under the app repo.
        #
        # The assembled workspace is what Nix evaluates from and it is read-only,
        # but a bench is a thing that gets written to: `bench build` writes into
        # apps/*/*/public/dist, yarn writes node_modules, and sites/ holds the dev
        # site's credentials. And bench's own is_bench_directory() wants apps/,
        # sites/, config/, logs/ and config/pids to all exist before it will
        # dispatch a single frappe command.
        #
        # Idempotent, and on the common path one `cat` and a string compare: the
        # stamp is a store file naming each copied app's source, which is
        # exactly what changes when a pin moves, and the app under development
        # by name only. Not the workspace's store path, which takes in that
        # app's source too: every uncommitted edit would then recopy every
        # pinned app. Its name has to be there: a rename (frappe-rename-app)
        # leaves apps/<old name> linking to this checkout, which only the
        # refresh's rebuilt apps/ removes, and frappe-test takes the first link
        # to the checkout as the app it tests.
        appBenchPins = pkgs.writeText "frappe-nix-app-bench-pins" (
          "dev ${cfg.app.name}\n"
          + lib.concatMapStrings (a: "${a.name} ${a.src}\n") (lib.filter (a: a.name != cfg.app.name) appList)
        );
        appBenchMaterialize = ''
          _bench="$FRAPPE_BENCH_ROOT"
          _want="${appBenchPins}"
          _stamp="$_bench/.frappe-nix-workspace"

          mkdir -p "$_bench/apps" "$_bench/sites" "$_bench/logs" "$_bench/config/pids"

          # Backstop. This tree lives inside the repository, and a copy of the
          # framework that leaked into the flake's source would change `self` on
          # every evaluation and grow without bound.
          [ -f "$_bench/.gitignore" ] || printf '*\n' > "$_bench/.gitignore"

          if [ "$(cat "$_stamp" 2>/dev/null || true)" != "$_want" ]; then
            echo "frappe-nix: refreshing ${cfg.app.benchDir}/apps from the flake pins…"

            # Cleared first and written last, so an interrupted refresh is
            # retried on the next entry rather than remembered as done.
            rm -f "$_stamp"

            _new="$_bench/.apps.new"
            rm -rf "$_new"
            mkdir -p "$_new"

            # Named apps, not `cp -R` of the workspace's apps/: this skips the app under
            # development (about to become a symlink), and it makes an app that
            # was *removed* from the pins actually disappear, which merging into
            # the existing tree would not. Copied from the sources rather than
            # through the assembled workspace, whose apps/ hold symlinked files —
            # `cp -R` would reproduce the links and hand the developer a tree
            # whose every file is read-only and lives in the store.
            ${lib.concatMapStrings (a: ''
              ${pkgs.coreutils}/bin/cp -R --reflink=auto ${a.src} "$_new/${a.name}"
              chmod -R u+w "$_new/${a.name}"
            '') (lib.filter (a: a.name != cfg.app.name) appList)}

            # Carry each app's node_modules across, its nested frontends' too
            # (erpnext's banking/node_modules). They are not an output of the
            # pin — the install runs outside Nix because nested frontends'
            # postinstall needs network the sandbox does not have — and
            # re-fetching them on every bump would make `nix flake update` cost
            # minutes per app. Carrying only apps/<app>/node_modules, which
            # holds the install's sentinel, left the nested ones behind under
            # a sentinel that still said "installed". frappe-nix-node-modules
            # re-checks each app's manifests, and the nested installs its
            # sentinel lists, immediately after this and reinstalls only what
            # genuinely moved. The app under development is a symlink to the
            # checkout, whose node_modules stay where they are.
            for _old in "$_bench"/apps/*; do
              [ -d "$_old" ] && [ ! -L "$_old" ] || continue
              _app="$(basename "$_old")"
              [ -d "$_new/$_app" ] || continue
              ${nodeModulesTool}/bin/frappe-nix-node-modules --carry "$_old" "$_new/$_app" || true
            done

            # Swap, then delete: a crash between the two leaves a complete old
            # tree and no stamp, which the next entry redoes from scratch.
            rm -rf "$_bench/.apps.old"
            [ -d "$_bench/apps" ] && mv "$_bench/apps" "$_bench/.apps.old"
            mv "$_new" "$_bench/apps"
            rm -rf "$_bench/.apps.old"

            printf '%s\n' "$_want" > "$_stamp"
            echo "frappe-nix: apps refreshed — compiled assets are stale, run 'bench-build'"
          fi

          # Outside the stamped block on purpose. It costs one readlink, and it
          # is the one thing that has to be true even when the stamp says the
          # tree is current: deleting apps/${cfg.app.name} by hand is a plausible
          # accident and this is what heals it.
          if [ "$(readlink "$_bench/apps/${cfg.app.name}" 2>/dev/null)" != "$DEVENV_ROOT" ]; then
            rm -rf "$_bench/apps/${cfg.app.name}"
            ln -s "$DEVENV_ROOT" "$_bench/apps/${cfg.app.name}"
          fi

          # Each app's nested public link: apps/<app>/<app>/public/node_modules
          # -> ../../node_modules. `bench build` is what writes it in a vanilla
          # bench — the package build counts on the same link (lib/bench.nix) —
          # and two things reach the installed packages only through it:
          #
          # - Build-time CSS imports. @frappe/esbuild-plugin-postcss2 reads a
          #   path like frappe/public/node_modules/highlight.js/styles/
          #   tomorrow.css cwd-relative to apps/frappe — and not only for frappe's
          #   own bundles: another app's stylesheet can import that same path
          #   (carbon_frappe's desk.bundle.scss does), so the watcher needs
          #   frappe's link even while watch.excludePublishers leaves frappe
          #   itself unwatched.
          # - Served files. sites/assets/<app> is <app>/public, so
          #   /assets/<app>/node_modules/... is this link: frappe's code editor
          #   loads ace-builds from it, and an app's hooks may include CSS or JS
          #   from it.
          #
          # A dev loop of `watch` never builds, so the link never comes to exist
          # on its own; and a pin bump rebuilds apps/ from the sources while
          # carrying only the top-level apps/*/node_modules across, destroying a
          # link a build did leave behind. So, like the dev-app heal above, on
          # every entry rather than only on pin change — at the cost of a stat
          # and a readlink per app while the link is in place. The app under
          # development included: its link lands in the developer's own tree,
          # where `bench build` puts it too, under the `node_modules` every
          # `bench new-app` .gitignore lists.
          #
          # The apps with a yarn.lock, which are the apps frappe-nix-node-modules
          # installs; the link may dangle on a first entry until it runs later in
          # enterShell. A link that already reaches apps/<app>/node_modules is
          # left as it is, so `bench build`'s absolute one is not rewritten to
          # this relative one and back on every build. A real directory at the
          # destination is left alone — `ln -sfn` does not replace one, it
          # nests inside it.
          for _app in ${lib.escapeShellArgs benchInfra.appsWithNode}; do
            _public="$_bench/apps/$_app/$_app/public"
            _link="$_public/node_modules"
            [ -d "$_public" ] || continue
            [ -L "$_link" ] || [ ! -e "$_link" ] || continue
            [ "$(readlink "$_link" 2>/dev/null)" = ../../node_modules ] && continue
            [ "$_link" -ef "$_bench/apps/$_app/node_modules" ] && continue
            ln -sfn ../../node_modules "$_link"
          done

          # sites/apps.txt and sites/apps.json, from the workspace's members —
          # the same call, on the same pyproject.toml, as the package build.
          # The provenance file carries what the flake knows (each pin's
          # commit and ref); apps/${cfg.app.name} is a symlink to this
          # checkout, which has a .git, so the tool reads the rest from there.
          ${workspaceTool}/bin/frappe-nix-workspace sync-registry \
            --pyproject ${appWorkspace}/pyproject.toml \
            --apps-dir "$_bench/apps" --sites-dir "$_bench/sites" \
            --provenance ${provenanceFile}

          # The dev defaults a scaffolded bench commits, which app mode has no
          # committed file to carry — the same set frappe_init/template.py's
          # reconcile_common_site_config writes, minus the ports, which
          # tasks."frappe:config" owns. Written once and never reconciled: after
          # this the file is the developer's.
          #
          # `mariadb_root_password: ""` is carried for parity, not because it
          # spares you the prompt. frappe reads it as
          # `conf.get("mariadb_root_password") or ... or getpass(...)`
          # (frappe/database/mariadb/setup_db.py), and an empty string is falsy,
          # so `bench new-site` asks anyway. The empty answer is the right one —
          # this MariaDB's root has no password — which is why `bench provision`
          # says to press Enter.
          if [ ! -f "$_bench/sites/common_site_config.json" ]; then
            ${pkgs.jq}/bin/jq -n ${
              lib.escapeShellArg (
                builtins.toJSON (
                  {
                    developer_mode = 1;
                    live_reload = true;
                    serve_default_site = true;
                    shallow_clone = true;
                    use_redis_auth = false;
                    background_workers = 1;
                    gunicorn_workers = 1;
                    mariadb_root_password = "";
                  }
                  // lib.optionalAttrs (cfg.defaultSite != "") { default_site = cfg.defaultSite; }
                )
              )
            } > "$_bench/sites/common_site_config.json"
          fi
        '';

        # The assembled workspace as a genuine `path` value.
        #
        # Import-from-derivation, and unavoidable: uv2nix's loadWorkspace takes
        # one directory, and Nix has no pure way to synthesise a directory. Kept
        # cheap by making that derivation a symlink farm rather than a copy of
        # the framework — see lib/app-workspace.nix.
        #
        # The dance is forced by two separate rules. uv2nix reaches for
        # lib.path.splitRoot, which rejects anything that is not a `path`, so the
        # derivation and its outPath string are both out. And a string carrying
        # store-path context cannot be appended to a path. So: read it once
        # through the string *with* context, which is what makes Nix realise it,
        # and only then drop the context to build the path.
        appWorkspacePath =
          let
            realized = builtins.readDir "${appWorkspace}";
          in
          builtins.seq realized (/. + builtins.unsafeDiscardStringContext "${appWorkspace}");

        effectiveWorkspaceRoot =
          if appMode then
            (if lockPresent then appWorkspacePath else throw missingLockMessage)
          else if cfg.workspaceRoot != null then
            cfg.workspaceRoot
          else
            throw "frappe-nix: set either `workspaceRoot` (a bench repo) or `app.enable` (a single app's repo).";

        overrides = import ../lib/overrides.nix;

        builtinOverrides = overrides.builtin {
          inherit pkgs;
          mariadb = cfg.mariadb.package;
        };

        dg = cfg.devguard;
        mc = dg.mail;
        # The catcher (the `mailpit` tree) and the guard that sends mail to it
        # (devguard.mail) are separate: Mailpit runs whether or not the guard
        # is on.
        mp = cfg.mailpit;
        mailpitEnabled = mp.enable;
        mailGuard = dg.enable && mc.enable;

        # What the egress guard lets through, for the banner: frappe_devguard
        # unions the two lists itself, so both are shown.
        egressAllowHosts = lib.unique (dg.egress.allowHosts ++ dg.integrations.allowHosts);

        sockets = cfg.sockets.enable;

        portOffset = portOffsetOf cfg;

        # Every base below is the preferred port, as the shell is evaluated.
        # devenv's allocator is the identity under flake integration, so
        # `devenv up` leases nginx's and Mailpit's itself (the frappe-ports
        # process) and they read theirs back from ports.json; see portLease.
        webBase = cfg.ports.http;

        # Per-bench, for the same reason every other port here is: a shared base
        # means two benches both resolve to 3306 and whichever answers first
        # wins. See the mysqld settings below for what connects over TCP at all
        # when the socket is right there.
        dbBase = cfg.ports.db;

        # These carry the per-bench offset through their option defaults
        # (ports.smtp and the rest), so a consumer overriding mailpit.port still
        # drives both Mailpit and the address Frappe is redirected to.
        mailpitSmtpBase = mp.port;
        mailpitHttpBase = mp.httpPort;
        mailpitPop3Base = mp.pop3.port;

        # Single source of truth: the same values reach Mailpit through
        # MAILPIT_* and Frappe through these baked defaults, so the two can
        # never drift. FRAPPE_DEVGUARD_* overrides them at runtime.
        devguardConfig = {
          enabled = dg.enable;
          guards = {
            egress = {
              inherit (dg.egress) enable;
              allow_hosts = dg.egress.allowHosts;
            };
            # Where to redirect is the catcher's (mailpit.*); whether to is
            # the guard's.
            mail = {
              inherit (mc) enable;
              inherit (mp) host port;
              http_port = mp.httpPort;
              inherit (mc) sender;
              inherit (mc) unmute;
              pop3_enabled = mailpitEnabled && mp.pop3.enable;
              pop3_port = mp.pop3.port;
              pop3_user = mp.pop3.user;
              pop3_password = mp.pop3.password;
            };
            backups.enable = dg.backups.enable;
            objectstore = {
              conditional_writes = dg.objectstore.conditionalWrites;
              enable = dg.objectstore.enable;
              mode = dg.objectstore.mode;
            };
            integrations = {
              enable = dg.integrations.enable;
              allow_hosts = dg.integrations.allowHosts;
            };
            google.enable = dg.google.enable;
            webhooks.enable = dg.webhooks.enable;
            plaid.enable = dg.plaid.enable;
            # The shared job denylist (python-devops-nix docs/conventions.md,
            # Job denylist), which guards/scheduler.py enforces.
            jobs = {
              inherit (dg.jobs) enable;
              block_server_scripts = dg.jobs.blockServerScripts;
              # Unioned with the built-in list (blocked_jobs), which lives in
              # _product.py so the two never drift.
              extra_blocked = dg.jobs.extraBlocked;
            };
          };
        };

        # The graft packages (lib/grafts.nix): frappe_devguard from
        # python-devops-nix's devguard core and lib/devguard, with
        # devguardConfig baked in as _baked.json; the others with the shared
        # _hook.py. Each has its own content hash, so unrelated frappe-nix
        # edits don't churn the virtualenvs.
        grafts = import ../lib/grafts.nix {
          inherit pkgs;
          inherit (inputs) python-devops-nix;
        };
        devguardPkg = grafts.devguard devguardConfig;

        mailpitPop3Auth = pkgs.writeText "mailpit-pop3-auth" ''
          ${mp.pop3.user}:${mp.pop3.password}
        '';

        # Unlike devguard there is nothing to bake into the others:
        # frappe_unixsock reads only runtime facts (the paths of sockets other
        # processes in this bench listen on); frappe_journald keys off
        # JOURNAL_STREAM, which systemd sets, and FRAPPE_NIX_LOG_LEVEL;
        # frappe_nodebuild reads the preload's path from
        # FRAPPE_NIX_ESBUILD_PRELOAD; frappe_benchcli's two routes are fixed,
        # and mirror the umbrella wrapper's `case` in lib/scripts.nix.
        inherit (grafts)
          unixsock
          journald
          nodebuild
          benchcli
          ;

        # `bench watch`, with the esbuild target `bench build` uses, only the
        # apps someone edits, no right-to-left rebuilds and native Sass. See
        # lib/bench-watch.py and the watch.* options.
        benchWatch = ../lib/bench-watch.py;
        benchWatchArgs = lib.escapeShellArgs (
          (
            if cfg.watch.apps != null then
              [ "--apps=${lib.concatStringsSep "," cfg.watch.apps}" ]
            else
              map (p: "--exclude-publisher=${p}") cfg.watch.excludePublishers
          )
          ++ lib.optional (!cfg.watch.rtl) "--skip-rtl"
          ++ lib.optional cfg.watch.nativeSass "--sass=${sassEmbedded}/${sassEmbedded.module}"
          ++ lib.optional (!cfg.watch.rtl || cfg.watch.nativeSass) "--preload=${../lib/js}/esbuild-preload.js"
        );
        sassEmbedded = import ../lib/sass-embedded.nix { inherit pkgs; };

        # The browser Print Designer's install looks for in the bench, linked on
        # shell entry (lib/chrome-headless-shell.nix). Linux only, as nixpkgs'
        # build is: elsewhere the download it would have made still runs.
        chromeHeadlessShell = import ../lib/chrome-headless-shell.nix { inherit pkgs; };
        linkChromium = lib.optionalString pkgs.stdenv.hostPlatform.isLinux (
          chromeHeadlessShell.link chromeHeadlessShell.package "$FRAPPE_BENCH_ROOT"
        );

        # The wkhtmltopdf Frappe's classic PDF generator runs: python-devops-nix's
        # pdfkiln, a drop-in that renders with Chromium (nixpkgs' chromium on Linux,
        # google-chrome on darwin).
        pdfkiln = inputs.python-devops-nix.packages.${pkgs.stdenv.hostPlatform.system}.pdfkiln;

        # The darwin shell's browser. google-chrome is unfree, and the bench's pkgs
        # (flake-parts', from its nixpkgs) allow no unfree package, so it comes from
        # an import that allows that one package and no other.
        googleChrome =
          (import inputs.nixpkgs {
            inherit (pkgs.stdenv.hostPlatform) system;
            config.allowUnfreePredicate = pkg: builtins.elem (lib.getName pkg) [ "google-chrome" ];
          }).google-chrome;

        pythonEnvs = import ../lib/python.nix {
          inherit pkgs lib;
          inherit (cfg)
            python
            name
            nodejs
            newerMacosWheels
            ;
          workspaceRoot = effectiveWorkspaceRoot;
          # The bench's absolute path, not "$FRAPPE_BENCH_ROOT": a process started
          # with a scrubbed environment (Frappe's Flow daemon keeps only its
          # INHERITED_ENV) expands the variable to nothing and loses every editable
          # app. Same value as FRAPPE_BENCH_ROOT (benchPath, below).
          # perSystem's config has no devenv.root; the shell's evaluated config does.
          editableRoot =
            let
              root = config.devenv.shells.default.devenv.root;
            in
            if appMode then "${root}/${cfg.app.benchDir}" else root;
          lockAuditRelock = if appMode then appRelockAdvice else null;
          # Keyed on the distribution name uv resolved the member to, which is
          # what the package set is indexed by — the app's own [project].name,
          # PEP 503 normalized.
          srcOverrides =
            lib.optionalAttrs appMode (
              lib.listToAttrs (
                map (
                  a:
                  lib.nameValuePair (normalizeDist
                    (builtins.fromTOML (builtins.readFile (a.src + "/pyproject.toml"))).project.name
                  ) a.src
                ) (lib.filter (a: builtins.pathExists (a.src + "/pyproject.toml")) appList)
              )
            )
            # Only applies if uv.lock already carries frappe-runtime — srcOverrides
            # filters to names present in the set — so a bench that has not declared
            # it is unaffected: it runs the split processes until enterShell has
            # reconciled the dependency in (see runtimeActive).
            // lib.optionalAttrs (cfg.runtime.enable && cfg.runtime.src != null) {
              frappe-runtime = cfg.runtime.src;
            };
          inherit (inputs) pyproject-nix;
          inherit (inputs) pyproject-build-systems;
          inherit (inputs) uv2nix python-devops-nix;
          extraOverrides = lib.composeManyExtensions [
            builtinOverrides
            cfg.pythonOverrides
          ];
          devguard = if dg.enable then devguardPkg else null;
          # Both envs, and therefore builtBench, the containers and the NixOS
          # module. Independent of devguard.enable: turning the guards off must
          # not silently put the web server back on TCP.
          inherit unixsock;
          # Both envs too; it only acts under a systemd unit, so the dev shell,
          # the OCI images and a terminal on the host keep stock output.
          inherit journald;
          # Both envs: builtBench builds its assets with prodPythonEnv's bench.
          inherit nodebuild;
          # The dev env only, whatever devguard.enable says: it is routing, not
          # a guard, and the shell's `bench` is not the only one a terminal can
          # reach.
          inherit benchcli;
        };

        # A bench still carrying the hash-era options gets a sentence, not an
        # "unexpected argument" from lib/bench.nix.
        benchInfraChecks =
          lib.throwIf (cfg.nodeOfflineHashes != { })
            "frappe-nix: nodeOfflineHashes was removed — node_modules are built from each app's yarn.lock directly, with one fetch per tarball by the integrity the lock states. Delete the option and node-offline-hashes.json."
            (
              lib.warnIf (lib.any (o: o ? yarnFlags) (lib.attrValues cfg.nodeOverrides))
                "frappe-nix: nodeOverrides.<app>.yarnFlags is not read — the offline install's flags are yarnConfigHook's; see the nodeOverrides option for what it takes."
                true
            );

        benchInfra =
          assert benchInfraChecks;
          import ../lib/bench.nix {
            inherit pkgs lib;
            base = inputs.python-devops-nix.lib;
            inherit (inputs) pnpm2nix;
            inherit (cfg)
              python
              nodejs
              nodeOverrides
              extraPackages
              esbuildTarget
              ;
            nodeNestedFrontendExcludes = nodeExcludes;
            inherit (pythonEnvs) prodPythonEnv rootPyproject;
            workspaceRoot = effectiveWorkspaceRoot;
            # The fallback locks: the app repository's in app mode (the assembled
            # workspace is rebuilt on every pin bump, so nothing can be committed
            # to it), the bench root's otherwise.
            nodeLocksDir = if appMode then locksPath else effectiveWorkspaceRoot + "/node-locks";
            nodeLocksLabel = if appMode then locksRel else "node-locks";
            nodeLocksCommand =
              if appMode then "nix run .#relock -- --node-locks" else "bench-update --node-locks";
            # In app mode the list is known exactly and the sources are wanted
            # unmirrored — benchRoot copies them into a tree `bench build` writes
            # into, and the workspace's own apps/ are symlinks. See lib/bench.nix.
            appNames = if appMode then map (a: a.name) appList else null;
            appSrcs =
              if appMode then lib.listToAttrs (map (a: lib.nameValuePair a.name a.src) appList) else null;
            provenance = appProvenance;
          };

        # ── CI mode's prebuilt assets (app mode) ─────────────────────────────
        #
        # A test bench needs compiled assets: frappe reads sites/assets/assets.json
        # for every island check and every boot, and a bench refreshed from the
        # pins has none. Every app but the one under development is a pin, so its
        # assets are a pure function of the pins and can be built once, in Nix, and
        # reused until a pin moves. That is this bench: builtBench over the pinned
        # apps alone. Nothing in it reaches the app under development (not its
        # source, not its distribution in the virtualenv, not its provenance), so an
        # edit to the app leaves it built. CI mode's frappe-test realizes it on
        # demand, copies it in and builds only the app under test on top
        # (py/frappe_nix_tools/frappe_nix_tools/app_tools/frappe_test.py). The shell
        # never builds it: see FRAPPE_NIX_PINNED_ASSETS_DRV below.
        pinnedApps = lib.filter (a: a.name != cfg.app.name) appList;
        pinnedDists = map (
          a: normalizeDist (builtins.fromTOML (builtins.readFile (a.src + "/pyproject.toml"))).project.name
        ) (lib.filter (a: builtins.pathExists (a.src + "/pyproject.toml")) pinnedApps);
        pinnedBenchInfra = import ../lib/bench.nix {
          inherit pkgs lib;
          base = inputs.python-devops-nix.lib;
          inherit (inputs) pnpm2nix;
          inherit (cfg)
            python
            nodejs
            nodeOverrides
            extraPackages
            esbuildTarget
            ;
          nodeNestedFrontendExcludes = nodeExcludes;
          # The root's own dependencies (frappe-bench, which `bench build` is) and
          # the pinned apps' distributions; not the app under development.
          prodPythonEnv = pythonEnvs.mkProdEnv "${normalizeDist cfg.app.name}-pinned-assets-env" (
            lib.genAttrs (pythonEnvs.rootDepNames ++ pinnedDists) (_: [ ])
          );
          # A workspace of the pinned apps only, for the registry benchRoot writes:
          # the full one takes in the app's source and would rebuild with it.
          workspaceRoot = import ../lib/app-workspace.nix {
            inherit pkgs lib;
            apps = pinnedApps;
            projectName = "${normalizeDist cfg.app.name}-pinned-bench";
            preset = presets.${cfg.app.frappeVersion};
          };
          nodeLocksDir = locksPath;
          nodeLocksLabel = locksRel;
          nodeLocksCommand = "nix run .#relock -- --node-locks";
          appNames = map (a: a.name) pinnedApps;
          appSrcs = lib.listToAttrs (map (a: lib.nameValuePair a.name a.src) pinnedApps);
          provenance = lib.filterAttrs (name: _: name != cfg.app.name) appProvenance;
        };

        # The "how to re-lock" half of the stale-lock message. Bench mode's
        # points at `uv lock` in a bench root the user owns; there is no such
        # root here.
        appRelockAdvice = ''
          This is what a pin bump looks like: `nix flake update` moved one of
          ${lib.concatMapStringsSep ", " (a: "apps/${a.name}") appList}, or this
          app's own pyproject.toml gained a requirement, and ${lockRel} was not
          regenerated with it.

          The workspace root named above is *generated* — it lives in the Nix
          store and there is nothing of yours to run `uv lock` in. Re-lock from
          this repository instead:

              nix run .#relock
        '';

        # Declared in modules/secrets.nix, which is top-level because
        # agenix-shell's own secret options are. Empty when secrets are off.
        secretsCfg = topLevel.config.frappe-nix.secrets;

        secretsTools = import ../lib/secrets.nix {
          inherit pkgs;
          inherit (inputs) python-devops-nix;
          cfg = secretsCfg;
        };

        # The app standards in app mode (`frappe-nix`, `frappe-init`, and every
        # lib/standards/tools/*.nix), their `nix run .#<tool>` apps and their
        # enterShell snippet, all only for an app that opted in (a
        # [tool.frappe-nix] table in its pyproject.toml, S35): `optedIn` is false
        # and the rest empty otherwise. See lib/standards/shell.nix.
        standardsShell = import ../lib/standards/shell.nix {
          inherit pkgs;
          inherit (inputs) python-devops-nix;
          pyproject = cfg.app.src + "/pyproject.toml";
        };

        # python-devops-nix's development shell pieces,
        # configured for frappe-nix: see lib/shell-tools.nix. On the bench's
        # own interpreter, so the shell carries no second Python.
        shellTools = import ../lib/shell-tools.nix {
          inherit pkgs;
          base = inputs.python-devops-nix.lib;
          inherit (cfg) python;
        };

        # FRAPPE_NIX_CI's enterShell snippets (lib.ciMode).
        inherit (shellTools) ciMode;

        scripts = import ../lib/scripts.nix {
          inherit lib pkgs;
          base = inputs.python-devops-nix.lib;
          inherit (benchInfra) appsWithNode;
          benchBin = "${pythonEnvs.devPythonEnv}/bin/bench";
          secrets = secretsTools;
          # The bench commands written in Python (py/frappe_nix_tools,
          # bench_cli.py), on frappe-nix's tool interpreter. Exec'd by path,
          # not put on PATH: a Python package in the shell's packages would put
          # its site-packages on PYTHONPATH ahead of the bench venv's. Not the
          # console script either, whose wrapper prepends its own PATH (see
          # lib/bench-cli.nix).
          benchCli = import ../lib/bench-cli.nix {
            inherit pkgs;
            inherit (standardsOutputs) frappeNixTools;
          };
          # edit-secret, rekey-secrets, check-secrets, and setup-backup-access
          # when restoring can fetch. Empty when secrets are off.
          secretScripts = secretsTools.scripts (
            lib.optionalAttrs cfg.restore.enable { fetch = lib.getExe backupFetch; }
          );
          restore = cfg.restore // {
            fetch = lib.getExe backupFetch;
            # Sourced by bench-restore at the moment it needs the credentials,
            # not by enterShell: see loadSecrets in python-devops-nix's
            # lib.secrets.tools for why.
            loadSecrets = lib.optionalString secretsTools.enabled (
              secretsTools.loadSecrets config.agenix-shell.installationScript
            );
            # Nix-time, not $FRAPPE_DEVGUARD_ENABLED: `devguard.enable = false`
            # is a persistent property of the bench, so every later `devenv up`
            # is unguarded too. A per-command disable is scoped to that command
            # and is nobody's problem.
            devguard = dg.enable;
          };
          # percona-toolkit is in the closure only when it will be used. With
          # `enable` off, a hand-run `bench-offline-migrate` still plans — it
          # needs no pt-osc to say what it would do — and for a real run looks
          # for the tool on PATH.
          offlineMigrate =
            cfg.offlineMigrate
            // lib.optionalAttrs cfg.offlineMigrate.enable {
              ptOsc = "${ptOscTool}/bin/frappe-nix-pt-osc";
            };
          nodeModulesBin = "${nodeModulesTool}/bin/frappe-nix-node-modules";
          nodeVerifyBin = "${nodeVerifyTool}/bin/frappe-nix-node-verify";
          pythonBin = "${pythonEnvs.devPythonEnv}/bin/python";
          nodeLocksBin = "${nodeLocksTool}/bin/frappe-nix-node-locks";
          inherit buildDepsSyncBin;
          nodeNestedFrontendExcludes = nodeExcludes;
          inherit appMode;
          lockDir = cfg.app.lockDir;
          # bench-get-app's clone (lib.sources).
          sources = lib.getExe shellTools.sources;
          # reconcile-apps renames before it installs, and replaces after.
          inherit (cfg) renamedApps replacedApps;
          # `relock` in the shell is the flake's `relock` app. A bench's only:
          # app mode's assembles the workspace, which the shell has no reason
          # to build, and its docs and messages already say `nix run .#relock`.
          relockBin = if appMode then null else "${relockTool}/bin/frappe-nix-relock";
          tui = lib.getExe tuiRun;
        };

        # reconcile-apps, with the renames and replacements around it (the
        # renamedApps and replacedApps options, in its configuration): the
        # script, and the frappe:apps-reconcile task.
        reconcileAppsExec = scripts.reconcile-apps.exec;

        # The app standards outputs; here for frappe-nix-tools, the package the
        # Python bench commands ship in.
        standardsOutputs = import ../lib/standards/outputs.nix {
          inherit pkgs;
          base = inputs.python-devops-nix.lib;
        };

        # The object-store half of `bench restore`: python-devops-nix's backup
        # fetch layer with frappe-nix's layout. See lib/backup-fetch.nix.
        backupFetch = import ../lib/backup-fetch.nix {
          inherit pkgs;
          inherit (inputs) python-devops-nix;
        };

        # Keeps `bench update` importable — see lib/bench-patches.nix for the
        # upstream hole it fills.
        benchPatchesTool = import ../lib/bench-patches.nix {
          inherit pkgs;
          inherit (standardsOutputs) frappeNixTools;
        };

        # Keeps `bench build` buildable — see lib/node-modules.nix for why the
        # install cannot simply be skipped once it has run.
        nodeModulesTool = import ../lib/node-modules.nix {
          inherit pkgs;
          inherit (standardsOutputs) frappeNixTools;
        };

        # Finds and repairs what yarn cannot see is broken in the cache and in
        # node_modules, ahead of that install. See lib/node-verify.py.
        nodeVerifyTool = import ../lib/node-verify.nix { inherit pkgs; };

        # pt-online-schema-change with its perl, for bench-offline-migrate. See
        # lib/offline-migrate.py.
        ptOscTool = import ../lib/offline-migrate.nix { inherit pkgs; };

        # Keeps the MariaDB datadir off btrfs copy-on-write: python-devops-nix's
        # lib.dbNocow (lib/shell-tools.nix) and the mariadb.noCow option.
        dbNocowTool = shellTools.dbNocow;

        # [tool.uv.extra-build-dependencies], derived from uv.lock after every
        # relock where the bench has the managed block (lib/build-deps.nix).
        buildDepsTools = import ../lib/build-deps.nix {
          inherit pkgs;
          inherit (inputs) python-devops-nix;
          extra = cfg.pythonBuildDependencies;
        };
        buildDepsSyncBin = "${buildDepsTools.sync}/bin/frappe-nix-build-deps-sync";

        # Keeps the workspace root in step with this frappe-nix: what
        # `frappe-init` would add to pyproject.toml on a re-run, plus the
        # re-lock, done on shell entry instead. See lib/root-sync.nix.
        rootSyncTool = import ../lib/root-sync.nix {
          inherit pkgs;
          buildDepsSync = buildDepsSyncBin;
          inherit (standardsOutputs) frappeNixTools;
        };

        # frappe-runtime is a normal workspace dependency, so a bench whose
        # pyproject.toml does not declare it resolves
        # ${devPythonEnv}/bin/frappe-runtime to a path that does not exist. A
        # bench that predates the runtime looks exactly like that, and it is
        # not an error here: the shell opens on the split processes for this one
        # session, enterShell reconciles the root (rootSyncTool), and the next
        # entry runs the runtime. Throwing instead — as this once did — blocked
        # the very shell hook that fixes it, and sent you to run the reconciler
        # from outside.
        #
        # Declared, not resolved: a name in [project].dependencies that uv.lock
        # does not carry is the lock audit's error (lib/python.nix), and it
        # says so before anything here is forced.
        runtimeDeclared = builtins.elem "frappe-runtime" pythonEnvs.rootDepNames;
        runtimeActive = cfg.runtime.enable && runtimeDeclared;

        # The dev-shell welcome banner: python-devops-nix's lib.banner, which
        # renders this spec with rich (nixpkgs' rich for cfg.python, kept out
        # of the bench's own environment). What is only known when the shell
        # starts is an @name@ placeholder, filled in enterShell (bannerVars).
        bannerSpec = {
          title = "${cfg.name} — Frappe Bench dev environment";
          commands = [
            {
              command = "devenv up";
              description = "start all services";
            }
            {
              command = "bench ui";
              description =
                if appMode then "the menu: stack and commands" else "the menu: stack, commands, app store";
            }
          ]
          ++ lib.optional (cfg.defaultSite != "") {
            command = "default site";
            description = cfg.defaultSite;
          }
          ++ (
            if appMode then
              [
                {
                  command = "bench-update";
                  description = "migrate + build";
                }
                {
                  command = "nix flake update";
                  description = "move the pinned apps";
                }
                {
                  command = "nix run .#relock";
                  description = "after any pin or manifest change";
                }
              ]
            else
              [
                {
                  command = "bench-update";
                  description = "pull + migrate + build";
                }
                {
                  command = "bench-update --pull";
                  description = "pull app submodules only";
                }
                {
                  command = "relock";
                  description = "re-lock uv.lock and node-locks/";
                }
              ]
          )
          ++ [
            {
              command = "bench-migrate";
              description = "run DB migrations";
            }
            {
              command = "bench-build";
              description = "build JS/CSS assets";
            }
            {
              command = "bench-clear-cache";
              description = "clear Frappe cache";
            }
            {
              command = "bench-console";
              description = "open Frappe Python REPL";
            }
          ];
          urls = [
            {
              label = "URL";
              url = "http://127.0.0.1:@port@";
            }
          ];
          facts = [
            {
              label = "Python";
              value = "${pythonEnvs.devPythonEnv}/bin/python";
            }
            {
              label = "Bench root";
              value = "@benchRoot@";
            }
          ]
          ++ lib.optional appMode {
            label = "App";
            value = [
              "apps/${cfg.app.name} → this repository (edits are live)"
              "the bench is generated; deleting it costs a re-copy, not the database"
            ];
          }
          ++ lib.optional sockets {
            label = "Sockets";
            value = "@runtime@/{mysql,redis,socketio,web}.sock";
          }
          ++ lib.optional (!mailGuard && mailpitEnabled) {
            label = "Mail";
            value = "the mail guard is off, so mail goes where each site sends it. ${mailpitUi} is up";
          }
          ++ lib.optional (cfg.defaultSite != "") {
            label = "Site";
            value = cfg.defaultSite;
          };
          # A persistent, project-level decision when off: while it stands,
          # bench restore will not carry production's encryption key
          # (restore.requireDevguard).
          guard = {
            inherit (dg) enable;
            egress = {
              inherit (dg.egress) enable;
              allow = egressAllowHosts;
            };
            mail = {
              enable = mailGuard;
              url = lib.optionalString mailpitEnabled "http://${mp.host}:@mailUi@";
              incoming = if mailpitEnabled && mp.pop3.enable then "served from Mailpit POP3" else "blocked";
            };
          };
          notes =
            lib.optional (mailGuard && !mailpitEnabled) {
              text = "⚠  Mailpit is off (mailpit.enable), so the mail the guard redirects to it fails to send.";
              style = "yellow";
            }
            ++ lib.optionals (cfg.runtime.enable && !runtimeDeclared) (
              map
                (text: {
                  inherit text;
                  style = "yellow";
                })
                [
                  "⚠  frappe-runtime is not in this shell's Python environment (uv.lock predates it):"
                  "   'devenv up' runs the split web/socketio/worker/scheduler processes until you"
                  "   re-enter the shell after the reconcile above has landed."
                ]
            );
        };
        # Mailpit's web UI, as the banner names it: @mailUi@ is the leased port
        # while the bench runs, else the preferred one.
        mailpitUi = "Mailpit (http://${mp.host}:@mailUi@)";

        # The menu (`bench ui`): python-devops-nix's lib.tui. It runs on its own
        # interpreter (textual, on the bench's Python), isolated from the
        # bench's environment, and changes nothing itself: every action is a
        # `bench …` command line it shows first. The store, lib/tui's
        # frappe_nix_tui, is a bench's: an app's siblings are flake inputs.
        tuiBase = inputs.python-devops-nix.lib.tui;
        tuiCommand = tuiBase.command {
          inherit pkgs;
          inherit (cfg) python;
          name = "frappe-nix-tui";
          plugins = lib.optional (!appMode) {
            name = "frappe_nix_tui";
            path = ../lib/tui/frappe_nix_tui;
          };
        };

        # The Commands tab: frappe-nix's own commands (bench_cli.py), built
        # here, and Frappe's, whose list takes the bench's apps to import: a
        # probe in the bench's environment, cached per environment.
        tuiOwnCommands = tuiBase.commands {
          inherit pkgs;
          name = "frappe-nix-commands";
          python = pkgs.python314.withPackages (_: [ standardsOutputs.frappeNixTools ]);
          target = "frappe_nix_tools.bench_cli:build_cli";
          cli = "bench";
          source = "frappe-nix";
        };
        tuiFrappeProbe = tuiBase.probe {
          interpreter = "${pythonEnvs.devPythonEnv}/bin/python";
          target = "frappe.utils.bench_helper:get_app_groups";
          cli = "bench";
          source = "frappe";
          interactive = [
            "console"
            "mariadb"
            "db-console"
            "jupyter"
            "serve"
            "watch"
          ];
        };

        tuiRun = tuiBase.script {
          inherit pkgs;
          tui = tuiCommand;
          name = "frappe-nix-ui";
          spec = {
            product = "frappe-nix";
            cli = "bench";
            root = "@benchRoot@";
            banner = bannerSpec;
            site = {
              label = "Site";
              url = "http://127.0.0.1:@port@";
              process = if runtimeActive then "runtime" else "web";
            };
            stack.actions = [
              {
                label = "Migrate";
                argv = [
                  "bench"
                  "migrate"
                ];
                help = "bench migrate: the site's patches and schema";
              }
              {
                label = "Build assets";
                argv = [
                  "bench"
                  "build"
                ];
              }
              {
                label = "Clear cache";
                argv = [
                  "bench"
                  "clear-cache"
                ];
              }
            ];
            actions = [
              {
                label = "Migrate";
                argv = [
                  "bench"
                  "migrate"
                ];
              }
              {
                label = "Build assets";
                argv = [
                  "bench"
                  "build"
                ];
              }
              {
                label = "Console";
                argv = [
                  "bench"
                  "console"
                ];
                interactive = true;
              }
            ]
            ++ lib.optional (!appMode) {
              label = "Update the bench";
              argv = [
                "bench"
                "update"
              ];
              help = "bench update: pull the apps, refresh the locks, migrate and build";
              after = "rebuild";
            };
            commands = [
              { file = "${tuiOwnCommands}"; }
              {
                probe = tuiFrappeProbe;
                cache = "@state@/frappe-nix/tui";
                cwd = "@benchRoot@/sites";
              }
            ];
          }
          // lib.optionalAttrs (!appMode) {
            plugin = {
              module = "frappe_nix_tui";
              config.catalog = "${../py/frappe_nix_tools/frappe_nix_tools/data/frappe-apps.json}";
            };
          };
          # As the banner's (enterShell), read when the menu starts and again
          # whenever the stack does: the ports are leased at `devenv up`.
          vars = {
            port = "$(p=\"$(frappe-nix-ports web 2>/dev/null)\"; echo \"\${p:-${toString webBase}}\")";
            mailUi = "$(p=\"$(frappe-nix-ports mailpit_ui 2>/dev/null)\"; echo \"\${p:-${toString mailpitHttpBase}}\")";
            benchRoot = "$FRAPPE_BENCH_ROOT";
            runtime = "$DEVENV_RUNTIME";
            state = "$DEVENV_STATE";
          };
        };

        nodeLocksTool = import ../lib/node-locks.nix {
          inherit pkgs;
          inherit (standardsOutputs) frappeNixTools;
        };

        relockTool = import ../lib/relock.nix {
          inherit pkgs lib appMode;
          inherit (cfg) nodejs;
          inherit (standardsOutputs) frappeNixTools;
          inherit nodeLocksTool buildDepsSyncBin;
          nodeNestedFrontendExcludes = nodeExcludes;
          workspace = if appMode then appWorkspaceSkeleton else null;
          lockDir = cfg.app.lockDir;
        };

        # The patch list frappe-bench ships. Resolved from the interpreter's own
        # sitePackages rather than globbed at runtime, so a python bump moves
        # this path loudly instead of silently turning the reconcile into a
        # no-op. Not `pathExists`-guarded: that would force the venv to build
        # during evaluation. The tool tolerates the file being absent, which is
        # what a bench whose pyproject.toml drops frappe-bench looks like.
        shippedBenchPatches = "${pythonEnvs.devPythonEnv}/${cfg.python.sitePackages}/bench/patches/patches.txt";

        # ── Editors (frappe-nix.ide; lib/ide.nix) ─────────────────────────
        ideLib = import ../lib/ide.nix { inherit lib; };
        pyrightConfig = ideLib.pyrightConfig {
          # PYTHONPATH's apps, in its order.
          inherit (benchInfra) appNames;
          inherit (cfg.python) pythonVersion;
          benchDir = if appMode then cfg.app.benchDir else null;
          devApp = if appMode then cfg.app.name else null;
          settings = cfg.ide.pyrightSettings;
        };
        # passthru.value is the same content as a Nix value, so a check can
        # read it without building the file (`nix flake check --no-build`
        # refuses import-from-derivation).
        pyrightConfigFile = pkgs.writeTextFile {
          name = "frappe-nix-pyrightconfig.json";
          text = builtins.toJSON pyrightConfig;
          passthru.value = pyrightConfig;
        };
        vscodeSettingsFile = pkgs.writeText "frappe-nix-vscode-settings.json" (
          builtins.toJSON ideLib.vscodeSettings
        );
        vscodeExtensionsFile = pkgs.writeText "frappe-nix-vscode-extensions.json" (
          builtins.toJSON ideLib.vscodeExtensions
        );

        # Anchored on $DEVENV_ROOT, not $PWD or $FRAPPE_BENCH_ROOT: the editor
        # opens the workspace root, which in app mode is the app's repository
        # and not the generated bench.
        ideSetup = ''
          # The repository's local exclude file (shared by its worktrees), or
          # empty outside a git checkout.
          _frappe_nix_ide_exclude="$(git -C "$DEVENV_ROOT" rev-parse --git-path info/exclude 2>/dev/null || true)"
          case "$_frappe_nix_ide_exclude" in
            "" | /*) ;;
            *) _frappe_nix_ide_exclude="$DEVENV_ROOT/$_frappe_nix_ide_exclude" ;;
          esac

          # A store symlink at $1 pointing at $2, unless something of the
          # developer's is there. A link the repository does not already
          # ignore goes in .git/info/exclude, which is never committed, so
          # it neither shows in `git status` nor needs a .gitignore change in
          # an existing repository.
          _frappe_nix_ide_link() {
            if [ -e "$DEVENV_ROOT/$1" ] && [ ! -L "$DEVENV_ROOT/$1" ]; then
              echo "frappe-nix: ./$1 is not a symlink, so it is yours; not linking $3 there (frappe-nix.ide)." >&2
              return 0
            fi
            if [ "$(readlink "$DEVENV_ROOT/$1" 2>/dev/null)" != "$2" ]; then
              ln -sfn "$2" "$DEVENV_ROOT/$1"
            fi
            if [ -n "$_frappe_nix_ide_exclude" ] &&
              ! git -C "$DEVENV_ROOT" check-ignore -q -- "$1" 2>/dev/null; then
              mkdir -p "$(dirname "$_frappe_nix_ide_exclude")"
              printf '/%s\n' "$1" >> "$_frappe_nix_ide_exclude"
            fi
          }
          _frappe_nix_ide_link .venv "${pythonEnvs.devPythonEnv}" "the dev virtualenv"
          _frappe_nix_ide_link pyrightconfig.json "${pyrightConfigFile}" "the generated pyright config"
          unset -f _frappe_nix_ide_link
          unset _frappe_nix_ide_exclude

          ${lib.optionalString cfg.ide.vscodeSettings ''
            # Seeded once; a project's own files are never overwritten.
            if [ ! -e "$DEVENV_ROOT/.vscode/settings.json" ]; then
              mkdir -p "$DEVENV_ROOT/.vscode"
              install -m 644 "${vscodeSettingsFile}" "$DEVENV_ROOT/.vscode/settings.json"
            fi
            if [ ! -e "$DEVENV_ROOT/.vscode/extensions.json" ]; then
              mkdir -p "$DEVENV_ROOT/.vscode"
              install -m 644 "${vscodeExtensionsFile}" "$DEVENV_ROOT/.vscode/extensions.json"
            fi
          ''}
        '';

      in
      lib.mkIf cfg.enable {
        packages.prodPythonEnv = pythonEnvs.prodPythonEnv;
        packages.devPythonEnv = pythonEnvs.devPythonEnv;
        # What `ide.enable` links to ./pyrightconfig.json, for an editor that
        # wants it somewhere else (`nix build .#pyrightConfig`).
        packages.pyrightConfig = pyrightConfigFile;
        frappe-nix.tui = tuiRun;
        # Unbuilt /bench tree — used by containers.nix and as input to builtBench.
        packages.benchRoot = benchInfra.benchRoot;
        # Production-ready bench with compiled assets + passthru interpreters.
        packages.builtBench = benchInfra.builtBench;
        packages.default = benchInfra.builtBench;

        # Deliberately outside every other output's dependency graph: it has to
        # evaluate when nothing that touches the Python workspace can.
        apps = lib.mkMerge [
          {
            relock = {
              type = "app";
              program = "${relockTool}/bin/frappe-nix-relock";
            };
          }
          # `nix run .#frappe-init -- --sync` with the frappe-nix flake.lock
          # pins, and `.#<tool>` for each app standards tool, in an opted-in
          # app (docs/app-standards/spec.md §3.3, §5).
          (lib.mkIf appMode standardsShell.apps)
        ];

        devenv.shells.default =
          {
            config,
            lib,
            pkgs,
            ...
          }:
          let
            # The bench tree. In a bench repo the project *is* the bench; in app
            # mode it is materialised under the project by enterShell.
            #
            # devenv's own root is deliberately NOT moved with it. $DEVENV_STATE
            # and $DEVENV_RUNTIME are both derived from it, so moving it would
            # drag the MariaDB datadir into the generated directory — making
            # `rm -rf` there destroy the dev database — and would lengthen every
            # socket path for no reason. Leaving it alone keeps the generated
            # tree disposable, which is the point of generating it.
            benchPath = if appMode then "${config.devenv.root}/${cfg.app.benchDir}" else config.devenv.root;

            # Every socket lives here, not in $DEVENV_STATE. DEVENV_RUNTIME is
            # ~27 bytes ($XDG_RUNTIME_DIR/devenv-<7 hex>, or /tmp/devenv-<7 hex>)
            # whereas $DEVENV_STATE is <project>/.devenv/state — which fits for a
            # shallow checkout and blows past the 108-byte sockaddr_un limit for
            # a deep one, as a bare "AF_UNIX path too long" from inside the
            # server. It is also created 0700, so the sockets are unreachable by
            # other users without any per-socket permission work.
            runtime = config.env.DEVENV_RUNTIME;

            # The port devenv allocated for mysqld, starting from dbBase, and
            # the same value it exports as MYSQL_TCP_PORT.
            #
            # Under sockets.enable nothing listens on it — skip-networking is
            # set — but it stays this bench's own number, and FRAPPE_DB_HOST/PORT
            # keep naming it precisely so a TCP client fails against *us* rather
            # than succeeding against a neighbour's 3306. See services.mysql.
            dbPort = config.processes.mysql.ports.main.value;

            mysqlSocket = "${runtime}/mysql.sock";
            redisSocket = "${runtime}/redis.sock";
            socketioSocket = "${runtime}/socketio.sock";
            webSocket = "${runtime}/web.sock";

            # Three slashes. `runtime` is absolute, so "unix://" + it gives
            # unix:///run/... — two would make node's
            # `connStr.replace("unix://","")` yield a *relative* path and
            # Python's urlparse yield a different wrong one, both silently.
            redisUrl = "unix://${redisSocket}";

            # The single public port: nginx when we are on sockets, otherwise
            # the web server itself. Read from the process that owns the
            # listener, which is where ports.main.allocate seeds it.
            #
            # NB the *preferred* port: under flake integration devenv's
            # allocator is the identity, so this is the base at every eval, and
            # in sockets mode nginx may be serving on another one that
            # frappe-ports leased (portLease). Never surface it in `env`; read
            # ports.json at run time. With sockets off it is the port, strictly.
            webPort =
              if sockets then
                config.processes.nginx.ports.main.value
              # Whichever process owns the public port: one runtime, or `bench serve`.
              else if runtimeActive then
                config.processes.runtime.ports.main.value
              else
                config.processes.web.ports.main.value;

            # How long frappe:config waits for the lease before it fails, in
            # bash: FRAPPE_NIX_UP_TIMEOUT (what frappe-test, frappe-demo and
            # frappe-shots wait for the whole bench; 300 s when it is unset or
            # not a positive whole number), less 30 s, at least 30 s. Shorter
            # than their wait, so its failure is in frappe-ports' log by the
            # time they print it.
            leaseWait = ''
              _up="''${FRAPPE_NIX_UP_TIMEOUT:-}"
              _up="''${_up//[[:space:]]/}"
              case "$_up" in "" | *[!0-9]*) _up=300 ;; esac
              _up=$((10#$_up))
              [ "$_up" -gt 0 ] || _up=300
              wait_s=$((_up > 60 ? _up - 30 : 30))
            '';

            # Runtime port leases (lib/port-lease.py). The frappe-ports process
            # claims nginx's and Mailpit's ports host-wide before anything binds
            # them and holds the claims for as long as the bench runs, moving
            # past a taken one in app mode; nginx, Mailpit and frappe:config
            # start after it and read ports.json. Every bench gets one: two
            # copies of one app (CI legs on one host, two clones) hash to the
            # same ports, and without the lease the second's nginx failed to
            # bind while its readiness check answered from the first's.
            portLease = rec {
              tool = import ../lib/port-lease.nix { inherit pkgs; };
              dir = "${runtime}/frappe-nix";
              file = "${dir}/ports.json";
              # Whether the lease is up: ports.json is there and its holder
              # still holds ports.lock (lib/port-lease-ready.sh). The one check
              # the frappe-ports probe, frappe:config's wait and the check
              # before `devenv up` share. A shell test and a flock, not `tool
              # ready`: those poll it several times a second per bench, and
              # `ready` was a Python start-up each that asked the holder for
              # its identity, seconds apiece on the loaded CI host (the tool
              # runs isolated now; lib/port-lease.nix says why).
              readyTool = import ../lib/port-lease-ready.nix { inherit pkgs; };
              ready = "${lib.getExe readyTool} ${lib.escapeShellArg runtime}";
              # Ours, beside the bench name: DEVENV_RUNTIME is a hash of this
              # checkout's path, so two copies of one bench differ here. nginx
              # answers it at /__frappe_nix/bench, which is how frappe-test
              # knows the web port it found is this bench's.
              benchId = "${cfg.name}/${baseNameOf runtime}";
              # KEY/LABEL=HOST:PORT, preferred. KEY is the ports.json key, LABEL
              # what the messages call it (the old check's names).
              wants = [
                "web/${if sockets then "nginx" else "web"}=127.0.0.1:${toString webPort}"
              ]
              ++ lib.optionals mailpitEnabled (
                [
                  "mailpit_smtp/mailpit-smtp=${mp.host}:${toString config.processes.mailpit.ports.smtp.value}"
                  "mailpit_ui/mailpit-ui=${mp.host}:${toString config.processes.mailpit.ports.ui.value}"
                ]
                ++ lib.optional mp.pop3.enable "mailpit_pop3/mailpit-pop3=${mp.host}:${toString config.processes.mailpit.ports.pop3.value}"
              );
              # Strict unless this bench may move (ports.strict). With sockets
              # off the ports are on the processes' command lines, fixed at
              # evaluation, so they cannot move whatever the option says.
              strictDefault =
                if !sockets then
                  true
                else if cfg.ports.strict != null then
                  cfg.ports.strict
                else
                  !appMode;
              # `hold`, checking (`"" "--dry-run"`) or holding (`"exec " ""`):
              # FRAPPE_NIX_STRICT_PORTS is read when `devenv up` runs. 1 makes
              # any bench strict; 0 lets an app-mode bench move (bench mode
              # moves only through the option, spec §5.12).
              hold = prefix: mode: ''
                _frappe_nix_strict=${lib.optionalString strictDefault "--strict"}
                case "''${FRAPPE_NIX_STRICT_PORTS:-}" in
                  1 | true | yes) _frappe_nix_strict=--strict ;;
                  0 | false | no) ${if appMode && sockets then "_frappe_nix_strict=" else ":"} ;;
                esac
                ${prefix}${lib.getExe tool} hold ${mode} $_frappe_nix_strict ${
                  lib.concatStringsSep " " (
                    [
                      "--runtime ${lib.escapeShellArg runtime}"
                      "--bench-id ${lib.escapeShellArg benchId}"
                      "--name ${lib.escapeShellArg cfg.name}"
                      "--root ${lib.escapeShellArg config.devenv.root}"
                      "--span ${toString cfg.ports.span}"
                    ]
                    # The FRAPPE_NIX_PORT_OFFSET hint, in app mode only: bench
                    # mode ignores the variable (portOffsetOf).
                    ++ lib.optional appMode "--offset ${toString portOffset}"
                    # ports.base pins the web port, unless ports.strict says otherwise.
                    ++ lib.optionals (cfg.ports.base != null && cfg.ports.strict == null) [
                      "--base ${toString cfg.ports.base}"
                      "--pin web"
                    ]
                    ++ lib.optional sockets "--render ${lib.escapeShellArg "${config.services.nginx.configFile}=${dir}/nginx.conf"}"
                    ++ map lib.escapeShellArg wants
                  )
                }'';
              # `frappe-nix-ports`: the leased ports while the bench runs, else
              # the preferred ones (exit 3).
              command = pkgs.writeShellApplication {
                name = "frappe-nix-ports";
                text = ''
                  lease=${lib.getExe tool}
                  case "''${1:-}" in
                    who)
                      shift
                      exec "$lease" who "$@"
                      ;;
                    --path)
                      echo ${lib.escapeShellArg file}
                      ;;
                    -h | --help)
                      echo "usage: frappe-nix-ports [--json | KEY]          the ports this bench serves on (exit 3: not up)"
                      echo "       frappe-nix-ports who PORT [--host HOST]  which bench, or what, holds PORT"
                      echo "       frappe-nix-ports --path                  where ports.json is"
                      ;;
                    *)
                      exec "$lease" show --runtime ${lib.escapeShellArg runtime} ${
                        lib.concatMapStringsSep " " (
                          w:
                          let
                            m = builtins.match "([a-z0-9_]+)/[^=]*=.*:([0-9]+)" w;
                          in
                          lib.escapeShellArg "--preferred=${builtins.elemAt m 0}=${builtins.elemAt m 1}"
                        ) wants
                      } "$@"
                      ;;
                  esac
                '';
              };
              # KEY's leased port, as a command substitution in a wrapper or a probe.
              read = key: "$(${pkgs.jq}/bin/jq -er '.${key}' ${lib.escapeShellArg file})";
            };

            redisCli =
              "${config.services.redis.package}/bin/redis-cli "
              + (if sockets then ''-s "${redisSocket}"'' else "-p ${toString config.services.redis.port}");

            # Whether the assets.json invariant check + reassert hooks are
            # wired in at all — nobody configured a hook, nothing here costs
            # anything (Nix laziness: assetsReassertCheck below is never
            # forced, so lib/assets-reassert.nix is never even imported).
            assetsReassertActive = cfg.watch.reassert.hooks != [ ];

            # `bench execute` needs one concrete site; a multi-tenant bench
            # (defaultSite = "") has none, so a non-empty hook list there is a
            # configuration error, not a silent no-op — the same posture
            # appsReconcile.enable takes by defaulting off instead.
            assetsReassertSite =
              if !assetsReassertActive then
                null
              else if cfg.defaultSite != "" then
                cfg.defaultSite
              else
                throw "frappe-nix: watch.reassert.hooks needs `defaultSite` set — it targets `bench execute` at one concrete site, and a multi-tenant dev bench (defaultSite = \"\") has no single answer.";

            # fswatch --latency wants seconds as a decimal, not milliseconds.
            assetsReassertDebounceSeconds =
              let
                ms = cfg.watch.reassert.debounceMs;
                whole = ms / 1000;
                frac = ms - whole * 1000;
              in
              "${toString whole}.${lib.fixedWidthNumber 3 frac}";

            # The one invariant-check-and-heal script, shared by the
            # devenv-restart task, the fswatch-driven bench-watch process, and
            # the manual `assets-reassert` script below — see
            # lib/assets-reassert.nix for why it lives in its own file.
            assetsReassertCheck = lib.optionalString assetsReassertActive (
              import ../lib/assets-reassert.nix {
                inherit lib pkgs redisCli;
                benchBin = "${pythonEnvs.devPythonEnv}/bin/bench";
                site = assetsReassertSite;
                hooks = cfg.watch.reassert.hooks;
              }
            );

            # mariadbd behind the reaping wrapper — see lib/mariadbd-wrapper.nix.
            mariadbWrapped = import ../lib/mariadbd-wrapper.nix {
              inherit lib pkgs;
              mariadb = cfg.mariadb.package;
            };

            # Keeps a client out of ~/.my.cnf and /etc/my.cnf, the way devenv's
            # own empty.cnf does for the probes it owns.
            emptyCnf = pkgs.writeText "empty.cnf" "";

            # Readiness that stays passed: once a process's probe has succeeded,
            # it keeps succeeding until that process starts again.
            #
            # process-compose (`depends_on: process_healthy`, which devenv's
            # `after` means by default) reads a dependency's health once, when
            # the dependent has finished waiting on everything else. If the
            # dependency was ready earlier but its latest probe failed, it counts
            # as "terminated", and the dependent is Skipped for good: no
            # restart, no retry (src/app/process.go, waitUntilReady). A
            # dependency that was ready early (frappe-ports, mysql, redis,
            # Mailpit) is read late (nginx waits on the runtime, the runtime on
            # the tasks), so a single probe that timed out on a busy host was
            # enough. On a CI host running eight benches at once, it was: nginx
            # "Skipped", frappe-ports "Running, Not Ready, exit 1", nothing on
            # the web port, and frappe-test and frappe-demo waiting 300 s for it.
            #
            # The latch is keyed on KEY's inode and mtime: a start stamp that
            # the process's own exec touches (`startStamp`), or the socket a
            # server makes afresh at each start (mysql, redis). A restart means
            # a new key, so it is probed again for real. No key (nothing there
            # yet) means a plain probe. `devenv up` clears the latches.
            latchDir = "${runtime}/frappe-nix/ready";
            startStamp = name: ''
              ${pkgs.coreutils}/bin/mkdir -p "${latchDir}" && ${pkgs.coreutils}/bin/touch "${latchDir}/${name}.start"
            '';
            # A subshell, so `exit` ends the probe whatever devenv wraps it in.
            latchedOn = key: name: probe: ''
              (
                _k="$(${pkgs.coreutils}/bin/stat -c %i.%.9Y "${key}" 2>/dev/null)" || _k=""
                if [ -n "$_k" ] && [ -e "${latchDir}/${name}.$_k" ]; then exit 0; fi
                { ${probe}
                } || exit 1
                if [ -n "$_k" ]; then ${pkgs.coreutils}/bin/mkdir -p "${latchDir}" && : > "${latchDir}/${name}.$_k"; fi
                exit 0
              )
            '';
            latched = name: latchedOn "${latchDir}/${name}.start" name;

            # Readiness for a process listening on a unix socket, latched
            # (`latched`; its exec has to begin with `startStamp NAME`).
            #
            # devenv infers a TCP connectivity probe from a process's allocated
            # ports; a socket-only process has none, so `after = [ "…web" ]` —
            # which means @ready — has nothing to wait on and devenv refuses the
            # whole task graph. This gives it something.
            #
            # Deliberately not `curl -f`: any HTTP response means the server is
            # accepting connections, which is all a dependent needs to know. On a
            # bench whose site has not been created yet Frappe answers 500, and
            # requiring 2xx would keep nginx down until after `bench provision`.
            socketReady = name: socket: path: {
              exec = latched name ''${pkgs.curl}/bin/curl -s -o /dev/null --max-time 4 --unix-socket "${socket}" http://localhost${path}'';
              initial_delay = 2;
              period = 5;
              probe_timeout = 5;
              # Generous: `bench serve` on a bench with a dozen apps spends a
              # while importing before it binds anything at all.
              failure_threshold = 60;
            };
          in
          {
            # devenv's own "Name of the project": the shell and frappe-nix name
            # the project the same way (python-devops-nix docs/conventions.md,
            # Identity options).
            name = lib.mkDefault cfg.name;

            # devenv's dotenv integration is loaded by the devenv CLI and
            # asserts against being combined with the flake integration
            # (`nix develop`, as opposed to `devenv shell`) — enabling it
            # unconditionally breaks every flake-based consumer of this
            # module. `mkDefault` keeps `.env` loading for `devenv shell`
            # while a flake-integrated shell falls back to off, and a
            # consumer can still override either way.
            dotenv.enable = lib.mkDefault (!config.devenv.flakesIntegration);

            packages =
              with pkgs;
              [
                pythonEnvs.devPythonEnv

                # Build dependencies
                gcc
                pkg-config
                openssl
                zlib
                libffi

                # PDF/printing. nixpkgs has no chromium for darwin, so the darwin
                # shell names google-chrome; pdfkiln renders with the same browser.
                cups
                poppler-utils
                (if pkgs.stdenv.hostPlatform.isDarwin then googleChrome else chromium)
                pdfkiln

                # Package managers. yarn is languages.javascript's; pnpm, in
                # the major its package.json names, when an app's lockfile is
                # pnpm's (lib/bench.nix, pnpmManagers).
                uv
                # `frappe-nix-build-deps {update,check}`: the managed
                # [tool.uv.extra-build-dependencies] block against uv.lock.
                buildDepsTools.command
                # The ports this bench serves on (`devenv up` leases them), and
                # which bench holds a port.
                portLease.command

                # Dev tools
                curl
                file
                git
                gnused
                htop
                jq
                just
                pv
              ]
              ++ benchInfra.pnpmManagers
              ++ lib.optional mailpitEnabled pkgs.mailpit
              # ragenix + the recipient checker, once the bench declares secrets.
              ++ secretsTools.packages
              # The fetcher, plus gnupg for backups Frappe encrypted: it shells
              # out to gpg to decrypt those, and frappe-nix otherwise leaves
              # gnupg out of the closure (modules/nixos.nix's servicePath makes
              # the same call).
              ++ lib.optionals cfg.restore.enable [
                backupFetch
                pkgs.gnupg
              ]
              # For the one-off `frappe-nix-db-nocow migrate` shell entry asks for.
              ++ lib.optional cfg.mariadb.noCow dbNocowTool
              ++ lib.optional (cfg.ide.enable && cfg.ide.languageServer.enable) cfg.ide.languageServer.package
              ++ cfg.extraDevPackages
              ++ cfg.extraPackages;

            languages.javascript = {
              enable = true;
              package = cfg.nodejs;
              yarn = {
                enable = true;
                install.enable = false;
              };
              # devenv turns on typescript-language-server by default. An
              # editor's language server has no business blocking shell entry,
              # and when nixpkgs cannot build it (its pnpm deps hash drifted at
              # devenv-nixpkgs 256551e) every uncached shell fails. A bench that
              # wants it sets this back to true.
              lsp.enable = lib.mkDefault false;
            };

            # BLAS and OpenMP pools at one thread, as production has them
            # (python-devops-nix's lib.python.threadCaps; modules/nixos.nix).
            env =
              inputs.python-devops-nix.lib.python.threadCaps
              // {
                DEV_SERVER = "1";
                FRAPPE_ENV_TYPE = "development";
                FRAPPE_STREAM_LOGGING = "1";
                FRAPPE_TUNE_GC = "1";
                LIVE_RELOAD = "1";
                NO_SERVICE_RESTART = "1";

                USE_PROFILER = "";
                USE_PROXY = "";
                NO_STATICS = "";

                FRAPPE_DB_TYPE = "mariadb";

                # The database has been socket-only since long before the rest
                # of this — `bench new-site --db-socket` already wrote db_socket
                # into every site_config.json — so it needs no `sockets` guard.
                FRAPPE_DB_SOCKET = mysqlSocket;

                # Same target builtBench compiles for, so a bundle that builds
                # here builds in the package too. See the esbuildTarget option.
                ESBUILD_TARGET = cfg.esbuildTarget;
                # frappe_nodebuild hands it to every `bench build` and `bench
                # watch`, as builtBench's build phase does. See lib/nodebuild.
                FRAPPE_NIX_ESBUILD_PRELOAD = "${../lib/js}/esbuild-preload.js";
                # Frappe ends a build by running every app's `yarn build` in turn
                # and stops at the first that fails, leaving the apps after it
                # unbuilt. The preload carries on, builds the rest and still exits
                # 1. Not builtBench, which should stop at the first failure.
                FRAPPE_NIX_KEEP_GOING = "1";
                # The shell's statement that devguard is on (devguard.enable),
                # for frappe-nix's own tools, as odoo-nix's ODOO_NIX_DEVGUARD
                # (python-devops-nix docs/conventions.md, Tool-owned variables).
                # frappe_devguard does not read it; FRAPPE_DEVGUARD_* is its
                # own.
                FRAPPE_NIX_DEVGUARD = if dg.enable then "1" else "0";
                # Where `devenv up` records the ports it leased and the bench's
                # identity (portLease): frappe-test, frappe-demo and frappe-shots
                # read the web port from it and check that the server answering
                # there is this bench. Present only while the bench runs.
                FRAPPE_NIX_PORTS_FILE = portLease.file;

                FRAPPE_BENCH_ROOT = benchPath;
                SITES_PATH = benchPath + "/sites";

                PYTHONPATH = benchInfra.appsPath benchPath;

                # Frappe app build scripts conventionally look for the framework
                # beside themselves, at <app>/../frappe. In app mode that is not
                # where it is — apps/<app> is a symlink and Node realpaths
                # __dirname, so the sibling lookup lands outside the bench
                # entirely. Exported in both modes so the two agree; it is inert
                # for anything that does not read it.
                FRAPPE_PATH = benchPath + "/apps/frappe";

                # The git worktree this flake lives in, which in app mode is NOT
                # the bench. Read by the secrets scripts and agecheck, where a
                # path under the generated bench would make `agenix -e` report
                # "no rule for file" and `agenix -r` skip it as "does not exist,
                # ignored" — exit 0, nothing rekeyed. uv2nix's editable finder
                # used to read this and now reads FRAPPE_BENCH_ROOT instead; see
                # lib/python.nix.
                REPO_ROOT = config.devenv.root;

                UV_PROJECT_ENVIRONMENT = config.env.DEVENV_STATE + "/uv-env";
                YARN_CACHE_FOLDER = config.env.DEVENV_STATE + "/yarn-cache";

                LD_LIBRARY_PATH = lib.makeLibraryPath (
                  [
                    pkgs.zlib
                    pkgs.openssl
                    pkgs.libffi
                    pkgs.file.out
                    pkgs.mariadb.client
                  ]
                  ++ cfg.extraLibraryPaths
                );
              }
              // {
                # frappe.db reads neither of these — db_socket is set, and
                # get_connection_settings drops host/port the moment it is. They
                # are here for everything that connects to `conf.db_host:db_port`
                # on its own (Insights' "Site DB", any app handed a data source),
                # which otherwise inherits frappe/config.py's 127.0.0.1:3306
                # default and lands in whichever bench happens to hold 3306.
                #
                # Under sockets.enable that port has no listener, so such a
                # client now gets ECONNREFUSED here instead of a silent success
                # against the wrong database. Do not drop these to match: an
                # unset FRAPPE_DB_PORT is what re-opens the 3306 hole.
                FRAPPE_DB_HOST = "127.0.0.1";
                FRAPPE_DB_PORT = toString dbPort;
              }
              // (
                if sockets then
                  {
                    FRAPPE_REDIS_CACHE = redisUrl;
                    FRAPPE_REDIS_QUEUE = redisUrl;

                    # Read by frappe_unixsock, which is the only way past
                    # frappe/app.py's hardcoded run_simple("0.0.0.0", int(port)).
                    FRAPPE_NIX_WEB_SOCKET = webSocket;
                  }
                  # optionalAttrs, not mkIf: `env` is an attrsOf, and mkIf false
                  # leaves the *name* declared with no definition rather than
                  # dropping it. devenv's shell derivation reads every key, so the
                  # build dies with "option ... was accessed but has no value
                  # defined" instead of quietly omitting the variable.
                  // lib.optionalAttrs (!runtimeActive) {
                    # Read by node_utils.js; realtime/index.js does
                    # `server.listen(uds || port)`.
                    FRAPPE_SOCKETIO_UDS = socketioSocket;
                  }
                else
                  {
                    # Fallback mode: still no fixed ports, just more of them.
                    FRAPPE_REDIS_CACHE = "redis://127.0.0.1:${toString config.services.redis.port}";
                    FRAPPE_REDIS_QUEUE = "redis://127.0.0.1:${toString config.services.redis.port}";
                  }
              )
              // (lib.optionalAttrs (cfg.defaultSite != "") {
                FRAPPE_SITE = cfg.defaultSite;
              })
              // (lib.optionalAttrs appMode {
                # What CI mode's frappe-test realizes when a bench has no assets
                # yet (pinnedBenchInfra above): the pinned apps' built bench, and the
                # command that links the app under test's node_modules from the
                # store. Their .drv paths without their string context, so the
                # shell does not depend on them and never builds them: a
                # developer's shell does not pay for assets it builds itself.
                FRAPPE_NIX_PINNED_ASSETS_DRV = builtins.unsafeDiscardStringContext pinnedBenchInfra.builtBench.drvPath;
                FRAPPE_NIX_APP_NODE_MODULES_DRV =
                  builtins.unsafeDiscardStringContext
                    (benchInfra.nodeModulesLinker [
                      cfg.app.name
                    ]).drvPath;
                # The flag builtBench builds with, for the same node_modules: the
                # pinned apps' and the app under test's, so the whole bench's.
                FRAPPE_NIX_YARN_IGNORE_SCRIPTS = if benchInfra.yarnIgnoreScripts then "1" else "";
              })
              // cfg.extraEnv;

            # The app standards' packages and enterShell snippet, as a module of
            # their own (lib/standards/shell.nix; empty unless the app opted in,
            # S35), so tests/standards/hookpoints.nix can find and evaluate them.
            imports = lib.optional appMode standardsShell.devenvModule;

            enterShell = ''
              # CI mode (FRAPPE_NIX_CI, lib.ciMode): read here, at entry, so
              # one shell derivation serves both. It skips the apps report, the
              # node_modules steps and the banner below; everything else runs.
              ${ciMode.exports}

              ${lib.optionalString (!appMode) ''
                # First, before anything below works in apps/<x>: check out the
                # app submodules a fresh clone has never had, then say which
                # apps/* need a hand — one taken out since, a half-finished
                # removal, a stray nested repo — and touch none of those. Shell
                # entry runs on every `nix develop` and direnv reload; past a
                # clone's first entry, only you, or `bench update --pull`, move
                # a submodule. python-devops-nix's lib.sources (lib/shell-tools.nix);
                # it always exits 0.
                ${ciMode.unlessCi ''${lib.getExe shellTools.sources} enter "$FRAPPE_BENCH_ROOT" || true''}

                # sites/apps.txt and sites/apps.json are generated from the
                # workspace members and the submodule checkouts — and committed,
                # because `nix build` reads the committed apps.json for the
                # commits it cannot see from a source tree without .git. Every
                # frappe-nix command that moves a pin regenerates them; this is
                # the one hook that also sees a pin moved by hand (`git
                # submodule update --remote`, a checkout inside apps/<x>). A
                # dirty sites/apps.json afterwards is the signal to commit it
                # with the bump. Cheap: a git rev-parse per app, a write only
                # when the content changed.
                ${workspaceTool}/bin/frappe-nix-workspace sync-registry \
                  --pyproject "$FRAPPE_BENCH_ROOT/pyproject.toml" \
                  --apps-dir "$FRAPPE_BENCH_ROOT/apps" \
                  --sites-dir "$FRAPPE_BENCH_ROOT/sites" || true

                # The workspace root is where a frappe-nix bump can ask something
                # new of a bench — frappe-runtime became a required dependency,
                # with a [tool.uv.sources] entry and a build backend to name. A
                # bench from before the bump has no way to know, so this brings
                # pyproject.toml up to what this frappe-nix expects (the same
                # ensure-root the reconciler runs: adds what is missing, changes
                # nothing already correct) and re-locks only when that changed
                # something. Quiet on the common path; when it does change the
                # files it says so, and that this shell was built from the old
                # lock. A failure is a warning, not a dead shell: the tool restores
                # both files and the next entry retries.
                ${rootSyncTool}/bin/frappe-nix-root-sync "$FRAPPE_BENCH_ROOT" || true
              ''}

              ${lib.optionalString appMode appBenchMaterialize}

              # Create required directories. Frappe writes pids and lock files
              # into config/ and logs/, so both must be real and writable.
              # (No socket dir: every socket lives in $DEVENV_RUNTIME, which
              # devenv creates 0700 for us. And no $DEVENV_STATE/mariadb —
              # devenv's mysql module uses $DEVENV_STATE/mysql.)
              mkdir -p "$FRAPPE_BENCH_ROOT/logs" "$FRAPPE_BENCH_ROOT/config/pids"

              ${lib.optionalString cfg.mariadb.noCow ''
                # Before anything writes to the datadir: the btrfs NOCOW
                # attribute only reaches files created after it is set. The
                # mariadbd wrapper writes its temp files to mysql-tmp. See
                # lib.dbNocow (lib/shell-tools.nix).
                ${lib.getExe dbNocowTool} prepare \
                  "''${MYSQL_HOME:-$DEVENV_STATE/mysql}" "$DEVENV_STATE/mysql-tmp" || true
              ''}

              # Symlink the Nix-built Python env to ./env where bench expects it.
              #
              # A classic `bench init` bench has a real env/ directory (its own
              # virtualenv). `ln -sfn` does not replace a directory — it creates
              # env/<store-path> *inside* it — so the guard below would never be
              # satisfied and bench would keep resolving env/bin/python to the
              # stale virtualenv, silently. Move it aside first.
              if [ -e "$FRAPPE_BENCH_ROOT/env" ] && [ ! -L "$FRAPPE_BENCH_ROOT/env" ]; then
                echo "⚠  $FRAPPE_BENCH_ROOT/env is a real directory (a classic bench virtualenv)."
                mkdir -p "$FRAPPE_BENCH_ROOT/.frappe-nix-backup"
                mv "$FRAPPE_BENCH_ROOT/env" "$FRAPPE_BENCH_ROOT/.frappe-nix-backup/env-$(date +%s)"
                echo "   moved to .frappe-nix-backup/ — frappe-nix symlinks env/ to the Nix venv"
              fi
              if [ "$(readlink "$FRAPPE_BENCH_ROOT/env" 2>/dev/null)" != "${pythonEnvs.devPythonEnv}" ]; then
                ln -sfn "${pythonEnvs.devPythonEnv}" "$FRAPPE_BENCH_ROOT/env"
              fi

              # The headless shell Print Designer's install wants at chromium/,
              # so that no app install downloads one: the egress guard refuses
              # the download, and the build it fetches does not run on NixOS.
              ${linkChromium}

              ${lib.optionalString cfg.ide.enable ideSetup}

              # Record bench's own patches as already done, so `bench update`
              # does not die importing bench.patches.v3 — a module bench deleted
              # in 2022 but still lists in the patches.txt it ships. This is what
              # `bench init` writes and frappe-nix otherwise never would; see
              # lib/bench-patches.nix. Quiet unless it changes something.
              ${benchPatchesTool}/bin/frappe-nix-bench-patches \
                "${shippedBenchPatches}" "$FRAPPE_BENCH_ROOT"

              # Install node_modules for each app (mutable, dev-friendly).
              #
              # The install is skipped for an app whose manifests are unchanged
              # since the last successful one — including the nested vite
              # frontends its postinstall installs (erpnext/banking,
              # hrms/frontend+roster, helpdesk/desk, …), which is where the
              # interesting churn is. A failure here is a warning, not a dead
              # shell: it is `bench build` that needs node_modules, and it
              # re-runs this and refuses to build against a stale one.
              #
              # Verified first: yarn calls a cache or node_modules that an install
              # cut short up-to-date, for as long as the lockfile stands, so the
              # install would skip right over it. What this finds damaged it
              # deletes, and the install puts back. Skipped, in well under a
              # second, while nothing has been installed since the last clean scan.
              ${lib.optionalString (benchInfra.appsWithNode != [ ]) (
                ciMode.unlessCi ''
                  ${nodeVerifyTool}/bin/frappe-nix-node-verify "$FRAPPE_BENCH_ROOT" ${lib.escapeShellArgs benchInfra.appsWithNode} || true
                  ${nodeModulesTool}/bin/frappe-nix-node-modules "$FRAPPE_BENCH_ROOT" ${lib.escapeShellArgs benchInfra.appsWithNode} || true
                ''
              )}

              ${ciMode.banner {
                inherit (cfg) name;
                interactive = ''
                  # Read back rather than interpolate: the ports are leased at
                  # `devenv up`, so a value baked in here is only the preferred one.
                  # While the bench runs, the leased ports; before, the preferred.
                  _port="$(${lib.getExe portLease.command} web 2>/dev/null || true)"
                  _mail_ui="$(${lib.getExe portLease.command} mailpit_ui 2>/dev/null || true)"

                  ${inputs.python-devops-nix.lib.banner.script {
                    inherit pkgs;
                    inherit (shellTools) banner;
                    spec = bannerSpec;
                    vars = {
                      port = "\${_port:-${toString webBase}}";
                      mailUi = "\${_mail_ui:-${toString mailpitHttpBase}}";
                      benchRoot = "$FRAPPE_BENCH_ROOT";
                    }
                    // lib.optionalAttrs sockets { runtime = "$DEVENV_RUNTIME"; };
                  }}
                '';
              }}
            '';

            services.mysql = {
              enable = true;
              # The reaping wrapper, not cfg.mariadb.package: this is the one
              # that reaches mariadbd. Everything else — the mysqlclient
              # override, LD_LIBRARY_PATH — keeps using the raw package.
              package = mariadbWrapped;
              settings = {
                mysqld = {
                  character-set-server = "utf8mb4";
                  collation-server = "utf8mb4_unicode_ci";
                  skip-character-set-client-handshake = true;
                  innodb-buffer-pool-size = "256M";
                  innodb-log-file-size = "64M";
                  max-connections = 200;
                  innodb-read-only-compressed = "OFF";
                }
                # Defaults, so a bench can still set either one on its own. See
                # the mariadb.durable option for what this trades.
                // lib.optionalAttrs (!cfg.mariadb.durable) {
                  innodb-flush-log-at-trx-commit = lib.mkDefault 2;
                  innodb-doublewrite = lib.mkDefault 0;
                }
                // (
                  # Frappe reaches the database over $DEVENV_RUNTIME/mysql.sock
                  # in both modes — get_connection_settings drops host/port
                  # entirely once db_socket is set — so the TCP listener was
                  # never for frappe. Under sockets.enable there is none.
                  #
                  # It used to be kept, on loopback, on this bench's own port,
                  # because an app that goes to `frappe.conf.db_host:db_port`
                  # rather than through frappe.db gets the 127.0.0.1:3306 default
                  # from frappe/config.py, and on a machine running a second
                  # bench that is *its* MariaDB. Insights' "Site DB" data source
                  # is one — ibis even rewrites host "localhost" back to
                  # 127.0.0.1 to force TCP past libmysqlclient's socket shortcut
                  # — and the neighbour it lands in fails `bench update`
                  # mid-migrate with an access-denied for a user it has never
                  # heard of.
                  #
                  # What actually closes that hole is not the listener, it is
                  # FRAPPE_DB_HOST/FRAPPE_DB_PORT naming this bench's own
                  # allocated port (see `env` below). With nothing behind it such
                  # a client gets ECONNREFUSED on a port that is provably ours,
                  # instead of a silent connection to a neighbour's database.
                  # Loud and local beats quiet and wrong.
                  #
                  # Dropping it also retires a failure class: the listener was
                  # the thing an orphaned mariadbd could hold against us, and
                  # devenv's allocator re-hands a cached port on an eval-cache
                  # replay rather than walking to the next free one. (The socket
                  # it can still hold — hence mariadbdReaper.)
                  #
                  # `port` stays in both modes, and not because anything binds
                  # it under sockets.enable. devenv's mysql module reads exactly
                  # this key — `hasPort` — to seed
                  # processes.mysql.ports.main.allocate, so dropping it silently
                  # reverts the allocator base to 3306, which is the one port
                  # this bench must never name. It is also what dbPort, and so
                  # FRAPPE_DB_PORT, resolves to. devenv then overwrites the value
                  # with the port it allocated; skip-networking wins over both.
                  {
                    port = dbBase; # allocator base, not a reservation
                  }
                  // (if sockets then { skip-networking = true; } else { bind-address = "127.0.0.1"; })
                );
              };
              initialDatabases = cfg.mariadb.initialDatabases;
            };

            # One instance serving both redis_cache and redis_queue. (There is no
            # third: redis_socketio was dropped from Frappe — realtime publishes
            # over redis_queue now — so setting it only left a dead config key.)
            services.redis = {
              enable = true;
              # port 0 is devenv's switch for "unix socket only": it emits
              # `unixsocket $DEVENV_RUNTIME/redis.sock` + `unixsocketperm 700`,
              # skips port allocation entirely, and moves its readiness probe to
              # `redis-cli -s`.
              port = if sockets then 0 else 13000;
            };

            # Mailpit keeps its SMTP and UI ports on TCP. It can listen on unix
            # sockets (`unix:<path>:<mode>`), but the mail guard's SMTP client,
            # python-devops-nix's devguard, cannot connect to one yet; moving
            # both there, with the UI behind nginx, is a later step.
            #
            # devenv's module declares the two ports (the CLI's allocator starts
            # from them) and the package; the process itself is ours, below,
            # because the ports it binds are the ones frappe-ports leased.
            services.mailpit = lib.mkIf mailpitEnabled {
              enable = true;
              uiListenAddress = "${mp.host}:${toString mailpitHttpBase}";
              smtpListenAddress = "${mp.host}:${toString mailpitSmtpBase}";
            };

            # The single public listener. Everything behind it is on a socket, so
            # this is the only port a browser — or another project — can see.
            #
            # Deliberately NOT a copy of the production vhost in modules/nixos.nix:
            # that one terminates behind an edge proxy on :443, this one *is* the
            # origin, and two of its headers are actively wrong here. See below.
            services.nginx = lib.mkIf sockets {
              enable = true;
              eventsConfig = "worker_connections 1024;";
              httpConfig = ''
                upstream frappe-web      { server unix:${webSocket}; }
                ${lib.optionalString (!runtimeActive) "upstream frappe-socketio { server unix:${socketioSocket}; }"}

                map $http_upgrade $connection_upgrade {
                  default upgrade;
                  ""      close;
                }

                server {
                  # The port frappe-ports leased, and this bench's identity: the
                  # config devenv writes is a template, rendered into
                  # $DEVENV_RUNTIME/frappe-nix/nginx.conf at `devenv up`.
                  listen 127.0.0.1:@WEB_PORT@;

                  # Which bench this is, on every answer, and on its own at
                  # /__frappe_nix/bench: a readiness check that only asks for any
                  # HTTP answer on the port passes against another bench's nginx.
                  add_header X-Frappe-Nix-Bench "@BENCH_ID@" always;
                  location = /__frappe_nix/bench {
                    default_type text/plain;
                    return 200 "@BENCH_ID@";
                  }

                  # nginx defaults to 1m; Frappe's own limit is 25m
                  # (frappe/app.py: request.max_content_length). Without this,
                  # every attachment over 1MB fails as a 413 Frappe never sees.
                  client_max_body_size 100m;

                  # The dev server has no timeout of its own, so nginx's default
                  # 60s would start failing slow reports, migrations and PDF
                  # renders that work today.
                  proxy_read_timeout 300s;
                  proxy_send_timeout 300s;
                  # Stream backup downloads straight through instead of spooling
                  # them into $DEVENV_STATE.
                  proxy_max_temp_file_size 0;

                  # $http_host, NOT $host: $host drops the port. Frappe builds the
                  # base URL for PDF rendering from request.host_url
                  # (frappe/utils/pdf.py), so with the port stripped the headless
                  # browser fetches /assets from :80 and every print format comes
                  # out unstyled.
                  proxy_set_header Host $http_host;
                  # Load-bearing, not decoration: an AF_UNIX peer has no address,
                  # so werkzeug reports REMOTE_ADDR as "<local>". frappe/auth.py's
                  # set_request_ip prefers this header, which is what keeps
                  # Activity Log, session IPs and 2FA allowlists meaningful.
                  proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
                  proxy_set_header X-Forwarded-Proto $scheme;

                  # NB no X-Frappe-Site-Name: frappe/app.py reads it *before*
                  # get_site_name(request.host), which would pin the bench to one
                  # site and break the documented defaultSite = "" multi-tenancy
                  # mode. The default site is the runtime's business instead:
                  # a Host that names no site on the bench (localhost:<port>)
                  # gets FRAPPE_SITE / default_site, on both the web and the
                  # socket.io path, and a Host that does keeps its site. See
                  # runtime/src/frappe_runtime/util.py, default_site_middleware.
                  #
                  # And no Origin override: production sets one only because a
                  # unix listener reports $scheme as http behind a TLS-terminating
                  # edge. Here there is no mismatch, and realtime/utils.js needs
                  # the browser's own Origin to rewrite.

                  location /socket.io {
                    proxy_pass http://${if runtimeActive then "frappe-web" else "frappe-socketio"};
                    proxy_http_version 1.1;
                    proxy_set_header Upgrade $http_upgrade;
                    proxy_set_header Connection $connection_upgrade;
                    # Repeated on purpose. nginx inherits proxy_set_header from the
                    # enclosing level ONLY when a block defines none of its own; the
                    # two Upgrade lines above switch inheritance off wholesale, and
                    # Host then falls back to $proxy_host -- the upstream's *name*.
                    # The realtime server resolves the site from Host when the
                    # handshake carries no Origin (a same-origin GET does not), so
                    # every connect was rejected with
                    #   namespace '/<site>' != site 'frappe-web'
                    # and the browser reported "Invalid namespace".
                    proxy_set_header Host $http_host;
                    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
                    proxy_set_header X-Forwarded-Proto $scheme;
                    proxy_read_timeout 3600s;
                  }

                  # Everything else, /assets included, stays with werkzeug's
                  # application_with_statics — it already tracks what `bench watch`
                  # rebuilds, which a static nginx root would not.
                  location / {
                    proxy_pass http://frappe-web;
                  }
                }
              '';
            };

            # Bench mode commits webserver_port and socketio_port, and both have
            # to be the port nginx is on: the realtime server authenticates
            # against webserver_port, and the browser (DEV_SERVER) dials
            # socketio_port. A moved port kept out of the committed file would
            # send both to the bench that holds the preferred one.
            assertions = [
              {
                assertion = appMode || !sockets || cfg.ports.strict != false;
                message = ''
                  frappe-nix (${cfg.name}): ports.strict = false is app mode's only. A
                  bench-mode web port is committed in sites/common_site_config.json, so it
                  cannot move; change ports.offset (or ports.base) in flake.nix instead.
                '';
              }
            ];

            # The top of the `devenv up` script: re-run it inside a systemd scope
            # of its own. See the processScope option for why.
            #
            # systemd-run from PATH, not pkgs.systemd: it has to talk to the user
            # manager that is actually running. --scope keeps the terminal, the
            # environment and the foreground process group, and execs the command
            # itself, so Ctrl-C reaches process-compose exactly as before.
            # FRAPPE_NIX_SCOPED stops the re-run from scoping itself again. The
            # show-environment probe makes a machine with no user manager (a bare
            # SSH login, a container) run unscoped instead of failing to start.
            #
            # Then, inside the scope, the lease's own check (portLease): a strict
            # bench whose port is taken stops here, before anything starts, with
            # the port and its holder named, as the old bound-port check did. It
            # holds nothing; frappe-ports, the first process, takes the leases.
            process.manager.before = lib.mkMerge [
              (
                let
                  ps = cfg.processScope;
                  unitName = lib.concatMapStrings (c: if builtins.match "[A-Za-z0-9_.-]" c != null then c else "-") (
                    lib.stringToCharacters cfg.name
                  );
                in
                lib.mkIf (ps.enable && config.process.manager.implementation != "native") ''
                  if [ -z "''${FRAPPE_NIX_SCOPED:-}" ] \
                    && command -v systemd-run >/dev/null 2>&1 \
                    && systemctl --user show-environment >/dev/null 2>&1; then
                    export FRAPPE_NIX_SCOPED=1
                    exec systemd-run --user --scope --quiet --collect \
                      --unit="frappe-nix-${unitName}-$$" \
                      --description=${lib.escapeShellArg "frappe-nix dev processes (${cfg.name})"} \
                      -p MemoryHigh=${lib.escapeShellArg ps.memoryHigh} \
                      ${lib.optionalString (ps.memoryMax != null) "-p MemoryMax=${lib.escapeShellArg ps.memoryMax}"} \
                      -- "$0" "$@"
                  fi
                ''
              )
              # Not when this bench's own frappe-ports is running: that holds
              # these very ports, and devenv attaches to the running manager
              # after this. Not under the native manager, which has no `before`.
              (lib.mkIf (config.process.manager.implementation != "native") ''
                if ! ${portLease.ready}; then
                  ${portLease.hold "" "--dry-run"} || exit 1
                  # A fresh start: the last run's readiness latches go (`latched`).
                  ${pkgs.coreutils}/bin/rm -rf ${lib.escapeShellArg latchDir}
                fi
              '')
            ];

            # Ordering uses devenv's own `after`, not the raw process-compose
            # `depends_on` this replaces: `after` is honoured by whichever manager
            # is in play (the process-compose backend derives depends_on from it),
            # and it defaults to @ready rather than @started, so these now wait for
            # mysql's and redis's actual readiness probes instead of racing them.
            processes =
              let
                # Anything that can send mail waits for the catcher, so the first
                # send of a session doesn't hit a closed port. Whenever Mailpit
                # runs, guard or not: a site whose own Email Account points at it
                # sends there too.
                needsMailpit = lib.optional mailpitEnabled "devenv:processes:mailpit";
                needsConfig = [
                  "frappe:config"
                ]
                ++ lib.optional cfg.appsReconcile.enable "frappe:apps-reconcile"
                ++ lib.optional assetsReassertActive "frappe:assets-reassert";

                # One process for the whole bench: the web app, realtime, the
                # background jobs and the scheduler. `bench serve`, `bench worker`,
                # `bench schedule` and node socket.io all collapse into this.
                #
                # cwd is the bench root, not sites/. The runtime chdirs into sites/
                # itself (frappe's execute_job re-inits per job with sites_path=".",
                # so the jobs need to be there), and bench resolves its bench by
                # walking *up* from cwd, so starting anywhere else finds another
                # bench or none.
                # Only ever selected under runtimeActive, so the binary is there:
                # a bench that has not declared frappe-runtime runs splitProcesses
                # instead (see runtimeActive for why that is not an error).
                runtimeProcess = {
                  runtime = {
                    cwd = benchPath;
                    # uvicorn binds without unlinking first, so a crashed run would
                    # leave EADDRINUSE behind. This belongs in exec, not a task: the
                    # manager re-runs exec on restart, not the task graph.
                    exec =
                      startStamp "runtime"
                      + lib.optionalString sockets ''
                        rm -f "${webSocket}"
                      ''
                      + ''
                        exec ${pythonEnvs.devPythonEnv}/bin/frappe-runtime \
                          ${if sockets then ''--uds "${webSocket}"'' else "--host 127.0.0.1 --port ${toString webPort}"} \
                          --job-threads ${toString cfg.runtime.jobThreads} \
                          --serve-assets''
                      # /assets and /files whatever watch.python says: nginx proxies
                      # them here. --dev adds the reloader.
                      + lib.optionalString cfg.watch.python " --dev";
                    after =
                      needsConfig
                      ++ [
                        "devenv:processes:mysql"
                        "devenv:processes:redis"
                      ]
                      ++ needsMailpit;
                  }
                  # /api/method/ping, not /socket.io/: a bare GET of the engine.io
                  # path has no EIO/transport query, so the server answers 400 and
                  # logs "unsupported version of the Socket.IO or Engine.IO
                  # protocols" on every probe. ping is cheap, side-effect free, and
                  # proves the WSGI half is wired through a2wsgi; the realtime half
                  # announces itself with the redis bridge line at startup.
                  // lib.optionalAttrs sockets { ready = socketReady "runtime" "${webSocket}" "/api/method/ping"; }
                  // lib.optionalAttrs (!sockets) {
                    ports.main.allocate = webBase;
                    # A process that allocates a port and has no probe falls back
                    # to `native` supervision, and anything declaring `after` on it
                    # then fails to load with "no health check exists" — see the
                    # long comment on nginx below for what that mode does. So the
                    # TCP path needs a probe just as much as the socket one.
                    ready = {
                      exec = latched "runtime" "${pkgs.curl}/bin/curl -s -o /dev/null --max-time 4 http://127.0.0.1:${toString webPort}/api/method/ping";
                      initial_delay = 2;
                      period = 5;
                      probe_timeout = 5;
                      failure_threshold = 60;
                    };
                  };
                };

                # The processes the runtime replaces, kept for runtime.enable = false
                # — and run for one session by a bench whose uv.lock predates the
                # runtime, until enterShell has reconciled it in.
                splitProcesses = {
                  web = {
                    # bench resolves its bench by walking *up* from cwd
                    # (bench/cli.py's change_working_directory → find_parent_bench),
                    # so a process started anywhere else either finds nothing and
                    # silently stops dispatching frappe commands, or — if this repo
                    # happens to sit inside another bench's apps/ — finds that one
                    # and runs against its database.
                    cwd = benchPath;
                    # --port is ignored when FRAPPE_NIX_WEB_SOCKET is set
                    # (frappe_unixsock rewrites the bind address), but still passed:
                    # it is the port the site is actually reachable on, and it is
                    # what `bench serve` logs.
                    exec = startStamp "web" + ''
                      exec ${pythonEnvs.devPythonEnv}/bin/bench serve --port ${toString webPort}${
                        lib.optionalString (!cfg.watch.python) " --noreload"
                      }
                    '';
                    after =
                      needsConfig
                      ++ [
                        "devenv:processes:mysql"
                        "devenv:processes:redis"
                      ]
                      ++ needsMailpit;
                  }
                  # Without nginx out front, the web server owns the public port.
                  // lib.optionalAttrs (!sockets) { ports.main.allocate = webBase; }
                  // lib.optionalAttrs sockets { ready = socketReady "web" "$FRAPPE_NIX_WEB_SOCKET" "/"; };

                  scheduler = {
                    # bench resolves its bench by walking *up* from cwd
                    # (bench/cli.py's change_working_directory → find_parent_bench),
                    # so a process started anywhere else either finds nothing and
                    # silently stops dispatching frappe commands, or — if this repo
                    # happens to sit inside another bench's apps/ — finds that one
                    # and runs against its database.
                    cwd = benchPath;
                    exec = ''
                      exec ${pythonEnvs.devPythonEnv}/bin/bench schedule
                    '';
                    after = [
                      "devenv:processes:mysql"
                      # The scheduler enqueues; it has always needed redis and never
                      # declared it.
                      "devenv:processes:redis"
                    ]
                    ++ needsMailpit;
                  };

                  worker = {
                    # bench resolves its bench by walking *up* from cwd
                    # (bench/cli.py's change_working_directory → find_parent_bench),
                    # so a process started anywhere else either finds nothing and
                    # silently stops dispatching frappe commands, or — if this repo
                    # happens to sit inside another bench's apps/ — finds that one
                    # and runs against its database.
                    cwd = benchPath;
                    exec = ''
                      exec ${pythonEnvs.devPythonEnv}/bin/bench worker
                    '';
                    after = [
                      "devenv:processes:mysql"
                      "devenv:processes:redis"
                    ]
                    ++ needsMailpit;
                  };

                  socketio = {
                    cwd = benchPath;
                    # node's server.listen() does not unlink a stale socket, so a
                    # crashed run would otherwise leave EADDRINUSE behind forever.
                    # This has to be in exec rather than a task: the manager re-runs
                    # exec on restart, not the task graph. (werkzeug needs no
                    # equivalent — it unlinks its own, and the reloader child
                    # inherits the fd instead of rebinding.)
                    exec =
                      startStamp "socketio"
                      + lib.optionalString sockets ''
                        rm -f "$FRAPPE_SOCKETIO_UDS"
                      ''
                      + ''
                        exec ${cfg.nodejs}/bin/node "$FRAPPE_BENCH_ROOT/apps/frappe/socketio.js"
                      '';
                    after = needsConfig ++ [ "devenv:processes:redis" ];
                  }
                  // lib.optionalAttrs (!sockets) {
                    ports.main.allocate = cfg.ports.socketio;
                    env.FRAPPE_SOCKETIO_PORT = toString config.processes.socketio.ports.main.value;
                  }
                  // lib.optionalAttrs sockets {
                    ready = socketReady "socketio" "$FRAPPE_SOCKETIO_UDS" "/socket.io/";
                  };
                };
              in
              {
                # The bench's TCP ports, leased before anything binds them and
                # held until it stops (portLease, lib/port-lease.py). Nothing to
                # wait for: it is the first thing that runs.
                frappe-ports = {
                  exec = startStamp "frappe-ports" + portLease.hold "exec " "";
                  # Not the file alone: one a killed holder left behind would
                  # pass before this holder has written its own. Latched
                  # (`latched`): nginx and Mailpit read it long after it passed.
                  # Cheap (portLease.ready), so failures come a second apart,
                  # and failing it many times over is no failure: the holder
                  # ends `devenv up` itself when it cannot lease, so the
                  # threshold only has to outlast a slow start on a loaded host
                  # (process-compose stops a process whose readiness fails that
                  # many times in a row; at 30 that was half a minute).
                  ready = {
                    exec = latched "frappe-ports" portLease.ready;
                    period = 1;
                    probe_timeout = 5;
                    failure_threshold = 600;
                  };
                  # A second run would lease afresh, perhaps other ports, under
                  # an nginx and a Mailpit already bound to the first's.
                  restart.on = "never";
                  # And a refusal ends `devenv up` with the holder named: by
                  # default process-compose only skips the processes after it
                  # and keeps the rest running. A bench that passed the check
                  # above can still lose a port to one starting with it.
                  # devenv's restart.on has no such value; its process-compose
                  # attributes win over the ones derived from it.
                  process-compose.availability.restart = "exit_on_failure";
                };

                # devenv's own probe is `mariadb-admin ping` with no timeout at
                # either layer. Against a server that accepts the connection and
                # then never answers — exactly what a wedged orphan does — every
                # probe blocks forever, and they pile up unbounded until the
                # readiness deadline kills the process. `timeout` is the hard
                # guarantee (--connect-timeout only covers the connect, not the
                # read that actually hangs); probe_timeout lets process-compose
                # reap it too.
                #
                # Latched on the server's socket (`latchedOn`): the runtime
                # reads it after the tasks, and again at each restart.
                mysql.ready = {
                  exec = lib.mkForce (
                    latchedOn mysqlSocket "mysql"
                      ''MYSQL_PWD="" ${pkgs.coreutils}/bin/timeout 5 ${cfg.mariadb.package}/bin/mariadb-admin --defaults-file=${emptyCnf} --connect-timeout=3 ping -u root --silent''
                  );
                  probe_timeout = 10;
                  period = 5;
                  failure_threshold = 60;
                };

                # devenv's own `redis-cli -s … ping`, latched on its socket as
                # mysql's is. Over TCP (sockets off) devenv's probe stands.
                redis.ready.exec = lib.mkIf sockets (
                  lib.mkForce (
                    latchedOn redisSocket "redis"
                      "${config.services.redis.package}/bin/redis-cli -s ${lib.escapeShellArg redisSocket} ping"
                  )
                );

                watch = {
                  # sites/ of *this* bench, where bench itself would run
                  # `frappe watch` from: frappe.init("") resolves the sites from
                  # the working directory. Anywhere else it either finds nothing
                  # or - if this repo sits inside another bench's apps/ - that
                  # bench's sites. Not `bench watch` itself: see benchWatch.
                  cwd = "${benchPath}/sites";
                  exec = ''
                    exec ${pythonEnvs.devPythonEnv}/bin/python ${benchWatch} ${benchWatchArgs}
                  '';
                  # After the config task as well as web: apps/wiki's frontend
                  # imports sites/common_site_config.json, so the file is a vite
                  # input and rewriting it under a running watcher is a rebuild.
                  after = needsConfig ++ [
                    (if runtimeActive then "devenv:processes:runtime" else "devenv:processes:web")
                  ];
                };
              }
              // (if runtimeActive then runtimeProcess else splitProcesses)
              // lib.optionalAttrs sockets {
                nginx = {
                  # The allocator's base, for the devenv CLI; under flake
                  # integration it is only the preferred port, and nginx serves
                  # on the one frappe-ports leased, from the config it rendered.
                  ports.main.allocate = webBase;
                  exec = lib.mkForce "exec ${config.services.nginx.package}/bin/nginx -c ${lib.escapeShellArg "${portLease.dir}/nginx.conf"} -e /dev/stderr";
                  after = [
                    "devenv:processes:frappe-ports"
                  ]
                  ++ (
                    if runtimeActive then
                      [ "devenv:processes:runtime" ]
                    else
                      [
                        "devenv:processes:web"
                        "devenv:processes:socketio"
                      ]
                  );
                  # Load-bearing, and not for the health reporting.
                  #
                  # devenv picks a supervisor per process
                  # (src/modules/processes.nix, `supervisionMode`):
                  # process-compose keeps the lifecycle only when it can also
                  # run the readiness check, which for a `ready = null` process
                  # means it must have no allocated ports and no tcp `listen`.
                  # nginx has a port and had no probe, so it — alone of our
                  # processes — fell back to `native`, meaning the wrapper
                  # process-compose execs supervises nginx itself.
                  #
                  # That flips one more switch in devenv-tasks: `native` clears
                  # `ignore_process_deps` (devenv-tasks/src/tasks.rs), so the
                  # wrapper stops trusting process-compose's `depends_on` and
                  # walks nginx's own dependency graph — web, socketio,
                  # frappe:config, and through them redis, mysql, mailpit —
                  # trying to *start* each one. Those are already running under
                  # their own wrappers, which hold the flocks in
                  # $DEVENV_RUNTIME/processes/guardians, so every claim comes
                  # back "process redis is already managed" and the failures
                  # cascade back up to nginx as `Dependency failed`. Result: the
                  # one process that owns the public port is the one that never
                  # starts.
                  #
                  # A probe of any kind puts nginx back on the `external` path
                  # with everything else. Deliberately not `curl -f`, for the
                  # reason socketReady spells out — and here it also keeps the
                  # probe about *nginx*: a 502 from a still-warming upstream is
                  # an answer, so this reports on the listener we own rather
                  # than re-testing the dependencies we already waited for. And
                  # the listener must be ours: the identity it answers is this
                  # bench's, not a neighbour's that holds the same port.
                  ready = {
                    exec = ''[ "$(${pkgs.curl}/bin/curl -s --max-time 4 "http://127.0.0.1:${portLease.read "web"}/__frappe_nix/bench")" = ${lib.escapeShellArg portLease.benchId} ]'';
                    initial_delay = 1;
                    period = 5;
                    probe_timeout = 5;
                    failure_threshold = 60;
                  };
                };
              }
              // lib.optionalAttrs assetsReassertActive {
                # The "bench watch rebuild" trigger for the asset-shadow
                # reassert (the devenv-restart trigger is
                # tasks."frappe:assets-reassert" below): esbuild's own
                # incremental rebuilds never run an app's own healing `build`
                # script (frappe/esbuild/esbuild.js gates that off in watch
                # mode), so nothing else re-checks sites/assets/assets.json
                # while `bench watch` is the only thing running. fswatch is
                # the portable choice — FSEvents on Darwin, inotify on Linux,
                # one API — since this flake targets both.
                assetsWatch = {
                  cwd = benchPath;
                  exec = ''
                    _assets="$FRAPPE_BENCH_ROOT/sites/assets/assets.json"
                    # `after` below only waits for `watch` to *start*, not for
                    # its first compile, and this file may not exist yet.
                    while [ ! -f "$_assets" ]; do
                      ${pkgs.coreutils}/bin/sleep 1
                    done
                    ${pkgs.fswatch}/bin/fswatch -o --latency ${assetsReassertDebounceSeconds} "$_assets" | \
                    while read -r _; do
                      ( ${assetsReassertCheck} ) || true
                    done
                  '';
                  # After watch, not just before it: this exists to react to
                  # *its* rebuilds, and starting first would just mean fswatch
                  # racing bench watch's first write of assets.json.
                  after = [
                    (if runtimeActive then "devenv:processes:runtime" else "devenv:processes:web")
                    "devenv:processes:watch"
                  ];
                };
              }
              // lib.optionalAttrs mailpitEnabled {
                mailpit = {
                  # devenv's command, on the ports frappe-ports leased.
                  exec = lib.mkForce (
                    lib.concatStringsSep " " (
                      [
                        (startStamp "mailpit" + "exec ${config.services.mailpit.package}/bin/mailpit")
                        ''--db-file "$DEVENV_STATE/mailpit/db.sqlite3"''
                        ''--listen "${mp.host}:${portLease.read "mailpit_ui"}"''
                        ''--smtp "${mp.host}:${portLease.read "mailpit_smtp"}"''
                      ]
                      ++ lib.optionals mp.pop3.enable [
                        ''--pop3 "${mp.host}:${portLease.read "mailpit_pop3"}"''
                        "--pop3-auth-file ${mailpitPop3Auth}"
                      ]
                      ++ map lib.escapeShellArg config.services.mailpit.additionalArgs
                    )
                  );
                  after = [ "devenv:processes:frappe-ports" ];
                  # Everything that can send mail waits for the catcher, and
                  # "wait" means @ready — devenv's default — so it needs a probe
                  # of its own. The UI port is a real check: Mailpit only serves
                  # it once its listeners are up.
                  # Latched (`latched`): the runtime reads it after the tasks.
                  ready.exec = latched "mailpit" "${pkgs.curl}/bin/curl -sf -o /dev/null --max-time 4 \"http://${mp.host}:${portLease.read "mailpit_ui"}/\"";
                }
                // lib.optionalAttrs mp.pop3.enable {
                  ports.pop3.allocate = mailpitPop3Base;
                };
              };

            # The one writer of the effective ports.
            #
            # webserver_port and socketio_port have to reach sites/common_site_config.json
            # — realtime/utils.js reads webserver_port straight out of the JSON and
            # node_utils.js has no env override for it, and on the Python side
            # boot.py copies socketio_port to the browser. Neither can come from
            # the environment.
            #
            # It runs here rather than in enterShell, and after frappe-ports,
            # because the ports are leased at `devenv up`: a shell eval knows
            # only the preferred ones (portLease).
            tasks = {
              "frappe:config" = {
                exec = ''
                  set -euo pipefail
                  config="$FRAPPE_BENCH_ROOT/sites/common_site_config.json"
                  ports=${lib.escapeShellArg portLease.file}
                  # Wait for the lease rather than read a ports.json not yet
                  # written. Under process-compose each process runs in its own
                  # devenv-tasks wrapper (`--mode all`), which runs this task too
                  # but leaves the ordering on frappe-ports to process-compose:
                  # in frappe-ports' own wrapper and in redis's it starts before
                  # the holder has written the file. Up to a deadline, not a
                  # count of tries (the tries' cost grows with the host's load),
                  # and past it the task fails, saying so, rather than going on
                  # to a ports.json that is not there or not this holder's.
                  ${leaseWait}
                  deadline=$((SECONDS + wait_s))
                  until ${portLease.ready}; do
                    if [ "$SECONDS" -ge "$deadline" ]; then
                      if [ -e "$ports" ]; then
                        echo "frappe-nix: frappe:config: $ports is there, but no frappe-ports holds this bench's lease (${portLease.dir}/ports.lock) after $wait_s s; see the frappe-ports process's log" >&2
                      else
                        echo "frappe-nix: frappe:config: frappe-ports has not leased this bench's ports ($ports) after $wait_s s; see the frappe-ports process's log" >&2
                      fi
                      exit 1
                    fi
                    ${pkgs.coreutils}/bin/sleep 0.5
                  done
                  port="$(${pkgs.jq}/bin/jq -er .web "$ports")"

                  ${lib.optionalString mailpitEnabled ''
                    # Mailpit's ports are leased too, and devguard cannot see
                    # them: it is loaded by a .pth in every interpreter, including
                    # ones started outside this shell. Hand it the leased values
                    # here — it prefers them over the baked-in preferred ones, and
                    # falls back to those (this bench's own range, never a shared
                    # 1025) when this file is out of reach. In one rename, so an
                    # interpreter starting meanwhile never reads half of it. Its
                    # own temp file: several wrappers run this task at once.
                    guard_tmp="$(${pkgs.coreutils}/bin/mktemp "$DEVENV_RUNTIME/devguard-runtime.json.XXXXXX")"
                    ${pkgs.jq}/bin/jq '{guards: {mail: ({port: .mailpit_smtp, http_port: .mailpit_ui}
                      + (if .mailpit_pop3 then {pop3_port: .mailpit_pop3} else {} end))}}' \
                      "$ports" > "$guard_tmp"
                    mv -f -- "$guard_tmp" "$DEVENV_RUNTIME/devguard-runtime.json"
                  ''}

                  [ -f "$config" ] || echo '{}' > "$config"

                  # Stage beside the target, not in $TMPDIR. A temp file on
                  # another filesystem (/tmp is usually tmpfs) makes `mv` fall
                  # back to copy-then-create, which is not atomic and can fail
                  # with "File exists" if the config is recreated in between
                  # (seen while a stack was being torn down). In the same
                  # directory the replace is a single rename(2): it cannot fail
                  # on an existing file, and a reader sees the old config or the
                  # new one, never a missing or half-written one.
                  tmp="$(mktemp "$config.XXXXXX")"
                  trap 'rm -f "$tmp"' EXIT
                  ${pkgs.jq}/bin/jq --argjson port "$port" '
                    .webserver_port = $port
                    | .socketio_port = $port
                    # Transport keys the shell now owns through the environment.
                    # Left in place they are a trap: a stale redis://localhost:13000
                    # here is another project'"'"'s Redis, and it would be used by
                    # anything that reads the config without inheriting our env.
                    # They cannot simply be corrected in place either — the socket
                    # paths live under $DEVENV_RUNTIME, which is a hash of the
                    # project directory and so differs in every clone.
                    | del(.redis_cache, .redis_queue, .redis_socketio,
                          .db_host, .db_port,
                          .file_watcher_port)
                  ' "$config" > "$tmp"

                  # Compare before writing. The port is derived from `name`, so
                  # after the first run this is a no-op and the committed file stays
                  # clean; a diff later means the lease genuinely had to move
                  # (app mode; bench mode always writes the preferred port).
                  if cmp -s "$tmp" "$config"; then
                    exit 0
                  fi

                  echo "frappe-nix: serving on http://127.0.0.1:$port (updating sites/common_site_config.json)"
                  mv -f -- "$tmp" "$config"

                  # boot.py copies socketio_port into bootinfo and sessions.py
                  # caches the whole bootinfo in redis, which survives restarts in
                  # $DEVENV_STATE. Without this every already-logged-in browser
                  # keeps dialling the old port, with no symptom but a socket.io
                  # connect failure.
                  keys="$(${redisCli} --scan --pattern '*bootinfo*' 2>/dev/null || true)"
                  if [ -n "$keys" ]; then
                    echo "$keys" | while read -r key; do
                      [ -z "$key" ] || ${redisCli} del "$key" > /dev/null
                    done
                    echo "frappe-nix: cleared cached bootinfo so browsers pick up the new port"
                  fi

                  # apps/wiki's frontend imports socketio_port from this file at
                  # *build* time, so its bundle still points at the old port.
                  echo "frappe-nix: if you use the wiki SPA, run 'bench build --app wiki'"
                '';
                # Needs redis up to clear the cache and the leased ports, and must
                # land before anything reads the config — including `watch`, since
                # the file is a vite input for wiki.
                after = [
                  "devenv:processes:frappe-ports"
                  "devenv:processes:redis"
                ];
                # Its output as it runs, in each wrapper's log. Hidden, a
                # failed run's stderr (the wait's message above) is printed only
                # when the wrapper exits, which a bench that never came up is
                # not seen doing.
                showOutput = true;
              };
            }
            // lib.optionalAttrs cfg.appsReconcile.enable {
              # The devenv-startup half of Part 1 — installs whatever
              # sites/apps.txt names that defaultSite's DB doesn't have yet. See
              # appsReconcile.enable, and lib/scripts.nix's reconcile-apps
              # (the same script, callable by hand).
              "frappe:apps-reconcile" = {
                exec = ''
                  export FRAPPE_SITE="${cfg.defaultSite}"
                  ${reconcileAppsExec}
                '';
                after = [
                  "devenv:processes:mysql"
                  "devenv:processes:redis"
                ];
              };
            }
            // lib.optionalAttrs assetsReassertActive {
              # The "devenv restart" trigger for the asset-shadow reassert —
              # runs once, before watch/runtime/web start serving (see
              # needsConfig above), so a bench that sat idle with a stale
              # assets.json heals before the first page load. The
              # fswatch-driven `assetsWatch` process above covers the other
              # trigger, a `bench watch` rebuild.
              "frappe:assets-reassert" = {
                exec = assetsReassertCheck;
                after = [
                  "devenv:processes:mysql"
                  "devenv:processes:redis"
                ];
              };
            };

            scripts =
              scripts
              // cfg.extraScripts
              // lib.optionalAttrs assetsReassertActive {
                # On-demand trigger for the same check the task/process run —
                # e.g. right after hand-testing a hook, without waiting for the
                # next `bench watch` rebuild or `devenv up`.
                assets-reassert.exec = assetsReassertCheck;
              };
          };
      };
  };
}
