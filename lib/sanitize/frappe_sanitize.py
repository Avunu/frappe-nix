"""`bench sanitize`: take the people out of a copy of a production site.

Neutralizing a restored site stops it from acting (the scheduler, mail); it leaves
every name and record as it was. This blanks or fakes the data itself, so that a
copy can go to someone who may not see the original.

It denies by default. The site's own metadata (DocField, Custom Field, Property
Setter) says what a column is: text is blanked unless a rule keeps or fakes it, so
a field nobody has thought about loses its contents rather than leaking them.
Numbers, dates, choices and links stay: they are what makes a copy worth having.
The rules are sanitize.toml beside this file, then <app>/sanitize.toml of each
installed app, in installation order, the later winning.

A Frappe record's name is its key and often a person's name ("Ada Birch",
"Ada Birch-Billing", a user's address), so records are renamed, and every Link,
Dynamic Link and child row that points at them with it. A replacement depends on
the value alone, so each column needs one UPDATE and none needs to know of another.

It is one transaction. Before it commits, the text that was kept is searched for
the values that were replaced; anything found rolls the whole of it back. What is
found is reported by place and never by value: the report ends up in logs.

No Frappe import: it needs a MariaDB connection and nothing else, and is tested
that way (tests/test_sanitize.py). It runs on the bench's interpreter for its
MariaDB driver.
"""

from __future__ import annotations

import argparse
import base64
import collections
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from itertools import pairwise
from pathlib import Path
from typing import Any

BUILTIN_RULES = Path(__file__).with_name("sanitize.toml")
#: What every user's password is afterwards.
DEV_PASSWORD = "admin"
#: The users Frappe itself looks up by name.
SYSTEM_USERS = ("Administrator", "Guest")
#: The folders Frappe makes. Anybody else's may be called after a customer.
SYSTEM_FOLDERS = ("Home", "Home/Attachments")
#: Naming rules that give a record a name nobody chose.
RANDOM_NAMES = frozenset(("hash", "autoincrement", "uuid"))

KINDS = ("name", "first", "last", "email", "phone", "street", "city", "zip", "code", "blank")
#: Field types that hold what somebody wrote. The others are choices, links,
#: numbers and dates.
WRITTEN = {
	"Attach",
	"Attach Image",
	"Autocomplete",
	"Barcode",
	"Code",
	"Data",
	"Geolocation",
	"HTML Editor",
	"JSON",
	"Long Text",
	"Markdown Editor",
	"Phone",
	"Read Only",
	"Signature",
	"Small Text",
	"Text",
	"Text Editor",
}
TEXT_COLUMNS = {
	"blob",
	"char",
	"json",
	"longblob",
	"longtext",
	"mediumblob",
	"mediumtext",
	"text",
	"tinytext",
	"varbinary",
	"varchar",
}
#: Tables that belong to Frappe and to no DocType, and are emptied.
INTERNAL = ("__Auth", "__UserSettings", "__global_search", "tabSessions")
#: Tables with rules of their own (see `_special`).
SPECIAL = ("tabDefaultValue", "tabFile", "tabSeries", "tabSingles")
#: A naming series is a prefix in capitals and a number; anything else may be words.
SERIES = re.compile(r"(?=.*[A-Z])[A-Z0-9/._-]+")


class SanitizeError(Exception):
	"""The site was not sanitized. The text never holds its data."""


# --- Rules ---------------------------------------------------------------------


@dataclass
class Rules:
	"""One sanitize.toml."""

	source: str
	config: list[str] = field(default_factory=list)
	numbered: list[str] = field(default_factory=list)
	empty: list[str] = field(default_factory=list)
	keep: list[str] = field(default_factory=list)
	clear: list[str] = field(default_factory=list)
	allow: list[str] = field(default_factory=list)
	fake: dict[str, str] = field(default_factory=dict)
	shipped: dict[str, str] = field(default_factory=dict)

	@classmethod
	def parse(cls, text: str, source: str) -> Rules:
		try:
			data = tomllib.loads(text)
		except tomllib.TOMLDecodeError as exc:
			raise SanitizeError(f"{source}: {exc}") from None
		lists, tables = ("config", "numbered", "empty", "keep", "clear", "allow"), ("fake", "shipped")
		unknown = sorted(set(data) - {*lists, *tables})
		if unknown:
			raise SanitizeError(f"{source}: unknown key {', '.join(unknown)}")
		for key in lists:
			value = data.get(key, [])
			if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
				raise SanitizeError(f"{source}: {key} must be a list of strings")
		for key in tables:
			value = data.get(key, {})
			if not isinstance(value, dict) or not all(isinstance(v, str) for v in value.values()):
				raise SanitizeError(f"{source}: {key} must be a table of strings")
		for pattern in [*data.get("keep", []), *data.get("clear", []), *data.get("fake", {})]:
			if pattern.count(".") != 1:
				raise SanitizeError(f'{source}: "{pattern}" is not "DocType.fieldname"')
		for pattern in [*data.get("keep", []), *data.get("config", []), *data.get("numbered", [])]:
			# Would turn deny-by-default off for the whole site.
			if not pattern.replace("*", "").replace("?", "").strip("."):
				raise SanitizeError(f'{source}: "{pattern}" keeps everything')
		for pattern, kind in data.get("fake", {}).items():
			if kind not in KINDS:
				raise SanitizeError(f'{source}: "{pattern}" = "{kind}": expected one of {", ".join(KINDS)}')
		return cls(source, **data)

	def action(self, doctype: str, fieldname: str) -> str | None:
		"""What this file says of a field, the most careful answer first."""
		name = f"{doctype}.{fieldname}"
		if any(fnmatchcase(name, p) for p in self.clear):
			return "clear"
		# A literal pattern says more than a wildcard one, and a long one more
		# than a short one.
		for pattern in sorted(self.fake, key=lambda p: ("*" in p or "?" in p, -len(p), p)):
			if fnmatchcase(name, pattern):
				return self.fake[pattern]
		if any(fnmatchcase(name, p) for p in self.keep):
			return "keep"
		return None


