import frappe
from frappe.tests import IntegrationTestCase

from erpnext_tw.tests.fixtures import account, make_item, make_purchase_invoice, make_sales_invoice


class TestFoundation(IntegrationTestCase):
	def test_taxable_invoice_posts_whole_yuan_tax_to_2281(self):
		# TAIWAN_ERP_SPEC.md §7: 5% of 50 is 2.5, which rounds half up to 3 (Banker's Rounding gives 2).
		si = make_sales_invoice([(make_item("_Test 應稅品項"), 50)])
		si.submit()
		self.assertEqual(si.total_taxes_and_charges, 3)
		credits = frappe.get_all(
			"GL Entry", {"voucher_no": si.name, "account": account("2281"), "is_cancelled": 0}, pluck="credit"
		)
		self.assertEqual(credits, [3])

	def test_duplicate_supplier_bill_is_blocked(self):
		first = make_purchase_invoice("AB12345678").insert()
		with self.assertRaisesRegex(frappe.ValidationError, first.name):
			make_purchase_invoice("AB12345678").insert()
