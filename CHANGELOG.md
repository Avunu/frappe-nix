# Changelog

## [4.1.0](https://github.com/Avunu/frappe-nix/compare/v4.0.0...v4.1.0) (2027-01-02)


### Features

* **bench:** bench pull, a sanitized copy of production by signing in ([#463](https://github.com/Avunu/frappe-nix/issues/463)) ([5f950b0](https://github.com/Avunu/frappe-nix/commit/5f950b0cc3cbffe0dc17118c30ffc18aaa412eb7))
* **bench:** bench sanitize takes the people out of a restored site ([#459](https://github.com/Avunu/frappe-nix/issues/459)) ([4d22111](https://github.com/Avunu/frappe-nix/commit/4d22111c5ed305cfb482ced182e968bc1b064bf0))
* **bench:** sanitize a copy on a server, where there is no bench ([#464](https://github.com/Avunu/frappe-nix/issues/464)) ([fa9512f](https://github.com/Avunu/frappe-nix/commit/fa9512fbbafa8d5549cea6701a1774811c4d8df9))
* **ci:** regenerate a stale doctypes.d.ts in autofix ([#460](https://github.com/Avunu/frappe-nix/issues/460)) ([65fa310](https://github.com/Avunu/frappe-nix/commit/65fa3103d8101cd8dba3c620aa0a2127af3af3d3))


### Bug Fixes

* **deps:** nix-devops v1.31.1, for port squash bodies ([#465](https://github.com/Avunu/frappe-nix/issues/465)) ([9fafb42](https://github.com/Avunu/frappe-nix/commit/9fafb421e81025c00da56a8d7b7ef2f2f203c95c))

## [4.0.0](https://github.com/Avunu/frappe-nix/compare/v3.6.1...v4.0.0) (2027-01-01)


### ⚠ BREAKING CHANGES

* **app-standards:** retire the frappe/marketplace registry ([#458](https://github.com/Avunu/frappe-nix/issues/458))

### Features

* **app-standards:** retire the frappe/marketplace registry ([#458](https://github.com/Avunu/frappe-nix/issues/458)) ([0668764](https://github.com/Avunu/frappe-nix/commit/0668764444f40a540be7b245e641025aef0b58e3))
* **devenv:** run the bench on devenv's native process manager ([#452](https://github.com/Avunu/frappe-nix/issues/452)) ([d85987e](https://github.com/Avunu/frappe-nix/commit/d85987ea4ccb6f8db2c31ae702b61c8b68d76576))
* **nixos:** install an app added to the bench on deploy ([#454](https://github.com/Avunu/frappe-nix/issues/454)) ([869ff6c](https://github.com/Avunu/frappe-nix/commit/869ff6c94dad3ac45ff39e62b1d7fb6144999eaf))


### Bug Fixes

* **ci:** render autofix.yml without a trailing blank line ([#453](https://github.com/Avunu/frappe-nix/issues/453)) ([37d0aec](https://github.com/Avunu/frappe-nix/commit/37d0aec5fbe95cb678ed4b7b97d14ad0613d7ba4))
* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#457](https://github.com/Avunu/frappe-nix/issues/457)) ([4a36966](https://github.com/Avunu/frappe-nix/commit/4a369667868a5dbce81eba5bf75b683836b976c1))
* **deps:** bump marketplace from `a1da633` to `01e146c` in the nix group ([#456](https://github.com/Avunu/frappe-nix/issues/456)) ([7205e25](https://github.com/Avunu/frappe-nix/commit/7205e25a1f593436684be8290b61cd12891ca24c))

## [3.6.1](https://github.com/Avunu/frappe-nix/compare/v3.6.0...v3.6.1) (2026-12-31)


### Bug Fixes

* **deps:** bump https://github.com/astral-sh/uv-pre-commit ([#446](https://github.com/Avunu/frappe-nix/issues/446)) ([d4b271b](https://github.com/Avunu/frappe-nix/commit/d4b271b89b17950fd0e5d4dd001f36818bb9dc29))
* **deps:** bump the nix group with 4 updates ([#448](https://github.com/Avunu/frappe-nix/issues/448)) ([6237b79](https://github.com/Avunu/frappe-nix/commit/6237b79284e42a8616daa55f96df2f780cd3154a))
* **devenv:** pin devenv back to e3f2634 ([#451](https://github.com/Avunu/frappe-nix/issues/451)) ([bbc1761](https://github.com/Avunu/frappe-nix/commit/bbc176135695f81397e19d40b5468ab5b004ad2b))

## [3.6.0](https://github.com/Avunu/frappe-nix/compare/v3.5.1...v3.6.0) (2026-12-30)


### Features

* **app-standards:** the listing tagline sets [project].description and the GitHub About text ([#444](https://github.com/Avunu/frappe-nix/issues/444)) ([8365778](https://github.com/Avunu/frappe-nix/commit/8365778e6efe868e260ca7c5a2793b34a4e958fd))
* **ci:** add an opt-in autofix workflow for apps ([#440](https://github.com/Avunu/frappe-nix/issues/440)) ([f8ec781](https://github.com/Avunu/frappe-nix/commit/f8ec7810de9dd556de7fbce1d7ee78aaca3168ad))
* **ci:** let GitHub Actions bumps auto-merge under the "all" policy ([#445](https://github.com/Avunu/frappe-nix/issues/445)) ([bca11ae](https://github.com/Avunu/frappe-nix/commit/bca11ae59381d709538452a9606f118af41eaace))
* **ports:** let a bench's ports move in CI mode ([#441](https://github.com/Avunu/frappe-nix/issues/441)) ([c3b8c3c](https://github.com/Avunu/frappe-nix/commit/c3b8c3cbacf1da59005036dfd4d80e671ba69f4c))


### Bug Fixes

* **deps:** bump j178/prek-action ([#437](https://github.com/Avunu/frappe-nix/issues/437)) ([4a989ba](https://github.com/Avunu/frappe-nix/commit/4a989badd9b15b3672336c0dbe15357492baf8ab))
* **nixos:** drop the cached asset map at every start ([#443](https://github.com/Avunu/frappe-nix/issues/443)) ([9913e7a](https://github.com/Avunu/frappe-nix/commit/9913e7a11061cccbd1ee0f7865f6adf64ffe5077))

## [3.5.1](https://github.com/Avunu/frappe-nix/compare/v3.5.0...v3.5.1) (2026-12-28)


### Bug Fixes

* **nixos:** GLib for WeasyPrint, in the units and the images ([#435](https://github.com/Avunu/frappe-nix/issues/435)) ([24dc3dd](https://github.com/Avunu/frappe-nix/commit/24dc3ddd322dfb66d963e1256bafd1a5e4457490))

## [3.5.0](https://github.com/Avunu/frappe-nix/compare/v3.4.0...v3.5.0) (2026-12-28)


### Features

* **standards:** put a bench and its in-tree app on the app standards ([#429](https://github.com/Avunu/frappe-nix/issues/429)) ([c8c005e](https://github.com/Avunu/frappe-nix/commit/c8c005e73a31844d33a0db7135192124c37454fb))


### Bug Fixes

* **app-tools:** stop the bench's flow server at the end of a CI job ([#433](https://github.com/Avunu/frappe-nix/issues/433)) ([5a58a8a](https://github.com/Avunu/frappe-nix/commit/5a58a8a0518015df8bfcaab9f662f943cd342c83))
* **deps:** bump the github-actions group with 2 updates ([#431](https://github.com/Avunu/frappe-nix/issues/431)) ([a13e117](https://github.com/Avunu/frappe-nix/commit/a13e11783e715e875da29827a117e2fa05dac9d3))
* **tooling:** build frappe-nix-tools with flit_core 4 ([#434](https://github.com/Avunu/frappe-nix/issues/434)) ([3fcd554](https://github.com/Avunu/frappe-nix/commit/3fcd554904a3f93a282df06f2ae16651083cbdc9))

## [3.4.0](https://github.com/Avunu/frappe-nix/compare/v3.3.1...v3.4.0) (2026-12-26)


### Features

* **ci:** roll a release out to every branch an app names ([#427](https://github.com/Avunu/frappe-nix/issues/427)) ([f5d2162](https://github.com/Avunu/frappe-nix/commit/f5d21623d45a929e1e6a82c1ad467ccaa0da5fda))

## [3.3.1](https://github.com/Avunu/frappe-nix/compare/v3.3.0...v3.3.1) (2026-12-26)


### Bug Fixes

* **standards:** let an app's Frappe 17 branch pass lint and listing ([#425](https://github.com/Avunu/frappe-nix/issues/425)) ([8ba56cc](https://github.com/Avunu/frappe-nix/commit/8ba56ccf69171535988cda7fe394227347114649))

## [3.3.0](https://github.com/Avunu/frappe-nix/compare/v3.2.0...v3.3.0) (2026-12-26)


### Features

* **standards:** let an app follow Frappe's develop ([#419](https://github.com/Avunu/frappe-nix/issues/419)) ([617515c](https://github.com/Avunu/frappe-nix/commit/617515c0745948cb4a4816ab9acee2a10b1cd2c3))
* **standards:** port merged pull requests between Frappe versions ([#420](https://github.com/Avunu/frappe-nix/issues/420)) ([92e6057](https://github.com/Avunu/frappe-nix/commit/92e6057d1822759dfa9d6fa3a748688eeaf8c813))
* **standards:** serve an app's other branches from its default branch ([#422](https://github.com/Avunu/frappe-nix/issues/422)) ([99e716a](https://github.com/Avunu/frappe-nix/commit/99e716ad49716eded96f43e4a0ce08eb28dfd322))


### Bug Fixes

* **assets:** build on Frappe's develop ([#424](https://github.com/Avunu/frappe-nix/issues/424)) ([16d8cdc](https://github.com/Avunu/frappe-nix/commit/16d8cdc90c39343c5e145a57697ad32061587968))
* **relock:** lock an app that pins two versions of one package ([#423](https://github.com/Avunu/frappe-nix/issues/423)) ([317a2e1](https://github.com/Avunu/frappe-nix/commit/317a2e14a4ad5d9255dc42ea960c0c14f0319cff))

## [3.2.0](https://github.com/Avunu/frappe-nix/compare/v3.1.4...v3.2.0) (2026-12-26)


### Features

* **runtime:** keep serving through the runtime's own restart ([#417](https://github.com/Avunu/frappe-nix/issues/417)) ([5d742ab](https://github.com/Avunu/frappe-nix/commit/5d742abd7fe4999e2f0c06bc8f0b8ed24c7c996b))

## [3.1.4](https://github.com/Avunu/frappe-nix/compare/v3.1.3...v3.1.4) (2026-12-24)


### Bug Fixes

* **deps:** bump https://github.com/astral-sh/uv-pre-commit ([#412](https://github.com/Avunu/frappe-nix/issues/412)) ([9381306](https://github.com/Avunu/frappe-nix/commit/93813061314e114345d84d5b56f90a90e007bc87))
* **deps:** bump the nix group with 3 updates ([#413](https://github.com/Avunu/frappe-nix/issues/413)) ([3aba331](https://github.com/Avunu/frappe-nix/commit/3aba331d673c73cfbde2708140a8236a209b6171))
* **devenv:** stop restarting healthy processes, and write assets.json whole ([#416](https://github.com/Avunu/frappe-nix/issues/416)) ([f760c9f](https://github.com/Avunu/frappe-nix/commit/f760c9f87a061173a6bc7e71549ede6ef7054036))

## [3.1.3](https://github.com/Avunu/frappe-nix/compare/v3.1.2...v3.1.3) (2026-12-22)


### Bug Fixes

* **deps:** bump googleapis/release-please-action ([#407](https://github.com/Avunu/frappe-nix/issues/407)) ([29e887f](https://github.com/Avunu/frappe-nix/commit/29e887f89c22a9126f42e33ebeb33b46c4c085b4))
* **node:** stop a --patch-dir path at a closing parenthesis ([#409](https://github.com/Avunu/frappe-nix/issues/409)) ([bf93421](https://github.com/Avunu/frappe-nix/commit/bf93421a559a9aadc655e8dcc4419dcfd9848e3c))

## [3.1.2](https://github.com/Avunu/frappe-nix/compare/v3.1.1...v3.1.2) (2026-12-21)


### Bug Fixes

* **provision:** pass sudo steps through; nothing runs sudo ([#404](https://github.com/Avunu/frappe-nix/issues/404)) ([6dd429f](https://github.com/Avunu/frappe-nix/commit/6dd429f046ef18edb8535893848a3c8ecdd50bfb))

## [3.1.1](https://github.com/Avunu/frappe-nix/compare/v3.1.0...v3.1.1) (2026-12-21)


### Bug Fixes

* **deps:** bump https://github.com/astral-sh/uv-pre-commit ([#399](https://github.com/Avunu/frappe-nix/issues/399)) ([1c94678](https://github.com/Avunu/frappe-nix/commit/1c9467883d62f7fe40a25112a1cc786828ff5298))
* **deps:** bump the nix group with 2 updates ([#400](https://github.com/Avunu/frappe-nix/issues/400)) ([7761f0b](https://github.com/Avunu/frappe-nix/commit/7761f0b70681e80f0521d1b007392eef24b643f0))
* **node:** link node_modules to the bench's real apps path when an app is a symlink ([#403](https://github.com/Avunu/frappe-nix/issues/403)) ([072b916](https://github.com/Avunu/frappe-nix/commit/072b91664b5fb3495eea8cfc9475539b4ec8bea4))

## [3.1.0](https://github.com/Avunu/frappe-nix/compare/v3.0.0...v3.1.0) (2026-12-18)


### Features

* **release:** derive a pnpm app's yarn.lock on the release branch ([#395](https://github.com/Avunu/frappe-nix/issues/395)) ([3aa7847](https://github.com/Avunu/frappe-nix/commit/3aa78471bebfb046488cd5327324329401f48043))


### Bug Fixes

* **presets:** add the version-16 overrides an app's relock needs ([#394](https://github.com/Avunu/frappe-nix/issues/394)) ([a1da08d](https://github.com/Avunu/frappe-nix/commit/a1da08d53ad23566c32d902e5da780d9b5d7aa70))

## [3.0.0](https://github.com/Avunu/frappe-nix/compare/v2.11.1...v3.0.0) (2026-12-18)


### Features

* **standards:** frappe-nix-tools on devops-nix's standards-core ([#387](https://github.com/Avunu/frappe-nix/issues/387)) ([feb64d6](https://github.com/Avunu/frappe-nix/commit/feb64d67de0607e4317600824864632fe2febd34))


### Bug Fixes

* **deps:** bump https://github.com/astral-sh/uv-pre-commit ([#383](https://github.com/Avunu/frappe-nix/issues/383)) ([c6f62da](https://github.com/Avunu/frappe-nix/commit/c6f62daf7f1da0ab300318287ef832c60be4f2c3))
* **deps:** bump the github-actions group across 1 directory with 5 updates ([#385](https://github.com/Avunu/frappe-nix/issues/385)) ([f4379ae](https://github.com/Avunu/frappe-nix/commit/f4379ae0ecec8987daed18651480a0abe6cd18fc))
* **deps:** bump the nix group across 1 directory with 3 updates ([#375](https://github.com/Avunu/frappe-nix/issues/375)) ([47f99be](https://github.com/Avunu/frappe-nix/commit/47f99be92377bc26edb09ede689614e620a047e7))
* **deps:** bump the nix group with 3 updates ([#389](https://github.com/Avunu/frappe-nix/issues/389)) ([d5f3330](https://github.com/Avunu/frappe-nix/commit/d5f3330861c6c1e51b678b844755c1b14eab8d50))
* **deps:** unblock the open Dependabot updates ([#381](https://github.com/Avunu/frappe-nix/issues/381)) ([319e1ce](https://github.com/Avunu/frappe-nix/commit/319e1cedb5e433d8a1d0b931e88d825b4ed833dc))
* **nixos:** give the bench wrapper the units' logging environment ([#391](https://github.com/Avunu/frappe-nix/issues/391)) ([795b7a5](https://github.com/Avunu/frappe-nix/commit/795b7a5f26dc2e2c0b1b1422cb8305e988ae62c8)), closes [#364](https://github.com/Avunu/frappe-nix/issues/364)

## [2.11.1](https://github.com/Avunu/frappe-nix/compare/v2.11.0...v2.11.1) (2026-12-17)


### Bug Fixes

* **bench:** search pnpm's hidden hoist for Sass includePaths ([#378](https://github.com/Avunu/frappe-nix/issues/378)) ([7ff619d](https://github.com/Avunu/frappe-nix/commit/7ff619d81ac9a00cb4522dc71738018143dd6ea9))
* **devenv:** start Mailpit with --database, not the removed --db-file ([#379](https://github.com/Avunu/frappe-nix/issues/379)) ([e8d275f](https://github.com/Avunu/frappe-nix/commit/e8d275f0f58976a922b251b53d9135494f7648c2))
* **sync:** a pnpm app needs no yarn.lock seed ([#373](https://github.com/Avunu/frappe-nix/issues/373)) ([1e81e9b](https://github.com/Avunu/frappe-nix/commit/1e81e9b98a8ca4a827a85f9c0fe7521a1a6f17d0))

## [2.11.0](https://github.com/Avunu/frappe-nix/compare/v2.10.3...v2.11.0) (2026-12-16)


### Features

* **ci:** replace the Attic binary cache with niks3, pushed with the job's OIDC token ([#367](https://github.com/Avunu/frappe-nix/issues/367)) ([f0f7304](https://github.com/Avunu/frappe-nix/commit/f0f7304b6ceab6df0f83fc3c92baa8d74288af67))
* **node:** accept a derived yarn.lock beside a pnpm-lock.yaml ([#354](https://github.com/Avunu/frappe-nix/issues/354)) ([a82247e](https://github.com/Avunu/frappe-nix/commit/a82247ee7678c3a722517c66fb5efd68f66201af))
* **node:** install yarn workspace members with their root ([#368](https://github.com/Avunu/frappe-nix/issues/368)) ([1341701](https://github.com/Avunu/frappe-nix/commit/13417015016fbfcc5941b9e7f1295f71eab71360))


### Bug Fixes

* **ci:** pin the nix-cache action at devops-nix v1.13.0 ([#372](https://github.com/Avunu/frappe-nix/issues/372)) ([761e11f](https://github.com/Avunu/frappe-nix/commit/761e11f9e974435b07252f466cc0b50ce3fe6f55))
* **deps:** bump https://github.com/astral-sh/uv-pre-commit ([#346](https://github.com/Avunu/frappe-nix/issues/346)) ([1f0ede8](https://github.com/Avunu/frappe-nix/commit/1f0ede8feae733c9f7bdefb32c78c388a1707865))
* **deps:** bump https://github.com/astral-sh/uv-pre-commit ([#357](https://github.com/Avunu/frappe-nix/issues/357)) ([b64b199](https://github.com/Avunu/frappe-nix/commit/b64b19917cf429fb228362cdd7190df66802cac3))
* **gate:** run script and frappe-types steps through the lock's package manager ([#356](https://github.com/Avunu/frappe-nix/issues/356)) ([9f2c058](https://github.com/Avunu/frappe-nix/commit/9f2c058242f3a6a6180a94ec33c3e3515948e809))
* **node:** discover node targets with devops-nix's candidates ([#365](https://github.com/Avunu/frappe-nix/issues/365)) ([3047f34](https://github.com/Avunu/frappe-nix/commit/3047f34c24c39564512236df76b58c98e5ff5c49))
* **node:** pack a git dependency's mirror tarball without hard links ([#345](https://github.com/Avunu/frappe-nix/issues/345)) ([fbb21ed](https://github.com/Avunu/frappe-nix/commit/fbb21ed91797f1686a475ae39146be5bd22ecc3d))
* **runtime:** close the source watcher's inotify instance before a re-exec ([#344](https://github.com/Avunu/frappe-nix/issues/344)) ([386b86f](https://github.com/Avunu/frappe-nix/commit/386b86f4f5de2ea27c6215aefba7e0106eef291d))
* **scaffold:** run managed hooks and scripts.check through the lock's package manager ([#355](https://github.com/Avunu/frappe-nix/issues/355)) ([ffe35f9](https://github.com/Avunu/frappe-nix/commit/ffe35f9d1940b7f4d5040a174d1511be41757c9a))

## [2.10.3](https://github.com/Avunu/frappe-nix/compare/v2.10.2...v2.10.3) (2026-12-04)


### Bug Fixes

* **deps:** hash a node lock's resolution fields, not the whole package.json ([#339](https://github.com/Avunu/frappe-nix/issues/339)) ([3f5f3ee](https://github.com/Avunu/frappe-nix/commit/3f5f3eef7abd118f967c2231253129f69aaa24a1))

## [2.10.2](https://github.com/Avunu/frappe-nix/compare/v2.10.1...v2.10.2) (2026-12-03)


### Bug Fixes

* **deps:** bump https://github.com/astral-sh/uv-pre-commit ([#334](https://github.com/Avunu/frappe-nix/issues/334)) ([972e361](https://github.com/Avunu/frappe-nix/commit/972e361b827171d39271b02be7492a1fe551af6e))
* **deps:** bump the nix group with 3 updates ([#337](https://github.com/Avunu/frappe-nix/issues/337)) ([3bfb45b](https://github.com/Avunu/frappe-nix/commit/3bfb45b4508125b71978c964afededf69cd92564))
* **frappe-test:** build missing assets before the site, from Nix in CI mode ([#330](https://github.com/Avunu/frappe-nix/issues/330)) ([9ba1b8b](https://github.com/Avunu/frappe-nix/commit/9ba1b8bdfb395f091601cd326cab3c63b87102b1))
* **python:** install a newer-macOS wheel on a Mac rather than a failing sdist ([#332](https://github.com/Avunu/frappe-nix/issues/332)) ([640bf2b](https://github.com/Avunu/frappe-nix/commit/640bf2b902f6ba9d1e289a8d60d8c0c1bb350dc7))
* **ratchet:** match ty: ignore with POSIX classes, not \s ([#328](https://github.com/Avunu/frappe-nix/issues/328)) ([3765873](https://github.com/Avunu/frappe-nix/commit/3765873b4378f4e1fb99d822d19e2b9cfed09184))

## [2.10.1](https://github.com/Avunu/frappe-nix/compare/v2.10.0...v2.10.1) (2026-12-01)


### Bug Fixes

* **app-standards:** ignore the dev virtualenv in .oxlintrc.json ([#327](https://github.com/Avunu/frappe-nix/issues/327)) ([bf8af31](https://github.com/Avunu/frappe-nix/commit/bf8af3144ee7d51cc2d31c96efd88be443a82312))
* **bench:** hand every command the wrapper redirects to its script ([#325](https://github.com/Avunu/frappe-nix/issues/325)) ([8f34bcf](https://github.com/Avunu/frappe-nix/commit/8f34bcf6ae0732aed8a1bbfacecf84eb1c7b04b1))
* **ci:** pin the docs check to site-docs v0.4.2, which raises its cap to 40 minutes ([#323](https://github.com/Avunu/frappe-nix/issues/323)) ([8f91d31](https://github.com/Avunu/frappe-nix/commit/8f91d310a9cec7483378534f528dace5c4ef4fc1))
* **deps:** bump https://github.com/astral-sh/uv-pre-commit ([#318](https://github.com/Avunu/frappe-nix/issues/318)) ([132a1d1](https://github.com/Avunu/frappe-nix/commit/132a1d16ee5d9a06edf0626df2225171b2b2a156))
* **deps:** give watchdog setuptools for its macOS sdist build ([#316](https://github.com/Avunu/frappe-nix/issues/316)) ([bf222d9](https://github.com/Avunu/frappe-nix/commit/bf222d9aa4f192edf738d78d606710c4ee02edb3))
* keep frappe-bench floored, and rebuild the direnv shell after a re-lock ([#326](https://github.com/Avunu/frappe-nix/issues/326)) ([3830867](https://github.com/Avunu/frappe-nix/commit/3830867a2cb8767c75f417f2cdd928dc5f0d9440))

## [2.10.0](https://github.com/Avunu/frappe-nix/compare/v2.9.2...v2.10.0) (2026-11-26)


### Features

* **ci:** let an Avunu reusable workflow call name its release tag ([#315](https://github.com/Avunu/frappe-nix/issues/315)) ([beeeb23](https://github.com/Avunu/frappe-nix/commit/beeeb23839d05625a31b6aaef3d49ab62aba534f))
* **nixos:** render PDFs with pdfkiln, a wkhtmltopdf drop-in on Chromium ([#309](https://github.com/Avunu/frappe-nix/issues/309)) ([5baa59d](https://github.com/Avunu/frappe-nix/commit/5baa59d6ca155c4923396e71204f2682a61c9c41))
* **standards:** add recommended@2.10 with a 7-day Dependabot cooldown ([#306](https://github.com/Avunu/frappe-nix/issues/306)) ([1cd652f](https://github.com/Avunu/frappe-nix/commit/1cd652fa38789d2aad5a691b32cd053d671825ca))


### Bug Fixes

* **apps:** stop reconcile copies that no run is waiting for ([#311](https://github.com/Avunu/frappe-nix/issues/311)) ([91d2ddd](https://github.com/Avunu/frappe-nix/commit/91d2dddb287da07576c3e79dc407fab19e9f1058))
* **ci:** give the selftests budgets that fit a loaded runner ([#310](https://github.com/Avunu/frappe-nix/issues/310)) ([86fe886](https://github.com/Avunu/frappe-nix/commit/86fe8867a18541536ad1bf6cfcaba997740ce7ab))
* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#303](https://github.com/Avunu/frappe-nix/issues/303)) ([353161f](https://github.com/Avunu/frappe-nix/commit/353161f95ceb69860ec34e0919b495e01e820e4b))
* **deps:** bump the github-actions group across 1 directory with 2 updates ([#313](https://github.com/Avunu/frappe-nix/issues/313)) ([8ebe1bf](https://github.com/Avunu/frappe-nix/commit/8ebe1bf44fd82d2ee46e993b4540cbb53c01222a))
* **deps:** bump the github-actions group with 2 updates ([#321](https://github.com/Avunu/frappe-nix/issues/321)) ([4b2c98e](https://github.com/Avunu/frappe-nix/commit/4b2c98ecc59a363b1bd896df4dbac0edc8a4a3b9))
* **deps:** bump the nix group with 2 updates ([#317](https://github.com/Avunu/frappe-nix/issues/317)) ([b9537e6](https://github.com/Avunu/frappe-nix/commit/b9537e69c1e30b04d570a9de665da33df4499056))
* **deps:** bump the nix group with 5 updates ([#300](https://github.com/Avunu/frappe-nix/issues/300)) ([0098ac7](https://github.com/Avunu/frappe-nix/commit/0098ac725589ef1800edeb128e130c279970df10))
* **migrate:** finish an interrupted rollback before snapshotting again ([#296](https://github.com/Avunu/frappe-nix/issues/296)) ([2e7e0b7](https://github.com/Avunu/frappe-nix/commit/2e7e0b72f797b0d9c186bd1423f6872c7e3ee538))
* **python:** point editable installs at the bench's absolute path ([#297](https://github.com/Avunu/frappe-nix/issues/297)) ([7d7b1c7](https://github.com/Avunu/frappe-nix/commit/7d7b1c73342cc06ad9c897dc458c1b8d49f88d50))
* relock and build Frappe's flow harness as a sub-package of the framework source ([#305](https://github.com/Avunu/frappe-nix/issues/305)) ([53a46f3](https://github.com/Avunu/frappe-nix/commit/53a46f30797c6ac9600e0f272249cae3513d6476))

## [2.9.2](https://github.com/Avunu/frappe-nix/compare/v2.9.1...v2.9.2) (2026-11-18)


### Bug Fixes

* **deps:** move nixpkgs forward to 2026-11-17 ([#298](https://github.com/Avunu/frappe-nix/issues/298)) ([295ce6f](https://github.com/Avunu/frappe-nix/commit/295ce6fb81e295028be587f1d3a957bbef903e4c))

## [2.9.1](https://github.com/Avunu/frappe-nix/compare/v2.9.0...v2.9.1) (2026-11-18)


### Bug Fixes

* **deps:** bump the github-actions group with 7 updates ([#294](https://github.com/Avunu/frappe-nix/issues/294)) ([73d3060](https://github.com/Avunu/frappe-nix/commit/73d3060c5fbf37e16da4fff985c53a2e619f4201))
* **deps:** bump the nix group across 1 directory with 9 updates ([#267](https://github.com/Avunu/frappe-nix/issues/267)) ([bcac200](https://github.com/Avunu/frappe-nix/commit/bcac2001d98700b163f5914e364e979fce715665))
* **python:** build Frappe's flow harness in the dev and production virtualenvs ([#288](https://github.com/Avunu/frappe-nix/issues/288)) ([4c54da6](https://github.com/Avunu/frappe-nix/commit/4c54da6bdbacec997dc1c4cef934765403098cd3))

## [2.9.0](https://github.com/Avunu/frappe-nix/compare/v2.8.0...v2.9.0) (2026-11-18)


### Features

* **app-standards:** hand an absorbed app's modules to the app that took them ([#292](https://github.com/Avunu/frappe-nix/issues/292)) ([a67183b](https://github.com/Avunu/frappe-nix/commit/a67183bb56b300fa5847cd504b0f9a698abb6923))
* **node:** build node targets that have link: dependencies ([#291](https://github.com/Avunu/frappe-nix/issues/291)) ([ca20fd0](https://github.com/Avunu/frappe-nix/commit/ca20fd05596da72c53834ea81e5662f4d47f070a))

## [2.8.0](https://github.com/Avunu/frappe-nix/compare/v2.7.0...v2.8.0) (2026-11-17)


### Features

* **release:** ship from a single release branch ([#287](https://github.com/Avunu/frappe-nix/issues/287)) ([59babef](https://github.com/Avunu/frappe-nix/commit/59babef48d2d8a0cfec083e2783ba1ebe798cf24))
* **sources:** add a repair app for a flake Nix cannot read ([#256](https://github.com/Avunu/frappe-nix/issues/256)) ([b90349e](https://github.com/Avunu/frappe-nix/commit/b90349e61c6e7e6eb4c617fd82e12c2082b8e67e))

## [2.7.0](https://github.com/Avunu/frappe-nix/compare/v2.6.2...v2.7.0) (2026-11-17)


### Features

* **ci:** release-driven frappe-nix rollout (rollout.yml) ([#281](https://github.com/Avunu/frappe-nix/issues/281)) ([4e6cb32](https://github.com/Avunu/frappe-nix/commit/4e6cb32672d0a23b2dd741c0ba73f21c40c851fb))


### Bug Fixes

* **ci:** keep the GitHub App's key off shared runners and away from app code ([#279](https://github.com/Avunu/frappe-nix/issues/279)) ([4968f02](https://github.com/Avunu/frappe-nix/commit/4968f0258fbc185bed379d1be3c0a3bd05b045a4))
* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#285](https://github.com/Avunu/frappe-nix/issues/285)) ([ab86dcc](https://github.com/Avunu/frappe-nix/commit/ab86dcce4eb36c145ed6fb16d4c4539d08fc68e2))

## [2.6.2](https://github.com/Avunu/frappe-nix/compare/v2.6.1...v2.6.2) (2026-11-17)


### Bug Fixes

* **app-standards:** keep Dependabot off frappe-nix reusable-workflow pins ([#278](https://github.com/Avunu/frappe-nix/issues/278)) ([66415f4](https://github.com/Avunu/frappe-nix/commit/66415f472e3cd24805b06b2bb3062e45cc160ea7))
* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#274](https://github.com/Avunu/frappe-nix/issues/274)) ([95597aa](https://github.com/Avunu/frappe-nix/commit/95597aa6070c001e2a6c9c21340e0b28983975a5))
* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#280](https://github.com/Avunu/frappe-nix/issues/280)) ([d7cb2d3](https://github.com/Avunu/frappe-nix/commit/d7cb2d367c19752eb6ba1055c7c3a33804eb6a29))
* **deps:** bump https://github.com/astral-sh/uv-pre-commit ([#270](https://github.com/Avunu/frappe-nix/issues/270)) ([89cce12](https://github.com/Avunu/frappe-nix/commit/89cce122150dd3d206169eb2f35660e819bf0fdc))
* unblock frappe-nix-tools, cover stale node locks, fix Dependabot drift report ([#276](https://github.com/Avunu/frappe-nix/issues/276)) ([b426566](https://github.com/Avunu/frappe-nix/commit/b426566fd5b97da06e4975b0265d1fdc3abb0498))

## [2.6.1](https://github.com/Avunu/frappe-nix/compare/v2.6.0...v2.6.1) (2026-11-11)


### Bug Fixes

* **frappe-test:** link the nix headless shell into the dev bench before apps install ([#268](https://github.com/Avunu/frappe-nix/issues/268)) ([e23cb4e](https://github.com/Avunu/frappe-nix/commit/e23cb4e36dfb19fff943dfbc6bbb4f9a566d06b4))

## [2.6.0](https://github.com/Avunu/frappe-nix/compare/v2.5.0...v2.6.0) (2026-11-10)


### Features

* **update:** bench-update moves apps with the shared sources pull ([#265](https://github.com/Avunu/frappe-nix/issues/265)) ([a94c76a](https://github.com/Avunu/frappe-nix/commit/a94c76abd778434e7e8521f715aa0eb4c8d9e107))

## [2.5.0](https://github.com/Avunu/frappe-nix/compare/v2.4.1...v2.5.0) (2026-11-10)


### Features

* **scaffold:** take oxlint desk and web globals from frappe-types' lint JSON ([#264](https://github.com/Avunu/frappe-nix/issues/264)) ([01ecc28](https://github.com/Avunu/frappe-nix/commit/01ecc287591717369bdb6fe772a1ec831c149207))


### Bug Fixes

* **gate:** replace a doctypes-mode copy in customizations mode ([#261](https://github.com/Avunu/frappe-nix/issues/261)) ([0c177bc](https://github.com/Avunu/frappe-nix/commit/0c177bc1716821514d4f2eb3543b6edf3b0378b4))

## [2.4.1](https://github.com/Avunu/frappe-nix/compare/v2.4.0...v2.4.1) (2026-11-08)


### Bug Fixes

* **standards:** let frappe-shots' quiet network ignore a Web Worker's script ([#258](https://github.com/Avunu/frappe-nix/issues/258)) ([3c91b80](https://github.com/Avunu/frappe-nix/commit/3c91b805e0350ea7624974e645467e27d01c1524))

## [2.4.0](https://github.com/Avunu/frappe-nix/compare/v2.3.0...v2.4.0) (2026-11-06)


### Features

* **app-standards:** require an add_to_apps_screen entry, so the About dialog shows the logo ([#254](https://github.com/Avunu/frappe-nix/issues/254)) ([988c9b3](https://github.com/Avunu/frappe-nix/commit/988c9b3543373140173d5a00145318d4055e0b43))

## [2.3.0](https://github.com/Avunu/frappe-nix/compare/v2.2.1...v2.3.0) (2026-11-05)


### Features

* **relock:** regenerate types/doctypes.d.ts in relock-plan after a nix bump ([#246](https://github.com/Avunu/frappe-nix/issues/246)) ([b4213b9](https://github.com/Avunu/frappe-nix/commit/b4213b9e3520cc9309603b7ff891d0bab4c12ca5))


### Bug Fixes

* **deps:** bump astral-sh/setup-uv ([#248](https://github.com/Avunu/frappe-nix/issues/248)) ([88857a8](https://github.com/Avunu/frappe-nix/commit/88857a8a55d8dc18c70cf19d2048cd4250d43527))
* **deps:** bump the pre-commit-hooks group with 2 updates ([#250](https://github.com/Avunu/frappe-nix/issues/250)) ([72fc7d8](https://github.com/Avunu/frappe-nix/commit/72fc7d804c598be89980c9a961fc7f2313e93a59))
* **overrides:** leave a static semgrep-core unpatched, so semgrep before 1.158.0 builds again ([#245](https://github.com/Avunu/frappe-nix/issues/245)) ([cb40958](https://github.com/Avunu/frappe-nix/commit/cb40958ca3f8a82d61a503609f937a0c8d23840e))
* **python:** lock and install every app's [tool.bench.dev-dependencies] in the dev env ([#247](https://github.com/Avunu/frappe-nix/issues/247)) ([f7f00cc](https://github.com/Avunu/frappe-nix/commit/f7f00cce15d0cf64a6f41494911efb8359f5343d))

## [2.2.1](https://github.com/Avunu/frappe-nix/compare/v2.2.0...v2.2.1) (2026-11-03)


### Bug Fixes

* **ci:** update Dependabot PRs without asking Dependabot to rebase ([#242](https://github.com/Avunu/frappe-nix/issues/242)) ([4f6067a](https://github.com/Avunu/frappe-nix/commit/4f6067abea11ea4f4e95ba5afdab0740092f5c5b))
* **overrides:** patch semgrep-core in one patchelf call, so semgrep 1.183.0 builds ([#241](https://github.com/Avunu/frappe-nix/issues/241)) ([b7713d3](https://github.com/Avunu/frappe-nix/commit/b7713d30c2dbe14b118ddbdead817821660d35e8))

## [2.2.0](https://github.com/Avunu/frappe-nix/compare/v2.1.0...v2.2.0) (2026-10-31)


### Features

* **ci:** let a profile auto-merge every bot PR and keep bot PRs up to date ([#234](https://github.com/Avunu/frappe-nix/issues/234)) ([de6fa0d](https://github.com/Avunu/frappe-nix/commit/de6fa0da642253cb962c275003cf3c8179f5fed6))
* **standards:** replace screenshots only past screenshots.change-threshold ([#233](https://github.com/Avunu/frappe-nix/issues/233)) ([33ad215](https://github.com/Avunu/frappe-nix/commit/33ad215c349e2183ad53ee2cc7f0ed5394df5967))


### Bug Fixes

* **deps:** bump https://github.com/astral-sh/uv-pre-commit ([#238](https://github.com/Avunu/frappe-nix/issues/238)) ([c9714e5](https://github.com/Avunu/frappe-nix/commit/c9714e5b1d5b11b8469beb03d73f5c88346da47c))
* **ports:** check the port lease with a flock, not a Python start-up ([#235](https://github.com/Avunu/frappe-nix/issues/235)) ([318d850](https://github.com/Avunu/frappe-nix/commit/318d8508bd50d30cbc5229e9ec015f51a057e704))
* **ports:** run the port-lease tool isolated, so its start-up never lists /nix/store ([#237](https://github.com/Avunu/frappe-nix/issues/237)) ([820fbb5](https://github.com/Avunu/frappe-nix/commit/820fbb5aaf23431f564d3c503d82a9b64c1d6415))
* **release:** move the release branch with the GitHub App when the release changes workflows ([#231](https://github.com/Avunu/frappe-nix/issues/231)) ([9fc4e9d](https://github.com/Avunu/frappe-nix/commit/9fc4e9de4f21b8f7e5fe986166142096ac5b5a21))

## [2.1.0](https://github.com/Avunu/frappe-nix/compare/v2.0.0...v2.1.0) (2026-10-31)


### Features

* **app-standards:** run Vue's TypeScript tooling on a managed TypeScript 5 alias ([#225](https://github.com/Avunu/frappe-nix/issues/225)) ([b28f8d1](https://github.com/Avunu/frappe-nix/commit/b28f8d1e0ac99711dee823da08e101e800df44b9))
* **ci:** let bot pushes and PRs use a GitHub App token named by ci.github-app ([#228](https://github.com/Avunu/frappe-nix/issues/228)) ([eb406f5](https://github.com/Avunu/frappe-nix/commit/eb406f59476ebe60819d594513f27c8043d1d805))
* **node:** pnpm apps install and build through lib.node ([#223](https://github.com/Avunu/frappe-nix/issues/223)) ([2ce52f0](https://github.com/Avunu/frappe-nix/commit/2ce52f0d66feadee372577cdfbc0c3f590dc249e))


### Bug Fixes

* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#222](https://github.com/Avunu/frappe-nix/issues/222)) ([ac41cbb](https://github.com/Avunu/frappe-nix/commit/ac41cbb66ba58d94ba22cb7ac19017268c998bab))
* **migrate:** write installed_apps with raw SQL, so a cold site renames ([#227](https://github.com/Avunu/frappe-nix/issues/227)) ([aed5cc2](https://github.com/Avunu/frappe-nix/commit/aed5cc227cfbe4c41f7b5165a61bcc5470ef1602))
* **runtime:** trust the proxy's forwarded headers on a unix socket ([#229](https://github.com/Avunu/frappe-nix/issues/229)) ([2d1cb3f](https://github.com/Avunu/frappe-nix/commit/2d1cb3fbe8dfa61817060c14a4c870a01150b738))
* **sync:** leave module needs to the org profile until it is locked ([#224](https://github.com/Avunu/frappe-nix/issues/224)) ([a144109](https://github.com/Avunu/frappe-nix/commit/a144109df32c36aff29246c7d46d3e1f4c429898))

## [2.0.0](https://github.com/Avunu/frappe-nix/compare/v1.5.0...v2.0.0) (2026-10-29)


### Features

* **bench:** a bare bench install-app opens the store as its picker ([#217](https://github.com/Avunu/frappe-nix/issues/217)) ([a0610bc](https://github.com/Avunu/frappe-nix/commit/a0610bcc9e0d742fff4da8b31743f0d5df42fdbd))
* **cli:** stop reading the 1.x environment variables and flags (FRAPPE_* renamed to FRAPPE_NIX_*, the scheduler guard names, frappe-init --frappe-version and --site, provision-site, lib.frappeSecrets, the pythonOverrides fixes); see docs/development/upgrading.md, 1.x to 2.0, step 4 ([ef2b600](https://github.com/Avunu/frappe-nix/commit/ef2b600928c47e5197ff36d05c4fdc5acd5a1434))
* **containers:** the images run as frappe, uid and gid 1000, by default (containers.nonRoot); chown the volumes a root image wrote once, see docs/development/upgrading.md, 1.x to 2.0, step 7 ([ef2b600](https://github.com/Avunu/frappe-nix/commit/ef2b600928c47e5197ff36d05c4fdc5acd5a1434))
* **devenv:** remove the 1.x dev shell option aliases (benchName, siteName, restore.withFiles, runtime.dev, assets.reassert, devguard.mail, devguard.scheduler) and containers.aliases; see docs/development/upgrading.md, 1.x to 2.0, step 2 ([ef2b600](https://github.com/Avunu/frappe-nix/commit/ef2b600928c47e5197ff36d05c4fdc5acd5a1434))
* **nixos:** remove services.frappe, extraConfig and extraConfigFiles, and make db_name and db_type module-owned in sites.&lt;fqdn&gt;.settings; see docs/development/upgrading.md, 1.x to 2.0, step 3 ([ef2b600](https://github.com/Avunu/frappe-nix/commit/ef2b600928c47e5197ff36d05c4fdc5acd5a1434))
* **nixos:** services.frappe-nix.hardening.enable defaults to true, so every unit runs under python-devops-nix's hardening baseline; see docs/development/upgrading.md, 1.x to 2.0, step 6 ([ef2b600](https://github.com/Avunu/frappe-nix/commit/ef2b600928c47e5197ff36d05c4fdc5acd5a1434))
* **standards:** add dependabot.ignore for ignore conditions on the managed Dependabot entries ([#207](https://github.com/Avunu/frappe-nix/issues/207)) ([ae1b903](https://github.com/Avunu/frappe-nix/commit/ae1b90370dd9def432126056eda82d732790c92f))
* turn on hardening and non-root images by default, and remove every 1.x alias ([#212](https://github.com/Avunu/frappe-nix/issues/212)) ([ef2b600](https://github.com/Avunu/frappe-nix/commit/ef2b600928c47e5197ff36d05c4fdc5acd5a1434))


### Bug Fixes

* **assets:** skip frappe's prebuilt-asset download in builtBench ([#210](https://github.com/Avunu/frappe-nix/issues/210)) ([d455ecf](https://github.com/Avunu/frappe-nix/commit/d455ecf502e37f9a9a28eb25e6fbe004be6585d1))
* **deps:** bump https://github.com/astral-sh/uv-pre-commit ([#218](https://github.com/Avunu/frappe-nix/issues/218)) ([0d0a42a](https://github.com/Avunu/frappe-nix/commit/0d0a42ad07c8a67276bbe26beed2158ac748de0c))
* **deps:** bump the github-actions group with 2 updates ([#220](https://github.com/Avunu/frappe-nix/issues/220)) ([c9ecc01](https://github.com/Avunu/frappe-nix/commit/c9ecc01a7c40d6de9e19ff58c6a3ae93f6a79b1f))
* **devguard:** force cloud_storage's local mode where frappe.init reads frappe.config ([#204](https://github.com/Avunu/frappe-nix/issues/204)) ([71a59a9](https://github.com/Avunu/frappe-nix/commit/71a59a99229a863cd2a4fe2cf23362f56c26bd17))
* **relock:** lock frappe-runtime at the frappe-nix revision flake.lock pins, not the branch head ([#214](https://github.com/Avunu/frappe-nix/issues/214)) ([2af12d1](https://github.com/Avunu/frappe-nix/commit/2af12d17bd96ef0637a0279dc0847c2a20251235))
* **restore:** print bench restore --help before reading the configuration, so the usage reads without FRAPPE_NIX_CLI_CONFIG and python-devops-nix's command-flags check can run it in the build sandbox ([b11ccbe](https://github.com/Avunu/frappe-nix/commit/b11ccbe6b242cd03351a6133daee7e7d8afa47c9))

## [1.5.0](https://github.com/Avunu/frappe-nix/compare/v1.4.1...v1.5.0) (2026-10-28)


### Features

* **ci:** comment test reports and check failures on pull requests, and push pre-commit fixes ([#185](https://github.com/Avunu/frappe-nix/issues/185)) ([2ffd8a5](https://github.com/Avunu/frappe-nix/commit/2ffd8a5b119c8fdc18ed261eb5c62b6672e74929))
* **cli:** bench ui, the dev shell's menu, with a store for Frappe apps ([#203](https://github.com/Avunu/frappe-nix/issues/203)) ([798eca7](https://github.com/Avunu/frappe-nix/commit/798eca73a7eb8388eccf72f8d1a3bf1bae2c5031))
* **standards:** link the documentation site from the generated README ([#193](https://github.com/Avunu/frappe-nix/issues/193)) ([527a24d](https://github.com/Avunu/frappe-nix/commit/527a24da073ecae76e0e6eb7224d59e558d3d541))


### Bug Fixes

* build on current nixpkgs, where minio-client is refused as insecure ([#200](https://github.com/Avunu/frappe-nix/issues/200)) ([d0ea173](https://github.com/Avunu/frappe-nix/commit/d0ea17391dc6d3cb1a0117bb5af68549d8b08747))
* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#184](https://github.com/Avunu/frappe-nix/issues/184)) ([d928def](https://github.com/Avunu/frappe-nix/commit/d928defdaaeb53f87be527aad9bce0837f7f0674))
* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#192](https://github.com/Avunu/frappe-nix/issues/192)) ([758138d](https://github.com/Avunu/frappe-nix/commit/758138dc137071720259dd00e0d7c1d5a80acf03))
* **deps:** bump the github-actions group across 1 directory with 3 updates ([#202](https://github.com/Avunu/frappe-nix/issues/202)) ([7199cd0](https://github.com/Avunu/frappe-nix/commit/7199cd067e6251e04d5699410c1b2d08f77f601f))
* **devguard:** stop requiring frappe_providers' migrator re-export, gone in Frappe 16.53 ([#196](https://github.com/Avunu/frappe-nix/issues/196)) ([c883089](https://github.com/Avunu/frappe-nix/commit/c883089efec3963642e04b004593fc85c9b74aed))
* **relock:** reconcile the root and refresh frappe-runtime's pin before locking; correct pypika-stubs' metadata ([#198](https://github.com/Avunu/frappe-nix/issues/198)) ([c13c662](https://github.com/Avunu/frappe-nix/commit/c13c662b420a42f59480b7f489a0743e0910de4d))
* **standards:** make a self-hosted workspace writable before checkout ([#194](https://github.com/Avunu/frappe-nix/issues/194)) ([0bd778d](https://github.com/Avunu/frappe-nix/commit/0bd778d97a1b9fba4968a37777091692c1a74514))
* **update:** refresh frappe-runtime's git pin whenever bench update or update-deps re-locks ([#195](https://github.com/Avunu/frappe-nix/issues/195)) ([9cbbfff](https://github.com/Avunu/frappe-nix/commit/9cbbfff4f3ac1ce6cbe0e0219617b610b057c73c))

## [1.4.1](https://github.com/Avunu/frappe-nix/compare/v1.4.0...v1.4.1) (2026-10-25)


### Bug Fixes

* **standards:** link the marketplace in the README only when the app sets listing.approved ([#189](https://github.com/Avunu/frappe-nix/issues/189)) ([6942d45](https://github.com/Avunu/frappe-nix/commit/6942d45186f80d082a673ed070ef1067c483a62d))

## [1.4.0](https://github.com/Avunu/frappe-nix/compare/v1.3.0...v1.4.0) (2026-10-23)


### Features

* **nixos:** keep db_name and db_type overridable through 1.x, with a warning ([99ec77b](https://github.com/Avunu/frappe-nix/commit/99ec77b05f4c698ee145ded70c9151af7b158efe))
* **nixos:** make a site's settings an RFC 42 block holding the computed site_config keys ([7aaa2b5](https://github.com/Avunu/frappe-nix/commit/7aaa2b59f688e169c3ec866a3d712fe8785facac))


### Bug Fixes

* **runtime:** accept any 5.x python-socketio and 4.x python-engineio, as Frappe v16 now needs ([#188](https://github.com/Avunu/frappe-nix/issues/188)) ([c8ca4be](https://github.com/Avunu/frappe-nix/commit/c8ca4be5da3b3f7230b34514e4fe44ed774b8d70))
* **standards:** pin oxfmt tabWidth to 2 so oxfmt 0.74 stops taking it from .editorconfig ([#187](https://github.com/Avunu/frappe-nix/issues/187)) ([ae70ef1](https://github.com/Avunu/frappe-nix/commit/ae70ef100245d5158022dfc5116277413422236f))

## [1.3.0](https://github.com/Avunu/frappe-nix/compare/v1.2.1...v1.3.0) (2026-10-23)


### Features

* **provision:** bench provision in Python, provision-site its alias (Track D, D5) ([492d966](https://github.com/Avunu/frappe-nix/commit/492d966baabf617de7de81d58c918e7bc549248c))


### Bug Fixes

* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#172](https://github.com/Avunu/frappe-nix/issues/172)) ([b35ce7f](https://github.com/Avunu/frappe-nix/commit/b35ce7f6c8587c53012fa80de6b17a89c68e1332))
* **devenv:** keep nested frontends' node_modules through app mode's refresh of the pinned apps ([bf9f7e5](https://github.com/Avunu/frappe-nix/commit/bf9f7e5598db71a4a413ff1970a5557f978147eb))
* **devenv:** refresh the app bench when the app under development is renamed ([a679964](https://github.com/Avunu/frappe-nix/commit/a6799640eccced2099f02cc91be16d6a2da1616c))
* **runtime:** keep the dev server up when the host is out of inotify watches ([#176](https://github.com/Avunu/frappe-nix/issues/176)) ([72fefce](https://github.com/Avunu/frappe-nix/commit/72fefce5e77e99b23cc57363a17e0e44c4e4e83a))
* **standards:** put prek on PATH in an opted-in app's dev shell, for the README's `prek install` ([#170](https://github.com/Avunu/frappe-nix/issues/170)) ([2f3a525](https://github.com/Avunu/frappe-nix/commit/2f3a52550ec2b461a7c5631aafc12a8cddb316a1))
* **standards:** say `nix develop -c` when frappe-shots or frappe-demo runs outside the dev shell ([#169](https://github.com/Avunu/frappe-nix/issues/169)) ([0ef3305](https://github.com/Avunu/frappe-nix/commit/0ef3305f3c58278463ebd33082d295012ba88878))
* **standards:** start frappe-shots' chromium in a short run directory when TMPDIR is long ([#168](https://github.com/Avunu/frappe-nix/issues/168)) ([9e85fd1](https://github.com/Avunu/frappe-nix/commit/9e85fd111ced7b02f503e30dc2be283cf217c9ff))

## [1.2.1](https://github.com/Avunu/frappe-nix/compare/v1.2.0...v1.2.1) (2026-10-22)


### Bug Fixes

* **app-tools:** frappe-nix-tools builds at 1.2.0 (its requires-frappe-nix test had pinned &lt;1.2) ([d7ef1e7](https://github.com/Avunu/frappe-nix/commit/d7ef1e786a515d8cca3b493caa9f87f9415681c5))
* **ci:** app-marketplace saves the uv cache only on GitHub-hosted runners ([b6f6cf9](https://github.com/Avunu/frappe-nix/commit/b6f6cf9565df435fb27ec5e89649100682ff619f))

## [1.2.0](https://github.com/Avunu/frappe-nix/compare/v1.1.1...v1.2.0) (2026-10-22)


### Features

* **containers:** container-&lt;role&gt; packages, OCI labels, healthchecks, opt-in non-root user ([144218c](https://github.com/Avunu/frappe-nix/commit/144218c83c81d4db7e421950cba5c3e535bd20f5))
* **deps:** node-locks, node-modules, bench-patches and setup requirements in Python (Track D, D4) ([33b5327](https://github.com/Avunu/frappe-nix/commit/33b53274acce2696a98cab3d7f0af03aba18941b))
* **devenv:** link .venv and a generated pyrightconfig.json for editors (frappe-nix.ide) ([#156](https://github.com/Avunu/frappe-nix/issues/156)) ([f4477b1](https://github.com/Avunu/frappe-nix/commit/f4477b1c3f63be14ca801abbbe202c12d659c109))
* **devenv:** seed .vscode only in bench mode by default (ide.vscodeSettings): ([f4477b1](https://github.com/Avunu/frappe-nix/commit/f4477b1c3f63be14ca801abbbe202c12d659c109))
* **journald:** build frappe_journald on python-devops-nix's formatter core ([d96ccf0](https://github.com/Avunu/frappe-nix/commit/d96ccf0d41c68e8bcbf6a045710a3e180b1c9abc))
* **nixos:** adopt python-devops-nix's production pieces (hardening, migrate, sockets, nginx) ([d96ccf0](https://github.com/Avunu/frappe-nix/commit/d96ccf0d41c68e8bcbf6a045710a3e180b1c9abc))
* **nixos:** adopt python-devops-nix's production pieces (hardening, migrate, sockets, nginx) ([#151](https://github.com/Avunu/frappe-nix/issues/151)) ([d96ccf0](https://github.com/Avunu/frappe-nix/commit/d96ccf0d41c68e8bcbf6a045710a3e180b1c9abc))
* **nixos:** make the unit sandbox opt-in with hardening.enable through 1.x ([d96ccf0](https://github.com/Avunu/frappe-nix/commit/d96ccf0d41c68e8bcbf6a045710a3e180b1c9abc))
* **update:** bench-update, update-deps and relock in Python, one relock entry point (Track D, D4) ([68ccf7b](https://github.com/Avunu/frappe-nix/commit/68ccf7b41ecf1d5b0bc9c6ef14e39ebf30ae8c42))


### Bug Fixes

* **app-tools:** treat a down whose process-compose exits before replying as stopped ([#162](https://github.com/Avunu/frappe-nix/issues/162)) ([f925b19](https://github.com/Avunu/frappe-nix/commit/f925b1991844a3d155176f87432aa5818b4217e6))
* **ci:** app workflows hash yarn.lock in a step, and give self-hosted runs room ([#161](https://github.com/Avunu/frappe-nix/issues/161)) ([2f9c53d](https://github.com/Avunu/frappe-nix/commit/2f9c53d7e9a8f47475389f34b6c889fb6ce2b312))
* **containers:** let bench start in images that have no git ([bea89e8](https://github.com/Avunu/frappe-nix/commit/bea89e88bd3035349fcc18dc748b2a16715a8843))
* **containers:** start the split set's scheduler and workers without bench ([ec5c731](https://github.com/Avunu/frappe-nix/commit/ec5c731c1983e779f28c9d747b3fa21d1c22e020))
* **containers:** write the Redis URLs bench-wide, so split workers find the queue ([638fabd](https://github.com/Avunu/frappe-nix/commit/638fabd1d26a25f0756c797ec2cc2f10408e0c10))
* **deps:** bump the github-actions group across 1 directory with 2 updates ([4665aaf](https://github.com/Avunu/frappe-nix/commit/4665aafbbf8141c8dac948ef41417847512f9177))
* **deps:** bump the nix group with 6 updates ([#163](https://github.com/Avunu/frappe-nix/issues/163)) ([8155aa2](https://github.com/Avunu/frappe-nix/commit/8155aa2f35ea6ee6f68f4dcb9c3da0e5f3f2c3ba))
* **nixos,runtime:** bind-mount the scheduler lock; survive a failing start ([11e52a7](https://github.com/Avunu/frappe-nix/commit/11e52a7237cbb3d058db276ea1ff871b6b8b35bc))
* **nixos:** own the scheduler lock's bind destination ([ff95644](https://github.com/Avunu/frappe-nix/commit/ff9564496a08ad6d49f8387e9438135a53f9f2a4))
* **standards:** build mysqlclient's listing check from a writable copy of its source ([#167](https://github.com/Avunu/frappe-nix/issues/167)) ([215081d](https://github.com/Avunu/frappe-nix/commit/215081d3889773953a474b5feebe79c93a82b982))

## [1.1.1](https://github.com/Avunu/frappe-nix/compare/v1.1.0...v1.1.1) (2026-10-21)


### Bug Fixes

* **ci:** probe a bench with ping, and cancel superseded runs on the shared host ([5ce00d1](https://github.com/Avunu/frappe-nix/commit/5ce00d14a46af5e039673abd1345b3fc407ae591))
* **devenv:** latch readiness so one failed probe never skips nginx ([eb36543](https://github.com/Avunu/frappe-nix/commit/eb36543ec163906f5c1bb255cb119465e6d15637))
* **gate:** build L9's wheels from trees with mtimes a ZIP can carry ([4e7fcae](https://github.com/Avunu/frappe-nix/commit/4e7fcae0555e887894eb4c349d2464ae7762c494))
* **gate:** install frappe's node_modules into a writable tree, never the store ([81df8ab](https://github.com/Avunu/frappe-nix/commit/81df8ab09e60960860944251da7c89ac571e2e63))
* **gate:** report a semgrep scan with no JSON as an environment error ([16ffba4](https://github.com/Avunu/frappe-nix/commit/16ffba4f8908305dbed2b78271015dee77336b90))

## [1.1.0](https://github.com/Avunu/frappe-nix/compare/v1.0.2...v1.1.0) (2026-10-20)


### Features

* **apps:** add bench-rename-app, the bench's half of renaming an app ([0f5cbc8](https://github.com/Avunu/frappe-nix/commit/0f5cbc8b8673f18a61f111429639a78ceb5a04b6))
* **ci:** let apps run the reusable workflows on a self-hosted NixOS runner ([#140](https://github.com/Avunu/frappe-nix/issues/140)) ([11d0cf9](https://github.com/Avunu/frappe-nix/commit/11d0cf9705ed0f53cb6f2692445b58fe065ade4c))
* **devenv:** lease dev-shell ports at devenv up so concurrent benches never collide ([#144](https://github.com/Avunu/frappe-nix/issues/144)) ([85f2c67](https://github.com/Avunu/frappe-nix/commit/85f2c670c714541642f129aa0244e65d83fd1359))


### Bug Fixes

* **ci:** give each selftest job its own port offset ([#143](https://github.com/Avunu/frappe-nix/issues/143)) ([8152cbf](https://github.com/Avunu/frappe-nix/commit/8152cbfc5ee61b833f3c1335a74bea3a6be3989d))
* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#145](https://github.com/Avunu/frappe-nix/issues/145)) ([e1f14fa](https://github.com/Avunu/frappe-nix/commit/e1f14fa1c49b37d05bcc02b5e37b252c0b4bfcb1))
* **devguard:** give the devguard source tree a store path, not a context-less string ([7051e43](https://github.com/Avunu/frappe-nix/commit/7051e4320c27323fd60c47bca4539bc096716877))
* **submodules:** check out a fresh clone's apps before Nix evaluates the bench ([9fc882a](https://github.com/Avunu/frappe-nix/commit/9fc882a2f5c36fc6481f496deb5ee72bcef8ac42))
* **submodules:** give checks.bootstrap-lock its lock as a value, not a toFile path ([de7b17a](https://github.com/Avunu/frappe-nix/commit/de7b17aa435d3d3819969424685ab47f43d86300))

## [1.0.2](https://github.com/Avunu/frappe-nix/compare/v1.0.1...v1.0.2) (2026-10-19)


### Bug Fixes

* **ratchet:** compare a renamed package's entries under its new name ([#138](https://github.com/Avunu/frappe-nix/issues/138)) ([c1ad546](https://github.com/Avunu/frappe-nix/commit/c1ad546b08709b17c4b2a167974b00dfa941a10a))

## [1.0.1](https://github.com/Avunu/frappe-nix/compare/v1.0.0...v1.0.1) (2026-10-19)


### Bug Fixes

* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#136](https://github.com/Avunu/frappe-nix/issues/136)) ([83046cb](https://github.com/Avunu/frappe-nix/commit/83046cbf8c2a30da91b7da3e1135e744e06552f0))
* **sync:** report a missing [project].description before relock ([#135](https://github.com/Avunu/frappe-nix/issues/135)) ([72711db](https://github.com/Avunu/frappe-nix/commit/72711db211e8f1aeb3787aa05f8c78a7ea8b094a))

## 1.0.0 (2026-10-18)


### Features

* `nix run` bench initializer (bench init equivalent) ([8e3cb18](https://github.com/Avunu/frappe-nix/commit/8e3cb182fec22279791f26993fdf58ffa5c4290c))
* add NixOS service module, migrate yarn2nix, fix mysqlclient ([eda4da7](https://github.com/Avunu/frappe-nix/commit/eda4da780bc21bc28d7d5e314f11cfb015628641))
* added packages frappe/utils/backups.py needs ([31b00b1](https://github.com/Avunu/frappe-nix/commit/31b00b1f552c6317e1e890285d380d5100b6bbd8))
* adopt Track B's names (name, defaultSite, services.frappe-nix, settings, FRAPPE_NIX_*) ([#123](https://github.com/Avunu/frappe-nix/issues/123)) ([cb05f42](https://github.com/Avunu/frappe-nix/commit/cb05f4247302e12363d400b0675e483c43459400))
* **app-mode:** develop one Frappe app from its own repository ([ec60c12](https://github.com/Avunu/frappe-nix/commit/ec60c129fb4ef7b83d6b05641a9cb5dfcf45914e))
* **app-mode:** develop one Frappe app from its own repository ([98a30bb](https://github.com/Avunu/frappe-nix/commit/98a30bb41264667450fad3076b460151ef48d588))
* **apps:** sources and apps commands in Python (Track D, D3) ([#131](https://github.com/Avunu/frappe-nix/issues/131)) ([5070baa](https://github.com/Avunu/frappe-nix/commit/5070baa2f49b8c38f601df5badc041720cd47c7c))
* auto bench migration via shell hook ([43dd790](https://github.com/Avunu/frappe-nix/commit/43dd790147a8982da765f41d3a25d3adf4ed098a))
* bench cli for prod enviro ([64e07b9](https://github.com/Avunu/frappe-nix/commit/64e07b912f82431ca608f8cee58221fb87c823dc))
* **bench:** full teardown for `bench uninstall-app` ([561b7d7](https://github.com/Avunu/frappe-nix/commit/561b7d73c0d71db64fc75dc6c395efe278ee975a))
* **bench:** let a workspace skip a nested frontend ([a9051a8](https://github.com/Avunu/frappe-nix/commit/a9051a8bb6a0e54c6951d1be66bd64eedcf92d86))
* **bench:** let a workspace skip a nested frontend ([6b303ec](https://github.com/Avunu/frappe-nix/commit/6b303ec8caa0ac04ef63def7be9f572133cdefe6))
* catch-all Mailpit interception for dev benches ([af83c4d](https://github.com/Avunu/frappe-nix/commit/af83c4df18ddd68b0d4517b67dc2691018f78dfb))
* catch-all Mailpit interception for dev benches ([e9dd203](https://github.com/Avunu/frappe-nix/commit/e9dd2036b471c95f7a5eeda8a07a0af9b51d5f5b))
* **devenv:** adopt the development shell option tree (watch, mailpit, devguard, ports) ([#124](https://github.com/Avunu/frappe-nix/issues/124)) ([ad75379](https://github.com/Avunu/frappe-nix/commit/ad7537909d75513fbffa4a708ef80449f00314cf))
* **devenv:** clone apps as partial clones that can switch branches ([7cbb2d0](https://github.com/Avunu/frappe-nix/commit/7cbb2d0c1d417878e383b562e7da070c5707b47b))
* **devenv:** reconcile app-install and asset-shadow drift ([#32](https://github.com/Avunu/frappe-nix/issues/32)) ([b08ec1c](https://github.com/Avunu/frappe-nix/commit/b08ec1cda5ffae967333b9856b72f13b8984b900))
* **devenv:** run several benches at once over unix sockets ([1d14d99](https://github.com/Avunu/frappe-nix/commit/1d14d99a5c511d7dae3092a9e558d2091f4540b3))
* **devenv:** verify and repair node dependencies; bench setup requirements ([8e78007](https://github.com/Avunu/frappe-nix/commit/8e78007ff12ab386883171091e2207db387ce49c))
* **devguard:** adopt python-devops-nix's devguard core (Phase 3) ([#112](https://github.com/Avunu/frappe-nix/issues/112)) ([b9a509d](https://github.com/Avunu/frappe-nix/commit/b9a509dfd781b1b23a0aedf1443d80b3d4c604f2))
* **devguard:** block backup egress and production-reaching scheduled jobs ([901f759](https://github.com/Avunu/frappe-nix/commit/901f75934282d4cf68e9f359df7296de6d01e4ae))
* **devguard:** guard object storage, integration HTTP, Google, webhooks, Plaid ([7fea81e](https://github.com/Avunu/frappe-nix/commit/7fea81ee886837a9bb9ba7f377334f6d83b19f2d))
* **devguard:** let an app relax a guard for its test runs only ([#132](https://github.com/Avunu/frappe-nix/issues/132)) ([36ec9b0](https://github.com/Avunu/frappe-nix/commit/36ec9b090b43d9927a9a05ce05a56f037d0d5fca))
* **devguard:** push mode for the object store — additive-only S3 ([3459eeb](https://github.com/Avunu/frappe-nix/commit/3459eeb10a445f2813c58024a210ecefc9927f18))
* **devguard:** push mode for the object store — additive-only S3 ([d13d69e](https://github.com/Avunu/frappe-nix/commit/d13d69e58b357386a1741d3cc28cd6cb6675a108))
* **devguard:** refuse every outbound connection from a dev bench (egress) ([#82](https://github.com/Avunu/frappe-nix/issues/82)) ([68caed8](https://github.com/Avunu/frappe-nix/commit/68caed8c0de6af89c38d4802f0108af9032f4d4f))
* **dev:** lint and type-check frappe-nix with its own tooling ([#57](https://github.com/Avunu/frappe-nix/issues/57)) ([9e63c96](https://github.com/Avunu/frappe-nix/commit/9e63c96bd8fcedaed148e979550e497d9a9842b5))
* extraPackages option plumbed through devenv.nix → lib/bench.nix → modules/nixos.nix (+ README), so one flake option now reaches both the dev shell and the production container ([b6768f7](https://github.com/Avunu/frappe-nix/commit/b6768f702d2795c907dcb2b84344a0c7890923d5))
* generate node hashes automatically ([a6cd509](https://github.com/Avunu/frappe-nix/commit/a6cd509cfd3d95232176b2fc4c0bb017a7a2acaf))
* implement safe deploy-time migration with rollback and maintenance mode ([fca02ff](https://github.com/Avunu/frappe-nix/commit/fca02ff2ba30b95fec2d0c27822913315ab1c3dd))
* **init:** frappe-init in Python, with the scaffolder conventions ([#108](https://github.com/Avunu/frappe-nix/issues/108)) ([fba9bb0](https://github.com/Avunu/frappe-nix/commit/fba9bb0cfc0de4c342d06388a8184179522f13d5))
* **init:** migrate an existing bench in place, not just scaffold a new one ([99b1f00](https://github.com/Avunu/frappe-nix/commit/99b1f00b7972aeeeeabe0d64b05f5e18709be65c))
* **init:** migrate an existing bench in place, not just scaffold a new one ([b6b2f8d](https://github.com/Avunu/frappe-nix/commit/b6b2f8da30e2f17e38c1298d11a465b48dd88a66))
* **init:** reconcile frappe-runtime into the bench like frappe-bench ([6569a37](https://github.com/Avunu/frappe-nix/commit/6569a376f7090449cd1260812418ddf82fa46515))
* **init:** reconcile frappe-runtime into the bench like frappe-bench ([cd44521](https://github.com/Avunu/frappe-nix/commit/cd4452124ddc46497eeb72ae4987eefea49386c5))
* **init:** scaffold secrets/, and report a committed site_config.json ([ba5cbb8](https://github.com/Avunu/frappe-nix/commit/ba5cbb8df5ff3f734dac0393576999782637abf4))
* journald-native logging -- journal fields, priorities, JSON access log ([7fe7d54](https://github.com/Avunu/frappe-nix/commit/7fe7d5458ce987a97c4ed339b92387177b5fa03a))
* **journald:** frappe_journald graft -- priorities for Frappe and bench logs ([d30c8c1](https://github.com/Avunu/frappe-nix/commit/d30c8c19b7831f91f8466452b729ad38e676f45b))
* managed app registry ([e84fca4](https://github.com/Avunu/frappe-nix/commit/e84fca4f9919474ad9f0325fcd248f613591799f))
* managed app registry ([f318756](https://github.com/Avunu/frappe-nix/commit/f31875658d42f3fc4f0bea6c4aa805a701c3fee3))
* **migrate:** alter large tables online ahead of bench migrate ([#53](https://github.com/Avunu/frappe-nix/issues/53)) ([96145f7](https://github.com/Avunu/frappe-nix/commit/96145f7c51d0b32eaedde3f404e6b1fb60505c34))
* more setuptools package dependancies ([a4864e9](https://github.com/Avunu/frappe-nix/commit/a4864e9366785216d771666dae4bde336ace4187))
* nixos-module based deployment ([261331a](https://github.com/Avunu/frappe-nix/commit/261331a7323c320660de4ee3ae814147ab7926bf))
* **nixos:** add chromium and wkhtmltopdf options for PDF rendering ([#80](https://github.com/Avunu/frappe-nix/issues/80)) ([9869c28](https://github.com/Avunu/frappe-nix/commit/9869c288df4257e4b6337af06fd2b40425491598))
* **nixos:** journald fields and services.frappe.logging ([043bc1b](https://github.com/Avunu/frappe-nix/commit/043bc1bcd3a6ad8f42cbecf3ee4809c445cac923))
* **nixos:** provision databases + users ([f7f4bbf](https://github.com/Avunu/frappe-nix/commit/f7f4bbf12706b8c9c430a5b0eab8d14653045138))
* **node:** build node_modules from committed node-locks/ via importNpmLock ([2463a3a](https://github.com/Avunu/frappe-nix/commit/2463a3a1d04d7829b58a0414b289ab8f5a0786af))
* optional redis client manager for cross-process rooms ([80926fe](https://github.com/Avunu/frappe-nix/commit/80926fefbdb99844f7a5bc4b6ae4b12a79bf6aa8))
* **python:** adopt python-devops-nix's Python environment (Phase 4) ([#127](https://github.com/Avunu/frappe-nix/issues/127)) ([0cdbc84](https://github.com/Avunu/frappe-nix/commit/0cdbc84400bc93f5377bca59fa471808dbc66a9c))
* **restore:** `bench restore` fetches, bootstraps, and carries the keys ([0798afa](https://github.com/Avunu/frappe-nix/commit/0798afa53a4cc4b4c80a40a87c40990d65eab8a8))
* **restore:** a tested object-store fetcher, and the options that drive it ([fc080ff](https://github.com/Avunu/frappe-nix/commit/fc080ff95e52b82a76f2da9c2dc63907d21eda7e))
* **restore:** bench restore in Python, with the restore conventions ([#98](https://github.com/Avunu/frappe-nix/issues/98)) ([dc68ef5](https://github.com/Avunu/frappe-nix/commit/dc68ef5dec5728fb692daf50628fbd4db151cbf5))
* **restore:** expose backup-fetch as a package ([6c1d6c7](https://github.com/Avunu/frappe-nix/commit/6c1d6c78febf55d733e5aff34a1ea657f6fe4929))
* run bench migrate on code changes ([f2448b8](https://github.com/Avunu/frappe-nix/commit/f2448b8e6bb16a601e0dd8774b899de0c2de6b56))
* run each bench as one frappe-runtime process ([a80a2b4](https://github.com/Avunu/frappe-nix/commit/a80a2b42776b363387bad813ed897827c19b11ae))
* **runtime:** journald-aware root logging for the entry points ([544d0b7](https://github.com/Avunu/frappe-nix/commit/544d0b79308721c319bf4205564431a8f6e28bb7))
* **scripts:** umbrella `bench` wrapper ([4f1755e](https://github.com/Avunu/frappe-nix/commit/4f1755eb25dfb858da3cd236e1d5f5bbe13fb5d8))
* **secrets:** adopt python-devops-nix's secrets toolkit and backup fetch ([#97](https://github.com/Avunu/frappe-nix/issues/97)) ([e95f67f](https://github.com/Avunu/frappe-nix/commit/e95f67f97de1322c89df9ffbc9218c31d4ca83ba))
* **secrets:** declare a bench's age secrets in Nix, generate the agenix rules ([c23840d](https://github.com/Avunu/frappe-nix/commit/c23840daed1b25450c2fb3534e0f82d8e3102899))
* **secrets:** declare a bench's age secrets in Nix, generate the agenix rules ([12318dd](https://github.com/Avunu/frappe-nix/commit/12318ddd4b04587e1cb4ace82fc86190b45da501))
* **secrets:** setup-backup-access, and make edit-secret scriptable ([f11f2a6](https://github.com/Avunu/frappe-nix/commit/f11f2a67e4f76c821e472a363a5ec5a535656f1f))
* **shell:** adopt python-devops-nix's development shell pieces (Phase 5) ([#130](https://github.com/Avunu/frappe-nix/issues/130)) ([7726a32](https://github.com/Avunu/frappe-nix/commit/7726a32608f3b0e5f7a527a2a3528bbedb5ac07d))
* **standards:** add frappe-listing, frappe-icon, frappe-demo and frappe-shots (N5) ([#72](https://github.com/Avunu/frappe-nix/issues/72)) ([73f504a](https://github.com/Avunu/frappe-nix/commit/73f504a0747ea206b9cb214e55fabdb426fe6248))
* **standards:** add frappe-test, CI mode, the worktree port salt and frappe-rename-app (N1) ([#66](https://github.com/Avunu/frappe-nix/issues/66)) ([d3bbc0b](https://github.com/Avunu/frappe-nix/commit/d3bbc0bd68b214778e7ef1dc539f57ec1ba7cebf))
* **standards:** add the CI gates, release and dependency workflows, and repo policy tools (N4) ([#106](https://github.com/Avunu/frappe-nix/issues/106)) ([a216ce9](https://github.com/Avunu/frappe-nix/commit/a216ce95ce051fe0bc5b95f112fcb85529910ede))
* **standards:** add the hook points the app standards build on (N3a) ([#63](https://github.com/Avunu/frappe-nix/issues/63)) ([e97d588](https://github.com/Avunu/frappe-nix/commit/e97d588cf5805dfb382b210379fafa0223013285))
* **standards:** add the managed-file engine, frappe-init --sync/--check and frappe-nix compat (N3) ([#67](https://github.com/Avunu/frappe-nix/issues/67)) ([ac61c87](https://github.com/Avunu/frappe-nix/commit/ac61c87d7c63de676b865899a1aa6fc85d933dce))
* **standards:** frappe-test, frappe-demo and frappe-shots in Python (Track D, D6) ([#120](https://github.com/Avunu/frappe-nix/issues/120)) ([212b917](https://github.com/Avunu/frappe-nix/commit/212b917730e580034b886e73de03e5105ee4516b))
* **standards:** register Vite bundles on every bench, and the docs-site node-target exclusion (N2) ([#71](https://github.com/Avunu/frappe-nix/issues/71)) ([60ba4aa](https://github.com/Avunu/frappe-nix/commit/60ba4aa3e492a35bab24b2bc79b13e5cede51641))
* **standards:** release frappe-nix with release-please and a release-1 branch (N6) ([#115](https://github.com/Avunu/frappe-nix/issues/115)) ([981d3b6](https://github.com/Avunu/frappe-nix/commit/981d3b6d85af1684818862e0416df5769ede05e4))
* use rich for shell banner ([15cf549](https://github.com/Avunu/frappe-nix/commit/15cf5491cba863097ecb297170204c0d1d12b2d0))


### Bug Fixes

* added a services.frappe.extraPath option (mirroring the existing extraEnv), and servicePath now includes it. ([ddc4a60](https://github.com/Avunu/frappe-nix/commit/ddc4a60afadffd9c7fb8c21867c987d0e77be8a8))
* added git to service path ([de88073](https://github.com/Avunu/frappe-nix/commit/de880731bb0d22f4a29994d40140f2d9ccbbf625))
* added pyvips pkg ([94b5755](https://github.com/Avunu/frappe-nix/commit/94b575524fa0de77dc78ed90fdf824f41852d616))
* **apps-report:** stop partial clones re-downloading history on submodule update ([#76](https://github.com/Avunu/frappe-nix/issues/76)) ([5124452](https://github.com/Avunu/frappe-nix/commit/5124452887ca0422ad0650b0e308862df6609b53))
* **assets:** register the RTL stylesheet key for Vite bundles ([#111](https://github.com/Avunu/frappe-nix/issues/111)) ([9f966e1](https://github.com/Avunu/frappe-nix/commit/9f966e178af0e16b19b0b8413299d4d6a918b221))
* **assets:** register the stylesheet of a cssCodeSplit: false build ([#103](https://github.com/Avunu/frappe-nix/issues/103)) ([b4d0f27](https://github.com/Avunu/frappe-nix/commit/b4d0f2784987187e6286a957d5cade3a400730ae))
* **backup-fetch:** stop percent-encoding MC_HOST_ credentials ([#36](https://github.com/Avunu/frappe-nix/issues/36)) ([79e9d6d](https://github.com/Avunu/frappe-nix/commit/79e9d6d656c9f44004c654ff81d6512c3652004d))
* **bench-get-app:** name the directory after the Frappe app, not the repo ([4126797](https://github.com/Avunu/frappe-nix/commit/4126797ed5273f31968942fa986beada40cef527))
* **bench-get-app:** name the directory after the Frappe app, not the repo ([66a4ac0](https://github.com/Avunu/frappe-nix/commit/66a4ac070241d6e80803ce5d8f0d928edd21f7ea))
* **bench-get-app:** record the branch; parse an empty branch field correctly ([8cc5ce5](https://github.com/Avunu/frappe-nix/commit/8cc5ce5b8f6f586aa5daf5a7bba662d3f16c447a))
* **bench-get-app:** record the branch; parse an empty branch field correctly ([51d7b9c](https://github.com/Avunu/frappe-nix/commit/51d7b9ce9f6cd36482c9f4cf6461fa684788b516))
* **bench-update:** don't let tool-generated lockfile dirt block a pull ([88a1640](https://github.com/Avunu/frappe-nix/commit/88a1640542be0f7e65d9ca8eed352487e67c1add))
* **bench-update:** don't let tool-generated lockfile dirt block a pull ([6c4324e](https://github.com/Avunu/frappe-nix/commit/6c4324e0718425b7545a4ee77f290c495ab893d2))
* **bench-update:** heal a shallow clone grafted by the old --depth 1 fetch ([70c9163](https://github.com/Avunu/frappe-nix/commit/70c91632ccc7e31b87fc108f773fa4fca5e378cb))
* **bench-update:** heal a shallow clone grafted by the old --depth 1 fetch ([3179a67](https://github.com/Avunu/frappe-nix/commit/3179a67615869fa308a21c6952742207bb66fb82))
* **bench:** disarm the parent build script of an excluded nested frontend ([69f284a](https://github.com/Avunu/frappe-nix/commit/69f284a37679ed7389199da31023b533ee46dbb2))
* **bench:** recognize bench --site &lt;name&gt; uninstall-app too ([fc6efe9](https://github.com/Avunu/frappe-nix/commit/fc6efe990c0cd6b0b513b8a9bebec6f1cc6fce84))
* **bench:** teardown belongs to remove-app, not uninstall-app ([2e80352](https://github.com/Avunu/frappe-nix/commit/2e80352ce19c6611c05107d0263bce96edde842e))
* better nginx health check ([2005717](https://github.com/Avunu/frappe-nix/commit/20057173d0e7adc3a9cee050df96aedd230c1203))
* **build:** resolve undeclared deps from frappe, keep es2017's object rest ([7f4f56c](https://github.com/Avunu/frappe-nix/commit/7f4f56cfba89ea9b628fca8b498daf0678277610))
* **build:** resolve undeclared deps from frappe, keep es2017's object rest ([a99913d](https://github.com/Avunu/frappe-nix/commit/a99913d47790df115b0299d934084f195c8eb808))
* **containers:** prefix the image names with containers.registry ([#94](https://github.com/Avunu/frappe-nix/issues/94)) ([751cad4](https://github.com/Avunu/frappe-nix/commit/751cad41ea37e4163b28655003f9c281383e5c78))
* corrected frappe bench root pointings ([1bb3da4](https://github.com/Avunu/frappe-nix/commit/1bb3da4cdbeff7adb579660bb316f86b8a0764c9))
* declare watchdog so --dev works ([dd6755a](https://github.com/Avunu/frappe-nix/commit/dd6755ac9735bf9b5597f732f1a4f3b12fab48c4))
* declare watchdog so --dev works ([7c2daa5](https://github.com/Avunu/frappe-nix/commit/7c2daa53089852e24a0605df9455cb633fd60066))
* **deps:** bump Avunu/site-docs/.github/workflows/check-docs.yml ([#126](https://github.com/Avunu/frappe-nix/issues/126)) ([5ae5d7f](https://github.com/Avunu/frappe-nix/commit/5ae5d7f5d6789a11808bb26f2d4169f11490b304))
* **deps:** bump https://github.com/astral-sh/uv-pre-commit ([#121](https://github.com/Avunu/frappe-nix/issues/121)) ([01dd807](https://github.com/Avunu/frappe-nix/commit/01dd807bffaebd72aee8446364081a5bc778a6ae))
* **deps:** bump the nix group with 4 updates ([#122](https://github.com/Avunu/frappe-nix/issues/122)) ([46449e1](https://github.com/Avunu/frappe-nix/commit/46449e18bce6b2aaff02822d8623acf985bdd1a6))
* **devenv:** check out a fresh clone's apps on its first shell entry ([ef659e7](https://github.com/Avunu/frappe-nix/commit/ef659e7eb181dd9ba8b3a0ae904e10af69f178ea))
* **devenv:** compile `watch` for the configured esbuild target ([6d3d197](https://github.com/Avunu/frappe-nix/commit/6d3d1978724185edff75a0a479f7cfd3d3a38371))
* **devenv:** don't force dotenv.enable under flake integration ([d484ce8](https://github.com/Avunu/frappe-nix/commit/d484ce883e0ed660c26bbdb3728186cfe9a0972a))
* **devenv:** don't force dotenv.enable under flake integration ([261be1c](https://github.com/Avunu/frappe-nix/commit/261be1c0565f7d3b6bad61d869a41f8f876caaed))
* **devenv:** forward Host on /socket.io so realtime resolves the site ([eab2774](https://github.com/Avunu/frappe-nix/commit/eab2774513dedf7dfabaffe5a94e234217c04908))
* **devenv:** heal materialized apps' public node_modules links ([660ef46](https://github.com/Avunu/frappe-nix/commit/660ef460d5e5a5a937acf99710f601103c31d87b))
* **devenv:** heal materialized apps' public node_modules links ([1435675](https://github.com/Avunu/frappe-nix/commit/1435675ffe83d0fced8ccc1c9de68520a9c5322f))
* **devenv:** heal the public node_modules link for every app with node deps ([ca0895f](https://github.com/Avunu/frappe-nix/commit/ca0895f4c4c828bc8593aefa170e21f639b35bfc))
* **devenv:** keep MariaDB's TCP listener, on this bench's own port ([0d1123f](https://github.com/Avunu/frappe-nix/commit/0d1123fe5cdd2870a24f873c201fb061e5d7e501))
* **devenv:** keep MariaDB's temp files on disk, not in /tmp ([aa46dc3](https://github.com/Avunu/frappe-nix/commit/aa46dc3293ab500365504b60ba201fb8ea0096d7))
* **devenv:** leave devenv's TypeScript language server off by default ([#100](https://github.com/Avunu/frappe-nix/issues/100)) ([e66ade1](https://github.com/Avunu/frappe-nix/commit/e66ade10b8ad4691c882ff6e9f7d64f042252edf))
* **devenv:** make bench update and bench build work in the dev shell ([#55](https://github.com/Avunu/frappe-nix/issues/55)) ([f7331c7](https://github.com/Avunu/frappe-nix/commit/f7331c7e87da18e8725696aab018bab0e1682f42))
* **devenv:** pass mariadbd's --tmpdir after devenv's arguments ([bd8a9bc](https://github.com/Avunu/frappe-nix/commit/bd8a9bc6c156aec5d308818306d3e1761fd119fe))
* **devenv:** re-lock on pull, and name a stale uv.lock instead of tripping over it ([fe27975](https://github.com/Avunu/frappe-nix/commit/fe279750faa172d54e6a9e0714c4ddec5a2f5854))
* **devenv:** re-lock on pull, and name a stale uv.lock instead of tripping over it ([d43a142](https://github.com/Avunu/frappe-nix/commit/d43a142f36d38c5e9072a8a4319953571a7c4359))
* **devenv:** reap orphaned mariadbd, and take the database off TCP ([8b54f47](https://github.com/Avunu/frappe-nix/commit/8b54f47f78dcea8c07b94bf9c5c884f752ca0980))
* **devenv:** record bench's own patches, so `bench update` can start ([e164db9](https://github.com/Avunu/frappe-nix/commit/e164db9401f31e00fdd9bd01d04f3249f40c686b))
* **devenv:** record bench's own patches, so `bench update` can start ([b89774f](https://github.com/Avunu/frappe-nix/commit/b89774fd54f151ec407f9c57eba0075431d5833d))
* **devenv:** reinstall node_modules when the app outgrows it ([740ba89](https://github.com/Avunu/frappe-nix/commit/740ba89d30701914726ca8c8762099abe31ce5cc))
* **devenv:** reliably install nested app frontends (vite) ([799b5d0](https://github.com/Avunu/frappe-nix/commit/799b5d054948a6a147768cebc3e3414de53755ac))
* **devenv:** replace common_site_config.json with a same-directory rename ([c213e4a](https://github.com/Avunu/frappe-nix/commit/c213e4a65d321d1d8a8f429977b70ab43da5faa2))
* **devenv:** replace common_site_config.json with a same-directory rename ([56cf97a](https://github.com/Avunu/frappe-nix/commit/56cf97aedf38e8d41ead629c4a975437bfbd8435)), closes [#40](https://github.com/Avunu/frappe-nix/issues/40)
* **devenv:** run reconcile-apps one copy at a time ([dd716e2](https://github.com/Avunu/frappe-nix/commit/dd716e265ea264572164061e2ea752bcec9f07d1))
* **devenv:** shell entry reports submodules, never checks them out ([a710b5c](https://github.com/Avunu/frappe-nix/commit/a710b5ca46f3377d3519fb440839278684c5516d))
* **devenv:** stop treeless app clones fetching a tree per commit ([#50](https://github.com/Avunu/frappe-nix/issues/50)) ([c4ecf58](https://github.com/Avunu/frappe-nix/commit/c4ecf58fa993c53fb9e6ca541547c9c57ddd3901))
* **devguard:** guard the backup integrations in both of their homes ([9ad4cf0](https://github.com/Avunu/frappe-nix/commit/9ad4cf0af0c5c6e0978fb8bc57e8ea4f7f7a241c))
* **devguard:** let push mode write to stores without If-None-Match ([d2144d0](https://github.com/Avunu/frappe-nix/commit/d2144d05129e98c8e0b8a9ed40145a51ee869651))
* **devguard:** patch the outgoing-server lookup Frappe 16 renamed ([a9d5b0f](https://github.com/Avunu/frappe-nix/commit/a9d5b0fc104ce51a21aa4b54eee446b666e1c02c))
* don't put the logs folder in the bench output ([13a7b4e](https://github.com/Avunu/frappe-nix/commit/13a7b4e4b5c991bf31222cc103f16910d94b19f5))
* don't recurse through submodules by default ([3e916ec](https://github.com/Avunu/frappe-nix/commit/3e916ec8cb13a55837b5b9f293de9851789f26ee))
* ensure siteDir/logs exists ([f47f277](https://github.com/Avunu/frappe-nix/commit/f47f277482110e7d6cb4513daeceb739cf276058))
* **frappe-test:** let shell checks snapshot a tree with the dev bench ([#113](https://github.com/Avunu/frappe-nix/issues/113)) ([f25a13c](https://github.com/Avunu/frappe-nix/commit/f25a13cee2c6966d76b2563acb31e65cb732ba31))
* **gate:** check types/doctypes.d.ts with frappe-types gen-registry ([#117](https://github.com/Avunu/frappe-nix/issues/117)) ([de60612](https://github.com/Avunu/frappe-nix/commit/de60612a38409a61004f3d311a9e2748d2a3d341))
* **gate:** run frappe-nix's own steps with this process's sys.path ([#116](https://github.com/Avunu/frappe-nix/issues/116)) ([ad69b07](https://github.com/Avunu/frappe-nix/commit/ad69b07641933c623a90e9accb7152ed61402ba3))
* include git pyton refresh and variables  in site env and ensure benchcli consumes site env ([dfc2bfc](https://github.com/Avunu/frappe-nix/commit/dfc2bfcb9b0263e47eaee74db2c5fbd46e1cbdb4))
* **init:** clone apps as partial clones, not shallow ones ([#91](https://github.com/Avunu/frappe-nix/issues/91)) ([5941c0c](https://github.com/Avunu/frappe-nix/commit/5941c0c5f8b289d03d913a7c4710b24913ade1f2))
* **init:** leave root setuptools unconstrained so app pins win ([3ebcade](https://github.com/Avunu/frappe-nix/commit/3ebcadeea7acdf19b0432ff3ea368a4323dfdea8))
* load frappe site secrets via systemd LoadCredential ([13b13a9](https://github.com/Avunu/frappe-nix/commit/13b13a9d29e88c446981faed80ea0a8bc1e85f78))
* local apps + gitsubmodule alignment on bench-update ([8a829f5](https://github.com/Avunu/frappe-nix/commit/8a829f5d18cb6342d5b2f47c9d6a6be17e4ee8df))
* make "file" available via the nixos module ([d0acab9](https://github.com/Avunu/frappe-nix/commit/d0acab936a646b1228a9db2c3ce7dc8bfc0d6970))
* make config writeable, not linked to nix store ([b83ddea](https://github.com/Avunu/frappe-nix/commit/b83ddea2db6a8e5136ab6f8dcccd2fc9b8088e4f))
* **migrate:** skip an uninstalled site instead of failing activation ([ff0d4c1](https://github.com/Avunu/frappe-nix/commit/ff0d4c1a1f2688d2ca0d9255b7831b3a180c6518))
* **migrate:** skip an uninstalled site instead of failing activation ([d6451d5](https://github.com/Avunu/frappe-nix/commit/d6451d5bd9a55d1f6acd5c644f989a91bcce0fe3))
* missing closing quote ([0e9be46](https://github.com/Avunu/frappe-nix/commit/0e9be46cb021800032b490c660b3c62fbf666f8f))
* **module:** make node available for bench migrate ([cbd5570](https://github.com/Avunu/frappe-nix/commit/cbd5570002771f14a11a672b6624ce577cb42dfa))
* new esbuild target ([62c048d](https://github.com/Avunu/frappe-nix/commit/62c048dcaec043f6d4c140830c475e49468c68e6))
* nginx group membership ([d133e98](https://github.com/Avunu/frappe-nix/commit/d133e985a16135f36641ec585650f190c403afc9))
* **nixos,runtime:** keep the scheduler lock host-local, retry a busy one ([#86](https://github.com/Avunu/frappe-nix/issues/86)) ([a9d5daa](https://github.com/Avunu/frappe-nix/commit/a9d5daac34dc1b493798f94392154afa04e86108))
* **nixos:** keep the migrate unit's 0077 umask to the snapshot ([#83](https://github.com/Avunu/frappe-nix/issues/83)) ([6e1956f](https://github.com/Avunu/frappe-nix/commit/6e1956f2b38e3f624eb0bf51a32e7e6e9f1dcf8d))
* **nixos:** make &lt;bench&gt;/assets resolve from the bench root ([fa576f0](https://github.com/Avunu/frappe-nix/commit/fa576f038aaccb4410054d8defb116e7520702ce))
* **nixos:** root bench runs as the service user ([#93](https://github.com/Avunu/frappe-nix/issues/93)) ([72858b3](https://github.com/Avunu/frappe-nix/commit/72858b3fc741b5196056a7e66fa2f0b3f9f9fa83))
* **nixos:** serve uploaded files and X-Accel private files from nginx ([c9e296b](https://github.com/Avunu/frappe-nix/commit/c9e296b6853949194fbc5635ece62d897da3fd30))
* **nixos:** serve uploaded files and X-Accel private files from nginx ([6ea843d](https://github.com/Avunu/frappe-nix/commit/6ea843df32fdd67d4f1359dc8c752b9f3ee1a965))
* **node-locks:** let yarn rewrite a seed copied out of the store ([8fd37b5](https://github.com/Avunu/frappe-nix/commit/8fd37b5f1fd7cba78e72bfb636daba91343dc00e))
* **node-locks:** let yarn rewrite a seed copied out of the store ([d0dead3](https://github.com/Avunu/frappe-nix/commit/d0dead36deccd71f8195e31973ade816424bb88e))
* **node-verify:** don't scan a linked public/node_modules as a second root ([e20ea7c](https://github.com/Avunu/frappe-nix/commit/e20ea7c7bec84334f19040043c1f770ffcc4fd44))
* override google-api-python-client for version-16 preset ([a025b67](https://github.com/Avunu/frappe-nix/commit/a025b67d64f3608f80d8b1ce7851326b28b0db99))
* override google-api-python-client for version-16 preset ([394e5f7](https://github.com/Avunu/frappe-nix/commit/394e5f7901c03fe81785798d5ad3ae4a0c84e371))
* **overrides:** wire cairocffi's runtime dlopen to an absolute cairo path ([f01d9f0](https://github.com/Avunu/frappe-nix/commit/f01d9f0190ff89875c63a2910c739cb2784727e2))
* **policy:** exempt Dependabot's generated subjects from the subject length ([#128](https://github.com/Avunu/frappe-nix/issues/128)) ([7a94c85](https://github.com/Avunu/frappe-nix/commit/7a94c859cfe87e989597fc59e11537940090a04c))
* **presets:** drop pypika-stubs from the version-16 overrides ([#62](https://github.com/Avunu/frappe-nix/issues/62)) ([fe78de0](https://github.com/Avunu/frappe-nix/commit/fe78de03cce5ac4b87aeced0b9e4fe6cfc930376))
* proper jq file merging ([6ce4265](https://github.com/Avunu/frappe-nix/commit/6ce4265de6e24d9d6bb67608b8c5b41a8e9a9222))
* proper socketio support ([8207ff4](https://github.com/Avunu/frappe-nix/commit/8207ff4f0c43154fdc8d1e4311912844271c35ea))
* **python:** drop the lock's subdirectory descent for an overridden src ([91d77fc](https://github.com/Avunu/frappe-nix/commit/91d77fcdb2cd86d07b1178f714a4fc2436c01d5a))
* **python:** drop the lock's subdirectory descent for an overridden src ([24d4b19](https://github.com/Avunu/frappe-nix/commit/24d4b196a1111923b35ce20ee5615e8ca548b9d9))
* remove hardcoded semgrep version ([31c8ab0](https://github.com/Avunu/frappe-nix/commit/31c8ab0d4b1723a756b404e1087d9234a42b0e5c))
* resolve sites path and runtime bench dir. make runtime bench ree writeable ([ef90fb2](https://github.com/Avunu/frappe-nix/commit/ef90fb207eaf12e196f7d2be475e8fa938dc1171))
* **restore:** run frappe-nix-bench without its console script's PATH ([#110](https://github.com/Avunu/frappe-nix/issues/110)) ([9874e1d](https://github.com/Avunu/frappe-nix/commit/9874e1de2dc127bdf74724b9a01f4be6a97f4fb4))
* run services from the runtime bench dir ([037d8a5](https://github.com/Avunu/frappe-nix/commit/037d8a5f12cd4a89669fb492f6ab2f1cdab24899))
* **runtime:** relax httpx floor to 0.27 so a bench with shipstation-client resolves ([fcd7253](https://github.com/Avunu/frappe-nix/commit/fcd72531c4d40d28a46d70005391e2344518f4ef))
* **runtime:** relax httpx floor to 0.27 so a bench with shipstation-client resolves ([6ce22c0](https://github.com/Avunu/frappe-nix/commit/6ce22c0e636d5f1c1537a91934a94baefc2bce8d))
* **runtime:** serve /files from the site default_site_middleware picks ([#61](https://github.com/Avunu/frappe-nix/issues/61)) ([9ce38ce](https://github.com/Avunu/frappe-nix/commit/9ce38ce11948aa593ae820de8bd21631b5fae481))
* **runtime:** serve the default site for a Host that names no site ([4c132dc](https://github.com/Avunu/frappe-nix/commit/4c132dccdffe1a8b2e8aeb47164530914356ffbb))
* **runtime:** stay in sites/ when the runner re-execs ([#64](https://github.com/Avunu/frappe-nix/issues/64)) ([deeb4a0](https://github.com/Avunu/frappe-nix/commit/deeb4a02fa719addce1d1df5c148350f956a0e5f))
* **scripts:** repair bench-get-app / bench-new-app ([d6aaddf](https://github.com/Avunu/frappe-nix/commit/d6aaddfde2d920a13b7c5ffd4cdb9071acdd72c8))
* **secrets:** a declared-but-not-yet-created secret must not break evaluation ([4fa8078](https://github.com/Avunu/frappe-nix/commit/4fa8078366cff6ab1fbae2b15645cc90cf1abfd6))
* **secrets:** a declared-but-not-yet-created secret must not break evaluation ([2fbeb56](https://github.com/Avunu/frappe-nix/commit/2fbeb56181a1abfa5b97fde443243fbf7be76408))
* **secrets:** ragenix takes identities variadically, and has no --decrypt ([46d3c02](https://github.com/Avunu/frappe-nix/commit/46d3c02b3b0b4b7fec155df336e272896190da21))
* **secrets:** rekey silently did nothing, and the check could never clear ([1dc55b8](https://github.com/Avunu/frappe-nix/commit/1dc55b8ca495ede51b677120b97b6a0fde95ca3a))
* set GIT_PYTHON_REFRESH ([cc5eb95](https://github.com/Avunu/frappe-nix/commit/cc5eb952c87d625f71163c694611531ba7371a60))
* **standards:** give frappe-listing's get-app check a MariaDB client ([#109](https://github.com/Avunu/frappe-nix/issues/109)) ([dbad47b](https://github.com/Avunu/frappe-nix/commit/dbad47b45710264263bdbfcbf1d6a11fae3ebf28))
* **standards:** harden pin fetching and test the dev-shell opt-in wiring ([#65](https://github.com/Avunu/frappe-nix/issues/65)) ([3fdb447](https://github.com/Avunu/frappe-nix/commit/3fdb447348c5a2a992e13265f18f28f24008d1b0))
* **standards:** keep the managed hooks out of the dev bench and venv ([#104](https://github.com/Avunu/frappe-nix/issues/104)) ([abdfa64](https://github.com/Avunu/frappe-nix/commit/abdfa649ee09eb3d11de2cb5dba2aa673b77851a))
* **standards:** register Vite bundles from frappe develop's spawned app builds (N2 follow-up) ([#74](https://github.com/Avunu/frappe-nix/issues/74)) ([9211257](https://github.com/Avunu/frappe-nix/commit/9211257517a5f30c253363a199e186df36b5f61c))
* **standards:** render .github/zizmor.yml only when there is something to audit ([#107](https://github.com/Avunu/frappe-nix/issues/107)) ([df219b5](https://github.com/Avunu/frappe-nix/commit/df219b5db270f5019fcd4b75c3fd88308f1c29fe))
* **standards:** resolve the open N3 review findings (follow-up to [#67](https://github.com/Avunu/frappe-nix/issues/67)) ([#68](https://github.com/Avunu/frappe-nix/issues/68)) ([2a078e7](https://github.com/Avunu/frappe-nix/commit/2a078e7ea43a411adea5040f6fc2b99ad48224f0))
* **standards:** skip tracked files in unmanaged directories when looking for legacy files ([#70](https://github.com/Avunu/frappe-nix/issues/70)) ([6d7eea8](https://github.com/Avunu/frappe-nix/commit/6d7eea8ed9c0bdab312f37265f028c1c6f6d721f))
* **standards:** stop git's detached auto maintenance racing temp-dir cleanup ([#129](https://github.com/Avunu/frappe-nix/issues/129)) ([71e015e](https://github.com/Avunu/frappe-nix/commit/71e015eadb54a22d9aa18fefdf49c83742048c42))
* standup erpnext and remote backup on version 16 ([72e147e](https://github.com/Avunu/frappe-nix/commit/72e147ed00d0faf32925ae022af8eca5f07872a0))
* standup erpnext and remote backup on version 16 ([8da4a60](https://github.com/Avunu/frappe-nix/commit/8da4a60a17ee1805b3352707c109c86501362a9b))
* symlink runtime bench dir ([f97d5a3](https://github.com/Avunu/frappe-nix/commit/f97d5a3b9000bf786337eb0f730fc775415b1cd5))
* **sync:** keep generated modules in the browser tsconfig project ([#101](https://github.com/Avunu/frappe-nix/issues/101)) ([ed7298c](https://github.com/Avunu/frappe-nix/commit/ed7298ced6f12a3d5269c72b8ed715ff5e88d9f5))


### Performance Improvements

* **devenv:** compile the watcher's Sass natively ([bce3c62](https://github.com/Avunu/frappe-nix/commit/bce3c62615a91951906780c2bef79f5801cfe96c))
* **devenv:** first shell entry clones an app's paired branch only ([#81](https://github.com/Avunu/frappe-nix/issues/81)) ([62e3914](https://github.com/Avunu/frappe-nix/commit/62e39140663eb3423341d3725b3cbae2530f56c9))
* **devenv:** stop the dev stack thrashing small machines ([436cbf6](https://github.com/Avunu/frappe-nix/commit/436cbf65891fdc52303226f8b0545fe1089339c4))
* **devenv:** watch only the apps a bench edits, and no RTL rebuilds ([0183068](https://github.com/Avunu/frappe-nix/commit/01830687a296c2daffd9d6fb4e3ed6867d0dec17))