def builtin_rules() -> Rules:
	return Rules.parse(BUILTIN_RULES.read_text(), "frappe-nix")


# --- The plan --------------------------------------------------------------------


@dataclass(frozen=True)
class Action:
	#: One of KINDS; "clear" (goes, whatever its type); "record" (another
	#: record's name); "pointer" (a record's name, whose type `by` names).
	kind: str
	by: str = ""


KEEP = Action("keep")
BLANK = Action("blank")


@dataclass(frozen=True)
class Column:
	table: str
	name: str
	nullable: bool
	limit: int | None
	unique: bool
	json: bool


@dataclass
class Plan:
	#: Tables whose rows go.
	empty: list[str]
	#: What changes, by table.
	change: dict[str, list[tuple[Column, Action]]]
	#: Text that stays, which is what is searched afterwards.
	keep: list[Column]
	#: tabSingles, by (doctype, fieldname).
	singles: dict[tuple[str, str], Action]
	#: Record types whose names say nothing of a person.
	plain: frozenset[str]
	#: The prefixes of names that are a series and a number.
	series: list[str]
	allow: list[str]
	#: table -> SQL that is true of the rows an app shipped.
	shipped: dict[str, str]
	#: Record types whose names are random, which there is no point in searching.
	random: frozenset[str]
	#: The site's defaults (tabDefaultValue) that go, by key.
	defaults: list[str]


def _query(cur, statement: str, args: Any = None) -> list[tuple]:
	cur.execute(statement, args)
	return list(cur.fetchall())


def quote(name: str) -> str:
	return "`" + name.replace("`", "``") + "`"


def literal(value: str) -> str:
	return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"


class Site:
	"""The metadata of the site a cursor is connected to."""

	def __init__(self, cur) -> None:
		self.db = _query(cur, "SELECT DATABASE()")[0][0]
		self.doctypes: dict[str, tuple[bool, bool, str]] = {
			name: (bool(single), bool(child), (autoname or "").strip())
			for name, single, child, autoname in _query(
				cur, "SELECT name, issingle, istable, autoname FROM tabDocType"
			)
		}
		#: doctype -> its naming rules. Customize Form can change one, and the
		#: records from before keep the names the old one gave them: both count.
		self.naming: dict[str, set[str]] = {
			name: {autoname.lower()} for name, (_single, _child, autoname) in self.doctypes.items()
		}
		for doctype, autoname in _query(
			cur, "SELECT doc_type, value FROM `tabProperty Setter` WHERE property = 'autoname'"
		):
			if doctype in self.naming:
				self.naming[doctype].add((autoname or "").strip().lower())
		#: doctype -> fieldname -> [fieldtype, options, fetch_from]
		self.fields: dict[str, dict[str, list[str]]] = collections.defaultdict(dict)
		for doctype, name, *rest in _query(
			cur,
			"SELECT parent, fieldname, fieldtype, options, fetch_from FROM tabDocField "
			"UNION ALL SELECT dt, fieldname, fieldtype, options, fetch_from FROM `tabCustom Field`",
		):
			self.fields[doctype][name] = [(v or "").strip() for v in rest]
		where = {"fieldtype": 0, "options": 1, "fetch_from": 2}
		for doctype, name, prop, value in _query(
			cur,
			"SELECT doc_type, field_name, property, value FROM `tabProperty Setter` "
			"WHERE property IN ('fieldtype', 'options', 'fetch_from')",
		):
			if name in self.fields[doctype]:
				self.fields[doctype][name][where[prop]] = (value or "").strip()
		#: child doctype -> the doctypes it is a table in
		self.parents: dict[str, set[str]] = collections.defaultdict(set)
		for doctype, fields in self.fields.items():
			for fieldtype, options, _fetch in fields.values():
				if fieldtype in ("Table", "Table MultiSelect"):
					self.parents[options].add(doctype)

	def is_child(self, doctype: str) -> bool:
		return self.doctypes.get(doctype, (False, False, ""))[1]

	def is_random(self, doctype: str) -> bool:
		"""Whether every name of a DOCTYPE record is a random one."""
		return self.is_child(doctype) or self.naming[doctype] <= RANDOM_NAMES

	def with_children(self, doctypes: set[str]) -> set[str]:
		"""DOCTYPES, and each child table that belongs to nothing else."""
		grown = set(doctypes)
		while more := {
			child
			for child, parents in self.parents.items()
			if child not in grown and self.is_child(child) and parents <= grown
		}:
			grown |= more
		return grown


