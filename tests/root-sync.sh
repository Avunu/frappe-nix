#!/usr/bin/env bash
# Checks for `frappe-nix-root-sync` — the shell-entry hook that brings a bench's
# pyproject.toml up to what the current frappe-nix expects and re-locks when
# that changed something. See lib/root-sync.nix.
#
# Usage: root-sync.sh <path-to-frappe-nix-root-sync> <bench-template-pyproject.toml>
#
# uv-independent: a stub `uv` on PATH records where it was called and writes the
# lock a real one would, and the assertions are about when the tool decides to
# call it, and about what is on disk afterwards — above all after a failure,
# since a half-reconciled root is the one state the next evaluation refuses.
set -euo pipefail

TOOL="$1"
TEMPLATE="$2"

ROOT="$(mktemp -d)"
trap 'rm -rf "$ROOT"' EXIT

fails=0
ok() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
no() {
  printf '  \033[31m✗\033[0m %s\n' "$1"
  fails=$((fails + 1))
}
check() { # <description> <command...>
  local desc=$1
  shift
  if "$@" > /dev/null 2>&1; then ok "$desc"; else no "$desc"; fi
}
check_not() { # <description> <command...> — passes when the command fails
  local desc=$1
  shift
  if "$@" > /dev/null 2>&1; then no "$desc"; else ok "$desc"; fi
}
check_eq() { # <description> <expected> <actual>
  if [ "$2" = "$3" ]; then ok "$1"; else no "$1 (expected '$2', got '$3')"; fi
}

# ── a stub uv ──────────────────────────────────────────────────────────────
# UV_CALLS — one line per invocation (the cwd), so "did it re-lock?" is a count
# UV_FAIL  — make the lock fail, as an unsatisfiable requirement would
BIN="$ROOT/bin"
mkdir -p "$BIN"
# Not `#!/usr/bin/env bash`: this also runs as a Nix check, where the sandbox
# has no /usr/bin/env.
printf '#!%s\n' "$(command -v bash)" > "$BIN/uv"
cat >> "$BIN/uv" <<'STUB'
echo "$PWD $*" >> "$UV_CALLS"
if [ "${UV_FAIL:-}" = "1" ]; then
  echo "  × No solution found when resolving dependencies" >&2
  exit 1
fi
printf 'version = 1\n# locked by the stub\n' > uv.lock
exit 0
STUB
chmod +x "$BIN/uv"
export PATH="$BIN:$PATH"
export UV_CALLS="$ROOT/uv-calls"
: > "$UV_CALLS"
uv_calls() { wc -l < "$UV_CALLS" | tr -d ' '; }

# ── fixture: a bench from before frappe-runtime ────────────────────────────
# What frappe-init wrote a bench as, minus everything the runtime later added:
# the dependency, its [tool.uv.sources] entry and its build backend. Everything
# else is deliberately *not* the template's value, so "left alone" is testable.
BENCH="$ROOT/bench"
mkdir -p "$BENCH/apps/frappe"
# A workspace member always has one; this one declares no dev-dependencies yet.
printf '[project]\nname = "frappe"\n' > "$BENCH/apps/frappe/pyproject.toml"
cat > "$BENCH/pyproject.toml" <<'EOF'
[project]
name = "old-bench"
version = "0.1.0"
requires-python = ">=3.12"

# The comment above the dependencies, kept by tomlkit.
dependencies = [
    "frappe-bench>=5.29.0",
    "setuptools",
]

[dependency-groups]
dev = ["ruff>=0.15.0", "mypy", "pre-commit>=4.5.1", "semgrep"]

[tool.uv]
package = false
override-dependencies = ["click>=8.2,<8.3"]

[tool.uv.extra-build-dependencies]
"backcall" = ["setuptools"]

[tool.uv.workspace]
members = ["apps/frappe"]

[tool.uv.sources]
frappe = { workspace = true }

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
EOF
printf 'version = 1\n# the lock from before\n' > "$BENCH/uv.lock"
cp "$BENCH/pyproject.toml" "$ROOT/pyproject.before"
cp "$BENCH/uv.lock" "$ROOT/uv.lock.before"

