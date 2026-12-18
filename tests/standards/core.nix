# The move onto devops-nix's standards-core, stages F1 and F2 (devops-nix docs/proposals,
# "frappe-nix and frappe-standards-profile on standards-core"; the same checks as
# odoo-nix's), offline:
#
#   standards-core-pins  the three pins of the core name one commit (devops-nix
#                        standards/DESIGN.md §10.3): flake.lock's devops-nix rev,
#                        py/frappe_nix_tools/pyproject.toml's standards-core URL and
#                        every Avunu/devops-nix/…@sha in .github/**. check.yml's
#                        standards-core-pins job adds that the commit is on devops-nix's
#                        main or a v* tag (network). `nix run .#bump-base` moves all
#                        three.
#   standards-unit       frappe-nix-tools' unittest suites (test_product.py among them:
#                        the product builds under the core's contract, with the values
#                        the engine uses today) on python314, the package's own
#                        interpreter, and on python312, its requires-python floor
#   standards-bump-base  `nix run .#bump-base`'s rewrite (lib/standards/bump_base.py) over
#                        a copy of .github/**, py/frappe_nix_tools/pyproject.toml and
#                        flake.lock: a made-up commit replaces every live pin (each
#                        uncommented `Avunu/devops-nix/…@<sha>` and the standards-core
#                        URL) and nothing commented out; the pins check refuses the
#                        result until flake.lock names the same commit, then passes
#
#   standards-conformance-data
#                        the static parts of standards-core's conformance check that F2
#                        covers (standards_core.testing.conformance): the product builds,
#                        its modules, schemas (app, modules and fleet-entry under the core's
#                        names, by reference to frappe-nix's), built-in profiles, deprecation
#                        table and variable names
#
# Not yet: standards-conformance itself (`python -m standards_core.testing.conformance
# frappe_nix_tools.product:PRODUCT`, with git on PATH as odoo-nix runs it). Its other static
# parts fail on what later stages bring: the manifest names handlers frappe-nix registers
# in F3 (gitignore, pyproject, init-py, package-json, yarn-lock, stylelint,
# release-please-manifest, semgrep-baseline, readme), and repo-policy.required-checks admits
# gates (typecheck, marketplace) that are ci.gates only in F4; its render part syncs each
# fixture, which needs the F3 discovery and template hooks. When F3 lands this check gives
# way to it.
{
  pkgs,
  checks,
  inputs,
  frappeNixTools,
  ...
}:

let
  inherit (pkgs) lib;
  base = inputs.devops-nix.lib;

  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../.github
      ../../flake.lock
      ../../py/frappe_nix_tools/pyproject.toml
    ];
  };

  # frappe-nix-tools on its floor, with its suites as the check phase.
  frappeNixTools312 = pkgs.python312Packages.callPackage ../../lib/standards/package.nix {
    inherit base;
    coreRev = inputs.devops-nix.rev or null;
  };

  # frappe-nix-tools' own interpreter, with the package (and so standards-core) on it.
  product = frappeNixTools.pythonModule.withPackages (_: [ frappeNixTools ]);

  core = pkgs.python3.withPackages (_: [ (base.standards.package { inherit pkgs; }) ]);
in
{
  standards-core-pins = base.standards.pins {
    inherit pkgs src;
    product = "frappe-nix";
    owner = "Avunu";
    input = "devops-nix";
  };

  standards-conformance-data =
    checks.script "standards-conformance-data"
      {
        env.PYTHONDONTWRITEBYTECODE = "1";
      }
      ''
        status=0
        ${product}/bin/python - <<'EOF' >"$out" || status=$?
        import sys

        from standards_core.testing import conformance

        from frappe_nix_tools.product import PRODUCT

        parts = (
            conformance._builds,
            conformance._modules,
            conformance._schemas,
            conformance._profiles,
            conformance._deprecations,
            conformance._env_names,
        )
        problems = [p for part in parts for p in part(PRODUCT)]
        for problem in problems:
            print(problem)
        print(f"frappe-nix: {len(parts)} static parts, {len(problems)} problem(s)")
        sys.exit(1 if problems else 0)
        EOF
        cat "$out"
        exit "$status"
      '';

  standards-unit = checks.script "standards-unit" { } ''
    echo "python314: ${frappeNixTools}"
    echo "python312: ${frappeNixTools312}"
  '';

  standards-bump-base = checks.script "standards-bump-base" { tools = [ pkgs.jq ]; } ''
    refute() {
      if "$@"; then
        echo "refuted, but it succeeded: $*" >&2
        exit 1
      fi
    }
    cp -r --no-preserve=mode ${src} tree
    node='.nodes[.nodes.root.inputs["devops-nix"]].locked.rev'
    old=$(jq -r "$node" tree/flake.lock)
    new=0123456789abcdef0123456789abcdef01234567
    pins() {
      ${core}/bin/python -m standards_core.testing.pins --root tree \
        --owner Avunu --input devops-nix
    }
    live() {
      grep -rhE '^[^#]*Avunu/devops-nix/[^@[:space:]]+@[0-9a-f]{40}' tree/.github
    }
    printf '      # uses: Avunu/devops-nix/.github/actions/x@%s # v0\n' \
      "$old" >>tree/.github/workflows/check.yml
    before=$(live | wc -l)
    ${pkgs.python3}/bin/python -I ${../../lib/standards/bump_base.py} tree "$new" "made up"
    moved=$(live | grep -c "@$new # made up\$")
    url=$(grep -c "@$new#subdirectory=standards" tree/py/frappe_nix_tools/pyproject.toml)
    echo "live pins in .github: $before; moved: $moved and $url standards-core URL"
    [ "$before" -ge 16 ] && [ "$moved" -eq "$before" ] && [ "$url" -eq 1 ]
    refute grep -q "$old" <(live)
    grep -qF "# uses: Avunu/devops-nix/.github/actions/x@$old # v0" \
      tree/.github/workflows/check.yml
    refute pins
    jq --arg new "$new" "$node = \$new" tree/flake.lock >lock
    mv lock tree/flake.lock
    pins
  '';
}