class Planner:
	def __init__(self, site: Site, rules: Iterable[Rules]) -> None:
		self.site = site
		self.rules = list(rules)
		config, empty = set(), set()
		for source in self.rules:
			# The later file wins, and a type is only one of the two.
			for doctype in site.doctypes:
				if any(fnmatchcase(doctype, p) for p in source.empty):
					empty.add(doctype)
					config.discard(doctype)
				elif any(fnmatchcase(doctype, p) for p in source.config):
					config.add(doctype)
					empty.discard(doctype)
		self.config = site.with_children(config)
		self.empty = site.with_children(empty)
		self.plain = frozenset(
			doctype
			for doctype, (single, _child, _autoname) in site.doctypes.items()
			if doctype in self.config
			# A Single's record is named after it, and a child row by a hash.
			or single
			or site.is_random(doctype)
			or any(fnmatchcase(doctype, p) for source in self.rules for p in source.numbered)
		)

	def link(self, doctype: str) -> Action:
		"""What happens to a name of a DOCTYPE record, wherever it stands."""
		if doctype in self.plain:
			return KEEP
		return Action("email") if doctype == "User" else Action("record")

	def rule(self, doctype: str, fieldname: str) -> Action | None:
		for source in reversed(self.rules):
			if action := source.action(doctype, fieldname):
				return KEEP if action == "keep" else Action(action)
		return None

	def field(self, doctype: str, fieldname: str, depth: int = 0) -> Action:
		"""What happens to a field that can hold text."""
		fieldtype, options, fetch = self.site.fields[doctype].get(fieldname, ("", "", ""))
		rule = self.rule(doctype, fieldname)
		if rule and rule.kind == "clear":
			return rule
		if fieldtype == "Link":
			return self.link(options) if options in self.site.doctypes else BLANK
		if fieldtype == "Dynamic Link":
			return Action("pointer", options) if options else BLANK
		if fieldtype == "Password":
			return BLANK
		# A record that takes its name from this field has the same one in it.
		if f"field:{fieldname}".lower() in self.site.naming.get(doctype, ()):
			return self.link(doctype)
		if fieldtype and fieldtype not in WRITTEN:
			return KEEP
		if doctype in self.config:
			# Whose settings they are is still somebody's address. A column
			# without a field is what a removed field left behind.
			contact = fieldtype == "Phone" or options in ("Email", "Phone")
			literal_rule = rule and any(f"{doctype}.{fieldname}" in r.fake for r in self.rules)
			if literal_rule:
				return rule
			return KEEP if fieldtype and not contact else BLANK
		if rule:
			return rule
		if fieldtype == "Phone" or options == "Phone":
			return Action("phone")
		if options == "Email":
			return Action("email")
		if fieldtype and "." in fetch and depth < 4:
			# A copy of a linked record's field goes the way of the original.
			link, source = fetch.split(".", 1)
			target = self.site.fields[doctype].get(link, ("", "", ""))
			if target[0] == "Link" and target[1] in self.site.doctypes:
				return self.field(target[1], source, depth + 1)
		return BLANK

	def column(self, doctype: str, name: str) -> Action:
		"""`field`, for the columns every table has as well."""
		if name in self.site.fields.get(doctype, {}):
			return self.field(doctype, name)
		if name == "name":
			return self.link(doctype)
		if name in ("owner", "modified_by"):
			return Action("email")
		if name == "parent":
			return Action("pointer", "parenttype")
		if name in ("parenttype", "parentfield"):
			return KEEP
		return self.field(doctype, name)


