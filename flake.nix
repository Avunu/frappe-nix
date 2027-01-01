{
  description = "Reusable Nix infrastructure for Frappe bench projects";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-parts.url = "github:hercules-ci/flake-parts";
    nix2container = {
      url = "github:nlewo/nix2container";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    pyproject-nix = {
      url = "github:pyproject-nix/pyproject.nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    uv2nix = {
      url = "github:pyproject-nix/uv2nix";
      inputs.pyproject-nix.follows = "pyproject-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    pyproject-build-systems = {
      url = "github:pyproject-nix/build-system-pkgs";
      inputs.pyproject-nix.follows = "pyproject-nix";
      inputs.uv2nix.follows = "uv2nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    # Decrypts age secrets into a dev shell. Imported by
    # modules/flake-module.nix, so consumers do not declare it themselves.
    #
    # The agenix *CLI* is deliberately not an input: ryantm/agenix destructures
    # `darwin` and `home-manager` positionally in its outputs, so they cannot be
    # `follows = ""`-ed away and would land in every consumer's lock. `ragenix`
    # is in nixpkgs, is a drop-in (same RULES / -e / -r / -d / -i), and ships an
    # `agenix` symlink.
    agenix-shell = {
      url = "github:aciceri/agenix-shell";
      inputs.nixpkgs.follows = "nixpkgs";
      inputs.flake-parts.follows = "flake-parts";
    };

    # The pieces frappe-nix shares with odoo-nix, as its lib: the dev shell's
    # tools, the NixOS module's production pieces, the container image parts,
    # the secrets toolkit, the backup fetch layer and the repository checks
    # (https://github.com/Avunu/nix-devops). And devenv: nix-devops pins and
    # tests it, so a new one comes with a nix-devops release and is not an
    # input here. nixpkgs and flake-parts are followed.
    nix-devops = {
      url = "github:Avunu/nix-devops/release";
      inputs.nixpkgs.follows = "nixpkgs";
      inputs.flake-parts.follows = "flake-parts";
    };

    # An app's pnpm-lock.yaml as one fetch per package, by the integrity
    # hashes the lock carries (nix-devops's lib.node passes it to
    # pnpm2nix's lockfile.nix). A source tree, not a flake: its own inputs
    # would only add nodes to a consumer's lock.
    pnpm2nix = {
      url = "github:FliegendeWurst/pnpm2nix-nzbr";
      flake = false;
    };

    # The registry checks an app must pass, pinned (docs/app-standards/spec.md S20).
    # Not flakes: plain source trees. They reach each app through its
    # flake.lock, where `frappe-nix pin-path <name>` finds them under the
    # frappe-nix node, and Dependabot's `nix` entry moves them here.
    #
    # frappe/pilot: the pilot-assets build (app-assets.yml).
    pilot = {
      url = "github:frappe/pilot/develop";
      flake = false;
    };
    # frappe/semgrep-rules: the rules every app's `lint` runs.
    frappe-semgrep-rules = {
      url = "github:frappe/semgrep-rules";
      flake = false;
    };
  };

  # The second cache is frappe-nix's own, public, filled by
  # .github/workflows/cache-populate.yml. Nix takes a nixConfig only from the flake it is run
  # on, never from an input, so the third is nix-devops's, the layer below, and a project
  # that builds on frappe-nix names both beside its own.
  nixConfig = {
    extra-substituters = [
      "https://devenv.cachix.org"
      "https://cache.avunu.io/frappe-nix"
      "https://cache.avunu.io/nix-devops"
    ];
    extra-trusted-public-keys = [
      "devenv.cachix.org-1:w1cLUi8dv3hnoSPGAuibQv+f9TZLr6cv/Hm9XgU50cw="
      "frappe-nix-1:WikM9ST0YCWnD13Ex8hnYe0Y8xJbhVmiZ/qfqezZad4="
      "nix-devops-1:yB/UIHsKLQXLTkDUo+pIbsDj1R9gpKsjqVpR7ZHu1gE="
    ];
  };

  outputs =
    {
      self,
      nixpkgs,
      flake-parts,
      ...
    }@inputs:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
        "aarch64-darwin"
      ];
      # Every output's nixpkgs. It allows exactly one unfree package, google-chrome,
      # the darwin dev shell's browser (modules/devenv.nix). The module imports its
      # own nixpkgs with the same allowance, since a bench's pkgs carry none.
      # allowUnfree stays unset.
      forAllSystems =
        f:
        nixpkgs.lib.genAttrs systems (
          system:
          f (
            import nixpkgs {
              inherit system;
              config.allowUnfreePredicate = pkg: builtins.elem (nixpkgs.lib.getName pkg) [ "google-chrome" ];
            }
          )
        );
      frappeInit =
        pkgs:
        import ./lib/init.nix {
          inherit pkgs;
          inherit (inputs) nix-devops;
        };
      # The app standards tools: packages.frappe-nix-tools, and one package and
      # app per lib/standards/tools/*.nix (`frappe-nix`, …).
      standards =
        pkgs:
        import ./lib/standards/outputs.nix {
          inherit pkgs;
          base = inputs.nix-devops.lib;
          coreRev = inputs.nix-devops.rev or null;
        };
      # nix-devops's development shell pieces, as the dev shell has
      # them (lib/shell-tools.nix).
      shellTools =
        pkgs:
        import ./lib/shell-tools.nix {
          inherit pkgs;
          base = inputs.nix-devops.lib;
        };
    in
    {
      flakeModules.default = ./modules/flake-module.nix;

      # importApply keeps the file's own path in the module system's errors.
      # The module takes nix-devops's lib: the thread caps, the unit
      # hardening, the migrate flow, the socket and nginx pieces and the journald
      # vocabulary it shares with odoo-nix. And nix-devops itself, for
      # packages.<system>.pdfkiln, the wkhtmltopdf the sites render PDFs with.
      nixosModules.default = nixpkgs.lib.modules.importApply ./modules/nixos.nix {
        base = inputs.nix-devops.lib;
        nixDevops = inputs.nix-devops;
      };

      lib = {
        mkFlake =
          {
            inputs ? { },
            ...
          }:
          config:
          flake-parts.lib.mkFlake {
            inputs = self.inputs // inputs;
          } config;

        overrides = import ./lib/overrides.nix;

        # `bench sanitize` for a server: lib/sanitize/copy.nix.
        sanitizeCopy = import ./lib/sanitize/copy.nix;
      };

      # `nix run github:Avunu/frappe-nix` scaffolds a new bench (bench-init style).
      packages = forAllSystems (
        pkgs:
        (standards pkgs).packages
        // rec {
          frappe-init = frappeInit pkgs;
          default = frappe-init;

          # The release flow's yarn.lock derivation (app-release.yml's derive-yarn-lock):
          # `nix run github:Avunu/frappe-nix/<rev>#pnpm-to-yarn -- convert .` writes a pnpm
          # app's yarn 1 lock beside its pnpm-lock.yaml, with the derived-from marker.
          pnpm-to-yarn = inputs.nix-devops.lib.node.pnpmToYarn { inherit pkgs; };

          # The apps/ checkout, outside the dev shell: a bench's .envrc runs
          # bootstrap on a fresh clone, before Nix evaluates the bench's flake
          # (lib/bootstrap.sh), and bootstrap runs sources from the revision
          # the bench's flake.lock pins. repair is for a person, when Nix cannot
          # read a bench's flake.
          inherit (shellTools pkgs) sources bootstrap repair;

          # The object-store half of `bench restore`, standalone. Exposed because
          # a production host restores too, and its NixOS module otherwise keeps
          # its own copy of the same folder-selection and download logic — which
          # is how the three copies of this got out of step in the first place.
          # `--fetch-only` style use: it prints a JSON manifest and touches no
          # database, so the deployment keeps its own restore half.
          backup-fetch = import ./lib/backup-fetch.nix {
            inherit pkgs;
            inherit (inputs) nix-devops;
          };
        }
      );

      apps = forAllSystems (
        pkgs:
        let
          program = "${frappeInit pkgs}/bin/frappe-init";
          app = {
            type = "app";
            inherit program;
            meta.description = "Scaffold a new frappe-nix bench (bench-init style)";
          };
        in
        (standards pkgs).apps
        // {
          default = app;
          frappe-init = app;
          # `nix run github:Avunu/frappe-nix/release#bootstrap -- ROOT`: a
          # fresh clone's apps, before its flake is evaluated (a bench's .envrc).
          bootstrap = {
            type = "app";
            program = pkgs.lib.getExe (shellTools pkgs).bootstrap;
            meta.description = "Check out a fresh clone's apps before Nix evaluates the bench's flake";
          };
          # `nix run github:Avunu/frappe-nix/release#repair`, from a bench: its
          # apps, settled, when Nix cannot read its flake. Here and not in the
          # bench's flake, which Nix cannot evaluate in that state.
          repair = {
            type = "app";
            program = pkgs.lib.getExe (shellTools pkgs).repair;
            meta.description = "Settle a bench's apps so that Nix can read its flake";
          };
          # `nix run github:Avunu/frappe-nix/<rev>#sources -- enter ROOT`: the
          # dev shell's apps/ checkout, outside it.
          sources = {
            type = "app";
            program = pkgs.lib.getExe (shellTools pkgs).sources;
            meta.description = "Check out a bench's apps as shell entry does (frappe-nix-sources)";
          };
          # `nix run .#bump-base -- REV [COMMENT]`: move every nix-devops
          # (standards-core) pin — flake.lock, frappe-nix-tools' standards-core
          # URL and uv.lock, the .github/** actions and workflows — to one commit
          # (needs network; never runs in a check). checks.standards-core-pins
          # compares them; checks.standards-bump-base tests the rewrite offline.
          bump-base = {
            type = "app";
            program = pkgs.lib.getExe (import ./lib/standards/bump-base.nix { inherit pkgs; });
            meta.description = "Move every nix-devops (standards-core) pin to one commit";
          };
          # `nix run .#standards-core-pins [-- --reachable URL]`: checks.standards-core-pins
          # on the work tree; with --reachable (check.yml), the pinned commit must also be
          # on URL's main or a v* tag (network).
          standards-core-pins = {
            type = "app";
            program = pkgs.lib.getExe (
              pkgs.writeShellApplication {
                name = "frappe-nix-standards-core-pins";
                runtimeInputs = [ pkgs.git ];
                text = ''
                  root="$(git rev-parse --show-toplevel)"
                  exec ${
                    pkgs.python3.withPackages (_: [ (inputs.nix-devops.lib.standards.package { inherit pkgs; }) ])
                  }/bin/python -m standards_core.testing.pins --root "$root" --owner Avunu "$@"
                '';
              }
            );
            meta.description = "Check that every nix-devops (standards-core) pin names one commit";
          };
        }
      );

      checks = forAllSystems (
        pkgs:
        let
          inherit (pkgs) lib;
          # Every check is registered through nix-devops's helper, which
          # names it frappe-nix-<x>-check (nix-devops
          # docs/conventions.md, Tests). The files under tests/ take it as
          # `checks`.
          checks = inputs.nix-devops.lib.checks.mk {
            inherit pkgs;
            product = "frappe-nix";
          };
          # nix-devops's development shell pieces, as the dev shell has
          # them (lib/shell-tools.nix).
          tools = shellTools pkgs;
          inherit (standards pkgs) frappeNixTools;
          grafts = import ./lib/grafts.nix {
            inherit pkgs;
            inherit (inputs) nix-devops;
          };
          # lib/<x> with frappe_<x> as lib/grafts.nix builds it (the shared
          # _hook.py merged in), so each suite tests the package that ships.
          graftTree = x: ''
            cp -r ${./lib + "/${x}"} ./${x}
            chmod -R u+w ./${x}
            rm -rf ./${x}/frappe_${x}
            cp -r --no-preserve=mode ${grafts.${x}}/frappe_${x} ./${x}/
          '';
        in
        {
          # The Python runtime under runtime/ builds as a distribution. Its unit
          # suite needs a bench (it imports frappe), so that runs from
          # runtime/scripts/run-tests.sh rather than here.
          runtime = pkgs.python3Packages.callPackage ./runtime/package.nix { };

          # What a restart of the runner is to its clients: nothing. The real runner and
          # uvicorn, with stubs for frappe and rq.
          runtime-restart =
            let
              python = pkgs.python3.withPackages (ps: [
                (ps.callPackage ./runtime/package.nix { })
                ps.redis
              ]);
            in
            checks.script "runtime-restart" { } ''
              ${python}/bin/python ${./tests/runtime-restart.py} | tee "$out"
            '';

          # Likewise Frappe-independent: stub modules stand in for frappe.app,
          # frappe.database and werkzeug.serving, and the assertions are about
          # which address the server was told to bind.
          unixsock = checks.script "unixsock" { } ''
            ${graftTree "unixsock"}
            ${pkgs.python3}/bin/python ./unixsock/tests/test_unixsock.py | tee "$out"
          '';

          # Frappe- and systemd-independent: stub frappe.utils.logger and
          # bench.utils modules stand in, JOURNAL_STREAM is pointed at the test's
          # own stderr, and the assertions are about the <N> prefix on every line
          # and the bench.log that is never created. The runtime's formatter is
          # rendered against the graft's, and its vendored _journald.py compared
          # with the core the graft merges in (nix-devops's
          # lib.journald.module), so the two cannot drift.
          journald = checks.script "journald" { } ''
            ${graftTree "journald"}
            ${pkgs.python3}/bin/python ./journald/tests/test_journald.py \
              ${./runtime/src/frappe_runtime} | tee "$out"
          '';

          # Frappe-, MariaDB- and percona-independent: a stub frappe.local.db
          # stands in for the database and a shell script for
          # pt-online-schema-change, and the assertions are about what planning
          # may write (nothing), what is on the command line (no credential) and
          # what is left behind (no option file). lib/offline-migrate.py.
          offline-migrate = checks.script "offline-migrate" { } ''
            ${pkgs.python3}/bin/python ${./tests/test_offline_migrate.py} ${./lib/offline-migrate.py} | tee "$out"
          '';

          # The bench root's bench-dev group (what `bench setup requirements
          # --dev` installs) over fixture benches: what each specifier becomes,
          # what add-app, remove-app and sync-apps write, and the root an app
          # that has not opted in keeps (S35). lib/frappe-workspace.py, with the
          # interpreter lib/workspace-tool.nix runs it under.
          frappe-workspace = checks.script "frappe-workspace" { } ''
            ${pkgs.python3.withPackages (ps: [ ps.tomlkit ])}/bin/python ${./tests/test_frappe_workspace.py} \
              ${./lib/frappe-workspace.py} ${./templates/bench/pyproject.toml} | tee "$out"
          '';

          # Frappe- and node-independent: a stub frappe.build stands in, and the
          # assertions are about the NODE_OPTIONS frappe's build hands node.
          nodebuild = checks.script "nodebuild" { } ''
            ${graftTree "nodebuild"}
            ${pkgs.python3}/bin/python ./nodebuild/tests/test_nodebuild.py | tee "$out"
          '';

          # Frappe- and bench-independent: a stub bench.cli and two stub scripts
          # stand in, and the assertions are about which command runs. Given
          # lib/scripts.nix, it also checks that the routes are the wrapper's.
          benchcli = checks.script "benchcli" { } ''
            ${graftTree "benchcli"}
            ${pkgs.python3}/bin/python ./benchcli/tests/test_benchcli.py ${./lib/scripts.nix} | tee "$out"
          '';

          # Also Frappe-independent: a fixture stands in for the patch list
          # frappe-bench ships, and the assertions are about what the reconcile
          # leaves in the bench root's patches.txt.
          bench-patches = checks.script "bench-patches" { tools = [ pkgs.findutils ]; } ''
            bash ${./tests/bench-patches.sh} \
              ${import ./lib/bench-patches.nix { inherit pkgs frappeNixTools; }}/bin/frappe-nix-bench-patches \
              2>&1 | tee "$out"
          '';

          # The datadir's btrfs NOCOW attribute: set on a fresh one, reported on
          # one already holding data, and the one-off copy that fixes that.
          # nix-devops's own test (lib.dbNocow), run against frappe-nix's
          # command in its shape: MariaDB's datadir strategy, a server found by
          # --datadir= on its command line. Branches on the sandbox's own
          # filesystem, so it checks the real attribute on a btrfs builder and
          # the no-op path everywhere else (frappe-nix#92: off btrfs, migrate
          # has nothing to do even with a server running).
          db-nocow =
            checks.script "db-nocow"
              {
                tools = [
                  pkgs.e2fsprogs
                  pkgs.procps
                ];
              }
              ''
                bash ${inputs.nix-devops}/tests/db-nocow.sh \
                  ${lib.getExe tools.dbNocow} datadir cmdline frappe-nix \
                  2>&1 | tee "$out"
              '';

          # The dev shell's watch process: which apps the publisher rule
          # leaves out (fixture hooks.py files, no frappe), and that the
          # esbuild preload corrects frappe's builds and no one else's, and
          # skips the right-to-left build only where asked (a stand-in esbuild
          # with getter exports, like the real one).
          bench-watch =
            checks.script "bench-watch"
              {
                tools = [
                  pkgs.python3
                  pkgs.nodejs
                ];
              }
              ''
                {
                  python3 ${./tests/bench-watch.py} ${./lib/bench-watch.py}
                  node ${./tests/esbuild-preload.js} ${./lib/js}/esbuild-preload.js
                } 2>&1 | tee "$out"
              '';

          # frappe-rename-app's site half over an in-memory database: an app
          # renamed in place, and one that the new app has absorbed (both
          # installed, the new one declaring the old one's modules).
          rename-absorb = checks.script "rename-absorb" { tools = [ pkgs.python3 ]; } ''
            python3 -I ${./tests/rename-absorb.py} ${./lib/rename/frappe_rename_app.py} 2>&1 | tee "$out"
          '';

          # Native Sass for the watcher: the packaged sass-embedded finds
          # nixpkgs' compiler and serves the legacy render() frappe's postcss
          # plugin calls — JS importer and includedFiles included. Linux and
          # Darwin alike, wherever nixpkgs builds dart-sass.
          sass-embedded =
            let
              sassEmbedded = import ./lib/sass-embedded.nix { inherit pkgs; };
            in
            checks.script "sass-embedded" { tools = [ pkgs.nodejs ]; } ''
              export HOME="$PWD"
              node ${./tests/sass-embedded.js} ${sassEmbedded}/${sassEmbedded.module} 2>&1 | tee "$out"
            '';

          # A node_modules' prebuilt sass compiler, as Frappe's develop has: a
          # program naming the loader a stock Linux has does not start in this
          # sandbox, and does once lib/node-prebuilt.nix has been over it.
          node-prebuilt =
            let
              nodePrebuilt = import ./lib/node-prebuilt.nix { inherit pkgs; };
              arch = if pkgs.stdenv.hostPlatform.isAarch64 then "arm64" else "x64";
              # As long as a real lock, which a careless search overflows on.
              filler = lib.concatStrings (lib.genList (n: "package-${toString n}@^1.0.0:\n") 40000);
              lockText = filler + "sass-embedded-linux-${arch}@1.100.0:\n" + filler;
            in
            assert nodePrebuilt.needed lockText == pkgs.stdenv.hostPlatform.isLinux;
            assert !(nodePrebuilt.needed (filler + "sass@^1.63.0:\n"));
            checks.script "node-prebuilt"
              { tools = lib.optional pkgs.stdenv.hostPlatform.isLinux pkgs.patchelf; }
              (
                if !pkgs.stdenv.hostPlatform.isLinux then
                  "touch $out"
                else
                  ''
                    for dir in tree/node_modules "tree/node_modules/a b/node_modules"; do
                      src="$dir/sass-embedded-linux-${arch}/dart-sass/src"
                      mkdir -p "$src"
                      cp ${lib.getExe pkgs.hello} "$src/dart"
                      chmod u+w "$src/dart"
                      patchelf --set-interpreter /lib64/no-such-loader.so.2 "$src/dart"
                      chmod a-w "$src/dart"
                      if "$src/dart" 2> /dev/null; then echo "FAIL $src/dart started before the fix"; exit 1; fi
                    done
                    ${nodePrebuilt.fix} tree
                    for dir in tree/node_modules "tree/node_modules/a b/node_modules"; do
                      "$dir/sass-embedded-linux-${arch}/dart-sass/src/dart" | tee -a "$out"
                    done
                  ''
              );

          # The installs Frappe's v17 build runs in each app: skipped where
          # node_modules exist, everything else handed to the real manager.
          node-installed = checks.script "node-installed" { } ''
            export HOME=$PWD YARN_OFFLINE=1
            mkdir -p real app/node_modules bare bench
            printf '#!%s\necho "real pnpm $*"\n' ${pkgs.runtimeShell} > real/pnpm
            chmod +x real/pnpm
            echo '{"name": "app", "version": "1.0.0", "scripts": {"build": "echo built"}}' | tee app/package.json > bare/package.json
            # Frappe's build: a `yarn run` whose program runs the installs, in a shell.
            echo '{"name": "bench", "version": "1.0.0", "scripts": {"production": "node build.js"}}' > bench/package.json
            echo 'for (const c of ["yarn install --frozen-lockfile", "yarn -s build", "pnpm install", "pnpm build"]) require("child_process").execSync(c, { cwd: "../app", stdio: "inherit" });' > bench/build.js
            export PATH=${
              import ./lib/node-installed.nix {
                inherit pkgs;
                inherit (pkgs) nodejs;
              }
            }/bin:$PWD/real:${pkgs.nodejs}/bin:$PATH
            (cd bench && yarn -s run production) | tee got
            diff got - << EOF
            frappe-nix: node_modules of $PWD/app come from Nix; yarn install skipped
            built
            frappe-nix: node_modules of $PWD/app come from Nix; pnpm install skipped
            real pnpm build
            EOF
            # With no node_modules, the real one installs (here, nothing).
            [ "$(cd bare && pnpm install)" = "real pnpm install" ]
            (cd bare && yarn install --offline) | grep "Done in"
            cp got "$out"
          '';

          # What shell entry does about apps/ (`frappe-nix-sources enter`,
          # nix-devops's lib.sources): checks out a fresh clone's apps
          # once, and past that touches nothing — entry once checked out any
          # submodule it found without a checkout, re-cloning apps that had
          # been removed.
          sources =
            checks.script "sources"
              {
                tools = [
                  pkgs.git
                  pkgs.findutils
                ];
              }
              ''
                export HOME="$PWD"
                bash ${./tests/sources.sh} \
                  ${lib.getExe tools.sources} \
                  2>&1 | tee "$out"
              '';

          # frappe-nix-repair: nix-devops's lib.sources repair, as this
          # flake configures it (tests/repair.sh).
          repair =
            checks.script "repair"
              {
                tools = [
                  pkgs.git
                ];
              }
              ''
                export HOME="$PWD" GIT_CONFIG_GLOBAL=/dev/null
                bash ${./tests/repair.sh} \
                  ${lib.getExe tools.repair} \
                  2>&1 | tee "$out"
              '';

          # frappe-nix-bootstrap and the bench template's .envrc: a fresh
          # clone, its tree dirty, gets apps/* from the pinned
          # frappe-nix-sources before `use flake`; `nix` is a stub
          # (tests/bootstrap.sh).
          bootstrap =
            checks.script "bootstrap"
              {
                tools = [
                  pkgs.git
                  pkgs.gawk
                ];
              }
              ''
                export HOME="$PWD" GIT_CONFIG_GLOBAL=/dev/null
                bash ${./tests/bootstrap.sh} \
                  ${lib.getExe tools.bootstrap} \
                  ${./templates/bench/.envrc} frappe-nix \
                  2>&1 | tee "$out"
              '';

          # lib/bootstrap-lock.nix: the pinned frappe-nix, read from a bench's
          # flake.lock alone (the node renamed, as a lock may have it).
          bootstrap-lock =
            let
              pinned = import ./lib/bootstrap-lock.nix;
              lock = {
                version = 7;
                root = "root";
                nodes = {
                  root.inputs = {
                    frappe-nix = "frappe-nix_2";
                    nixpkgs = [
                      "frappe-nix_2"
                      "nixpkgs"
                    ];
                  };
                  frappe-nix_2.locked = {
                    type = "github";
                    owner = "Avunu";
                    repo = "frappe-nix";
                    rev = "e1f14fa1c49b37d05bcc02b5e37b252c0b4bfcb1";
                    narHash = "sha256-OlOiOcu7OpTvDBKYSHgEIQ9HbJQLCVoGKvLLMlhjKPA=";
                    lastModified = 1792505124;
                  };
                };
              };
              results = {
                renamed-node =
                  pinned {
                    inherit lock;
                    input = "frappe-nix";
                  }
                  == "github:Avunu/frappe-nix/e1f14fa1c49b37d05bcc02b5e37b252c0b4bfcb1?narHash=sha256-OlOiOcu7OpTvDBKYSHgEIQ9HbJQLCVoGKvLLMlhjKPA%3D";
                follows =
                  !(builtins.tryEval (pinned {
                    inherit lock;
                    input = "nixpkgs";
                  })).success;
                no-input =
                  !(builtins.tryEval (pinned {
                    inherit lock;
                    input = "odoo-nix";
                  })).success;
              };
            in
            checks.eval "bootstrap-lock" {
              expected = lib.mapAttrs (_: _: true) results;
              actual = results;
              message = "lib/bootstrap-lock.nix";
            };

          # Node-independent in the same spirit: a stub yarn stands in for the
          # install, and the assertions are about when a pulled app is judged to
          # have outgrown its node_modules.
          node-modules = checks.script "node-modules" { tools = [ pkgs.findutils ]; } ''
            bash ${./tests/node-modules.sh} \
              ${import ./lib/node-modules.nix { inherit pkgs frappeNixTools; }}/bin/frappe-nix-node-modules \
              2>&1 | tee "$out"
          '';

          # The shell-entry root sync over a bench from before frappe-runtime,
          # with a stub uv standing in for the lock; the assertions are about
          # what pyproject.toml gains, when the lock is regenerated, and that a
          # failed lock leaves both files exactly as they were.
          root-sync = checks.script "root-sync" { tools = [ pkgs.python3 ]; } ''
            bash ${./tests/root-sync.sh} \
              ${import ./lib/root-sync.nix { inherit pkgs frappeNixTools; }}/bin/frappe-nix-root-sync \
              ${./templates/bench/pyproject.toml} \
              2>&1 | tee "$out"
          '';

          # The fallback lock generator over the same fixture tree the Nix-side
          # discovery is checked against, with a stub yarn standing in for the
          # resolver; the assertions are about what lands in node-locks/, for
          # which targets, and when it is regenerated.
          node-locks =
            checks.script "node-locks"
              {
                tools = [
                  pkgs.findutils
                  pkgs.jq
                ];
              }
              ''
                export HOME="$PWD"
                bash ${./tests/node-locks.sh} \
                  ${import ./lib/node-locks.nix { inherit pkgs frappeNixTools; }}/bin/frappe-nix-node-locks \
                  ${./tests/fixtures/node-targets/apps} \
                  2>&1 | tee "$out"
              '';

          # The registry writer over a fixture bench: which apps land in
          # sites/apps.txt, and what apps.json records about each. Real git
          # repositories stand in for the checkouts, so the provenance
          # precedence is tested against git's answers rather than a stub's.
          apps-registry =
            checks.script "apps-registry"
              {
                tools = [
                  pkgs.git
                  pkgs.jq
                  pkgs.python3
                ];
              }
              ''
                export HOME="$PWD"
                bash ${./tests/apps-registry.sh} \
                  ${import ./lib/workspace-tool.nix { inherit pkgs; }}/bin/frappe-nix-workspace \
                  2>&1 | tee "$out"
              '';

          # The other half of an exclusion: a nested frontend that is not
          # installed must also not be reachable from its parent app's build
          # script, or `bench build` fails on the missing binary instead of
          # just missing the frontend's routes.
          nested-frontend-scripts = checks.script "nested-frontend-scripts" { } ''
            bash ${./tests/nested-frontend-scripts.sh} \
              ${pkgs.nodejs}/bin/node \
              ${./lib/js/drop-nested-frontend-scripts.js} \
              2>&1 | tee "$out"
          '';
        }
        # frappe-nix.secrets as a bench declares it: the option tree, the
        # agenix-shell secret set, the rules and flake.lib.secrets that
        # nix-devops's module derives from frappe-nix's names and sites.
        # The toolkit's own tests (agecheck, edit-secret, rekey-secrets,
        # check-secrets, the backup fetch layer) are nix-devops's.
        // import ./tests/secrets-module.nix { inherit self pkgs; }
        # frappe_devguard: frappe-nix's guards against the package a bench
        # grafts, nix-devops's core suite on the presets' interpreters,
        # and its absence from the production virtualenv (design rule 7).
        // import ./tests/devguard.nix { inherit self pkgs inputs; }
        # Renamed and removed options, through nixpkgs' own helpers: each
        # removed name is refused, naming the new one, and a rename warns; and
        # the development shell option tree.
        // import ./tests/removed.nix { inherit self pkgs inputs; }
        // import ./tests/ide.nix { inherit self pkgs inputs; }
        # `bench ui`: the menu's spec, the store's plugin and the TUI headless.
        // import ./tests/tui.nix { inherit self pkgs inputs; }
        # Finding and repairing what yarn cannot see is broken, and the Python
        # half of `bench setup requirements`.
        // import ./tests/node-verify.nix { inherit pkgs checks; }
        // import ./tests/setup-requirements.nix {
          inherit pkgs checks;
          inherit (inputs) nix-devops;
        }
        # The real mariadbd, started through the dev shell's wrapper the way
        # devenv starts it: argument order, and where its temp files go.
        // import ./tests/mariadbd-wrapper.nix { inherit pkgs checks; }
        # The `bench restore` script itself, rendered and driven against a
        # fixture bucket and a stub bench.
        // import ./tests/bench-restore.nix {
          inherit pkgs checks;
          inherit (inputs) nix-devops;
        }
        # `bench pull`, against nix-devops's own service, with a stub identity
        # provider and a stub bench.
        // import ./tests/bench-pull.nix {
          inherit self pkgs checks;
          inherit (inputs) nix-devops;
        }
        # `bench sanitize`, on a real MariaDB.
        // import ./tests/sanitize.nix { inherit pkgs checks; }
        # `bench-migrate` and `bench-offline-migrate`: the step in front of the
        # migrate, over stubs.
        // import ./tests/offline-migrate-scripts.nix {
          inherit pkgs checks;
          inherit (inputs) nix-devops;
        }
        # The `reconcile-apps` script (issue #32, part 1): sites/apps.txt vs.
        # a site's actually-installed apps, driven against a stub bench.
        // import ./tests/reconcile-apps.nix {
          inherit pkgs checks;
          inherit (inputs) nix-devops;
        }
        # `bench provision`: the site and its apps, over stubs.
        // import ./tests/provision.nix {
          inherit pkgs checks;
          inherit (inputs) nix-devops;
        }
        # The asset-shadow reassert check (issue #32, part 2): the
        # assets.json invariant and its reassert hooks, standalone.
        // import ./tests/assets-reassert.nix { inherit pkgs checks; }
        # `bench-update --pull` over a submodule, a local app and a stray repo.
        // import ./tests/bench-update.nix {
          inherit pkgs checks;
          inherit (inputs) nix-devops;
        }
        # `update-deps`: how it calls yarn in a bench (never writing a lock the
        # app's repository owns) and in app mode.
        // import ./tests/update-deps.nix {
          inherit pkgs checks;
          inherit (inputs) nix-devops;
        }
        # `nix run .#relock`, in a bench and in app mode, over stubs.
        // import ./tests/relock.nix {
          inherit pkgs checks;
          inherit (inputs) nix-devops;
        }
        # `bench-get-app` against file:// remotes: what it records.
        // import ./tests/bench-get-app.nix {
          inherit pkgs checks;
          inherit (inputs) nix-devops;
        }
        # `bench-remove-app`, its inverse: what it tears out — with a dirty
        # .gitmodules too — and what it refuses to touch.
        // import ./tests/bench-remove-app.nix {
          inherit pkgs checks;
          inherit (inputs) nix-devops;
        }
        # `bench-rename-app`: the bench's half of renaming an app — the checkout
        # and its clone moved, not downloaded again — and what it refuses first.
        // import ./tests/bench-rename-app.nix {
          inherit pkgs checks;
          inherit (inputs) nix-devops;
        }
        # `bench-new-app` over a stub upstream scaffolder: what it registers.
        // import ./tests/bench-new-app.nix {
          inherit pkgs checks;
          inherit (inputs) nix-devops;
        }
        # The bench template's dev group, built with the overrides a bench gets
        # and each tool run; the canary workflow builds it against that day's PyPI.
        # Also checks.semgrep-static: the last release with a static semgrep-core.
        // import ./tests/dev-tools.nix { inherit pkgs checks inputs; }
        # The stale-uv.lock preflight, over a fixture workspace, and which env
        # it holds to the bench-dev group.
        // import ./tests/lock-audit.nix {
          inherit pkgs checks inputs;
          inherit (inputs) nix-devops;
        }
        # On a Mac, a wheel for a newer macOS than nixpkgs' SDK rather than an
        # sdist (lib/python.nix, newerMacosWheels), over a fixture lock.
        // import ./tests/newer-macos-wheels.nix {
          inherit pkgs checks inputs;
          inherit (inputs) nix-devops;
        }
        # [tool.uv.extra-build-dependencies] from uv.lock: frappe-nix's always,
        # the template, the after-lock sync, a bench's own entries.
        // import ./tests/build-deps.nix {
          inherit pkgs checks;
          inherit (inputs) nix-devops;
        }
        # What an editable workspace member is built from in the dev shell.
        // import ./tests/editable-src.nix { inherit pkgs checks; }
        # Frappe's flow harness, over a fixture bench: the editable build's
        # `editables`, the production build's offline web UI, app mode's input.
        // import ./tests/flow-webui.nix {
          inherit pkgs checks inputs;
          inherit (inputs) nix-devops;
        }
        # Which apps/<x> and apps/<x>/<y> get a node lock, over a fixture tree.
        // import ./tests/node-targets.nix {
          inherit pkgs checks;
          base = inputs.nix-devops.lib;
        }
        # Which lock each target builds from — its own, a fallback, a forced
        # fallback — and the notices that go with it. (The yarn.lock reader
        # itself is nix-devops's lib.node, tested there.)
        // import ./tests/node-locks-precedence.nix {
          inherit pkgs checks;
          base = inputs.nix-devops.lib;
        }
        # The manifest hash of a node lock's stamp, against the Python side's.
        // import ./tests/node-stamp.nix { inherit pkgs checks; }
        # A pnpm app (lib.node over pnpm2nix): its frontend a workspace member,
        # its node_modules built offline and linked into benchRoot.
        // import ./tests/node-pnpm.nix {
          inherit pkgs checks;
          base = inputs.nix-devops.lib;
          inherit (inputs) pnpm2nix;
        }
        # link: dependencies and a frontend two levels down with its own lock:
        # each node_modules built offline, linked into benchRoot, and asked of
        # yarn what Frappe's build asks.
        // import ./tests/node-links.nix {
          inherit pkgs checks;
          base = inputs.nix-devops.lib;
        }
        # A yarn workspace at an app root (frappe/builder's): its members
        # installed with the root, offline, and linked into benchRoot.
        // import ./tests/node-workspace.nix {
          inherit pkgs checks;
          base = inputs.nix-devops.lib;
        }
        # The bench workspace app mode assembles around a single app.
        // import ./tests/app-workspace.nix { inherit pkgs checks; }
        # `frappe-init --migrate` over a synthetic classic bench. Offline, so it
        # is cheap enough to gate PRs on.
        // import ./tests/migrate-classic.nix {
          inherit pkgs checks;
          frappe-init = frappeInit pkgs;
        }
        # The journald fields and services.frappe-nix.logging, at evaluation. Linux
        # only because it evaluates a NixOS system, but no VM: cheap enough for
        # every PR.
        // nixpkgs.lib.optionalAttrs pkgs.stdenv.hostPlatform.isLinux (
          import ./tests/logging-fields.nix { inherit self pkgs checks; }
          # What services.frappe-nix.migrate.offline puts in the migrate unit, on and off,
          # and the migrate flow around it.
          // import ./tests/offline-migrate-unit.nix { inherit self pkgs checks; }
          # nix-devops's production pieces in the units: the sandbox and its
          # profiles, environmentFiles, the slow query log, the socket directories.
          // import ./tests/production-unit.nix { inherit self pkgs checks; }
          # sites.<site>.settings as an RFC 42 block: the computed keys in it, a
          # host's key over one, nested sets merged, a non-JSON value refused.
          // import ./tests/settings-nixos.nix { inherit self pkgs checks; }
          # What services.frappe-nix.chromium and .wkhtmltopdf put in the units and the
          # bench wrapper.
          // import ./tests/pdf-renderers-unit.nix { inherit self pkgs checks; }
          // import ./tests/bench-wrapper-env.nix { inherit self pkgs checks; }
          # The container image names, with and without containers.registry.
          // import ./tests/containers-registry.nix { inherit self pkgs checks; }
        )
        # NixOS VM tests (Linux only — each builds a VM), named vm-test-run-frappe-nix-<x>.
        // nixpkgs.lib.optionalAttrs pkgs.stdenv.hostPlatform.isLinux {
          migrate-rollback = checks.nixosTest "migrate-rollback" (
            import ./tests/migrate-rollback.nix { inherit self pkgs; }
          );
          socket-runtime = checks.nixosTest "socket-runtime" (
            import ./tests/socket-runtime.nix { inherit self pkgs; }
          );
          socket = checks.nixosTest "socket" (import ./tests/socket.nix { inherit self pkgs; });
          pdf-renderers = checks.nixosTest "pdf-renderers" (
            import ./tests/pdf-renderers.nix { inherit self pkgs; }
          );
        }
        # frappe-nix's own lint and type checks, and the drift check that keeps
        # its ruff config on the pinned upstream Frappe's. See dev/.
        // import ./dev/checks.nix { inherit pkgs inputs checks; }
        # The repository checks frappe-nix shares with odoo-nix
        # (nix-devops docs/conventions.md, Formatter and Repository files):
        # nixfmt-rs, statix and deadnix over the tree with statix.toml compared
        # to the shared copy, and .editorconfig, .pre-commit-config.yaml,
        # committed.toml and ruff.toml carrying the shared settings
        # (committed.toml's allowed_scopes as a set).
        // {
          nix-lint = inputs.nix-devops.lib.checks.nixLint {
            inherit pkgs;
            src = ./.;
            product = "frappe-nix";
            # Fixtures stand in for third-party benches and templates hold
            # @PLACEHOLDERS@, so neither is Nix that parses; keep these in step
            # with `exclude` in .pre-commit-config.yaml.
            ignore = [
              "tests/fixtures"
              "templates"
            ];
          };
          shared-config = inputs.nix-devops.lib.checks.sharedConfig {
            inherit pkgs;
            src = ./.;
            product = "frappe-nix";
            # frappe-nix's Python is written in Frappe's style, as its
            # ruff.toml extends Frappe's own config and its code is read and
            # copied next to Frappe's: tabs, where the shared copy (vendored
            # into both products, linted by neither) uses Ruff's four spaces.
            exceptions.".editorconfig" = [
              [
                "*.py"
                "indent_style"
              ]
            ];
          };
        }
        # The app standards checks, one file per area, and `standards-all`
        # that builds them all. See tests/standards/default.nix.
        // import ./tests/standards { inherit self pkgs inputs; }
        # nix-devops's conformance checks: ci-pins, dependabot,
        # check-names, env-vars, option-paths, config-blocks and command-flags
        # (its docs/conventions.md, Tests).
        // import ./tests/conventions.nix { inherit self pkgs inputs; }
      );

      # frappe-nix's own dev shell: what a bench gets, pointed back at this
      # repository. `.envrc` enters it; see dev/devenv.nix.
      devShells = forAllSystems (pkgs: {
        default = inputs.nix-devops.inputs.devenv.lib.mkShell {
          inherit inputs pkgs;
          modules = [ ./dev/devenv.nix ];
        };
      });

      # Configure the formatter for nix fmt
      formatter = forAllSystems (
        pkgs:
        pkgs.writeShellScriptBin "nixfmt" ''
          # Files or flags passed by the nix driver: forward them directly
          [ "$#" -gt 0 ] && exec ${pkgs.lib.getExe pkgs.nixfmt-rs} "$@"
          # Bare 'nix fmt': skip templates/, whose @PLACEHOLDER@ files don't parse
          exec ${pkgs.findutils}/bin/find . \
            \( -path ./templates -o -path ./.git -o -path ./.direnv \) -prune -o \
            -name '*.nix' -exec ${pkgs.lib.getExe pkgs.nixfmt-rs} {} +
        ''
      );
    };
}
