import re

import frappe
from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification
from frappe.utils import get_datetime, strip_html

from erpnext_tw import ecpay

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


def validate_rounded_total(doc, method=None):
	# E-invoice amounts are whole yuan, taken from rounded_total, which is 0 when rounding is off.
	if doc.disable_rounded_total:
		frappe.throw("發票金額須為整數元：不可停用四捨五入總額（Disable Rounded Total）")


def clear_einvoice_fields(doc, method=None):
	# no_copy keeps them out of a duplicate, but the desk's Amend copies no_copy fields too.
	# A reissued invoice gets its own number (TAIWAN_ERP_SPEC.md §3.4).
	doc.einvoice_number = None
	doc.einvoice_status = None


PENDING, UPLOADED, FAILED = "待上傳", "已上傳", "上傳失敗"
# ECPay RtnCodes, observed in its test environment.
INVOICE_NOT_FOUND = 2  # GetIssue
NO_ALLOWANCES = 7  # GetAllowanceList
INVOICE_ALREADY_VOID = 5070453  # Invalid
ALLOWANCE_ALREADY_VOID = 2000063  # AllowanceInvalid


def queue_upload(doc, method=None):
	"""Sales Invoice on_submit and on_cancel (TAIWAN_ERP_SPEC.md §3.4): a submitted invoice is issued and a
	submitted Credit Note makes an allowance; cancelling voids it. The upload runs in a background job."""
	# An invoice submitted before ECPay was configured has nothing to void. Opening invoices carry
	# receivables invoiced before migration (§3.6).
	if not ecpay.is_enabled() or doc.is_opening == "Yes" or (doc.docstatus == 2 and not doc.einvoice_status):
		return
	doc.db_set("einvoice_status", PENDING)
	enqueue_upload(doc.name)


def enqueue_upload(name):
	frappe.enqueue(
		"erpnext_tw.einvoice.upload",
		name=name,
		job_id=f"einvoice::{name}",
		deduplicate=True,
		enqueue_after_commit=True,
	)


def retry_uploads():
	"""Scheduled: pending uploads whose job was lost, and failed ones."""
	if not ecpay.is_enabled():
		return
	for name in frappe.get_all("Sales Invoice", {"einvoice_status": ["in", (PENDING, FAILED)]}, pluck="name"):
		enqueue_upload(name)


def upload(name):
	doc = frappe.get_doc("Sales Invoice", name)
	if doc.einvoice_status not in (PENDING, FAILED):
		return
	try:
		if doc.docstatus == 1:
			number = make_allowance(doc) if doc.is_return else issue(doc)
		else:
			# None when nothing reached ECPay before the cancel: no upload is due.
			number = void_allowance(doc) if doc.is_return else void(doc)
	except Exception as e:
		# Notify once when it starts failing; the scheduler keeps retrying (§2.3).
		if doc.einvoice_status != FAILED:
			frappe.log_error(f"電子發票上傳失敗：{name}", reference_doctype="Sales Invoice", reference_name=name)
			# Recipients are matched by email, which Administrator's name is not.
			enqueue_create_notification(
				frappe.db.get_value("User", doc.owner, "email"),
				{
					"type": "Alert",
					"document_type": "Sales Invoice",
					"document_name": name,
					"subject": f"電子發票上傳失敗：{name}",
					"email_content": str(e),
				},
			)
		doc.db_set("einvoice_status", FAILED)
		return
	values = {"einvoice_number": number}
	# A cancel during the upload queued no job (this one held the job id): leave it pending, and
	# retry_uploads voids it.
	if frappe.db.get_value("Sales Invoice", name, "docstatus", for_update=True) == doc.docstatus:
		values["einvoice_status"] = UPLOADED if number else None
	doc.db_set(values)


def relate_number(doc):
	# ECPay's unique key for an invoice. The creation time keeps it unique when a site is rebuilt
	# and its names start over, and in the test environment, which every developer shares.
	return f"{doc.name}-{get_datetime(doc.creation):%y%m%d%H%M%S}"


def amounts(doc):
	"""The tax-inclusive total in whole yuan, and each row's tax-inclusive share of it."""
	# rounded_total is whole: smallest_currency_fraction_value is 1 (§3.3).
	total = abs(doc.rounded_total)
	factor = total / abs(doc.net_total)
	return int(total), [round(abs(row.net_amount) * factor, 7) for row in doc.items]


def tax_type(doc):
	# One Item Tax Template per invoice (validate_single_tax_category); none means taxable.
	template = doc.items[0].item_tax_template
	if not template:
		return "1"
	if frappe.db.get_value("Item Tax Template", template, "title") == "免稅":
		return "3"
	frappe.throw(f"電子發票不支援此課稅別：{template}")