def make_plan(cur, rules: Iterable[Rules]) -> Plan:
	site = Site(cur)
	planner = Planner(site, rules)
	rules = planner.rules
	is_json = {
		(table, m[1])
		for table, clause in _query(
			cur,
			"SELECT table_name, check_clause FROM information_schema.check_constraints "
			"WHERE constraint_schema = DATABASE()",
		)
		if (m := re.fullmatch(r"json_valid\(`(.+)`\)", clause))
	}
	random = frozenset(d for d in site.doctypes if site.is_random(d))
	plan = Plan([], {}, [], {}, planner.plain, [], [a for r in rules for a in r.allow], {}, random, [])
	for table, name, data_type, nullable, limit, key, generated in _query(
		cur,
		"SELECT table_name, column_name, data_type, is_nullable, character_maximum_length, "
		"column_key, coalesce(generation_expression, '') "
		"FROM information_schema.columns JOIN information_schema.tables USING (table_schema, table_name) "
		"WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE' ORDER BY table_name, ordinal_position",
	):
		doctype = table.removeprefix("tab")
		if table in SPECIAL:
			continue
		if doctype in planner.empty or table in INTERNAL or doctype not in site.doctypes:
			# The last is a table whose DocType is gone, or that an app made itself.
			if table not in plan.empty:
				plan.empty.append(table)
			continue
		if generated:
			continue
		column = Column(
			table, name, nullable == "YES", limit, key in ("PRI", "UNI"), (table, name) in is_json
		)
		if data_type not in TEXT_COLUMNS:
			# A number or a date goes only when it is named.
			rule = planner.rule(doctype, name)
			if rule and rule.kind == "clear":
				plan.change.setdefault(table, []).append((column, rule))
			continue
		action = planner.column(doctype, name)
		if action == KEEP:
			plan.keep.append(column)
		else:
			plan.change.setdefault(table, []).append((column, action))
	for doctype, name in _query(cur, "SELECT DISTINCT doctype, field FROM tabSingles"):
		if name in ("owner", "modified_by"):
			action = Action("email")
		elif name in ("name", "creation", "modified", "docstatus", "idx"):
			action = KEEP
		else:
			action = planner.field(doctype, name)
		plan.singles[doctype, name] = BLANK if action.kind in ("pointer", "clear") else action
	# System Settings copies each of its fields to the site's defaults, under the
	# field's name. What goes there goes here too; the rest stays, and is searched.
	kept = {name for (_doctype, name), action in plan.singles.items() if action == KEEP}
	for (key,) in _query(cur, "SELECT DISTINCT defkey FROM tabDefaultValue WHERE defkey IS NOT NULL"):
		rule = planner.rule("DefaultValue", key)
		copied = key not in kept and any(name == key for _doctype, name in plan.singles)
		if rule != KEEP if rule else copied:
			plan.defaults.append(key)
	plan.keep += [
		Column("tabDefaultValue", name, True, None, False, False) for name in ("defkey", "defvalue")
	]
	plan.series = sorted(
		{s for (s,) in _query(cur, "SELECT name FROM tabSeries") if s and SERIES.fullmatch(s)}
	)
	shipped = {d: sql for r in rules for d, sql in r.shipped.items() if d in site.doctypes}
	for doctype, sql in shipped.items():
		plan.shipped[f"tab{doctype}"] = sql
	for child, parents in site.parents.items():
		if site.is_child(child) and (sources := sorted(parents & set(shipped))):
			plan.shipped[f"tab{child}"] = " OR ".join(
				f"(parenttype = {literal(p)} AND parent IN (SELECT name FROM {quote('tab' + p)} WHERE {shipped[p]}))"
				for p in sources
			)
	return plan


# --- What replaces a value -------------------------------------------------------

#: Invented on purpose: a real surname in this list would be somebody's.
# fmt: off
_FIRST = [
	"Ada", "Alba", "Arlo", "Bea", "Boyd", "Cato", "Cleo", "Cora", "Dax", "Dora",
	"Edda", "Enzo", "Esme", "Ezra", "Faye", "Finn", "Gia", "Hugo", "Ida", "Ines",
	"Ivo", "Jada", "Jude", "Kai", "Lena", "Levi", "Lola", "Luca", "Mara", "Milo",
	"Nell", "Nico", "Noor", "Odin", "Opal", "Otto", "Pia", "Remy", "Rhea", "Saul",
	"Skye", "Theo", "Uma", "Vera", "Wade", "Wren", "Yara", "Zane", "Zeke", "Zora",
]
_LAST_A = [
	"Amber", "Ash", "Birch", "Bram", "Cinder", "Clover", "Copper", "Dusk", "Elder",
	"Ember", "Fable", "Fern", "Flint", "Frost", "Hazel", "Hollow", "Juniper", "Lark",
	"Linden", "Maple", "Marsh", "Mock", "Moss", "Nettle", "Onyx", "Pebble", "Quill",
	"Raven", "Reed", "Rowan", "Rune", "Sable", "Sample", "Sorrel", "Tansy", "Test",
	"Thistle", "Umber", "Willow", "Wisp",
]
_LAST_B = [
	"bell", "bottom", "bury", "combe", "croft", "dale", "fold", "garth", "hurst",
	"ley", "mere", "mont", "ridge", "stead", "thwaite", "wick",
]
_CITIES = [
	"Sampleton", "Testbury", "Mockford", "Dummerville", "Fakenham-on-Test",
	"Port Fixture", "New Example",
]
# fmt: on


