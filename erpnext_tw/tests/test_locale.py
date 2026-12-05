import os

import frappe
from babel.messages.pofile import read_po
from frappe.gettext.translate import _has_valid_placeholders
from frappe.tests import UnitTestCase

UPSTREAM = ("frappe", "erpnext")


def read_catalog(app, filename):
	# get_app_path lowercases its arguments, and zh_TW.po is case-sensitive on Linux.
	path = os.path.join(frappe.get_app_path(app, "locale"), filename)
	if not os.path.exists(path):
		return []
	with open(path, "rb") as f:
		return [m for m in read_po(f) if m.id]


def translations(app, lang):
	# What bench compile-po-to-mo keeps: it drops fuzzy entries and those with unknown placeholders.
	return {
		(m.id, m.context): m.string
		for m in read_catalog(app, f"{lang}.po")
		if m.string and not m.fuzzy and _has_valid_placeholders(m)
	}


def is_simplified(char):
	# TAIWAN_ERP_SPEC.md §3.2: a Chinese character in GB2312 but not in Big5. GB2312 also holds
	# Cyrillic, accented Latin and symbols such as ≤ that Big5 lacks, so look only at CJK.
	if not "\u4e00" <= char <= "\u9fff":
		return False
	try:
		char.encode("gb2312")
	except UnicodeEncodeError:
		return False
	try:
		char.encode("big5")
	except UnicodeEncodeError:
		return True
	return False


class TestZhTwOverrides(UnitTestCase):
	def setUp(self):
		self.upstream = {(m.id, m.context) for app in UPSTREAM for m in read_catalog(app, "main.pot")}

	def test_overrides_match_upstream(self):
		for message in read_catalog("erpnext_tw", "zh_TW.po"):
			with self.subTest(msgid=message.id):
				# An upstream wording change leaves the override silently unused.
				self.assertTrue((message.id, message.context) in self.upstream, "msgid not found upstream")
				self.assertTrue(_has_valid_placeholders(message), "placeholders differ; the compiler drops it")

	def test_no_simplified_text_served(self):
		# Frappe serves zh-TW over its parent zh, apps in install order (frappe/translate.py).
		served = {}
		for lang in ("zh", "zh_TW"):
			for app in (*UPSTREAM, "erpnext_tw"):
				served.update(translations(app, lang))
		simplified = {
			msgid: text
			for (msgid, context), text in served.items()
			if (msgid, context) in self.upstream and any(is_simplified(c) for c in text)
		}
		self.assertEqual(simplified, {})
