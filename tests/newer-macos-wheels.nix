# Which file a locked package is installed from on a Mac (lib/python.nix,
# newerMacosWheels): a wheel for a newer macOS than nixpkgs' SDK where the lock
# has no wheel the SDK takes, rather than the sdist; anything the SDK takes, or
# anything off a Mac, as uv2nix chose it. Over tests/fixtures/newer-macos-wheels.
#
# Pure evaluation, against an aarch64-darwin package set whatever the system
# this runs on: the answers are computed here, and the derivation only compares
# them with what was expected.
{
  pkgs,
  checks,
  python-devops-nix,
  inputs,
}:

let
  inherit (pkgs) lib;

  setFor =
    system: newerMacosWheels:
    let
      sysPkgs = import inputs.nixpkgs { inherit system; };
    in
    (import ../lib/python.nix {
      pkgs = sysPkgs;
      inherit lib python-devops-nix newerMacosWheels;
      python = sysPkgs.python314;
      workspaceRoot = ./fixtures/newer-macos-wheels;
      name = "newer-macos-wheels";
      inherit (inputs) pyproject-nix pyproject-build-systems uv2nix;
    }).pythonSet;

  # The file a package's src fetches, by its name.
  fileOf = set: name: baseNameOf (builtins.head set.${name}.src.urls);

  mac = setFor "aarch64-darwin" true;
  macOff = setFor "aarch64-darwin" false;
  linux = setFor "x86_64-linux" true;

  cases = [
    {
      what = "a Mac, only a macOS 15 wheel: that wheel, not the sdist";
      got = fileOf mac "late-mac";
      want = "late_mac-1.0-cp314-cp314-macosx_15_0_arm64.whl";
    }
    {
      what = "a Mac, a wheel the SDK takes: as uv2nix chose it";
      got = fileOf mac "early-mac";
      want = "early_mac-1.0-cp314-cp314-macosx_11_0_arm64.whl";
    }
    {
      what = "a Mac, no macOS wheel at all: the sdist";
      got = fileOf mac "no-mac";
      want = "no_mac-1.0.tar.gz";
    }
    {
      what = "a Mac with newerMacosWheels = false: the sdist";
      got = fileOf macOff "late-mac";
      want = "late_mac-1.0.tar.gz";
    }
    {
      what = "Linux: untouched";
      got = fileOf linux "late-mac";
      want = "late_mac-1.0-cp314-cp314-manylinux_2_28_x86_64.whl";
    }
  ];
in
{
  newer-macos-wheels = checks.script "newer-macos-wheels" { } ''
    fails=0
    ${lib.concatMapStrings (c: ''
      if [ ${lib.escapeShellArg c.got} = ${lib.escapeShellArg c.want} ]; then
        echo "ok   ${c.what}"
      else
        echo "FAIL ${c.what}: ${c.got}, want ${c.want}"
        fails=$((fails + 1))
      fi
    '') cases}
    [ "$fails" = 0 ]
  '';
}
