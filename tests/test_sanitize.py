"""lib/sanitize/frappe_sanitize.py against a real MariaDB and a small site with
Frappe's own tables: what is renamed, faked, blanked, emptied and kept, what is
refused, and that a refusal changes nothing.

Run: python -I tests/test_sanitize.py <lib/sanitize> <MariaDB socket> <frappe-sanitize-copy>
"""

import importlib
import json
import re
import subprocess
import sys
import unittest

import MySQLdb

sys.path.insert(0, sys.argv[1])
COPY = sys.argv.pop(3)
SOCKET = sys.argv.pop(2)
sys.argv.pop(1)

fs = importlib.import_module("frappe_sanitize")

DB = "sanitize_test"
STANDARD = (
	"name varchar(140) PRIMARY KEY, creation datetime(6), modified datetime(6), owner varchar(140) DEFAULT 'Administrator', "
	"modified_by varchar(140) DEFAULT 'Administrator', docstatus tinyint NOT NULL DEFAULT 0, idx int NOT NULL DEFAULT 0"
)
HIDDEN = "_user_tags text, _comments text, _assign text, _liked_by text"
CHILD = "parent varchar(140), parentfield varchar(140), parenttype varchar(140)"
SQL_TYPE = {"Int": "int NOT NULL DEFAULT 0", "Check": "tinyint NOT NULL DEFAULT 0", "Date": "date"}


