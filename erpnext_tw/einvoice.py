import re

import frappe

TAX_ID_WEIGHTS = (1, 2, 1, 2, 1, 2, 4, 1)


def is_valid_tax_id(tax_id):
	"""統一編號 check digit (TAIWAN_ERP_SPEC.md §3.4)."""
	if not re.fullmatch(r"[0-9]{8}", tax_id):
		return False
	total = sum(sum(divmod(int(digit) * weight, 10)) for digit, weight in zip(tax_id, TAX_ID_WEIGHTS))
	# A 7th digit of 7 gives 28, whose digit sum 10 counts as 1 or as 0: either total may be divisible.
	return total % 5 == 0 or (tax_id[6] == "7" and (total + 1) % 5 == 0)


def validate_customer_tax_id(doc, method=None):
	# Blank for buyers without a 統一編號; Sales Invoice copies it read-only from the Customer.
	if doc.tax_id and not is_valid_tax_id(doc.tax_id):
		frappe.throw(f"統一編號 {doc.tax_id} 無效：須為 8 碼數字且檢查碼正確")


def validate_single_tax_category(doc, method=None):
	# Taxable, zero-rated and exempt sales go on separate invoices (統一發票使用辦法第 8 條第 2 項).
	# An item's Item Tax Template decides its category; items without one are taxable (§3.3).
	if len({row.item_tax_template or "" for row in doc.items}) > 1:
		frappe.throw("每張發票只能有一種課稅別：應稅與免稅品項須分開開立")


def clear_einvoice_fields(doc, method=None):
	# no_copy keeps them out of a duplicate, but the desk's Amend copies no_copy fields too.
	# A reissued invoice gets its own number (TAIWAN_ERP_SPEC.md §3.4).
	doc.einvoice_number = None
	doc.einvoice_status = None
