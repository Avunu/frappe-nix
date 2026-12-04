# The manifest hash in a node lock's stamp (nix/node-locks/<target>/source.json,
# "package.json"): sha256 of the fields yarn resolves a lock from, as canonical
# JSON (attribute names sorted, no whitespace). A version, a name or a script
# bump installs nothing, so it moves no lock and no stamp.
#
# py/frappe_nix_tools/frappe_nix_tools/deps/node_locks.py writes the same value
# (manifest_hash); tests/node-stamp.nix holds the two to each other. Change the
# list only together with RESOLUTION_FIELDS there: every stamp that a manifest
# with a new field in it would write is stale to the other side.
{ }:

let
  fields = [
    "bundleDependencies"
    "bundledDependencies"
    "dependencies"
    "devDependencies"
    "optionalDependencies"
    "overrides"
    "packageManager"
    "peerDependencies"
    "resolutions"
    "workspaces"
  ];
  only = builtins.listToAttrs (
    map (name: {
      inherit name;
      value = null;
    }) fields
  );

  # The value for a parsed package.json.
  ofManifest =
    manifest: builtins.hashString "sha256" (builtins.toJSON (builtins.intersectAttrs only manifest));

  # The value for the package.json at PATH.
  ofFile = path: ofManifest (builtins.fromJSON (builtins.readFile path));
in
{
  inherit fields ofManifest ofFile;
}