class Faker:
	"""Replacements as SQL expressions, so that a table is one UPDATE.

	A value is hashed with a salt and the hash picks the fake: the same value
	gets the same one in every table, and another on the next run, because the
	salt is random, used once and kept nowhere.
	"""

	def __init__(self, plan: Plan, salt: str) -> None:
		self.salt = salt
		self.plain = ", ".join(map(literal, sorted(plan.plain))) or "NULL"
		self.series = (
			literal("^(" + "|".join(re.escape(s) for s in plan.series) + ")[0-9]{2,}$") if plan.series else ""
		)

	def value(self, kind: str, column: str, limit: int | None = None) -> str:
		v = quote(column)
		normal = f"lower(trim({v}))"
		if kind == "phone":
			normal = f"regexp_replace({v}, '[^0-9]', '')"
		h = f"sha2(concat({literal(self.salt)}, {normal}), 256)"
		exact = f"CONVERT({v} USING utf8mb4) COLLATE utf8mb4_bin"

		def number(at: int, modulo: int) -> str:
			return f"(conv(substr({h}, {at}, 7), 16, 10) MOD {modulo})"

		def pick(at: int, words: list[str]) -> str:
			return f"elt(1 + {number(at, len(words))}, {', '.join(map(literal, words))})"

		first = pick(1, _FIRST)
		last = f"concat({pick(8, _LAST_A)}, {pick(15, _LAST_B)})"
		fake = {
			"name": f"concat({first}, ' ', {last})",
			"first": first,
			"last": last,
			# A name is a key: the rest of the hash keeps two from meeting.
			"record": f"concat({first}, ' ', {last}, ' ', substr({h}, 23, 8))",
			"email": f"concat('user-', substr({h}, 23, 12), '@example.com')",
			"phone": f"concat('+1 555 ', lpad({number(1, 10**7)}, 7, '0'))",
			"street": f"concat(1 + {number(1, 9999)}, ' ', {pick(8, _LAST_A)}, ' Street')",
			"city": pick(1, _CITIES),
			"zip": f"lpad({number(1, 10**5)}, 5, '0')",
			"code": f"substr({h}, 23, 12)",
		}[kind]
		if limit and limit < 40 and kind != "record":
			fake = f"left({fake}, {limit})"
		same = f"{v} IS NULL OR {v} = ''"
		if kind in ("email", "record"):
			same += f" OR {exact} IN ({', '.join(map(literal, SYSTEM_USERS))})"
		if kind == "record" and self.series:
			same += f" OR {exact} REGEXP {self.series}"
		return f"CASE WHEN {same} THEN {v} ELSE {fake} END"

	def pointer(self, column: str, by: str) -> str:
		kind = f"CONVERT({quote(by)} USING utf8mb4) COLLATE utf8mb4_bin"
		return (
			f"CASE WHEN {kind} IN ({self.plain}) THEN {quote(column)} "
			f"WHEN {kind} = 'User' THEN {self.value('email', column)} "
			f"ELSE {self.value('record', column)} END"
		)

	def column(self, column: Column, action: Action) -> str:
		if action.kind in ("blank", "clear"):
			if column.nullable:
				return "NULL"
			if column.unique:
				return "concat('x', `name`)"
			return "'{}'" if column.json else "DEFAULT" if action.kind == "clear" else "''"
		if action.kind == "pointer":
			return self.pointer(column.name, action.by)
		# Two people may get one name; two records may not.
		kind = "record" if action.kind == "name" and column.unique else action.kind
		return self.value(kind, column.name, column.limit)


# --- What must not be left -------------------------------------------------------
# As in odoo-nix's odoo_nix_cli/sanitize.py. Both are to come from nix-devops
# (its docs/proposals/dev-data.md).

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"\+?\d[\d\s().\-/]{5,}\d")
_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")  # noqa: RUF001
_TAG = re.compile(r"<[^>]*>")
#: The words of a name that are compared. Longer ones are the same person.
_WORDS = 6
#: The least certain kind of find.
WORD = "one word of a name"


def _digits(text: str) -> str:
	# The last ten: with or without a country code is the same number.
	return re.sub(r"\D", "", text)[-10:]


class Known:
	"""The real values, in the forms a text could repeat them in."""

	def __init__(self, allow: Iterable[str] = ()) -> None:
		self.emails: set[str] = set()
		self.numbers: set[str] = set()
		#: first two words -> the whole runs that start with them
		self.phrases: dict[tuple[str, str], set[tuple[str, ...]]] = {}
		#: The single words of names: a report is called "Sales to Birch" as often
		#: as "Sales to Ada Birch". Many are ordinary words too, so `forget` takes
		#: out those an app uses, and what is left is a warning (`sanitize`).
		self.words: set[str] = set()
		allow = [a.lower() for a in allow]
		self.allow = {tuple(_WORD.findall(a)) for a in allow}
		self.allow_emails = {a for a in allow if "@" in a}

	def add(self, kind: str, value: str) -> None:
		if kind == "email":
			self.emails |= {m.lower() for m in _EMAIL.findall(value)} - self.allow_emails
		elif kind == "phone":
			number = _digits(value)
			if len(number) >= 7:
				self.numbers.add(number)
		elif kind in ("name", "record", "street"):
			words = tuple(_WORD.findall(value.lower()))[:_WORDS]
			# One word, or "Main Street", is as likely to be a coincidence.
			if len(words) >= (3 if kind == "street" else 2) and words not in self.allow:
				self.phrases.setdefault(words[:2], set()).add(words)
		if kind in ("name", "record", "first", "last") and "@" not in value:
			self.words |= {
				w
				for w in _WORD.findall(value.lower())
				if len(w) >= 4 and not any(c.isdigit() for c in w) and (w,) not in self.allow
			}

	def forget(self, text: str) -> None:
		"""TEXT came with an app: what it says is nobody's."""
		words = [w.lower() for w in _WORD.findall(text)]
		self.words.difference_update(words)
		for i, pair in enumerate(pairwise(words)):
			for phrase in [p for p in self.phrases.get(pair, ()) if tuple(words[i : i + len(p)]) == p]:
				self.phrases[pair].discard(phrase)

	def find(self, text: str) -> str | None:
		"""What kind of real value a text repeats."""
		if "@" in text and any(m.lower() in self.emails for m in _EMAIL.findall(text)):
			return "email"
		if any(_digits(m) in self.numbers for m in _PHONE.findall(text)):
			return "phone number"
		plain = _TAG.sub(" ", text) if "<" in text else text
		words = [w.lower() for w in _WORD.findall(plain)]
		for i, pair in enumerate(pairwise(words)):
			for phrase in self.phrases.get(pair, ()):
				if tuple(words[i : i + len(phrase)]) == phrase:
					return "name or address"
		return WORD if self.words.intersection(words) else None


