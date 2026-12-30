"""``fleet.description``: the listing's tagline is the repository's About text (``{description}``)."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from frappe_nix_tools.plugin import fleet


def target(root, *, listing=True, entry=None):
	return SimpleNamespace(modules={"listing": listing}, root=root, entry=entry or {})


class TestFleetDescription(unittest.TestCase):
	def setUp(self):
		self._tmp = tempfile.TemporaryDirectory()
		self.root = Path(self._tmp.name)

	def tearDown(self):
		self._tmp.cleanup()

	def write_listing(self, text):
		(self.root / "marketplace").mkdir(exist_ok=True)
		(self.root / "marketplace" / "listing.toml").write_text(text)

	def test_the_listing_tagline_wins(self):
		self.write_listing('tagline = "A short tagline for the unit"\n')
		t = target(self.root, entry={"description": "Fleet text"})
		self.assertEqual(fleet.description(t), "A short tagline for the unit")

	def test_the_fleet_entry_is_the_fallback(self):
		t = target(self.root, entry={"description": "Fleet text"})
		self.assertEqual(fleet.description(t), "Fleet text")

	def test_listing_off_ignores_the_tagline(self):
		self.write_listing('tagline = "A short tagline for the unit"\n')
		self.assertEqual(fleet.description(target(self.root, listing=False)), "")

	def test_nothing_set_is_empty(self):
		self.assertEqual(fleet.description(target(self.root)), "")


if __name__ == "__main__":
	unittest.main()
