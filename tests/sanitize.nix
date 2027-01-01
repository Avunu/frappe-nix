# `bench sanitize` (lib/sanitize) against a real MariaDB: a small site with
# Frappe's own tables, sanitized, and searched for the people who were in it.
# And `frappe-sanitize-copy` (lib.sanitizeCopy) on the same site, from a bench package that is
# no more than what it reads of one.
{ pkgs, checks }:
let
  python = pkgs.python3.withPackages (ps: [ ps.mysqlclient ]);
  bench = pkgs.runCommand "bench" { passthru.pythonEnv = python; } ''
    mkdir -p $out/bench/apps/club/club
    echo 'clear = ["Club Member.shoe_size"]' > $out/bench/apps/club/club/sanitize.toml
  '';
  copy = import ../lib/sanitize/copy.nix {
    inherit pkgs;
    package = bench;
  };
in
{
  sanitize =
    checks.script "sanitize"
      {
        tools = [
          pkgs.coreutils
          pkgs.mariadb
          python
        ];
      }
      ''
        mariadb-install-db --no-defaults --datadir="$PWD/data" \
          --auth-root-authentication-method=normal > install.log 2>&1 || { cat install.log >&2; exit 1; }
        mariadbd --no-defaults --datadir="$PWD/data" --socket="$PWD/s.sock" --skip-networking \
          --pid-file="$PWD/pid" > server.log 2>&1 &
        server=$!
        trap 'kill "$server"; wait "$server" || true' EXIT
        for _ in $(seq 1 120); do
          mariadb-admin --no-defaults -uroot -S "$PWD/s.sock" ping > /dev/null 2>&1 && break
          kill -0 "$server" || { cat server.log >&2; exit 1; }
          sleep 0.5
        done
        python -I ${./test_sanitize.py} ${../lib/sanitize} "$PWD/s.sock" ${pkgs.lib.getExe copy} 2>&1 | tee "$out"
      '';
}