def _texts(cur, table: str, column: str, where: str = "TRUE") -> Iterator[str]:
	cur.execute(
		f"SELECT DISTINCT {quote(column)} FROM {quote(table)} WHERE {quote(column)} <> '' AND ({where})"
	)
	while rows := cur.fetchmany(5000):
		for (value,) in rows:
			yield value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)


def collect(cur, plan: Plan) -> Known:
	"""The values the plan replaces."""
	known = Known(plan.allow)
	series = re.compile("(?:" + "|".join(map(re.escape, plan.series)) + ")[0-9]{2,}") if plan.series else None
	system = {u.lower() for u in SYSTEM_USERS}
	for table, columns in plan.change.items():
		for column, action in columns:
			kinds = [(action.kind, "TRUE")]
			if action.kind == "pointer":
				by = quote(action.by)
				plain = ", ".join(map(literal, sorted(plan.plain))) or "NULL"
				kinds = [("email", f"{by} = 'User'"), ("record", f"{by} <> 'User' AND {by} NOT IN ({plain})")]
			for kind, where in kinds:
				if kind in ("blank", "clear", "city", "zip", "code"):
					continue
				for value in _texts(cur, table, column.name, where):
					if value.lower() in system or (kind == "record" and series and series.fullmatch(value)):
						continue
					known.add(kind, value)
					if kind == "record":
						# A record named after an address, as a user is.
						known.add("email", value)
	return known


@dataclass(frozen=True)
class Leak:
	table: str
	column: str
	kind: str
	rows: int

	def __str__(self) -> str:
		return f"{self.table}.{self.column}: {self.kind} ({self.rows} value(s))"


def find_leaks(cur, plan: Plan, known: Known) -> list[Leak]:
	"""Where a kept column repeats a real value."""
	shipped = {}
	for table, where in plan.shipped.items():
		try:
			cur.execute(f"SELECT 1 FROM {quote(table)} WHERE {where} LIMIT 1")
			cur.fetchall()
			shipped[table] = where
		except Exception:  # A column this version of Frappe does not have.
			continue
	columns = [c for c in plan.keep if not (c.name == "name" and c.table.removeprefix("tab") in plan.random)]
	for column in columns:
		if where := shipped.get(column.table):
			for text in _texts(cur, column.table, column.name, where):
				known.forget(text)
	found: collections.Counter[tuple[str, str, str]] = collections.Counter()
	for column in columns:
		where = shipped.get(column.table)
		for text in _texts(cur, column.table, column.name, f"NOT coalesce({where}, 0)" if where else "TRUE"):
			if kind := known.find(text):
				found[column.table, column.name, kind] += 1
	kept = [f"{literal(d)}, {literal(f)}" for (d, f), a in plan.singles.items() if a == KEEP]
	if kept:
		where = f"(doctype, field) IN ({', '.join(f'({k})' for k in kept)})"
		for text in _texts(cur, "tabSingles", "value", where):
			if kind := known.find(text):
				found["tabSingles", "value", kind] += 1
	return [Leak(*key, rows) for key, rows in sorted(found.items())]


# --- The work --------------------------------------------------------------------


def is_neutralized(cur) -> bool:
	"""What a restored copy is and production is not: `bench restore` pauses the
	scheduler and switches every Email Account off."""
	paused = _query(
		cur, "SELECT value FROM tabSingles WHERE doctype = 'System Settings' AND field = 'enable_scheduler'"
	)
	mail = _query(
		cur, "SELECT count(*) FROM `tabEmail Account` WHERE enable_outgoing = 1 OR enable_incoming = 1"
	)
	return not any(str(v) not in ("0", "", "None") for (v,) in paused) and not mail[0][0]


def neutralize(cur) -> None:
	"""What `bench restore` does to a copy, in the caller's transaction."""
	cur.execute(
		"UPDATE tabSingles SET value = '0' WHERE doctype = 'System Settings' AND field = 'enable_scheduler'"
	)
	cur.execute("UPDATE `tabEmail Account` SET enable_outgoing = 0, enable_incoming = 0")


