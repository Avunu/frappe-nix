#!/usr/bin/env bash
# `bench pull` from sign-in to restore (tests/bench-pull.nix, which sets PULL,
# UNSET, UNGUARDED, SERVER, RCLONE, AGE and STUB).
set -euo pipefail

WORK="$(mktemp -d)"
cd "$WORK"

# ── the service, with two copies, and who may have them ──────────────────
age-keygen -pq -o identity 2>/dev/null
put() { # <project> <stamp> <suffix> <file>
  mkdir -p "store/$1"
  age -r "$(age-keygen -y identity)" \
    -o "store/$1/$2.$(stat -c %s "$4").$(sha256sum "$4" | cut -d' ' -f1).$3.age" "$4"
}
echo 'the day before' | gzip >old
echo 'the newest' | gzip >new
put acme 20261229-072416 sql.gz old
put acme 20261230-072416 sql.gz new
echo dev-acme >groups
echo secret >client-secret
cat >server.json <<EOF
{"listen_port": 8480, "url": "http://127.0.0.1:8480", "issuer": "http://127.0.0.1:8481",
 "client_id": "dev-data", "client_secret_file": "$WORK/client-secret", "identity_file": "$WORK/identity",
 "source": "$WORK/store", "s3": null, "rclone": "$RCLONE", "age": "$AGE",
 "projects": {"acme": {"groups": ["dev-acme"]}}}
EOF
python3 -I "$STUB" serve 8481 groups >provider.log 2>&1 &
provider=$!
"$SERVER" server.json >server.log 2>&1 &
server=$!
trap 'kill $provider $server 2>/dev/null || true' EXIT
for _ in $(seq 100); do
  grep -q ready server.log && break
  sleep 0.1
done
BROWSER="$(command -v python3) -I $STUB browse %s"
export BROWSER

# ── the bench ────────────────────────────────────────────────────────────
mkdir -p bin bench/sites
printf 'frappe\n' >bench/sites/apps.txt
{
  echo "#!$(command -v bash)"
  cat <<'STUB_BENCH'
printf '%s\n' "$*" >>"$BENCH_LOG"
case " $* " in
  *" list-apps "*) echo '{"erp.example.com": ["frappe"]}' ;;
  *" restore "*) gzip -dc "$4" >"$BENCH_LOG.restored" ;;
esac
STUB_BENCH
} >bin/bench
{
  echo "#!$(command -v bash)"
  echo 'exec bench migrate'
} >bin/bench-migrate
chmod +x bin/*
export PATH="$WORK/bin:$PATH" BENCH_LOG="$WORK/bench.log"
export FRAPPE_BENCH_ROOT="$WORK/bench" FRAPPE_SITE=erp.example.com DEVENV_STATE="$WORK/state"

die() {
  echo "FAIL $1" >&2
  cat run.log bench.log server.log >&2
  exit 1
}
pull() { # <what> <command...>: succeeds
  local what="$1"
  shift
  rm -f bench.log bench.log.restored
  : >bench.log
  "$@" >run.log 2>&1 || die "$what"
  echo "ok   $what"
}
refused() { # <what> <said> <command...>: fails, says so, and leaves the bench alone
  local what="$1" said="$2"
  shift 2
  : >bench.log
  if "$@" >run.log 2>&1; then die "$what: it went on"; fi
  grep -qF -- "$said" run.log || die "$what: it did not say '$said'"
  [ ! -s bench.log ] || die "$what: it reached the bench"
  echo "ok   $what"
}

# ── refused before anybody signs in ──────────────────────────────────────
refused "no service is named" frappe-nix.devData.url "$UNSET"
refused "the guard rails are off" "FRAPPE_NIX_RESTORE_ALLOW_UNGUARDED=1 bench pull" "$UNGUARDED"
refused "there is no site" "FRAPPE_SITE is unset" env FRAPPE_SITE= "$PULL"
! grep -q login provider.log server.log || die "somebody had to sign in for that"

# ── the copies ───────────────────────────────────────────────────────────
pull "--list, with the guard rails off too" "$UNGUARDED" --list
grep -q '^20261230-072416' run.log || die "the newest is not listed"
[ ! -s bench.log ] || die "--list reached the bench"

# ── what is refused leaves no site behind ────────────────────────────────
echo staff >groups
refused "a user in another group" "none of the groups" "$PULL"
echo dev-acme >groups
refused "a date there is no copy of" "no copy matches 2001" "$PULL" --at 2001
echo 'a PostgreSQL dump' >other
put acme 20261231-072416 dump other
refused "a copy of something else" "is not a Frappe database" "$PULL"
rm store/acme/20261231-*
[ ! -e bench/sites/erp.example.com ] || die "a refused pull made a site"

# ── a fresh clone ────────────────────────────────────────────────────────
pull "the newest, into a site that did not exist" "$PULL"
[ "$(cat bench.log.restored)" = 'the newest' ] || die "it is not the newest"
grep -q -- '--site erp.example.com restore .*--force' bench.log || die "not restored over what was there"
grep -q 'disable-scheduler' bench.log || die "the scheduler was left on"
grep -q 'tabEmail Account' bench.log || die "mail was left on"
[ "$(tail -n 1 bench.log)" = migrate ] || die "not migrated last"
grep -q "password 'admin'" run.log || die "the password was not said"
[ "$(jq -r 'keys | join(",")' bench/sites/erp.example.com/site_config.json)" = db_name,db_password,db_type ] ||
  die "the site's config holds more than a new site's"
[ "$(stat -c %a state/frappe-nix/restore/dev-data-acme)" = 700 ] || die "others can read the download"

# ── and a site that is there ─────────────────────────────────────────────
refused "--no-force" "--no-force refuses" "$PULL" --no-force
pull "an earlier one, not migrated" "$PULL" --at 2026-12-29 --no-migrate
[ "$(cat bench.log.restored)" = 'the day before' ] || die "it is not the day before's"
! grep -q migrate bench.log || die "--no-migrate migrated"
pull "the same again" "$PULL" --at 2026-12-29
grep -q cached run.log || die "downloaded twice"
