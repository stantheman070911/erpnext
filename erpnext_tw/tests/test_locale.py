import frappe
from babel.messages.pofile import read_po
from frappe.tests import UnitTestCase


def read_catalog(app, filename):
	with open(frappe.get_app_path(app, "locale", filename), "rb") as f:
		return read_po(f)


def is_simplified(char):
	# TAIWAN_ERP_SPEC.md §3.2: a character in GB2312 but not in Big5.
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
	def test_overrides(self):
		upstream = {(m.id, m.context) for app in ("frappe", "erpnext") for m in read_catalog(app, "main.pot")}
		for message in read_catalog("erpnext_tw", "zh_TW.po"):
			if not message.id:
				continue
			with self.subTest(msgid=message.id):
				# An upstream wording change leaves the override silently unused.
				self.assertTrue((message.id, message.context) in upstream, "msgid not found upstream")
				self.assertEqual([c for c in message.string if is_simplified(c)], [])