def password_hash(password: str) -> str:
	"""passlib's pbkdf2_sha256, which Frappe checks passwords with."""

	def encode(raw: bytes) -> str:
		return base64.b64encode(raw).decode().rstrip("=").replace("+", ".")

	salt, rounds = secrets.token_bytes(16), 29000
	digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
	return f"$pbkdf2-sha256${rounds}${encode(salt)}${encode(digest)}"


def _rewrite(cur, plan: Plan, faker: Faker) -> None:
	for table in plan.empty:
		# Not TRUNCATE, which commits.
		cur.execute(f"DELETE FROM {quote(table)}")
	for table, columns in plan.change.items():
		sets = ", ".join(f"{quote(c.name)} = {faker.column(c, a)}" for c, a in columns)
		try:
			cur.execute(f"UPDATE {quote(table)} SET {sets}")
		except Exception as exc:
			# Not str(exc): it quotes the row.
			code = exc.args[0] if exc.args else type(exc).__name__
			raise SanitizeError(
				f"{table}: MariaDB refused the replacement (error {code}). "
				"Give the column a rule in the app's sanitize.toml."
			) from None


def _special(cur, plan: Plan, faker: Faker) -> None:
	"""The tables whose rows are not one record type's."""
	by_kind: dict[str, list[str]] = collections.defaultdict(list)
	for (doctype, name), action in plan.singles.items():
		if action != KEEP:
			by_kind[action.kind].append(f"({literal(doctype)}, {literal(name)})")
	for kind, keys in by_kind.items():
		value = "NULL" if kind == "blank" else faker.value(kind, "value")
		cur.execute(f"UPDATE tabSingles SET value = {value} WHERE (doctype, field) IN ({', '.join(keys)})")
	# A user's own defaults; the site's stay.
	cur.execute("DELETE FROM tabDefaultValue WHERE parent NOT IN ('__default', '__global')")
	for key in plan.defaults:
		cur.execute("DELETE FROM tabDefaultValue WHERE defkey = %s", (key,))
	folders = ", ".join(map(literal, SYSTEM_FOLDERS))
	cur.execute(f"DELETE FROM tabFile WHERE is_folder = 0 OR name NOT IN ({folders})")
	cur.execute("UPDATE tabFile SET owner = 'Administrator', modified_by = 'Administrator'")
	names = [s for (s,) in _query(cur, "SELECT name FROM tabSeries") if s and s not in plan.series]
	for name in names:
		cur.execute("DELETE FROM tabSeries WHERE name = %s", (name,))


def _users(cur, password: str) -> None:
	"""Everybody signs in with their (fake) address and DEV_PASSWORD."""
	system = ", ".join(map(literal, SYSTEM_USERS))
	cur.execute(
		"UPDATE tabUser SET first_name = name, last_name = NULL, full_name = name, username = lower(name), "
		f"email = concat(lower(name), '@example.com') WHERE name IN ({system})"
	)
	for (name,) in _query(cur, "SELECT name FROM tabUser WHERE enabled = 1 AND name <> 'Guest'"):
		cur.execute(
			"INSERT INTO __Auth (doctype, name, fieldname, password, encrypted) VALUES ('User', %s, 'password', %s, 0)",
			(name, password),
		)


def sanitize(
	conn,
	rules: Iterable[Rules],
	say=lambda _message: None,
	*,
	strict: bool = False,
	known_copy: bool = False,
) -> tuple[Plan, list[Leak]]:
	"""Sanitize the site's database CONN is connected to, or leave it as it was.

	Refuses one that is not neutralized. That is what a copy is and production is
	not, so it is also what stands between this and the wrong database: with
	KNOWN_COPY the caller vouches for it, and it is neutralized here. Returns the
	plan, and where one word of a name is in what was kept: that is too often a
	coincidence to refuse for.
	"""
	cur = conn.cursor()
	conn.rollback()
	try:
		if known_copy:
			neutralize(cur)
		if not is_neutralized(cur):
			raise SanitizeError(
				"this site is not neutralized, so it may be production. Sanitizing destroys data: "
				"do it on a copy (`bench restore` neutralizes one; for a dump of your own, `bench restore FILE --neutralize`)."
			)
		plan = make_plan(cur, rules)
		tables = [*plan.empty, *plan.change, *SPECIAL]
		odd = _query(
			cur,
			"SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE() "
			"AND table_type = 'BASE TABLE' AND engine <> 'InnoDB' AND table_rows > 0",
		)
		if odd := sorted({t for (t,) in odd} & (set(tables) - set(INTERNAL))):
			raise SanitizeError(f"not InnoDB, so not undone if this fails: {', '.join(odd)}")
		say(f"reading the values to replace, from {sum(map(len, plan.change.values()))} columns")
		known = collect(cur, plan)
		# An assignment sees the row as it was, whatever else the UPDATE sets.
		cur.execute(
			"SET SESSION sql_mode = 'SIMULTANEOUS_ASSIGNMENT,STRICT_TRANS_TABLES', "
			"foreign_key_checks = 0, group_concat_max_len = 1048576"
		)
		faker = Faker(plan, secrets.token_hex(16))
		say(f"emptying {len(plan.empty)} tables, and replacing or blanking in {len(plan.change)}")
		_rewrite(cur, plan, faker)
		_special(cur, plan, faker)
		# One hash for everybody: the password is public, and hashing is slow.
		_users(cur, password_hash(DEV_PASSWORD))
		say(f"searching {len(plan.keep)} columns that were kept for real values")
		leaks = find_leaks(cur, plan, known)
		if certain := [leak for leak in leaks if strict or leak.kind != WORD]:
			raise SanitizeError(
				"real values are still in what the rules keep. Nothing was changed.\n  "
				+ "\n  ".join(map(str, certain))
			)
		conn.commit()
	except BaseException:
		conn.rollback()
		raise
	return plan, leaks