def issue(doc):
	# A retry after a request that got no answer finds that invoice instead of issuing another.
	found = ecpay.call("GetIssue", {"RelateNumber": relate_number(doc)}, ok=(1, INVOICE_NOT_FOUND))
	if int(found["RtnCode"]) == 1:
		return found["IIS_Number"]
	total, row_amounts = amounts(doc)
	return ecpay.call(
		"Issue",
		{
			"RelateNumber": relate_number(doc),
			"CustomerIdentifier": doc.tax_id or "",
			"CustomerName": doc.customer_name,
			# Print 1 with no carrier: the buyer gets a paper 證明聯, which needs an address.
			"CustomerAddr": " ".join(strip_html(doc.address_display or "").split()),
			"CustomerEmail": doc.contact_email or "",
			"CustomerPhone": re.sub(r"\D", "", doc.contact_mobile or ""),
			"Print": "1",
			"Donation": "0",
			"InvType": "07",
			"TaxType": tax_type(doc),
			# ItemPrice is before tax; ItemAmount is tax-inclusive either way.
			"vat": "0",
			"SalesAmount": total,
			# The books' tax; ECPay accepts it within 1 yuan of its own calculation.
			"TaxAmount": int(doc.total_taxes_and_charges),
			"Items": [
				{
					"ItemSeq": seq,
					"ItemName": row.item_name,
					"ItemCount": row.qty,
					"ItemWord": row.uom,
					"ItemPrice": row.net_rate,
					"ItemAmount": amount,
				}
				for seq, (row, amount) in enumerate(zip(doc.items, row_amounts), 1)
			],
		},
	)["InvoiceNo"]


def void(doc):
	found = ecpay.call("GetIssue", {"RelateNumber": relate_number(doc)}, ok=(1, INVOICE_NOT_FOUND))
	if int(found["RtnCode"]) == INVOICE_NOT_FOUND:
		return None
	ecpay.call(
		"Invalid",
		{"InvoiceNo": found["IIS_Number"], "InvoiceDate": found["IIS_Create_Date"][:10], "Reason": "發票作廢"},
		ok=(1, INVOICE_ALREADY_VOID),
	)
	return found["IIS_Number"]


def original_invoice(doc, ok=(1,)):
	"""ECPay's record of the invoice a Credit Note returns against."""
	if not doc.return_against:
		frappe.throw("折讓須指定原發票（Return Against）")
	return ecpay.call(
		"GetIssue", {"RelateNumber": relate_number(frappe.get_doc("Sales Invoice", doc.return_against))}, ok=ok
	)


def unrecorded_allowance(doc, invoice):
	# Allowance has no key like RelateNumber. After a request that got no answer, take the live
	# allowance of this amount that no Credit Note has recorded, instead of making a second one.
	recorded = frappe.get_all(
		"Sales Invoice",
		{"return_against": doc.return_against, "einvoice_number": ["is", "set"]},
		pluck="einvoice_number",
	)
	listing = ecpay.call(
		"GetAllowanceList",
		{"SearchType": "1", "InvoiceNo": invoice["IIS_Number"], "Date": invoice["IIS_Create_Date"][:10]},
		ok=(1, NO_ALLOWANCES),
	)
	total = amounts(doc)[0]
	for allowance in listing.get("AllowanceInfo") or []:
		if (
			allowance["IA_Invalid_Status"] == "0"
			and allowance["IA_Allow_No"] not in recorded
			and allowance["IA_Total_Tax_Amount"] == total
		):
			return allowance["IA_Allow_No"]


def make_allowance(doc):
	invoice = original_invoice(doc)
	if number := unrecorded_allowance(doc, invoice):
		return number
	total, row_amounts = amounts(doc)
	return ecpay.call(
		"Allowance",
		{
			"InvoiceNo": invoice["IIS_Number"],
			"InvoiceDate": invoice["IIS_Create_Date"][:10],
			"AllowanceNotify": "N",
			"CustomerName": doc.customer_name,
			"AllowanceAmount": total,
			"Items": [
				{
					"ItemSeq": seq,
					"ItemName": row.item_name,
					"ItemCount": abs(row.qty),
					"ItemWord": row.uom,
					# Allowance prices are tax-inclusive: ItemPrice × ItemCount must be within 1 of ItemAmount.
					"ItemPrice": round(amount / (abs(row.qty) or 1), 7),
					"ItemAmount": amount,
				}
				for seq, (row, amount) in enumerate(zip(doc.items, row_amounts), 1)
			],
		},
	)["IA_Allow_No"]


def void_allowance(doc):
	# An original that never reached ECPay has no allowance.
	invoice = original_invoice(doc, ok=(1, INVOICE_NOT_FOUND))
	if int(invoice["RtnCode"]) == INVOICE_NOT_FOUND:
		return None
	number = doc.einvoice_number or unrecorded_allowance(doc, invoice)
	if number:
		ecpay.call(
			"AllowanceInvalid",
			{"InvoiceNo": invoice["IIS_Number"], "AllowanceNo": number, "Reason": "折讓作廢"},
			ok=(1, ALLOWANCE_ALREADY_VOID),
		)
	return number
