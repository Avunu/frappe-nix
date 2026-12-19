# The move onto nix-devops's standards-core, stages F1 to F3 (nix-devops docs/proposals,
# "frappe-nix and frappe-standards-profile on standards-core"; the same checks as
# odoo-nix's), offline:
#
#   standards-core-pins  the three pins of the core name one commit (nix-devops
#                        standards/DESIGN.md §10.3): flake.lock's nix-devops rev,
#                        py/frappe_nix_tools/pyproject.toml's standards-core URL and
#                        every Avunu/nix-devops/…@sha in .github/**. check.yml's
#                        standards-core-pins job adds that the commit is on nix-devops's
#                        main or a v* tag (network). `nix run .#bump-base` moves all
#                        three.
#   standards-unit       frappe-nix-tools' unittest suites (test_product.py among them:
#                        the product builds under the core's contract, with the values
#                        the engine uses today) on python314, the package's own
#                        interpreter, and on python312, its requires-python floor
#   standards-bump-base  `nix run .#bump-base`'s rewrite (lib/standards/bump_base.py) over
#                        a copy of .github/**, py/frappe_nix_tools/pyproject.toml and
#                        flake.lock: a made-up commit replaces every live pin (each
#                        uncommented `Avunu/nix-devops/…@<sha>` and the standards-core
#                        URL) and nothing commented out; the pins check refuses the
#                        result until flake.lock names the same commit, then passes
#
#   standards-conformance
#                        frappe-nix-tools against standards-core's contract (nix-devops
#                        standards/DESIGN.md §11.4): the static part (the product, its
#                        modules, schemas, profiles, manifest and handlers, deprecations,
#                        variable names, repo-policy's required checks against ci.gates)
#                        and the render part (each of product.fixtures synced offline under
#                        each built-in profile, then again: the second sync changes nothing
#                        and `sync --check` passes), as odoo-nix runs it: with git on PATH
#                        and a home for the throwaway checkouts.
{
  pkgs,
  checks,
  inputs,
  frappeNixTools,
  ...
}:

let
  inherit (pkgs) lib;
  base = inputs.nix-devops.lib;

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
    coreRev = inputs.nix-devops.rev or null;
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
    input = "nix-devops";
  };

  standards-conformance =
    checks.script "standards-conformance"
      {
        tools = [ pkgs.git ];
      }
      ''
        export HOME="$TMPDIR" PYTHONDONTWRITEBYTECODE=1
        ${product}/bin/python -m standards_core.testing.conformance frappe_nix_tools.product:PRODUCT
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
    node='.nodes[.nodes.root.inputs["nix-devops"]].locked.rev'
    old=$(jq -r "$node" tree/flake.lock)
    new=0123456789abcdef0123456789abcdef01234567
    pins() {
      ${core}/bin/python -m standards_core.testing.pins --root tree \
        --owner Avunu --input nix-devops
    }
    live() {
      grep -rhE '^[^#]*Avunu/nix-devops/[^@[:space:]]+@[0-9a-f]{40}' tree/.github
    }
    printf '      # uses: Avunu/nix-devops/.github/actions/x@%s # v0\n' \
      "$old" >>tree/.github/workflows/check.yml
    before=$(live | wc -l)
    ${pkgs.python3}/bin/python -I ${../../lib/standards/bump_base.py} tree "$new" "made up"
    moved=$(live | grep -c "@$new # made up\$")
    url=$(grep -c "@$new#subdirectory=standards" tree/py/frappe_nix_tools/pyproject.toml)
    echo "live pins in .github: $before; moved: $moved and $url standards-core URL"
    [ "$before" -ge 16 ] && [ "$moved" -eq "$before" ] && [ "$url" -eq 1 ]
    refute grep -q "$old" <(live)
    grep -qF "# uses: Avunu/nix-devops/.github/actions/x@$old # v0" \
      tree/.github/workflows/check.yml
    refute pins
    jq --arg new "$new" "$node = \$new" tree/flake.lock >lock
    mv lock tree/flake.lock
    pins
  '';
}