def describe(plan: Plan) -> Iterator[str]:
	"""What each column gets, for `--plan`. Never a value."""
	for table in plan.empty:
		yield f"{table}: every row goes"
	for table, columns in sorted(plan.change.items()):
		for column, action in columns:
			detail = f" (of the type in {action.by})" if action.by else ""
			yield f"{table}.{column.name}: {action.kind}{detail}"
	for (doctype, name), action in sorted(plan.singles.items()):
		if action != KEEP:
			yield f"{doctype}.{name}: {action.kind}"
	for key in plan.defaults:
		yield f"DefaultValue.{key}: clear"
	for column in plan.keep:
		yield f"{column.table}.{column.name}: kept"


# --- The command -----------------------------------------------------------------


def open_database(**where: Any):
	"""A connection, by whichever driver the bench has."""
	try:
		import MySQLdb as driver  # Frappe 16
	except ImportError:
		import pymysql as driver  # Frappe 15
	return driver.connect(charset="utf8mb4", **where)


def connect(sites: Path, site: str):
	"""The site's own database, as its own user."""
	config = {}
	for path in (sites / "common_site_config.json", sites / site / "site_config.json"):
		if path.is_file():
			config.update(json.loads(path.read_text()))
	if config.get("db_type", "mariadb") != "mariadb":
		raise SanitizeError("only MariaDB sites can be sanitized")
	if not config.get("db_name"):
		raise SanitizeError(f"no site {site} in {sites}")
	socket = os.environ.get("FRAPPE_DB_SOCKET") or config.get("db_socket")
	where = (
		{"unix_socket": socket}
		if socket
		else {"host": config.get("db_host") or "127.0.0.1", "port": int(config.get("db_port") or 3306)}
	)
	return open_database(
		user=config.get("db_user") or config["db_name"],
		password=config.get("db_password") or "",
		database=config["db_name"],
		**where,
	)


def app_rules(cur, apps: Path) -> list[Rules]:
	"""frappe-nix's rules, then each installed app's own."""
	rules = [builtin_rules()]
	for (app,) in _query(cur, "SELECT app_name FROM `tabInstalled Application` ORDER BY idx"):
		path = apps / app / app / "sanitize.toml"
		if path.is_file():
			rules.append(Rules.parse(path.read_text(), str(path)))
	return rules


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(
		prog="bench sanitize",
		description="Take the people out of a restored copy of a production site. It destroys data, in place.",
	)
	parser.add_argument("--site", default=os.environ.get("FRAPPE_SITE"), help="default: $FRAPPE_SITE")
	parser.add_argument("--plan", action="store_true", help="say what each column gets, and change nothing")
	parser.add_argument("--strict", action="store_true", help="refuse for a single word of a name too")
	args = parser.parse_args(argv)
	if not args.site:
		parser.error("no site: set FRAPPE_SITE or give --site")
	root = Path(os.environ.get("FRAPPE_BENCH_ROOT") or ".")
	try:
		conn = connect(root / "sites", args.site)
		rules = app_rules(conn.cursor(), root / "apps")
		if args.plan:
			for line in describe(make_plan(conn.cursor(), rules)):
				print(line)
			return 0
		_plan, leaks = sanitize(conn, rules, say=lambda m: print(f"  {m}", flush=True), strict=args.strict)
	except SanitizeError as exc:
		print(f"bench sanitize: {exc}", file=sys.stderr)
		return 1
	# Redis still has the records as they were.
	if bench := shutil.which("bench"):
		env = {**os.environ, "_FRAPPE_BENCH_RAW": "1"}
		if subprocess.run([bench, "--site", args.site, "clear-cache"], env=env, check=False).returncode:
			print("the cache was not cleared: run `bench clear-cache`", file=sys.stderr)
	if leaks:
		print("\nWhat was kept has a word in it that is also in somebody's name. Look at these:")
		for leak in leaks:
			print(f"  {leak}")
	print(f"\n{args.site} is sanitized. Every user signs in with the password {DEV_PASSWORD!r}.")
	print("Hand on the database file of a new backup (`bench backup`), and nothing else: the site config")
	print("beside it can hold production's encryption key, and the uploads, the older backups and")
	print("MariaDB's data directory still hold real data.")
	return 0


if __name__ == "__main__":
	sys.exit(main())
