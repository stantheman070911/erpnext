import frappe
from frappe.desk.page.setup_wizard.setup_wizard import setup_complete
from frappe.utils import getdate

from erpnext_tw.install import setup_company

COMPANY = "_Test 台灣公司"
ABBR = "_TTW"


def before_tests():
	# A fresh site goes through what a client's does (TAIWAN_ERP_SPEC.md §3.3): the setup wizard,
	# here with the upstream Taiwan chart in place of the accountant's, then setup_company.
	if frappe.is_setup_complete():
		return
	year = getdate().year
	setup_complete(
		{
			"language": "繁體中文",
			"country": "Taiwan",
			"timezone": "Asia/Taipei",
			"currency": "TWD",
			"company_name": COMPANY,
			"company_abbr": ABBR,
			"chart_of_accounts": "Taiwan - Chart of Accounts",
			"fy_start_date": f"{year}-01-01",
			"fy_end_date": f"{year}-12-31",
		}
	)
	# setup_complete reports a failed stage in its return value and the error log, not by raising.
	if not frappe.is_setup_complete():
		raise Exception("Setup wizard failed; see Error Log")
	setup_company(COMPANY)
	frappe.db.commit()


def account(number):
	# The upstream chart's default receivable, payable and income accounts are unusable (§3.3).
	return frappe.get_value("Account", {"company": COMPANY, "account_number": number, "is_group": 0})


def make_item(item_code, exempt=False):
	if not frappe.db.exists("Item", item_code):
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": item_code,
				"item_group": "All Item Groups",
				"stock_uom": "Kg",
				"is_stock_item": 0,
				"taxes": [{"item_tax_template": f"免稅 - {ABBR}"}] if exempt else [],
			}
		).insert()
	return item_code


def make_sales_invoice(items, customer="_Test 餐廳"):
	"""An unsaved Sales Invoice with one of each (item_code, rate), taxed with the default 營業稅 5%."""
	if not frappe.db.exists("Customer", customer):
		frappe.get_doc({"doctype": "Customer", "customer_name": customer}).insert()
	si = frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": COMPANY,
			"customer": customer,
			"debit_to": account("1141"),
			"taxes_and_charges": f"營業稅 5% - {ABBR}",
			"items": [
				{"item_code": code, "qty": 1, "rate": rate, "income_account": account("4111")}
				for code, rate in items
			],
		}
	)
	# Only the form adds the default template's taxes (§3.3).
	si.append_taxes_from_master()
	return si


def make_purchase_invoice(bill_no, supplier="_Test 供應商"):
	if not frappe.db.exists("Supplier", supplier):
		frappe.get_doc({"doctype": "Supplier", "supplier_name": supplier}).insert()
	return frappe.get_doc(
		{
			"doctype": "Purchase Invoice",
			"company": COMPANY,
			"supplier": supplier,
			"bill_no": bill_no,
			"credit_to": account("2141"),
			"items": [
				{"item_code": make_item("_Test 進貨品項"), "qty": 1, "rate": 100, "expense_account": account("5121")}
			],
		}
	)