toml_get() { # <file> <python expression over d>
  python3 -c "import sys, tomllib; d = tomllib.load(open(sys.argv[1], 'rb')); print($2)" "$1"
}
# A fixed, old mtime, so "was it rewritten?" does not depend on the filesystem's
# timestamp resolution or on how fast the run was.
EPOCH=946684800
stamp() { touch -d "@$EPOCH" "$1"; }
mtime() { stat -c %Y "$1"; }
has_dep() { # <file> <name>
  toml_get "$1" "any(x.split('[')[0].split('>')[0].split('=')[0].strip() == '$2' for x in d['project']['dependencies'])" | grep -qx True
}

echo "── the template parses as it is ──"
check "the bench template is valid TOML unrendered (ensure-root reads it that way)" \
  python3 -c "import sys, tomllib; tomllib.load(open(sys.argv[1], 'rb'))" "$TEMPLATE"
check_eq "…and its override-dependencies token is a string, so the file stays parseable" \
  "@OVERRIDES@" "$(toml_get "$TEMPLATE" "d['tool']['uv']['override-dependencies']")"

echo "── a bench that predates the runtime ──"
out="$("$TOOL" "$BENCH" 2>&1)" && rc=0 || rc=$?
check_eq "exits 0" 0 "$rc"
check "frappe-runtime is now a dependency" has_dep "$BENCH/pyproject.toml" frappe-runtime
check_eq "…with the template's git source" runtime \
  "$(toml_get "$BENCH/pyproject.toml" "d['tool']['uv']['sources']['frappe-runtime']['subdirectory']")"
check_eq "…and its build backend named for uv" "['hatchling']" \
  "$(toml_get "$BENCH/pyproject.toml" "d['tool']['uv']['extra-build-dependencies']['frappe-runtime']")"
check_eq "the lock was regenerated, once" 1 "$(uv_calls)"
check_eq "…from the bench root, refreshing frappe-runtime's pin" "$BENCH lock --upgrade-package frappe-runtime" "$(cat "$UV_CALLS")"
check "…and is the new lock" grep -q 'locked by the stub' "$BENCH/uv.lock"
check "it says the shell was built from the old lock" grep -q 're-enter the shell' <<< "$out"
check "it lists what it added" grep -q '+ \[project\].dependencies += frappe-runtime' <<< "$out"
check_eq "pypika-stubs' corrected metadata is added (its pypika cap gone)" "[['pypika']]" \
  "$(toml_get "$BENCH/pyproject.toml" "[e['requires-dist'] for e in d['tool']['uv']['dependency-metadata'] if e['name'] == 'pypika-stubs']")"

echo "── nothing already correct is touched ──"
check_eq "[project].name kept" old-bench "$(toml_get "$BENCH/pyproject.toml" "d['project']['name']")"
check_eq "requires-python kept" ">=3.12" "$(toml_get "$BENCH/pyproject.toml" "d['project']['requires-python']")"
check_eq "the bench's own override-dependencies kept" "['click>=8.2,<8.3']" \
  "$(toml_get "$BENCH/pyproject.toml" "d['tool']['uv']['override-dependencies']")"
check_eq "the bench's own dev group kept, ruff, pre-commit and semgrep included" \
  "['ruff>=0.15.0', 'mypy', 'pre-commit>=4.5.1', 'semgrep']" \
  "$(toml_get "$BENCH/pyproject.toml" "d['dependency-groups']['dev']")"
check_eq "the app source kept" True \
  "$(toml_get "$BENCH/pyproject.toml" "d['tool']['uv']['sources']['frappe']['workspace']")"
check "the comment in the file survived (tomlkit, not a rewrite)" \
  grep -q 'The comment above the dependencies' "$BENCH/pyproject.toml"
check_eq "existing extra-build-dependencies kept" "['setuptools']" \
  "$(toml_get "$BENCH/pyproject.toml" "d['tool']['uv']['extra-build-dependencies']['backcall']")"