class Site:
	"""A site made by hand: DocTypes, their tables, and rows."""

	def __init__(self):
		self.conn = MySQLdb.connect(unix_socket=SOCKET, user="root", charset="utf8mb4")
		self.cur = self.conn.cursor()
		self.sql(f"DROP DATABASE IF EXISTS {DB}")
		self.sql(f"CREATE DATABASE {DB} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
		self.sql(f"USE {DB}")
		self.sql(
			f"CREATE TABLE tabDocType ({STANDARD}, issingle tinyint DEFAULT 0, istable tinyint DEFAULT 0, custom tinyint DEFAULT 0, autoname varchar(140))"
		)
		self.sql(
			f"CREATE TABLE tabDocField ({STANDARD}, {CHILD}, fieldname varchar(140), label varchar(140), fieldtype varchar(140), options text, fetch_from text)"
		)
		self.sql(
			f"CREATE TABLE `tabCustom Field` ({STANDARD}, dt varchar(140), fieldname varchar(140), label varchar(140), fieldtype varchar(140), options text, fetch_from text, is_system_generated tinyint DEFAULT 0)"
		)
		self.sql(
			f"CREATE TABLE `tabProperty Setter` ({STANDARD}, doc_type varchar(140), field_name varchar(140), property varchar(140), value text, is_system_generated tinyint DEFAULT 0)"
		)
		self.sql("CREATE TABLE tabSingles (doctype varchar(140), field varchar(140), value longtext)")
		self.sql("CREATE TABLE tabSeries (name varchar(100) PRIMARY KEY, current int)")
		self.sql(f"CREATE TABLE tabDefaultValue ({STANDARD}, {CHILD}, defkey varchar(140), defvalue text)")
		self.sql(f"CREATE TABLE tabFile ({STANDARD}, is_folder tinyint DEFAULT 0, file_name varchar(140))")
		self.sql(
			"CREATE TABLE __Auth (doctype varchar(140), name varchar(255), fieldname varchar(140), password text, encrypted tinyint, PRIMARY KEY (doctype, name, fieldname))"
		)
		self.sql("CREATE TABLE __global_search (doctype varchar(100), name varchar(140), content text)")
		for name in ("Custom Field", "Property Setter", "DocField", "DefaultValue", "File"):
			self.row("DocType", name=name, istable=int(name in ("DocField", "DefaultValue")))
		self.row("DocType", name="DocType")
		self.field("DocType", "fields", "Table", "DocField")

	def sql(self, statement, args=None):
		self.cur.execute(statement, args)
		return self.cur.fetchall()

	def row(self, table, **values):
		names = ", ".join(f"`{k}`" for k in values)
		self.sql(
			f"INSERT INTO `tab{table}` ({names}) VALUES ({', '.join(['%s'] * len(values))})",
			tuple(values.values()),
		)

	def field(self, doctype, name, fieldtype="Data", options=None, **more):
		self.row(
			"DocField",
			name=f"f{abs(hash((doctype, name))):x}"[:10] + name[:8],
			parent=doctype,
			parenttype="DocType",
			parentfield="fields",
			fieldname=name,
			label=name.replace("_", " ").title(),
			fieldtype=fieldtype,
			options=options,
			**more,
		)

	def doctype(self, name, *fields, extra="", **values):
		"""FIELDS: name, or (name, fieldtype, options)."""
		self.row("DocType", name=name, **values)
		columns = [STANDARD, HIDDEN] + ([CHILD] if values.get("istable") else [])
		for f in fields:
			f = (f,) if isinstance(f, str) else f
			fieldtype = f[1] if len(f) > 1 else "Data"
			self.field(name, f[0], fieldtype, f[2] if len(f) > 2 else None, **(f[3] if len(f) > 3 else {}))
			if not values.get("issingle") and fieldtype != "Table":
				kind = SQL_TYPE.get(
					fieldtype,
					"varchar(140)" if fieldtype in ("Data", "Link", "Dynamic Link", "Select") else "longtext",
				)
				columns.append(f"`{f[0]}` {kind}")
		if not values.get("issingle"):
			self.sql(f"CREATE TABLE `tab{name}` ({', '.join(columns)}{extra})")

	def one(self, statement):
		rows = self.sql(statement)
		assert len(rows) == 1, (statement, rows)
		return rows[0][0] if len(rows[0]) == 1 else rows[0]

	def save(self):
		"""Remember every row, for `reset`: creating the tables is what takes long."""
		self.saved = {
			table: self.sql(f"SELECT * FROM `{table}`")
			for (table,) in self.sql(
				f"SELECT table_name FROM information_schema.tables WHERE table_schema = '{DB}' AND table_type = 'BASE TABLE'"
			)
		}

	def reset(self):
		self.conn.rollback()
		for table, rows in self.saved.items():
			self.sql(f"DELETE FROM `{table}`")
			if rows:
				self.cur.executemany(
					f"INSERT INTO `{table}` VALUES ({', '.join(['%s'] * len(rows[0]))})", rows
				)
		self.conn.commit()

	def dump(self):
		"""Every row of every table, as text."""
		out = {}
		for (table,) in self.sql(
			f"SELECT table_name FROM information_schema.tables WHERE table_schema = '{DB}' AND table_type = 'BASE TABLE'"
		):
			out[table] = sorted(map(repr, self.sql(f"SELECT * FROM `{table}`")))
		return out


SHOP = None


def make_shop():
	"""A small ERPNext: customers named after themselves, their contacts and invoices."""
	s = Site()
	s.doctype(
		"Email Account", ("enable_outgoing", "Check"), ("enable_incoming", "Check"), ("password", "Password")
	)
	s.doctype(
		"Installed Applications", ("installed_applications", "Table", "Installed Application"), issingle=1
	)
	s.doctype("Installed Application", "app_name", istable=1)
	s.row("Installed Application", name="ia1", parent="Installed Applications", app_name="club")
	s.doctype("System Settings", ("enable_scheduler", "Check"), ("contact", "Data", "Email"), issingle=1)
	s.doctype(
		"User",
		("email", "Data", "Email"),
		"first_name",
		"last_name",
		"full_name",
		"username",
		("bio", "Small Text"),
		("enabled", "Check"),
	)
	s.doctype("Country", "code")
	s.doctype(
		"Customer",
		"customer_name",
		("country", "Link", "Country"),
		("size", "Select", "Small\nLarge"),
		("primary_contact", "Link", "Contact"),
		("details", "Text"),
		("date_of_birth", "Date"),
		"allergy",
		autoname="naming_series:",
	)
	s.sql("ALTER TABLE tabCustomer ADD COLUMN removed_field varchar(140)")
	s.doctype(
		"Contact", "first_name", "last_name", ("phone", "Data", "Phone"), ("links", "Table", "Dynamic Link")
	)
	s.doctype(
		"Dynamic Link",
		("link_doctype", "Link", "DocType"),
		("link_name", "Dynamic Link", "link_doctype"),
		istable=1,
	)
	s.doctype(
		"Sales Invoice",
		("customer", "Link", "Customer"),
		("buyer", "Data", None, {"fetch_from": "customer.customer_name"}),
		("amount", "Int"),
		("remarks", "Text"),
		autoname="naming_series:",
	)
	s.doctype("Account", "account_name")
	s.doctype(
		"GL Entry",
		("account", "Link", "Account"),
		("party_type", "Link", "DocType"),
		("party", "Dynamic Link", "party_type"),
		("voucher_no", "Dynamic Link", "voucher_type"),
		("voucher_type", "Link", "DocType"),
		autoname="hash",
	)
	s.doctype(
		"Club Member",
		"full_name",
		("buddy", "Link", "Club Member"),
		("shoe_size", "Int"),
		custom=1,
		autoname="field:full_name",
		extra=", UNIQUE (full_name)",
	)
	s.doctype("Report", "report_name", "is_standard", ("query", "Code"))
	s.doctype("Navbar Item", "item_label", istable=1)
	s.doctype("Navbar Settings", ("items", "Table", "Navbar Item"), "brand_text", issingle=1)
	s.doctype("Comment", ("content", "Text"))
	s.doctype("Version", ("data", "Code"))

	for user in ("Administrator", "Guest", "ada@real.test"):
		s.row(
			"User",
			name=user,
			email=user if "@" in user else "boss@real.test",
			first_name="Ada",
			last_name="Quackenbush",
			full_name="Ada Quackenbush",
			username="adaq",
			bio="I am Ada",
			enabled=1,
		)
	s.sql("INSERT INTO __Auth VALUES ('User', 'ada@real.test', 'password', 'real-hash', 0)")
	s.row("Country", name="France", code="fr")
	for name, owner in (("Ada Quackenbush", "ada@real.test"), ("Bo Vandersnoot", "Administrator")):
		s.row(
			"Contact",
			name=f"{name}-{name}",
			first_name=name.split()[0],
			last_name=name.split()[1],
			phone="+1 (555) 010-7788",
		)
		s.row(
			"Dynamic Link",
			name=f"dl{name[:2]}",
			parent=f"{name}-{name}",
			parenttype="Contact",
			parentfield="links",
			link_doctype="Customer",
			link_name=name,
		)
		s.row(
			"Customer",
			name=name,
			customer_name=name,
			country="France",
			size="Small",
			primary_contact=f"{name}-{name}",
			details=f"call {name}",
			date_of_birth="1980-01-02",
			allergy="nuts",
			removed_field="old secret",
			owner=owner,
			_liked_by=json.dumps([owner]),
		)
	# Frappe compares names without their case.
	s.row(
		"Sales Invoice",
		name="ACC-SINV-2026-00001",
		customer="Ada Quackenbush",
		buyer="Ada Quackenbush",
		amount=5,
		remarks="for Ada",
	)
	s.row(
		"Sales Invoice",
		name="ACC-SINV-2026-00002",
		customer="ada quackenbush ",
		buyer="Ada Quackenbush",
		amount=6,
	)
	s.sql("INSERT INTO tabSeries VALUES ('ACC-SINV-2026-', 2), ('Bo Vandersnoot-', 9)")
	s.row("Account", name="Debtors - X", account_name="Debtors")
	s.row(
		"GL Entry",
		name="0a1b2c3d4e",
		account="Debtors - X",
		party_type="Customer",
		party="Ada Quackenbush",
		voucher_type="Sales Invoice",
		voucher_no="ACC-SINV-2026-00001",
	)
	s.row("Club Member", name="Ada Quackenbush", full_name="Ada Quackenbush", shoe_size=40)
	s.row(
		"Club Member",
		name="Bo Vandersnoot",
		full_name="Bo Vandersnoot",
		buddy="Ada Quackenbush",
		shoe_size=41,
	)
	s.row(
		"Report",
		name="Sales Person Summary",
		report_name="Sales Person Summary",
		is_standard="Yes",
		query="select 1",
	)
	s.row(
		"Navbar Item",
		name="nav1",
		parent="Navbar Settings",
		parenttype="Navbar Settings",
		parentfield="items",
		item_label="Log out",
	)
	s.row("Comment", name="c1", content="Ada Quackenbush called")
	s.row("Version", name="v1", data="{}")
	s.row("File", name="Home", is_folder=1, owner="ada@real.test", file_name="Home")
	s.row("File", name="f1", is_folder=0, file_name="ada-passport.pdf")
	s.row(
		"DefaultValue",
		name="d1",
		parent="ada@real.test",
		defkey="company_contact",
		defvalue="Ada Quackenbush",
	)
	s.row("DefaultValue", name="d2", parent="__default", defkey="currency", defvalue="EUR")
	s.sql(
		"INSERT INTO tabSingles VALUES ('System Settings', 'enable_scheduler', '0'), ('System Settings', 'contact', 'ada@real.test'), "
		"('Navbar Settings', 'brand_text', 'Quackenbush Ltd'), ('Navbar Settings', 'owner', 'ada@real.test')"
	)
	s.sql("INSERT INTO __global_search VALUES ('Customer', 'Ada Quackenbush', 'Ada Quackenbush')")
	s.sql("CREATE TABLE `tabGone Doctype` (name varchar(140), secret text)")
	s.sql("INSERT INTO `tabGone Doctype` VALUES ('x', 'Ada Quackenbush')")
	return s


def shop():
	"""The site of `make_shop`, as it was made."""
	global SHOP
	if SHOP is None:
		SHOP = make_shop()
		SHOP.conn.commit()
		SHOP.save()
	else:
		SHOP.reset()
	return SHOP


REAL = re.compile(
	r"quackenbush|vandersnoot|real\.test|adaq|nuts|old secret|passport|0107788|real-hash|010-7788", re.I
)


class SanitizeTest(unittest.TestCase):
	maxDiff = None

	@classmethod
	def setUpClass(cls):
		cls.site = s = shop()
		cls.plan, cls.leaks = fs.sanitize(s.conn, [fs.builtin_rules()])

	def test_nobody_is_left(self):
		for table, rows in self.site.dump().items():
			for row in rows:
				self.assertNotRegex(row, REAL, table)
		self.assertEqual(self.leaks, [])

	def test_a_renamed_record_keeps_its_links(self):
		one = self.site.one
		name, shown, contact = one(
			"SELECT name, customer_name, primary_contact FROM tabCustomer WHERE owner <> 'Administrator'"
		)
		self.assertTrue(name.startswith(shown + " "), (name, shown))
		self.assertEqual(one(f"SELECT count(*) FROM tabContact WHERE name = '{contact}'"), 1)
		self.assertEqual(one("SELECT link_name FROM `tabDynamic Link` WHERE name = 'dlAd'"), name)
		self.assertEqual(one("SELECT parent FROM `tabDynamic Link` WHERE name = 'dlAd'"), contact)
		# "ada quackenbush " is the same customer.
		self.assertEqual(
			self.site.sql("SELECT DISTINCT customer, buyer FROM `tabSales Invoice`"), ((name, shown),)
		)
		self.assertEqual(
			one("SELECT party, voucher_no, account FROM `tabGL Entry`"),
			(name, "ACC-SINV-2026-00001", "Debtors - X"),
		)

	def test_a_custom_doctype_nobody_wrote_rules_for(self):
		buddy = self.site.one("SELECT buddy FROM `tabClub Member` WHERE shoe_size = 41")
		self.assertEqual(
			self.site.one(f"SELECT name, full_name FROM `tabClub Member` WHERE name = '{buddy}'"),
			(buddy, buddy),
		)

	def test_a_user_is_the_same_address_everywhere(self):
		address = self.site.one("SELECT name FROM tabUser WHERE name LIKE '%@%'")
		self.assertRegex(address, r"^user-[0-9a-f]{12}@example\.com$")
		self.assertEqual(self.site.one("SELECT email FROM tabUser WHERE name LIKE '%@%'"), address)
		self.assertEqual(
			self.site.one("SELECT owner FROM tabCustomer WHERE owner <> 'Administrator'"), address
		)
		self.assertEqual(self.site.one("SELECT value FROM tabSingles WHERE field = 'contact'"), address)

	def test_the_system_users_stay(self):
		self.assertEqual(
			self.site.one("SELECT full_name, email FROM tabUser WHERE name = 'Administrator'"),
			("Administrator", "administrator@example.com"),
		)

	def test_passwords(self):
		rows = dict(self.site.sql("SELECT name, password FROM __Auth"))
		self.assertEqual(len(rows), 2)
		self.assertIn("Administrator", rows)
		for value in rows.values():
			self.assertRegex(value, r"^\$pbkdf2-sha256\$29000\$[A-Za-z0-9./]{22}\$[A-Za-z0-9./]{43}$")

	def test_what_makes_a_copy_worth_having_stays(self):
		one = self.site.one
		self.assertEqual(one("SELECT DISTINCT country, size FROM tabCustomer"), ("France", "Small"))
		self.assertEqual(one("SELECT sum(amount) FROM `tabSales Invoice`"), 11)
		self.assertEqual(one("SELECT count(*) FROM tabCustomer WHERE date_of_birth IS NOT NULL"), 0)
		self.assertEqual(one("SELECT query FROM tabReport"), "select 1")
		self.assertEqual(one("SELECT defvalue FROM tabDefaultValue"), "EUR")
		self.assertEqual(one("SELECT name, owner FROM tabFile"), ("Home", "Administrator"))
		self.assertEqual(one("SELECT name, current FROM tabSeries"), ("ACC-SINV-2026-", 2))

	def test_rows_of_a_settings_page_stay_on_it(self):
		self.assertEqual(self.site.one("SELECT parent FROM `tabNavbar Item`"), "Navbar Settings")

	def test_emptied(self):
		for table in ("tabComment", "tabVersion", "__global_search", "tabGone Doctype"):
			self.assertEqual(self.site.one(f"SELECT count(*) FROM `{table}`"), 0, table)


class RefusalTest(unittest.TestCase):
	def refused(self, site, message, rules="", **kwargs):
		site.conn.commit()
		before = site.dump()
		with self.assertRaises(fs.SanitizeError) as caught:
			fs.sanitize(site.conn, [fs.builtin_rules(), fs.Rules.parse(rules, "app")], **kwargs)
		self.assertIn(message, str(caught.exception))
		self.assertNotRegex(str(caught.exception), REAL)
		self.assertEqual(site.dump(), before)

	def test_not_neutralized(self):
		s = shop()
		s.sql("UPDATE tabSingles SET value = '1' WHERE field = 'enable_scheduler'")
		self.refused(s, "not neutralized")
		s.sql("UPDATE tabSingles SET value = '0' WHERE field = 'enable_scheduler'")
		s.row("Email Account", name="Sales", enable_outgoing=1)
		s.conn.commit()
		self.refused(s, "not neutralized")

	def test_a_name_in_what_is_kept(self):
		for text in ("where customer = 'Ada Quackenbush'", "ada@real.test", "tel 1-555-010-7788 ext"):
			s = shop()
			s.row("Report", name="Mine", report_name="Mine", is_standard="No", query=text)
			s.conn.commit()
			self.refused(s, "tabReport.query: ")

	def test_a_phone_number_without_its_country_code(self):
		s = shop()
		s.row("Report", name="Mine", report_name="Mine", is_standard="No", query="tel (555) 010-7788")
		self.refused(s, "tabReport.query: phone number")

	def test_a_real_value_in_a_site_wide_default(self):
		s = shop()
		s.row("DefaultValue", name="d3", parent="__global", defkey="notify", defvalue="ada@real.test")
		self.refused(s, "tabDefaultValue.defvalue: email")
		fs.sanitize(s.conn, [fs.builtin_rules(), fs.Rules.parse('clear = ["DefaultValue.notify"]', "app")])
		self.assertEqual(s.sql("SELECT defkey FROM tabDefaultValue"), (("currency",),))

	def test_a_replacement_the_database_refuses(self):
		s = shop()
		s.sql("ALTER TABLE tabContact ADD CONSTRAINT short CHECK (name LIKE '%-%')")
		self.addCleanup(s.sql, "ALTER TABLE tabContact DROP CONSTRAINT short")
		self.refused(s, "tabContact: MariaDB refused")

	def test_one_word_of_a_name_is_a_warning(self):
		s = shop()
		s.row("Report", name="Sales to Quackenbush", report_name="x", is_standard="No", query="select 2")
		s.conn.commit()
		self.refused(s, "tabReport.name: one word of a name", strict=True)
		_plan, leaks = fs.sanitize(s.conn, [fs.builtin_rules()])
		self.assertEqual([str(leak) for leak in leaks], ["tabReport.name: one word of a name (1 value(s))"])

	def test_what_an_app_ships_is_nobodys_name(self):
		s = shop()
		s.row("Contact", name="Sales Person Summary", first_name="Sales", last_name="Person")
		s.row("Report", name="Mine", report_name="Sales Person Summary", is_standard="No", query="select 2")
		s.conn.commit()
		self.assertEqual(fs.sanitize(s.conn, [fs.builtin_rules()])[1], [])


class CustomizedTest(unittest.TestCase):
	"""What people changed or made on the site itself."""

	def test_a_setting_copied_to_the_defaults(self):
		s = shop()
		s.row("DefaultValue", name="d3", parent="__default", defkey="contact", defvalue="ada@real.test")
		s.row("DefaultValue", name="d4", parent="__default", defkey="enable_scheduler", defvalue="0")
		s.conn.commit()
		fs.sanitize(s.conn, [fs.builtin_rules()])
		self.assertEqual(
			s.sql("SELECT defkey FROM tabDefaultValue ORDER BY 1"), (("currency",), ("enable_scheduler",))
		)

	def test_folders(self):
		s = shop()
		for name in ("Home/Attachments", "Home/Ada Quackenbush"):
			s.row("File", name=name, is_folder=1, file_name=name.split("/")[1])
		s.conn.commit()
		fs.sanitize(s.conn, [fs.builtin_rules()])
		self.assertEqual(s.sql("SELECT name FROM tabFile ORDER BY 1"), (("Home",), ("Home/Attachments",)))

	def test_a_naming_rule_changed_in_customize_form(self):
		# To a name, and from one: the records from before still have theirs.
		for old, new in (("hash", "field:visitor"), ("field:visitor", "hash")):
			s = shop()
			self.addCleanup(s.sql, "DROP TABLE IF EXISTS tabVisit")
			s.sql("DROP TABLE IF EXISTS tabVisit")
			s.doctype("Visit", "visitor", ("after", "Link", "Visit"), autoname=old)
			s.row("Property Setter", name="v", doc_type="Visit", property="autoname", value=new)
			s.row("Visit", name="Cy Wobbleton", visitor="Cy Wobbleton")
			s.row("Visit", name="0a1b2c3d4e", visitor="Cy Wobbleton", after="Cy Wobbleton")
			s.conn.commit()
			fs.sanitize(s.conn, [fs.builtin_rules()])
			name, visitor = s.one("SELECT name, visitor FROM tabVisit WHERE after IS NULL")
			self.assertEqual(visitor, name)
			self.assertEqual(s.one("SELECT after FROM tabVisit WHERE after IS NOT NULL"), name)
			self.assertNotIn("Wobbleton", repr(s.sql("SELECT * FROM tabVisit")))


class CopyTest(unittest.TestCase):
	"""`frappe-sanitize-copy` (lib/sanitize/sanitize_copy.py), as a server runs it, on a site that
	is as production left it. tests/sanitize.nix's bench has an app `club` with a rule."""

	def setUp(self):
		self.site = s = shop()
		s.sql("UPDATE tabSingles SET value = '1' WHERE field = 'enable_scheduler'")
		s.row("Email Account", name="Sales", enable_outgoing=1, enable_incoming=1)
		s.conn.commit()

	def run_copy(self, *args):
		self.site.conn.commit()
		done = subprocess.run(
			[COPY, *args, "--socket", SOCKET, "--user", "root"], capture_output=True, text=True, check=False
		)
		self.site.conn.commit()
		self.assertNotRegex(done.stdout + done.stderr, REAL)
		return done

	def test_it_neutralizes_and_sanitizes(self):
		done = self.run_copy(DB, "--yes")
		self.assertEqual(done.returncode, 0, done.stderr)
		for table, rows in self.site.dump().items():
			for row in rows:
				self.assertNotRegex(row, REAL, table)
		self.assertEqual(self.site.one("SELECT value FROM tabSingles WHERE field = 'enable_scheduler'"), "0")
		self.assertEqual(self.site.one("SELECT count(*) FROM `tabEmail Account`"), 0)

	def test_the_rules_of_the_benchs_apps(self):
		self.assertEqual(self.run_copy(DB, "--yes").returncode, 0)
		self.assertEqual(self.site.one("SELECT max(shoe_size) FROM `tabClub Member`"), 0)

	def test_a_refusal_leaves_it_live(self):
		self.site.row("Report", name="Mine", report_name="Mine", is_standard="No", query="ada@real.test")
		self.site.conn.commit()
		before = self.site.dump()
		done = self.run_copy(DB, "--yes")
		self.assertEqual(done.returncode, 1)
		self.assertIn("tabReport.query: email", done.stderr)
		self.assertEqual(self.site.dump(), before)

	def test_it_has_to_be_told(self):
		before = self.site.dump()
		done = self.run_copy(DB)
		self.assertEqual(done.returncode, 2)
		self.assertIn("--yes", done.stderr)
		self.assertEqual(self.site.dump(), before)

	def test_a_database_that_is_not_there(self):
		done = self.run_copy("ada@real.test", "--yes")
		self.assertEqual(done.returncode, 1)
		self.assertRegex(done.stderr, r"\(error 1049\)")


class RulesTest(unittest.TestCase):
	def test_an_apps_own(self):
		s = shop()
		rules = fs.Rules.parse(
			'keep = ["Customer.allergy"]\nclear = ["Club Member.shoe_size"]\nempty = ["GL Entry"]\n[fake]\n"Customer.details" = "phone"',
			"app",
		)
		fs.sanitize(s.conn, [fs.builtin_rules(), rules])
		self.assertEqual(s.one("SELECT DISTINCT allergy FROM tabCustomer"), "nuts")
		self.assertEqual(s.one("SELECT max(shoe_size) FROM `tabClub Member`"), 0)
		self.assertEqual(s.one("SELECT count(*) FROM `tabGL Entry`"), 0)
		self.assertRegex(s.sql("SELECT details FROM tabCustomer")[0][0], r"^\+1 555 \d{7}$")

	def test_names_that_are_numbers(self):
		s = shop()
		s.sql("UPDATE `tabSales Invoice` SET name = 'x7f3k2' WHERE amount = 6")
		s.conn.commit()
		rules = fs.Rules.parse('numbered = ["Sales Invoice"]', "app")
		fs.sanitize(s.conn, [fs.builtin_rules(), rules])
		self.assertEqual(s.one("SELECT name FROM `tabSales Invoice` WHERE amount = 6"), "x7f3k2")

	def test_a_mistake(self):
		for text, message in (
			("keep = ['*.*']", "keeps everything"),
			("config = ['*']", "keeps everything"),
			("numbered = ['*']", "keeps everything"),
			("keep = ['Customer']", 'not "DocType.fieldname"'),
			("kepe = []", "unknown key kepe"),
			("[fake]\n'A.b' = 'nam'", "expected one of"),
			("keep = 'x.y'", "must be a list"),
			("keep = [", "app: "),
		):
			with self.assertRaises(fs.SanitizeError) as caught:
				fs.Rules.parse(text, "app")
			self.assertIn(message, str(caught.exception))

	def test_the_plan_changes_nothing_and_names_nobody(self):
		s = shop()
		before = s.dump()
		text = "\n".join(fs.describe(fs.make_plan(s.cur, [fs.builtin_rules()])))
		self.assertEqual(s.dump(), before)
		self.assertNotRegex(text, REAL)
		self.assertIn("tabCustomer.name: record", text)
		self.assertIn("tabCustomer.removed_field: blank", text)
		self.assertIn("tabGL Entry.party: pointer (of the type in party_type)", text)
		self.assertIn("tabReport.query: kept", text)

	def test_another_run_gives_other_fakes(self):
		names = []
		for _ in range(2):
			s = shop()
			fs.sanitize(s.conn, [fs.builtin_rules()])
			names.append(s.sql("SELECT name FROM tabCustomer ORDER BY 1"))
		self.assertNotEqual(*names)


if __name__ == "__main__":
	unittest.main(verbosity=2)
