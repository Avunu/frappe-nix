# Checks for lib/node-stamp.nix, the manifest hash in a node lock's stamp. Pure
# evaluation over the one package.json text that tests/test_deps.py also hashes
# (STAMP_FIXTURE, GOLDEN), and over the field list itself: the Python side's
# RESOLUTION_FIELDS must name the same fields, or the two hash different things.
{
  pkgs,
  checks,
}:

let
  inherit (pkgs) lib;
  stamp = import ../lib/node-stamp.nix { };

  # Escapes, a non-ASCII character and a nested object, in fields that count.
  fixture = ''
    {"name":"stamp-fixture","version":"16.5.1","description":"not part of the stamp","scripts":{"build":"vite build"},"dependencies":{"left-pad":"^1.3.0","odd":"a/b \"q\" \\ é"},"devDependencies":{"esbuild":"~0.19.2"},"optionalDependencies":{},"resolutions":{"react":"18.2.0"},"workspaces":{"packages":["packages/*"]},"packageManager":"yarn@1.22.22"}
  '';
  manifest = builtins.fromJSON fixture;
  golden = "d39a26c9aa46ac4c7f068e6a9d6628a0bdfad6b20e451368b214e17df0cce698";
  emptyObject = builtins.hashString "sha256" "{}";

  # "same" when the manifest hashes as the golden value does, else "moved".
  verdict = changed: if stamp.ofManifest changed == golden then "same" else "moved";

  # The quoted names in the Python side's RESOLUTION_FIELDS tuple, read from its source.
  pySource = builtins.readFile ../py/frappe_nix_tools/frappe_nix_tools/deps/node_locks.py;
  pyTuple = builtins.elemAt (builtins.split "RESOLUTION_FIELDS = \\(" pySource) 2;
  pyBody = builtins.head (builtins.split "\\)" pyTuple);
  pyFields = map builtins.head (
    builtins.filter builtins.isList (builtins.split ''"([A-Za-z]+)"'' pyBody)
  );

  sh = lib.escapeShellArg;
in
{
  node-stamp = checks.script "node-stamp" { } ''
    fails=0
    ok()  { printf '  \033[32m✓\033[0m %s\n' "$1"; }
    no()  { printf '  \033[31m✗\033[0m %s\n' "$1"; fails=$((fails + 1)); }
    eq()  { if [ "$2" = "$3" ]; then ok "$1"; else no "$1"$'\n'"      expected: $2"$'\n'"      got:      $3"; fi; }

    echo "── the value the Python side writes ───────────────────────────"
    eq "the manifest hash of the fixture is the golden value" ${sh golden} ${sh (stamp.ofManifest manifest)}
    eq "the same from the file, read back" ${sh golden} ${sh (stamp.ofFile ./fixtures/node-stamp/package.json)}
    eq "a manifest with no resolution fields hashes the empty object" ${sh emptyObject} ${
      sh (stamp.ofManifest { name = "x"; })
    }

    echo "── what moves it ─────────────────────────────────────────────"
    eq "a version, name, description or script bump moves nothing" ${sh "same"} ${
      sh (
        verdict (
          manifest
          // {
            version = "16.5.2";
            name = "renamed";
            description = "other";
            scripts = { };
          }
        )
      )
    }
    eq "a resolution field moves it" ${sh "moved"} ${
      sh (
        verdict (
          manifest
          // {
            resolutions = {
              react = "18.3.0";
            };
          }
        )
      )
    }
    eq "so does a dependency" ${sh "moved"} ${
      sh (
        verdict (
          manifest
          // {
            dependencies = {
              left-pad = "^1.3.1";
            };
          }
        )
      )
    }

    echo "── the field list ────────────────────────────────────────────"
    eq "the fields are the Python side's RESOLUTION_FIELDS, in order" ${sh "same"} ${
      sh (if pyFields == stamp.fields then "same" else "different")
    }
    eq "and sorted, as both sides keep them" ${sh "same"} ${
      sh (if stamp.fields == lib.sort lib.lessThan stamp.fields then "same" else "different")
    }

    if [ "$fails" -gt 0 ]; then echo "$fails check(s) failed"; exit 1; fi
    echo "all node-stamp checks passed" | tee "$out"
  '';
}