echo "── a second run is a no-op ──"
cp "$BENCH/pyproject.toml" "$ROOT/pyproject.synced"
stamp "$BENCH/pyproject.toml"
out="$("$TOOL" "$BENCH" 2>&1)" && rc=0 || rc=$?
check_eq "exits 0" 0 "$rc"
check_eq "says nothing" "" "$out"
check "pyproject.toml byte-identical" cmp -s "$BENCH/pyproject.toml" "$ROOT/pyproject.synced"
check_eq "…and not even rewritten (mtime kept)" "$EPOCH" "$(mtime "$BENCH/pyproject.toml")"
check_eq "uv not called again" 1 "$(uv_calls)"

echo "── an app's [tool.bench.dev-dependencies] become the bench-dev group ──"
# What `bench setup requirements --dev` installs, frappe's shape: a table of
# name = "specifier". apps/frappe declared none above, so no group yet.
printf '[project]\nname = "frappe"\n\n[tool.bench.dev-dependencies]\nfreezegun = "~=1.5.5"\nFaker = "18.10.1"\n' \
  > "$BENCH/apps/frappe/pyproject.toml"
: > "$UV_CALLS"
out="$("$TOOL" "$BENCH" 2>&1)" && rc=0 || rc=$?
check_eq "exits 0" 0 "$rc"
check_eq "the group holds them, read as bench reads them (a bare version is ==)" \
  "['faker==18.10.1', 'freezegun~=1.5.5']" \
  "$(toml_get "$BENCH/pyproject.toml" "d['dependency-groups']['bench-dev']")"
check_eq "the bench's own dev group is still untouched" \
  "['ruff>=0.15.0', 'mypy', 'pre-commit>=4.5.1', 'semgrep']" \
  "$(toml_get "$BENCH/pyproject.toml" "d['dependency-groups']['dev']")"
check_eq "the lock was regenerated, once" 1 "$(uv_calls)"
check "it lists the group" grep -q 'bench-dev = faker==18.10.1, freezegun~=1.5.5' <<< "$out"
: > "$UV_CALLS"
out="$("$TOOL" "$BENCH" 2>&1)" && rc=0 || rc=$?
check_eq "a second run says nothing" "" "$out"
check_eq "…and does not re-lock" 0 "$(uv_calls)"
# A submodule not checked out: its directory is there, its pyproject.toml is
# not. What it declares is unknown, so the group is left, and it says so.
mv "$BENCH/apps/frappe/pyproject.toml" "$ROOT/frappe-pyproject.toml"
cp "$BENCH/pyproject.toml" "$ROOT/pyproject.with-group"
: > "$UV_CALLS"
out="$("$TOOL" "$BENCH" 2>&1)" && rc=0 || rc=$?
check_eq "a member with no pyproject.toml: exits 0" 0 "$rc"
check "…leaves the group as it was" cmp -s "$BENCH/pyproject.toml" "$ROOT/pyproject.with-group"
check_eq "…does not re-lock" 0 "$(uv_calls)"
check "…and says why" grep -q 'apps/frappe has no readable pyproject.toml.*bench-dev left as it was' <<< "$out"
printf '[project]\nname = "frappe"\n' > "$BENCH/apps/frappe/pyproject.toml"
check "the app dropping its table" "$TOOL" "$BENCH"
check_eq "…takes the group with it" False \
  "$(toml_get "$BENCH/pyproject.toml" "'bench-dev' in d['dependency-groups']")"

echo "── a root with no dev group gets the template's ──"
NODEV="$ROOT/nodev"
mkdir -p "$NODEV"
grep -v '^dev = ' "$ROOT/pyproject.before" > "$NODEV/pyproject.toml"
check "runs" "$TOOL" "$NODEV"
check_eq "…and its dev group is the template's" \
  "$(toml_get "$TEMPLATE" "d['dependency-groups']['dev']")" \
  "$(toml_get "$NODEV/pyproject.toml" "d['dependency-groups']['dev']")"
check_eq "the template's dev group has coverage, unittest-xml-reporting, ruff, pre-commit and semgrep" "True" \
  "$(toml_get "$TEMPLATE" "{x.split('>')[0] for x in d['dependency-groups']['dev']} >= {'coverage', 'unittest-xml-reporting', 'ruff', 'pre-commit', 'semgrep'}")"

