"""frappe-nix's halves of standards-core's ``ci`` steps (``frappe-nix ci <step>``, spec §4.5, §5.8).

standards-core runs the steps (``standards_core.ci``, ``standards_core.commands.ci``); what
only frappe-nix knows stays here, behind the product's ``CiConfig`` (``plugin/ci.py``):

- ``lockcheck``: what a relock's lock files may say before a job with the App's key pushes
  them (``ci.verify_relock``);
- ``npmrange``: the npm version ranges ``lockcheck`` reads a yarn lock's entries against;
- ``rolloutpatch``: what a rollout patch's lock files may say (``ci.rollout_lock_rules``).
"""
