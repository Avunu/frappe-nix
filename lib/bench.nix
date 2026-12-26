# Bench infrastructure: app discovery, node_modules, benchRoot, and builtBench.
#
# benchRoot  — unbuilt /bench tree for dev shells and as a build input. Also
#              where sites/apps.txt and sites/apps.json are generated: the
#              registry is an output of the package, never a copy of what the
#              bench happens to have committed. And where each app's (and each
#              nested frontend's) node_modules, built from its yarn.lock, are
#              linked in.
# builtBench — benchRoot + compiled assets (`bench build`), the deployable
#              artifact. Exposes passthru.{pythonEnv,python,nodejs,appsPath,
#              appNames,registeredApps} so the NixOS module can discover
#              interpreters and the registered apps from the package.

{
  pkgs,
  lib,
  prodPythonEnv,
  workspaceRoot,
  nodejs,
  # nix-devops's lib: lib.node, the JavaScript targets both products
  # share (its docs/conventions.md, JavaScript) — the yarn.lock reader, and
  # the whole install for an app whose lockfile is pnpm's.
  base,
  # pnpm2nix-nzbr's source (frappe-nix's `pnpm2nix` input): what lib.node
  # reads a pnpm-lock.yaml with. Only a pnpm app needs it.
  pnpm2nix ? null,
  # The interpreter prodPythonEnv is built on, as passthru.python: the NixOS
  # module runs its migrate flow (nix-devops's, stdlib only) on it, so
  # the flow adds no second interpreter to the closure.
  python ? null,
  # "app/subdir" keys of nested frontends to leave out entirely: no lock, no
  # node_modules, and the parent app's build/postinstall scripts that drive the
  # subdir are dropped from its package.json (see dropNestedFrontendScripts).
  nodeNestedFrontendExcludes ? [ ],
  # Per target key (an app name, or "app/subdir"): extra attributes for the
  # stdenv derivation that runs that target's `yarn install --offline` —
  # postPatch, nativeBuildInputs, preInstall, or a yarnOfflineCache of your
  # own. The install flags are yarnConfigHook's and not among them.
  nodeOverrides ? { },
  # Per target key: top-level node_modules entries that are linked into the
  # bench tree as real directories (of links to the store entry's children)
  # rather than as one link each. For a build script that tests an entry with
  # lstat and reinstalls when it is a symlink; merged over the ones Frappe
  # itself has (nodeRealEntryDefaults).
  nodeRealEntries ? { },
  extraPackages ? [ ],
  # Exported as ESBUILD_TARGET to builtBench's `bench build`. frappe's es2017
  # default cannot lower async generators or BigInt literals, and the sandbox's
  # common_site_config.json is an empty stub, so its esbuild_target never
  # applies here. Object rest/spread is lowered regardless; see
  # lib/js/esbuild-preload.js.
  esbuildTarget ? "es2022",
  # Where the fallback locks live — node-locks/<target>/yarn.lock for a target
  # that ships no yarn.lock of its own (or whose upstream one is forced aside).
  # The workspace root's in a bench; the app repository's nix/node-locks in
  # app mode (there is no bench root to commit to there, and the assembled
  # workspace is rebuilt on every pin bump).
  nodeLocksDir ? workspaceRoot + "/node-locks",
  # How that directory is spelled in messages, and the command that writes it
  # — both differ between a bench and an app repository.
  nodeLocksLabel ? "node-locks",
  nodeLocksCommand ? "bench-update --node-locks",
  # App mode hands both of these over instead of letting them be discovered.
  #
  # Discovery is right for a bench, where apps/ is the checkout and readDir is the
  # only thing that knows what is in it. For an assembled workspace the list is
  # known exactly, so the readDir is pure cost — it forces that workspace to be
  # built during evaluation.
  #
  # `appSrcs` matters more, and names the *original* sources rather than anything
  # under `workspaceRoot`. lib/app-workspace.nix mirrors each app — real
  # directories, symlinked files — and a path added to the store as a *source*
  # keeps no references, so copying one of those mirrors into a derivation gives
  # it links whose targets are not in the sandbox. Which fails as a missing file
  # the build can plainly see on disk. Everything below that reaches an app's
  # bytes goes through appSrcOf for that reason.
  appNames ? null,
  appSrcs ? null,
  # The bench root's pyproject.toml, parsed. lib/python.nix reads the same
  # file; the default here is for callers that do not go through it.
  rootPyproject ? builtins.fromTOML (builtins.readFile (workspaceRoot + "/pyproject.toml")),
  # `{ <app> = { commit_hash; branch; is_repo; }; }` — what the caller knows
  # about where each app came from that the source tree cannot say. App mode
  # fills this from its flake inputs; a bench repo has nothing to add (its
  # .gitmodules is in the tree, and the tool reads that itself).
  provenance ? { },
}:

let
  # Directories only: readDir also reports files, and a stray tracked file under
  # apps/ would otherwise become an "app" on PYTHONPATH and in benchRoot.
  discoveredAppNames = builtins.attrNames (
    lib.filterAttrs (_: type: type == "directory") (builtins.readDir (workspaceRoot + "/apps"))
  );

  names = if appNames != null then appNames else discoveredAppNames;

  # Where an app's source actually lives, which is not necessarily where the
  # workspace says it does. See the argument comment above.
  appSrcOf = app: if appSrcs != null then appSrcs.${app} else workspaceRoot + "/apps/${app}";

  appsPath = root: lib.concatMapStringsSep ":" (app: "${root}/apps/${app}") names;

  # ── the registry ────────────────────────────────────────────────────────
  #
  # sites/apps.txt is what frappe.get_all_apps() returns and what `install-app`
  # checks a name against; sites/apps.json is bench's record of each app's
  # version and pin. Both are written by `frappe-nix-workspace sync-registry`
  # (lib/frappe-workspace.py) — the same tool the dev shell and frappe-init run
  # — from one rule: the registered apps are the [tool.uv.workspace].members,
  # in declared order, frappe first. Members, because that is what the
  # virtualenv actually installs; a directory under apps/ that is not one is
  # on PYTHONPATH and nothing more.
  #
  # The rule is mirrored here, in Nix, for two things the build cannot do: an
  # evaluation-time warning about an app that will silently not be registered,
  # and passthru.registeredApps for the NixOS module and tests. benchRoot diffs
  # this list against what the tool wrote, so the two cannot drift.
  workspaceTool = import ./workspace-tool.nix { inherit pkgs; };

  # Explicit `apps/<x>` entries only, like the tool: a glob would need a second
  # matcher here that agrees with Python's, so neither side accepts one.
  memberNames = lib.unique (
    lib.concatMap (
      member:
      let
        parts = lib.splitString "/" (lib.removeSuffix "/" member);
      in
      if
        builtins.length parts == 2
        && builtins.head parts == "apps"
        && builtins.match ".*[*?[].*" member == null
      then
        [ (lib.last parts) ]
      else
        [ ]
    ) (rootPyproject.tool.uv.workspace.members or [ ])
  );

  isFrappeApp = app: builtins.pathExists (appSrcOf app + "/${app}/hooks.py");

  presentMembers = lib.filter (app: lib.elem app names && isFrappeApp app) memberNames;

  registeredApps =
    let
      apps =
        lib.optional (lib.elem "frappe" presentMembers) "frappe"
        ++ lib.filter (app: app != "frappe") presentMembers;
      unregistered = lib.filter (app: isFrappeApp app && !(lib.elem app apps)) names;
    in
    lib.warnIf (unregistered != [ ]) (
      "frappe-nix: not registered — a hooks.py but no [tool.uv.workspace] member, "
      + "so on PYTHONPATH only and invisible to frappe: "
      + lib.concatMapStringsSep ", " (a: "apps/${a}") unregistered
      + ". Register with bench-get-app / `frappe-nix-workspace add-app`, or remove the directory."
    ) apps;

  registryExpected = pkgs.writeText "apps.txt.expected" (
    lib.concatMapStrings (app: app + "\n") registeredApps
  );

  provenanceFile = pkgs.writeText "apps-provenance.json" (builtins.toJSON provenance);

  # ── node_modules ────────────────────────────────────────────────────────
  #
  # Every node target — an app with a package.json, and each nested frontend
  # under it (lib/node-targets.nix) — gets a node_modules installed by yarn,
  # offline, from a yarn.lock: the app's own when it ships one, which is the
  # rule, or the bench's fallback in node-locks/<target>/yarn.lock when it
  # does not (written by `frappe-nix-node-locks`, lib/node-locks.nix, and
  # committed). Nothing is hashed by hand and nothing is committed for an app
  # that carries its own lock: lib/yarn-lock.nix turns the lock into one
  # fetchurl per tarball, by the integrity the lock states, and nixpkgs'
  # yarnConfigHook installs from the resulting mirror exactly as it would from
  # a fetchYarnDeps one. A git dependency is fetched by its commit at
  # evaluation time.
  #
  # The dev shell does not use these: it installs with a plain online
  # `yarn install`, as upstream tooling expects (lib/node-modules.nix).

  # Dev-shell contract only (scripts.nix, enterShell): a frozen install
  # wants a lockfile, so this is the apps that have one, yarn's or pnpm's.
  appsWithNode = lib.filter (
    app:
    builtins.pathExists (appSrcOf app + "/package.json")
    && (
      builtins.pathExists (appSrcOf app + "/yarn.lock")
      || builtins.pathExists (appSrcOf app + "/pnpm-lock.yaml")
    )
  ) names;

  yarnLock = base.node.yarnLockWith { label = "frappe-nix"; };

  # An app (or nested frontend) with a pnpm-lock.yaml installs with pnpm,
  # through lib.node, whose rules it then follows whole: package.json's
  # packageManager or devEngines.packageManager names the pnpm major. A yarn.lock
  # beside the pnpm lock is refused by lib.node.detect unless it is pnpm-to-yarn's
  # derivation of that lock (its marker names the lock's sha256); then it is
  # never read here. Every other target keeps the yarn path below exactly as it
  # was, fallback locks and all.
  isPnpm = t: builtins.pathExists (t.src + "/pnpm-lock.yaml");
  pnpmTargetOf =
    t:
    base.node.detect {
      inherit (t) src key;
      label = "frappe-nix";
    };

  discoveredTargets = (import ./node-targets.nix { inherit lib; }).discover {
    inherit base names appSrcOf;
    excludes = nodeNestedFrontendExcludes;
  };

  # A nested frontend with no lockfile of its own that the app root's pnpm
  # lock lists as an importer is that workspace's member: installed once, at
  # the app root, as frappe/pilot installs it — not a target of its own.
  coveredByPnpmRoot =
    t:
    t.subdir != null
    && !(builtins.pathExists (t.src + "/yarn.lock"))
    && !(isPnpm t)
    && (
      let
        root = lib.findFirst (r: r.key == t.app) null discoveredTargets;
      in
      root != null && isPnpm root && lib.elem t.subdir (pnpmTargetOf root).members
    );
  # yarn workspaces. An app root whose package.json declares `workspaces` and
  # ships the yarn.lock for all of them (frappe/builder: workspaces frontend
  # and frappe-ui, one lock at the root) is installed the way `yarn install`
  # does it there: once, at the root, with every member's package.json in
  # place. The lock is written for that install alone — dependencies hoisted
  # to the root, the members linked to each other by name, a member's link:
  # dependency re-rooted ("@framework/ui@link:../frappe/ui" for builder/
  # frontend's "link:../../frappe/ui") — so a member cannot be installed on
  # its own from it, nor from a fallback in node-locks/ (resolved from the
  # member's package.json alone, which names a workspace sibling by a version
  # the registry may not have, and cannot hold the link). Installed without
  # its members, the root gets an empty node_modules and the member's build
  # finds no tools ("vite: not found").
  #
  # Only for a root whose own yarn.lock builds it: a fallback (or a forced
  # one) is resolved by frappe-nix-node-locks from the root's package.json
  # alone, without the members, and covers none of them.
  yarnWorkspaceMembersOf =
    t:
    let
      declared = (lib.importJSON (t.src + "/package.json")).workspaces or [ ];
      # yarn 1 takes either the list or { packages = [ … ]; nohoist = …; }.
      patterns = if builtins.isList declared then declared else declared.packages or [ ];
    in
    if t.subdir != null || isPnpm t || !(hasUpstreamLock t) || isForced t then
      [ ]
    else
      # nix-devops's expandWorkspaces, the rule yarn applies: the directories the
      # patterns match that have a package.json. A submodule that is not checked
      # out has none, and yarn passes over it, so the install does too.
      lib.filter (m: !(lib.elem "${t.app}/${m}" nodeNestedFrontendExcludes)) (
        base.node.expandWorkspaces {
          inherit (t) src key;
          label = "frappe-nix";
          inherit patterns;
        }
      );

  # A nested frontend with no lockfile of its own that its app root's yarn
  # workspace lists: installed with the root (above), not a target of its own.
  coveredByYarnWorkspace =
    t:
    t.subdir != null
    && !(builtins.pathExists (t.src + "/yarn.lock"))
    && !(isPnpm t)
    && (
      let
        root = lib.findFirst (r: r.key == t.app) null discoveredTargets;
      in
      root != null && lib.elem t.subdir (yarnWorkspaceMembersOf root)
    );

  nodeTargets = lib.filter (t: !coveredByPnpmRoot t && !coveredByYarnWorkspace t) discoveredTargets;
  pnpmTargets = lib.filter isPnpm nodeTargets;
  pnpmManagers = lib.unique (
    map (
      t:
      base.node.managerPackage {
        inherit pkgs nodejs;
        target = pnpmTargetOf t;
        label = "frappe-nix";
      }
    ) pnpmTargets
  );
  nodeTargetKeys = map (t: t.key) nodeTargets;

  lockDirOf = t: nodeLocksDir + "/${t.key}";
  upstreamLockOf = t: t.src + "/yarn.lock";
  fallbackLockOf = t: lockDirOf t + "/yarn.lock";
  hasUpstreamLock = t: builtins.pathExists (upstreamLockOf t);
  hasFallbackLock = t: builtins.pathExists (fallbackLockOf t);

  # The generator's stamp: what the fallback was resolved from, and whether it
  # was asked for over an upstream lock ("forced" — the remedy for a yarn.lock
  # upstream never regenerated, which resolves offline to "Couldn't find any
  # versions for …").
  stampOf =
    t:
    if builtins.pathExists (lockDirOf t + "/source.json") then
      lib.importJSON (lockDirOf t + "/source.json")
    else
      { };
  isForced = t: hasFallbackLock t && (stampOf t).forced or false;

  # A file of an app's tree as a store path of its own. `t.src + "/x"` carries
  # the whole tree as its string context, so a derivation that copies one file
  # out of it would still depend on all of it: for the app under development,
  # whose tree is the checkout, that is every commit. Applied to what a
  # node_modules is built from (its manifests and lock), which then rebuild
  # only when those files change. A store name cannot start with a dot.
  fileOf =
    path:
    builtins.path {
      inherit path;
      # The name only: the path keeps its context, and with it the file.
      name = lib.removePrefix "." (builtins.unsafeDiscardStringContext (baseNameOf path));
    };

  # Which lock builds a target. By rule, not by presence: the app's own wins
  # unless the bench deliberately forced it aside.
  lockOf =
    t:
    if isPnpm t then
      {
        file = t.src + "/pnpm-lock.yaml";
        label = "apps/${t.key}/pnpm-lock.yaml";
        fallback = false;
        pnpm = true;
      }
    else if hasUpstreamLock t && !isForced t then
      {
        file = fileOf (upstreamLockOf t);
        label = "apps/${t.key}/yarn.lock";
        fallback = false;
      }
    else if hasFallbackLock t then
      {
        file = fileOf (fallbackLockOf t);
        label = "${nodeLocksLabel}/${t.key}/yarn.lock";
        fallback = true;
      }
    else
      null;

  lockedTargets = lib.filter (t: lockOf t != null) nodeTargets;

  # `link:` dependencies (lib/node-links.nix): a package.json entry that is a
  # directory of the source tree — frappe/flow's "@framework/ui":
  # "link:../ui", erpnext/islands' "link:../../frappe/ui". The store's
  # node_modules cannot hold such a link (its destination is the tree), so the
  # install leaves it out and benchRoot makes it, in the tree. Everything a
  # link needs is conditional on the target having one: a target without is
  # the derivation it always was.
  nodeLinks = import ./node-links.nix { inherit lib; };
  nodeStamp = import ./node-stamp.nix { };
  linksFor =
    t:
    if isPnpm t then
      [ ]
    else
      let
        own = nodeLinks.linksOf {
          inherit t;
          appNames = names;
        };
        # A workspace root's install (yarnWorkspaceMembersOf) puts more links in
        # its node_modules than its own package.json names, all of them into the
        # tree: one per member, by the member's name, and each member's link:
        # dependencies, hoisted to the root. They are links like any other
        # here — left out of the store, made in benchRoot — but for where they
        # sit: in the root's node_modules, so their text is relative to that.
        workspace = lib.concatMap (
          m:
          let
            src = t.src + "/${m}";
            name = (lib.importJSON (src + "/package.json")).name or null;
            scoped = name != null && lib.hasPrefix "@" name;
            up = if scoped then "../../" else "../";
          in
          # The member itself. yarn names a nameless one by nothing, so no link.
          lib.optional (name != null) {
            inherit name;
            rel = m;
            scope = if scoped then builtins.head (lib.splitString "/" name) else null;
            dest = "${t.key}/${m}";
            destApp = t.app;
            destSub = m;
            treeTarget = up + m;
            # Its manifest goes into the install whole (devDependencies too:
            # they are what builds it), not cut down to what a link reads.
            member = true;
          }
          ++ map (l: l // { treeTarget = (if l.scope != null then "../../../" else "../../") + l.dest; }) (
            nodeLinks.linksOf {
              t = {
                key = "${t.key}/${m}";
                inherit src;
              };
              appNames = names;
            }
          )
        ) (yarnWorkspaceMembersOf t);
      in
      # One link per name: two members linking one package share the hoisted
      # link. A target that is no workspace root keeps its links as they were.
      if workspace == [ ] then
        own
      else
        lib.attrValues (lib.listToAttrs (map (l: lib.nameValuePair l.name l) (own ++ workspace)));
  linkTargets = lib.filter (t: linksFor t != [ ]) lockedTargets;

  # frappe/studio/frontend's build starts with scripts/unlink-frappe-ui.mjs:
  # a node_modules/frappe-ui that is a symlink is taken for a developer's
  # `yarn link`, removed, and reinstalled from the network.
  nodeRealEntryDefaults = {
    "frappe/studio/frontend" = [ "frappe-ui" ];
  };
  realEntries = nodeRealEntryDefaults // nodeRealEntries;
  realEntriesFor = t: realEntries.${t.key} or [ ];
  missingLocks = lib.filter (t: lockOf t == null) nodeTargets;

  # Evaluation-time notices about the fallback directory, per target: a
  # fallback that is stale against the manifests it was resolved from; one
  # sitting unused beside an upstream lock (the app grew one, or the bench
  # predates the rule); and leftovers of the npm-based scheme this replaced.
  # None is fatal — the build proceeds from whatever lockOf chose.
  noticesFor =
    t:
    let
      s = stampOf t;
      hashOf = f: builtins.hashFile "sha256" f;
      # The stamp's manifest hash is over the resolution fields (lib/node-stamp.nix);
      # a stamp from before that is the whole file's hash, still current while the
      # file is unchanged.
      manifestMoved =
        hasFallbackLock t
        && s ? "package.json"
        && s."package.json" != nodeStamp.ofFile (t.src + "/package.json")
        && s."package.json" != hashOf (t.src + "/package.json");
      upstreamMoved =
        isForced t && hasUpstreamLock t && s ? "yarn.lock" && s."yarn.lock" != hashOf (upstreamLockOf t);
    in
    lib.optional (manifestMoved || upstreamMoved)
      "frappe-nix: ${nodeLocksLabel}/${t.key}/yarn.lock is older than apps/${t.key}'s ${
        if upstreamMoved then "yarn.lock" else "package.json"
      } — regenerate it: ${nodeLocksCommand} ${t.key}"
    ++
      # Not a pnpm target: its yarn.lock, derived or not, is never the one built from.
      lib.optional (hasFallbackLock t && hasUpstreamLock t && !isForced t && !isPnpm t)
        "frappe-nix: ${nodeLocksLabel}/${t.key} is unused — apps/${t.key} ships a yarn.lock and builds from it. `git rm -r ${nodeLocksLabel}/${t.key}`, or make it a deliberate override: ${nodeLocksCommand} ${t.key}"
    ++
      lib.optional (builtins.pathExists (lockDirOf t + "/package-lock.json"))
        "frappe-nix: ${nodeLocksLabel}/${t.key}/package-lock.json is from the npm-based scheme frappe-nix no longer uses; `${nodeLocksCommand}` removes it";

  withNotices = msgs: x: builtins.foldl' (acc: m: lib.warn m acc) x msgs;

  # A pnpm target's node_modules: lib.node's, from the manifests alone (the
  # app's package.json, the lock, pnpm-workspace.yaml and each member's
  # package.json), one fetch per package by the lock's integrity.
  pnpmModulesFor =
    t:
    base.node.modules {
      inherit pkgs nodejs pnpm2nix;
      label = "frappe-nix";
      target = pnpmTargetOf t;
      overrides = nodeOverrides.${t.key} or { };
      name = lib.replaceStrings [ "/" ] [ "-" ] t.key;
    };

  nodeModulesFor =
    t:
    if isPnpm t then
      pnpmModulesFor t
    else
      let
        lock = lockOf t;
        pname = lib.replaceStrings [ "/" ] [ "-" ] t.key;
        links = linksFor t;
        # Workspace members installed with this root (yarnWorkspaceMembersOf).
        members = yarnWorkspaceMembersOf t;
        # The rest of installPhase for a workspace root (yarnWorkspaceMembersOf);
        # nothing for any other target, whose derivation stays as it was.
        workspaceInstall = lib.optionalString (members != [ ]) ''
          ${lib.concatMapStrings (m: ''
            # A workspace member's own node_modules: what yarn could not
            # hoist (a second version of a package), linked into the
            # member in the tree by benchRoot.
            if [ -d ${m}/node_modules ]; then
              # yarnConfigHook patches the shebangs of the root's
              # node_modules only, and fixup's pass over $out looks for
              # node on the host PATH, where it is not: a member's own vite
              # would keep "#!/usr/bin/env node", which the sandbox has no
              # /usr/bin/env for ("vite: not found").
              patchShebangs ${m}/node_modules
              mkdir -p $out/${m}
              cp -R ${m}/node_modules $out/${m}/node_modules
            fi
          '') members}
          find $out -path '*/node_modules/.bin/*' -xtype l -delete
          # Every link of a workspace install points into the tree. One
          # left in the store would dangle in the bench: a link yarn put
          # somewhere other than the root's node_modules, which linksFor
          # does not know to make.
          dangling=$(find $out -xtype l)
          if [ -n "$dangling" ]; then
            echo "frappe-nix: ${t.key}: links of the workspace install that benchRoot would not make:" >&2
            echo "$dangling" >&2
            exit 1
          fi
        '';
        patchDir = nodeLinks.patchDirOf t links;
        # Only what `yarn install` reads. Not the app: a node_modules that took
        # the whole tree as its source would be rebuilt — every tarball
        # re-linked, every package re-extracted — for a change to any Python
        # file in the app.
        #
        # With a link: dependency the manifests are laid out as the bench is
        # (apps/<target>, apps/<link destination>), each destination with its
        # package.json: yarn reads it through the link and installs the linked
        # package's dependencies into the target, and without it would leave
        # them out without a word. Not the file as it is, but the part of it
        # this lock can install (nodeLinks.manifestFor). Its patch-package
        # directory comes too, when the target's postinstall applies one —
        # and nothing else of it.
        manifestFiles = dir: ''
          mkdir -p ${dir}
          cp ${fileOf (t.src + "/package.json")} ${dir}/package.json
          cp ${lock.file} ${dir}/yarn.lock
          ${lib.concatMapStrings
            (
              f:
              lib.optionalString (builtins.pathExists (t.src + "/${f}")) ''
                cp ${fileOf (t.src + "/${f}")} ${dir}/${f}
              ''
            )
            [
              ".yarnrc"
              ".npmrc"
            ]
          }
        '';
        # One link per destination: two names may link the same directory.
        linkDests = lib.attrValues (lib.listToAttrs (map (l: lib.nameValuePair l.dest l) links));
        linkManifestOf =
          l:
          if l.member or false then
            null
          else if builtins.pathExists (linkSrcOf l + "/package.json") then
            nodeLinks.manifestFor {
              lockFile = lock.file;
              manifestFile = linkSrcOf l + "/package.json";
            }
          else
            null;
        linkDropped = lib.concatMap (
          l:
          lib.optionals (linkManifestOf l != null) (
            map (d: "${d} (apps/${l.dest})") (linkManifestOf l).dropped
          )
        ) linkDests;
        linkSrcOf = l: appSrcOf l.destApp + lib.optionalString (l.destSub != "") "/${l.destSub}";
        manifests = pkgs.runCommand "${pname}-manifests" { } (
          if links == [ ] then
            manifestFiles "$out"
          else
            ''
              ${manifestFiles "$out/apps/${t.key}"}
              ${lib.concatMapStrings (l: ''
                mkdir -p $out/apps/${l.dest}
                ${
                  # A workspace member's manifest whole; a link's, cut down.
                  if l.member or false then
                    ''
                      cp ${fileOf (linkSrcOf l + "/package.json")} $out/apps/${l.dest}/package.json
                    ''
                  else
                    lib.optionalString (linkManifestOf l != null) ''
                      cp ${pkgs.writeText "package.json" (builtins.toJSON (linkManifestOf l).manifest)} $out/apps/${l.dest}/package.json
                    ''
                }
              '') linkDests}
              ${lib.optionalString (patchDir != null) ''
                mkdir -p $out/apps/${patchDir.link.dest}/${patchDir.dir}
                cp -r ${
                  linkSrcOf patchDir.link + "/${patchDir.dir}"
                }/. $out/apps/${patchDir.link.dest}/${patchDir.dir}/
              ''}
            ''
        );
        remedy =
          if lock.fallback then
            "regenerate it: ${nodeLocksCommand} ${t.key}"
          else
            "force a repaired lock over it: ${nodeLocksCommand} ${t.key} (then commit ${nodeLocksLabel}/), or leave the target out: nodeNestedFrontendExcludes";
      in
      withNotices (noticesFor t) (
        pkgs.stdenv.mkDerivation (
          {
            name = "${pname}-node-modules";
            src = manifests;
            nativeBuildInputs = [
              pkgs.yarnConfigHook
              pkgs.yarn
              nodejs
            ]
            # For the patches a link: dependency brings (buildPhase below).
            ++ lib.optional (patchDir != null) pkgs.patch;
            yarnOfflineCache = yarnLock.mkOfflineMirror {
              # A git dependency's mirror member is `tar -C <fetchGit checkout>`
              # (the library's only runCommand). Once the store has been
              # optimised (nix-store --optimise, nix.optimise, auto-optimise-store)
              # identical files of that checkout are one inode, and GNU tar
              # packs them as hard links; yarn 1's extractor rewrites a hard
              # link's target as if it were a symlink's, links the file to
              # itself (ENOENT), falls back to the network and, offline, fails
              # by unlinking the member from the read-only mirror (EACCES). So
              # the archive would depend on the store's state, not the commit:
              # pack every file as itself, as prefetch-yarn-deps' fresh clone
              # does. Upstream: nix-devops lib/node/yarn-lock.nix.
              pkgs = pkgs // {
                runCommand = name: env: pkgs.runCommand name (env // { TAR_OPTIONS = "--hard-dereference"; });
              };
              lockFile = lock.file;
              name = pname;
            };
            # The hook's own flags: --frozen-lockfile, --ignore-scripts (no
            # lifecycle scripts in the sandbox; every native piece a Frappe
            # frontend needs is a platform package or a prebuilt binary),
            # --ignore-engines, --ignore-platform. The one failure that is about
            # the lock rather than the build gets its remedy next to yarn's
            # message, which names neither.
            preConfigure = ''
              echo "frappe-nix: node_modules for ${t.key} from ${lock.label}"
              echo "  (a \"Couldn't find any versions for … in our cache\" error below means that lock does not cover package.json — ${remedy})"
            ''
            + lib.optionalString (linkDropped != [ ]) ''
              echo "  ${lock.label} has no entry for these dependencies of a linked package; they are not installed here and resolve from the linked package's own node_modules (and a \`yarn install\` in apps/${t.key} will not find it up to date):"
              ${lib.concatMapStrings (d: ''
                echo "    ${d}"
              '') linkDropped}
            '';
            dontBuild = true;
            installPhase = ''
              runHook preInstall
              mkdir -p $out
              cp -R node_modules $out/node_modules
              runHook postInstall
            '';
          }
          // lib.optionalAttrs (links != [ ]) {
            sourceRoot = "${manifests.name}/apps/${t.key}";
            # Not only the source root: where the target and a linked package
            # want different versions of one dependency, yarn installs the
            # linked package's under the link — in the destination's own
            # node_modules, which is not this derivation's to ship. In the
            # bench that directory is the destination's, from its own lock.
            postUnpack = "chmod -R u+w ${manifests.name}";
            dontBuild = false;
            buildPhase = ''
              runHook preBuild

              ${lib.optionalString (patchDir != null) ''
                # The target's postinstall, done here: lifecycle scripts do not
                # run, and patch-package in the bench tree would be patching the
                # store. Its patches are git diffs against the target directory.
                for p in node_modules/${patchDir.link.name}/${patchDir.dir}/*.patch; do
                  [ -e "$p" ] || continue
                  echo "frappe-nix: applying ''${p##*/} (${patchDir.link.name}/${patchDir.dir})"
                  patch -p1 --forward --no-backup-if-mismatch -i "$p"
                done
              ''}

              # .yarn-integrity records the lock as fixup-yarn-lock rewrote it
              # for the offline mirror; the bench tree has the lock as shipped.
              # Frappe's build asks yarn whether such a target is installed
              # (`yarn check --integrity`, `yarn install --frozen-lockfile`)
              # and installs from the network when the answer is no.
              node ${./restore-yarn-integrity.js} node_modules/.yarn-integrity ${lock.file}
              cp ${lock.file} yarn.lock
              if ! YARN_IGNORE_SCRIPTS=true yarn check --integrity --production=false; then
                echo "frappe-nix: ${t.key}: yarn does not take this node_modules for an installed ${lock.label} — \`bench build\` would try to install it from the network" >&2
                exit 1
              fi

              runHook postBuild
            '';
            # The links themselves stay out of the store, where they would
            # dangle; benchRoot makes them in the tree (passthru.linkDeps).
            installPhase = ''
              runHook preInstall
              mkdir -p $out
              cp -R node_modules $out/node_modules
              ${lib.concatMapStrings (l: ''
                rm $out/node_modules/${l.name}
                ${lib.optionalString (
                  l.scope != null
                ) "rmdir --ignore-fail-on-non-empty $out/node_modules/${l.scope}"}
              '') links}
              find $out/node_modules/.bin -xtype l -delete 2>/dev/null || true
              ${workspaceInstall}runHook postInstall
            '';
            passthru.linkDeps = links;
            passthru.workspaceMembers = members;
          }
          # The lock where it lies, not lock.file: evaluation that builds nothing
          # (nix flake check --no-build) has not copied that one to the store.
          //
            lib.optionalAttrs
              (nodePrebuilt.needed (
                builtins.readFile (if lock.fallback then fallbackLockOf t else upstreamLockOf t)
              ))
              {
                preFixup = ''
                  ${nodePrebuilt.fix} "$out"
                '';
              }
          // (nodeOverrides.${t.key} or { })
        )
      );

  nodePrebuilt = import ./node-prebuilt.nix { inherit pkgs; };

  nodeModules = lib.listToAttrs (map (t: lib.nameValuePair t.key (nodeModulesFor t)) lockedTargets);

  # A missing lock is not fatal here — the dev shell never needs it — but the
  # package it produces has no node_modules for that target, and `bench build`
  # runs `yarn install` (online) the moment it finds an app without one.
  warnMissingLocks = lib.warnIf (missingLocks != [ ]) (
    "frappe-nix: no yarn.lock for ${
      lib.concatMapStringsSep ", " (t: "apps/${t.key}") missingLocks
    } — the app ships none and ${nodeLocksLabel}/ has no fallback. Run `${nodeLocksCommand}` (it resolves one from package.json) and commit ${nodeLocksLabel}/. "
    + "Until then the package carries no node_modules for it, and builtBench fails on any of them with a build script."
  );

  # The excluded subdirs belonging to one app, from the flat "app/subdir" list.
  excludedSubdirsOf =
    app:
    map (lib.removePrefix "${app}/") (lib.filter (lib.hasPrefix "${app}/") nodeNestedFrontendExcludes);

  # Excluding a nested frontend also has to disarm whatever in the *parent* app
  # builds it -- see lib/js/drop-nested-frontend-scripts.js for why skipping the
  # install alone is not enough. Done here, in benchRoot, rather than in
  # builtBench's buildPhase, so a later `bench build` over a dev bench or the
  # deployed tree walks into the same repaired package.json.
  dropNestedFrontendScripts = ./js/drop-nested-frontend-scripts.js;

  # Shell that lays node_modules from the store into a bench, for TARGETS (each
  # with a lock). ROOT is a shell word for the bench root: $out/bench in
  # benchRoot, "$BENCH" in nodeModulesLinker. With KEEP a target whose node_modules
  # already exists is left as it is: in a dev bench that one is the developer's
  # own install, and replacing it with links into the store would undo it.
  # With PHYSICAL, a link whose directory is not where the tree says it is (an app
  # under test is a symlink to its checkout, in CI mode) is worked out from the
  # real directories; every other link keeps treeTarget's text. ROOT must then be
  # a shell word a cd does not move, such as "$BENCH". Otherwise every link gets
  # treeTarget's text, as every bench's links always have.
  linkNodeModulesFor =
    {
      root,
      targets,
      keep ? false,
      physical ? false,
    }:
    let
      keepGuard =
        t: step:
        if keep then
          ''
            if [ -e ${root}/apps/${t.key}/node_modules ]; then
              echo "frappe-nix: apps/${t.key}/node_modules is there already; left as it is"
            else
            ${step}
            fi
          ''
        else
          step;
      # One link, as shell. Without PHYSICAL it is treeTarget's text, as it has always
      # been. With PHYSICAL it is treeTarget's text too, wherever the link's directory
      # is where the tree says it is. Where it is not, the link is made relative to the
      # real directory it sits in, through the dependency's own entry in the bench's
      # apps/, so it follows that entry if the entry is repointed. An app under test
      # is a symlink to its checkout (CI mode): its node_modules live in the checkout,
      # and treeTarget would climb out of the wrong directory.
      linkCommand =
        t: l:
        let
          realpath = "${pkgs.coreutils}/bin/realpath";
          dirname = "${pkgs.coreutils}/bin/dirname";
          treeLink = "ln -s ${lib.escapeShellArg l.treeTarget} ${lib.escapeShellArg l.name}";
        in
        if !physical then
          treeLink
        else
          # The scope directory is made before this runs (see above). "." is the
          # node_modules directory, which holds it and every unscoped link, so the test
          # below compares node_modules' real path with where the tree puts it.
          ''
            if [ "$(${realpath} -m .)" = "$(${realpath} -m ${root})/apps/${t.key}/node_modules" ]; then
              ${treeLink}
            else
              linkdir=$(${dirname} ${lib.escapeShellArg l.name})
              linkdir=$(${realpath} -m "$linkdir")
              appsdir=$(${realpath} -m ${root})/apps
              target=$(${realpath} -ms --relative-to="$linkdir" "$appsdir")/${lib.escapeShellArg l.dest}
              ln -s "$target" ${lib.escapeShellArg l.name}
            fi
          '';
    in
    ''
      # node_modules, for every target with a lock: a real directory of links
      # to the store's packages, not one link to the store's node_modules. Vite
      # (8, via rolldown) mkdirs node_modules/.vite-temp while it bundles an ESM
      # vite.config, and only an EACCES is tolerated — the sandbox's read-only
      # store answers EROFS and the build dies. Node, esbuild and vite realpath
      # through the per-entry links; the directory itself is writable wherever
      # the tree is copied to (builtBench's $TMPDIR).
      _link_node_modules() { # <store node_modules> <destination>
        mkdir -p "$2"
        for entry in "$1"/* "$1"/.[!.]*; do
          { [ -e "$entry" ] || [ -L "$entry" ]; } || continue
          ln -s "$entry" "$2/''${entry##*/}"
        done
      }
      ${
        # Only where a target needs it: a bench without is the derivation it was.
        lib.optionalString (lib.any (t: linksFor t != [ ] || realEntriesFor t != [ ]) targets) ''
          # One such link, made a real directory of links to what it held.
          _real_entry() { # <entry, relative to the current node_modules>
            local store
            store=$(readlink "$1")
            rm "$1"
            _link_node_modules "$store" "$1"
          }
        ''
      }${
        lib.concatMapStrings (
          t:
          keepGuard t (
            if isPnpm t then
              # lib.node's linking: the app's and each workspace member's
              # node_modules, scoped packages entry by entry, and a link to a
              # member pointed at the member in this tree (the store holds only
              # its node_modules). PHYSICAL does not reach this branch: its links
              # are nix-devops's, and have not been checked against a symlinked app.
              ''
                (
                  cd ${root}/apps/${t.key}
                  modules=${nodeModules.${t.key}}
                  ${base.node.linkModules (pnpmTargetOf t).members}
                )
              ''
            else
              ''
                rm -rf ${root}/apps/${t.key}/node_modules
                _link_node_modules ${nodeModules.${t.key}}/node_modules ${root}/apps/${t.key}/node_modules
              ''
              + lib.optionalString (linksFor t != [ ] || realEntriesFor t != [ ]) ''
                (
                  cd ${root}/apps/${t.key}/node_modules
                  ${lib.concatMapStrings (entry: ''
                    if [ -L ${lib.escapeShellArg entry} ]; then
                      _real_entry ${lib.escapeShellArg entry}
                    fi
                  '') (realEntriesFor t)}
                  ${lib.concatMapStrings (l: ''
                    ${lib.optionalString (l.scope != null) ''
                      # The scope holds store packages and a link into the tree.
                      if [ -L ${lib.escapeShellArg l.scope} ]; then
                        _real_entry ${lib.escapeShellArg l.scope}
                      else
                        mkdir -p ${lib.escapeShellArg l.scope}
                      fi
                    ''}
                    ${linkCommand t l}
                    if [ ! -e ${lib.escapeShellArg "${l.name}/package.json"} ]; then
                      echo "frappe-nix: apps/${t.key}: the link: dependency ${l.name} does not reach apps/${l.dest} in the bench tree" >&2
                      exit 1
                    fi
                  '') (linksFor t)}
                )
              ''
              + lib.concatMapStrings (m: ''
                # Workspace member ${m}: its own node_modules, when the install
                # left one (nodeModulesFor); the rest resolves from the root's.
                if [ -d ${nodeModules.${t.key}}/${m}/node_modules ]; then
                  rm -rf ${root}/apps/${t.key}/${m}/node_modules
                  _link_node_modules ${nodeModules.${t.key}}/${m}/node_modules ${root}/apps/${t.key}/${m}/node_modules
                fi
              '') (yarnWorkspaceMembersOf t)
          )
        ) targets
      }
    '';

  # A command that links the store's node_modules for APPS' targets into the
  # bench at its first argument, leaving any target that has one already alone.
  # CI mode's frappe-test runs it for the app under test (its checkout ships no
  # node_modules) instead of a yarn install, which CI mode does not do.
  nodeModulesLinker =
    apps:
    pkgs.writeShellScript "frappe-nix-link-node-modules" ''
      set -euo pipefail
      cd "$1"
      BENCH="$PWD"
      ${linkNodeModulesFor {
        root = ''"$BENCH"'';
        targets = lib.filter (t: lib.elem t.app apps) lockedTargets;
        keep = true;
        physical = true;
      }}
    '';

  benchRoot = warnMissingLocks (
    pkgs.runCommand "bench-root"
      {
        # Not pkgs.git: sync-registry reads a checkout's .git when there is one,
        # and a store copy that happened to carry one must not change the output.
        # Without git on PATH the tool falls through to .gitmodules and the seed.
        nativeBuildInputs = [
          workspaceTool
        ]
        ++ lib.optionals (nodeNestedFrontendExcludes != [ ]) [ nodejs ];
      }
      ''
        mkdir -p $out/bench/{sites,logs,config/pids}

        ln -s ${prodPythonEnv} $out/bench/env

        mkdir -p $out/bench/apps
        ${lib.concatStringsSep "\n" (
          map (app: ''
            cp -r ${appSrcOf app} $out/bench/apps/${app}
            chmod -R u+w $out/bench/apps/${app}
            ${lib.optionalString (excludedSubdirsOf app != [ ]) ''
              node ${dropNestedFrontendScripts} \
                $out/bench/apps/${app}/package.json \
                ${lib.escapeShellArgs (excludedSubdirsOf app)}
            ''}
          '') names
        )}

        ${linkNodeModulesFor {
          root = "$out/bench";
          targets = lockedTargets;
        }}

        # The registry. The committed apps.json, if any, is only a *seed*: the
        # lowest-ranked source, consulted for a commit hash the sandbox cannot
        # read (a bench repo's apps/ are submodules, and the flake's source tree
        # carries their files but not their .git). Versions, order and required
        # apps are always recomputed from the sources.
        frappe-nix-workspace sync-registry \
          --pyproject ${workspaceRoot + "/pyproject.toml"} \
          --apps-dir $out/bench/apps \
          --sites-dir $out/bench/sites \
          ${
            lib.optionalString (builtins.pathExists (
              workspaceRoot + "/.gitmodules"
            )) "--gitmodules ${workspaceRoot + "/.gitmodules"}"
          } \
          ${
            lib.optionalString (builtins.pathExists (workspaceRoot + "/sites/apps.json"))
              "--seed ${workspaceRoot + "/sites/apps.json"}"
          } \
          ${lib.optionalString (provenance != { }) "--provenance ${provenanceFile}"}
        # The Nix mirror of the membership rule (registeredApps) must agree with
        # what the tool wrote, or passthru would describe a different bench.
        diff ${registryExpected} $out/bench/sites/apps.txt

        ${lib.optionalString (builtins.pathExists (workspaceRoot + "/config")) ''
          cp -r ${workspaceRoot + "/config"}/* $out/bench/config/ 2>/dev/null || true
          chmod -R u+w $out/bench/config
        ''}
      ''
  );

  # Production-ready bench with compiled assets. Runs `bench build` (frappe's
  # esbuild pipeline) inside the Nix sandbox, producing sites/assets/ with
  # hashed bundles. No network access required — node_modules are pre-built.
  builtBench = pkgs.stdenv.mkDerivation {
    name = "built-bench";

    dontUnpack = true;
    dontConfigure = true;

    # yarn stays: `bench build` is `yarn run production` in apps/frappe, and
    # every app with a build script is built with `yarn build`. It only runs
    # scripts against the node_modules already linked in; nothing is installed
    # — where Frappe's build asks yarn to install (below), yarn finds it done.
    nativeBuildInputs = [
      prodPythonEnv
      nodejs
      pkgs.yarn
      pkgs.git
    ]
    # A pnpm app's build script may call pnpm itself.
    ++ pnpmManagers;

    buildPhase = ''
      runHook preBuild
      ${lib.optionalString (pnpmTargets != [ ]) ''
        # pnpm in the sandbox (lib.node.sandboxEnv): no switch to the version
        # devEngines names, no install before `pnpm run`. Only with a pnpm
        # app, so a yarn bench's build is the derivation it was; and here
        # rather than as attributes, whose names reading passthru evaluates
        # (tests/devguard.nix reads it on a bench with no apps/ at all).
        ${lib.concatStrings (lib.mapAttrsToList (n: v: "export ${n}=${v}\n") base.node.sandboxEnv)}
      ''}

      # Start from the unbuilt benchRoot — copy so we can write into it.
      cp -a ${benchRoot}/bench $TMPDIR/bench
      chmod -R u+w $TMPDIR/bench

      # bench build writes into sites/assets and apps/*/public/dist.
      mkdir -p $TMPDIR/bench/sites/assets
      mkdir -p $TMPDIR/bench/config/pids

      export ESBUILD_TARGET=${lib.escapeShellArg esbuildTarget}
      # Read by frappe_nodebuild, which prodPythonEnv carries: frappe's build
      # replaces NODE_OPTIONS, so exporting --require here would not reach it.
      # The whole directory: the preload requires its neighbour, vite-register.cjs.
      export FRAPPE_NIX_ESBUILD_PRELOAD=${./js}/esbuild-preload.js
      export FRAPPE_BENCH_ROOT=$TMPDIR/bench
      export SITES_PATH=$TMPDIR/bench/sites
      export PYTHONPATH=${appsPath "$TMPDIR/bench"}
      export NODE_OPTIONS="--max-old-space-size=4096"
      export HOME=$TMPDIR/home
      mkdir -p $HOME
      ${lib.optionalString (linkTargets != [ ]) ''
        # Frappe's build runs yarn on some frontends itself: `yarn check
        # --integrity` and, failing that, `yarn install` for the island
        # toolchain; an unconditional `yarn install --frozen-lockfile` for
        # others. Those are the targets with a link: dependency, whose
        # node_modules record the lock the tree has and the flag they were
        # installed with (--ignore-scripts). With the same flag here yarn
        # answers "up to date" and touches nothing; without it, it reinstalls
        # from the network. It also keeps a postinstall from running against
        # the store. `yarn run` is not affected. NODE_ENV has to stay unset:
        # yarn skips its up-to-date shortcut under NODE_ENV=production.
        export YARN_IGNORE_SCRIPTS=true
      ''}

      # A classic bench always has sites/common_site_config.json, and some
      # vite configs read it unconditionally on load (erpnext/banking's
      # proxyOptions.ts, for the dev-server proxy port) — a missing file is an
      # ENOENT in the middle of `yarn build`. Frontends also import
      # socketio_port from it by name (frappe/studio/frontend's socket.js),
      # which Vite 8 refuses when the key is absent; the bundle uses it only
      # on a page served from an explicit port, so it gets bench's default.
      # Build-time only: installPhase takes sites/ from benchRoot, and the
      # real file is the operator's.
      [ -f $TMPDIR/bench/sites/common_site_config.json ] \
        || echo '{"socketio_port": 9000}' > $TMPDIR/bench/sites/common_site_config.json

      # --force: build frappe's assets rather than first trying frappe's
      # prebuilt ones. That download finds its release tag with git in
      # apps/frappe, which is no repository here, and requests a URL made of
      # the error. Given the right tag it would still fail, since the sandbox
      # has no network, and frappe's archive is not built with ESBUILD_TARGET
      # or the preload anyway. The flag also recompiles translations that are
      # already current, and a fresh sites/assets/locale has none.
      cd $TMPDIR/bench
      # v16's build runs yarn's own check, which passes (above).
      if grep -qF 'pnpm install' apps/frappe/esbuild/esbuild.js 2> /dev/null; then
        export PATH=${import ./node-installed.nix { inherit pkgs nodejs; }}/bin:$PATH
      fi
      ${prodPythonEnv}/bin/bench build --production --force 2>&1

      runHook postBuild
    '';

    installPhase = ''
      runHook preInstall

      # Start from benchRoot (preserves the store symlink for env), then take
      # apps/ as the build left it. The whole tree, not just esbuild's
      # apps/<app>/<app>/public/dist: a nested frontend's `vite build` writes
      # wherever its config says (erpnext/public/banking, hrms/public/frontend)
      # and its `copy-html-entry` writes the page under <app>/www/ — cherry-
      # picking dist/ shipped a package whose frontends had built and were
      # missing. node_modules travel as they are: directories of links into
      # the store (benchRoot), which cp -a preserves.
      mkdir -p $out/bench
      for entry in ${benchRoot}/bench/* ${benchRoot}/bench/.[!.]*; do
        { [ -e "$entry" ] || [ -L "$entry" ]; } || continue
        [ "''${entry##*/}" = apps ] && continue
        cp -a "$entry" $out/bench/
      done
      cp -a $TMPDIR/bench/apps $out/bench/apps
      chmod -R u+w $out/bench/sites

      # `bench build` links each app's <app>/public/node_modules at
      # apps/<app>/node_modules by absolute path — the build tree's. Point
      # those at $out, as the sites/assets links are below.
      find $out/bench/apps -type l | while IFS= read -r link; do
        target=$(readlink "$link")
        case "$target" in
          "$TMPDIR/bench"/*|/build/bench/*)
            newtarget=$(echo "$target" | sed "s|$TMPDIR/bench|$out/bench|; s|^/build/bench|$out/bench|")
            ln -sfn "$newtarget" "$link"
            ;;
        esac
      done

      # bench build creates sites/assets/ with symlinks to each app's public dir
      # and compiled files (locale .mo files, etc.). The symlinks point into the
      # build tree ($TMPDIR) which won't exist in the store. Replace them with
      # links to $out and copy any real files.
      rm -rf $out/bench/sites/assets
      mkdir -p $out/bench/sites/assets
      for item in $TMPDIR/bench/sites/assets/*; do
        name=$(basename "$item")
        if [ -L "$item" ]; then
          # Rewrite symlink: /build/bench/apps/foo/... → $out/bench/apps/foo/...
          target=$(readlink "$item")
          newtarget=$(echo "$target" | sed "s|$TMPDIR/bench|$out/bench|g; s|/build/bench|$out/bench|g")
          ln -s "$newtarget" "$out/bench/sites/assets/$name"
        elif [ -d "$item" ]; then
          cp -a "$item" "$out/bench/sites/assets/$name"
        else
          cp -a "$item" "$out/bench/sites/assets/$name"
        fi
      done

      runHook postInstall
    '';

    passthru = {
      pythonEnv = prodPythonEnv;
      inherit nodejs extraPackages;
    }
    // lib.optionalAttrs (python != null) { inherit python; }
    // {
      appNames = names;
      # The contents of sites/apps.txt, in order: the workspace members that
      # are Frappe apps. A subset of appNames, which is every apps/ directory.
      inherit registeredApps;
      # Every app and nested frontend that has (or should have) a node lock.
      nodeTargets = nodeTargetKeys;
      # Function: root -> colon-separated PYTHONPATH of apps under root.
      # Usage: pkg.passthru.appsPath "${pkg}/bench"
      inherit appsPath;
    };
  };

in
{
  appNames = names;
  nodeTargets = nodeTargetKeys;
  # Which lock each target builds from ("apps/<key>/yarn.lock" or the
  # fallback's label; null for none), and the notices evaluation would print
  # — as data, for tests/node-locks-precedence.nix.
  nodeLockSources = lib.listToAttrs (
    map (t: lib.nameValuePair t.key (if lockOf t == null then null else (lockOf t).label)) nodeTargets
  );
  nodeLockNotices =
    lib.concatMap noticesFor nodeTargets
    ++
      lib.optional (missingLocks != [ ])
        "missing: ${lib.concatMapStringsSep " " (t: t.key) missingLocks}";
  # The real-directory entries in effect, per target key: the built-in ones
  # with the caller's merged over them — as data, for tests/node-links.nix.
  nodeRealEntries = realEntries;
  # The pnpm packages the apps' lockfiles and package.json name, for the
  # dev shell's PATH (yarn is there already).
  inherit pnpmManagers;
  inherit
    registeredApps
    appsWithNode
    appsPath
    nodeModules
    nodeModulesLinker
    benchRoot
    builtBench
    ;
  # Whether yarn has to be told --ignore-scripts to take these node_modules for
  # installed (builtBench's YARN_IGNORE_SCRIPTS, below its buildPhase): a build
  # outside the sandbox over the same node_modules needs the same.
  yarnIgnoreScripts = linkTargets != [ ];
}