echo "── a bench that points frappe-runtime somewhere else keeps its entry ──"
FORK="$ROOT/fork"
mkdir -p "$FORK"
# The fork's entry goes into [tool.uv.sources], next to the app's.
sed 's|^frappe = { workspace = true }$|&\nfrappe-runtime = { git = "https://example.com/me/frappe-nix", subdirectory = "runtime" }|' \
  "$ROOT/pyproject.before" > "$FORK/pyproject.toml"
check_eq "fixture: the fork's source is where it should be" "https://example.com/me/frappe-nix" \
  "$(toml_get "$FORK/pyproject.toml" "d['tool']['uv']['sources']['frappe-runtime']['git']")"
: > "$UV_CALLS"
check "runs" "$TOOL" "$FORK"
check "the dependency is added" has_dep "$FORK/pyproject.toml" frappe-runtime
check_eq "the bench's own source wins over the template's" "https://example.com/me/frappe-nix" \
  "$(toml_get "$FORK/pyproject.toml" "d['tool']['uv']['sources']['frappe-runtime']['git']")"

echo "── a bench with its own metadata for a package keeps it ──"
OWNMETA="$ROOT/ownmeta"
mkdir -p "$OWNMETA"
{
  cat "$ROOT/pyproject.before"
  printf '\n[[tool.uv.dependency-metadata]]\nname = "pypika_stubs"\nversion = "0.48.0a1"\nrequires-dist = ["pypika>=0.48"]\n'
  printf '\n[[tool.uv.dependency-metadata]]\nname = "other"\nrequires-dist = []\n'
} > "$OWNMETA/pyproject.toml"
check "runs" "$TOOL" "$OWNMETA"
check_eq "its entry wins over the template's (by normalized name), and its others stay" \
  "[('pypika_stubs', ['pypika>=0.48']), ('other', [])]" \
  "$(toml_get "$OWNMETA/pyproject.toml" "[(e['name'], e['requires-dist']) for e in d['tool']['uv']['dependency-metadata']]")"

echo "── a bench whose frappe-bench has no floor gets it, and re-locks ──"
# With no lower bound, a conflict between frappe-bench's pins and an app's does
# not fail the lock: uv settles on frappe-bench 4.1.2, whose bench dies at import.
FLOOR="$ROOT/floor"
mkdir -p "$FLOOR/apps/frappe"
cp "$BENCH/apps/frappe/pyproject.toml" "$FLOOR/apps/frappe/pyproject.toml"
sed 's|"frappe-bench>=5.29.0",|"frappe-bench",|' "$BENCH/pyproject.toml" > "$FLOOR/pyproject.toml"
cp "$BENCH/uv.lock" "$FLOOR/uv.lock"
cp "$FLOOR/pyproject.toml" "$ROOT/pyproject.floorless"
check "fixture: synced but for a frappe-bench with no floor" grep -q '"frappe-bench",' "$FLOOR/pyproject.toml"
: > "$UV_CALLS"
out="$("$TOOL" "$FLOOR" 2>&1)" && rc=0 || rc=$?
check_eq "exits 0" 0 "$rc"
check_eq "frappe-bench has the floor, in place of the bare name" "['frappe-bench>=5.29.0']" \
  "$(toml_get "$FLOOR/pyproject.toml" "[x for x in d['project']['dependencies'] if x.startswith('frappe-bench')]")"
check "it says so" grep -q 'frappe-bench -> frappe-bench>=5.29.0' <<< "$out"
check_eq "the lock was regenerated, once" 1 "$(uv_calls)"
# The case it is for: the floor makes the lock fail, and the shell keeps opening.
cp "$ROOT/pyproject.floorless" "$FLOOR/pyproject.toml"
stamp "$FLOOR/pyproject.toml"
out="$(UV_FAIL=1 "$TOOL" "$FLOOR" 2>&1)" && rc=0 || rc=$?
check_eq "when the floor cannot lock, it exits non-zero" 1 "$rc"
check "…puts pyproject.toml back as it was" cmp -s "$FLOOR/pyproject.toml" "$ROOT/pyproject.floorless"
check_eq "…mtime included" "$EPOCH" "$(mtime "$FLOOR/pyproject.toml")"
check "…and passes uv's diagnosis through, naming the conflict to override" grep -q 'No solution found' <<< "$out"

