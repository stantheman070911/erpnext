import frappe
from frappe.tests import IntegrationTestCase

from erpnext_tw.einvoice import is_valid_tax_id
from erpnext_tw.tests.fixtures import ABBR, make_item, make_sales_invoice


class TestTaxId(IntegrationTestCase):
	def test_check_digit(self):
		# 10458575 is divisible by 5 as is; 10458574 only when the 7th digit's 10 counts as 1.
		for tax_id in ("04595257", "10458575", "10458574"):
			with self.subTest(tax_id=tax_id):
				self.assertTrue(is_valid_tax_id(tax_id))
		for tax_id in ("04595258", "12345678", "0459525", "045952570", "0459525A", "０４５９５２５７"):
			with self.subTest(tax_id=tax_id):
				self.assertFalse(is_valid_tax_id(tax_id))

	def test_customer_tax_id(self):
		for name, tax_id in (("_Test 有統編", "04595257"), ("_Test 無統編", "")):
			frappe.get_doc({"doctype": "Customer", "customer_name": name, "tax_id": tax_id}).insert()
		with self.assertRaisesRegex(frappe.ValidationError, "04595258"):
			frappe.get_doc({"doctype": "Customer", "customer_name": "_Test 錯統編", "tax_id": "04595258"}).insert()


class TestSalesInvoice(IntegrationTestCase):
	def test_einvoice_fields_update_after_submit_and_clear_on_copy(self):
		si = make_sales_invoice([(make_item("_Test 應稅品項"), 100)])
		si.submit()
		si.reload()
		si.einvoice_number = "AB12345678"
		si.einvoice_status = "已上傳"
		si.save()
		si.reload()
		self.assertEqual((si.einvoice_number, si.einvoice_status), ("AB12345678", "已上傳"))

		# The desk's Duplicate leaves out no_copy fields.
		duplicate = frappe.copy_doc(si, ignore_no_copy=False)
		self.assertEqual((duplicate.einvoice_number, duplicate.einvoice_status), (None, None))

		# Its Amend copies them, as copy_doc does by default; the reissued invoice must not keep the number.
		si.cancel()
		amended = frappe.copy_doc(si)
		amended.update({"docstatus": 0, "amended_from": si.name})
		amended.insert()
		self.assertEqual((amended.einvoice_number, amended.einvoice_status), (None, None))

	def test_single_tax_category(self):
		taxable, exempt = make_item("_Test 應稅品項"), make_item("_Test 免稅品項", exempt=True)
		with self.assertRaisesRegex(frappe.ValidationError, "課稅別"):
			make_sales_invoice([(taxable, 100), (exempt, 100)]).insert()

		make_sales_invoice([(taxable, 100), (taxable, 50)]).insert()
		# The template comes from the Item, as the check relies on for invoices created by code.
		si = make_sales_invoice([(exempt, 100), (exempt, 50)]).insert()
		self.assertEqual({row.item_tax_template for row in si.items}, {f"免稅 - {ABBR}"})
		self.assertEqual(si.total_taxes_and_charges, 0)