echo "── a failed lock restores both files ──"
FAIL="$ROOT/fail"
mkdir -p "$FAIL"
cp "$ROOT/pyproject.before" "$FAIL/pyproject.toml"
cp "$ROOT/uv.lock.before" "$FAIL/uv.lock"
stamp "$FAIL/pyproject.toml"
stamp "$FAIL/uv.lock"
: > "$UV_CALLS"
out="$(UV_FAIL=1 "$TOOL" "$FAIL" 2>&1)" && rc=0 || rc=$?
check_eq "exits non-zero" 1 "$rc"
check_eq "uv was tried" 1 "$(uv_calls)"
check "pyproject.toml is byte-identical to before" cmp -s "$FAIL/pyproject.toml" "$ROOT/pyproject.before"
check_eq "…with its mtime, so git and mtime stamps see no change" "$EPOCH" "$(mtime "$FAIL/pyproject.toml")"
check "uv.lock is byte-identical to before" cmp -s "$FAIL/uv.lock" "$ROOT/uv.lock.before"
check_eq "…with its mtime" "$EPOCH" "$(mtime "$FAIL/uv.lock")"
check "it says the files were restored" grep -q 'restored' <<< "$out"
check "…and how to do it by hand" grep -q "'uv lock'" <<< "$out"
check "…and how to settle two apps' bench-dev pins, which a hand edit there cannot" \
  grep -q 'pin the package in \[dependency-groups\].dev' <<< "$out"
check "uv's own diagnosis is passed through" grep -q 'No solution found' <<< "$out"

echo "── a failed lock on a bench with no lock yet leaves none behind ──"
NOLOCK="$ROOT/nolock"
mkdir -p "$NOLOCK"
cp "$ROOT/pyproject.before" "$NOLOCK/pyproject.toml"
check_not "exits non-zero" env UV_FAIL=1 "$TOOL" "$NOLOCK"
check "pyproject.toml restored" cmp -s "$NOLOCK/pyproject.toml" "$ROOT/pyproject.before"
check "no uv.lock was left behind" test ! -e "$NOLOCK/uv.lock"

echo "── no uv on PATH ──"
NOUV="$ROOT/nouv"
mkdir -p "$NOUV"
cp "$ROOT/pyproject.before" "$NOUV/pyproject.toml"
out="$(PATH="${PATH#"$BIN":}" "$TOOL" "$NOUV" 2>&1)" && rc=0 || rc=$?
check_eq "exits non-zero" 1 "$rc"
check "pyproject.toml restored" cmp -s "$NOUV/pyproject.toml" "$ROOT/pyproject.before"
check "it names uv" grep -q 'uv is not on PATH' <<< "$out"

echo "── a pyproject.toml that does not parse ──"
BAD="$ROOT/bad"
mkdir -p "$BAD"
printf '[project\nname = "broken"\n' > "$BAD/pyproject.toml"
cp "$BAD/pyproject.toml" "$ROOT/pyproject.bad"
: > "$UV_CALLS"
check_not "exits non-zero" "$TOOL" "$BAD"
check "the file is untouched" cmp -s "$BAD/pyproject.toml" "$ROOT/pyproject.bad"
check_eq "uv not called" 0 "$(uv_calls)"

echo "── a root with no [project].name is not this hook's to invent ──"
NONAME="$ROOT/noname"
mkdir -p "$NONAME"
printf '[project]\nrequires-python = ">=3.12"\ndependencies = []\n' > "$NONAME/pyproject.toml"
cp "$NONAME/pyproject.toml" "$ROOT/pyproject.noname"
out="$("$TOOL" "$NONAME" 2>&1)" && rc=0 || rc=$?
check_eq "exits non-zero" 1 "$rc"
check "it says which key and which flag" grep -q 'no \[project\].name; pass --name' <<< "$out"
check "the file is untouched" cmp -s "$NONAME/pyproject.toml" "$ROOT/pyproject.noname"

echo "── usage ──"
check_not "no argument" "$TOOL"
check_not "a directory with no pyproject.toml" "$TOOL" "$ROOT/bin"

echo ""
if [ "$fails" -eq 0 ]; then
  echo "All root-sync checks passed."
else
  echo "$fails check(s) failed."
  exit 1
fi
