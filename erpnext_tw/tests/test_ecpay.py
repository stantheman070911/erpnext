import unittest
from unittest.mock import patch

import frappe
import requests
from erpnext.controllers.sales_and_purchase_return import make_return_doc
from frappe.tests import IntegrationTestCase

from erpnext_tw import ecpay
from erpnext_tw.einvoice import FAILED, UPLOADED, relate_number, upload
from erpnext_tw.tests.fixtures import make_item, make_sales_invoice

# ECPay's published test merchant (developers.ecpay.com.tw/7849/).
STAGE = {
	"ecpay_url": "https://einvoice-stage.ecpay.com.tw",
	"ecpay_merchant_id": "2000132",
	"ecpay_hash_key": "ejCk326UnaZWKisg",
	"ecpay_hash_iv": "q9jcZX8Ib9LM8wYk",
}


def submitted_invoice(items, tax_id="04595257"):
	customer = f"_Test 餐廳 {tax_id}"
	if not frappe.db.exists("Customer", customer):
		frappe.get_doc({"doctype": "Customer", "customer_name": customer, "tax_id": tax_id}).insert()
	si = make_sales_invoice(items, customer)
	si.update({"contact_email": "test@example.com", "address_display": "台北市信義區市府路1號"})
	si.submit()
	return si


def status(si):
	return frappe.db.get_value("Sales Invoice", si.name, ["einvoice_number", "einvoice_status"])


class TestEcpayOffline(IntegrationTestCase):
	def test_encryption_matches_published_vector(self):
		# developers.ecpay.com.tw/7958/
		with patch.dict(frappe.conf, STAGE):
			data = ecpay.encrypt({"Name": "Test", "ID": "A123456789"})
			self.assertEqual(
				data, "uvI4yrErM37XNQkXGAgRgJAgHn2t72jahaMZzYhWL1HmvH4WV18VJDP2i9pTbC+tby5nxVExLLFyAkbjbS2Dvg=="
			)
			self.assertEqual(ecpay.decrypt(data), {"Name": "Test", "ID": "A123456789"})

	def test_failure_notifies_once(self):
		with patch.dict(frappe.conf, STAGE):
			si = submitted_invoice([(make_item("_Test 應稅品項"), 100)])
		with patch("erpnext_tw.ecpay.call", side_effect=ecpay.EcpayError("Issue", 1, "test")):
			upload(si.name)
			upload(si.name)
		self.assertEqual(status(si), (None, FAILED))
		self.assertEqual(frappe.db.count("Notification Log", {"document_name": si.name, "for_user": si.owner}), 1)

	def test_not_configured_skips_upload(self):
		with patch.dict(frappe.conf, {"ecpay_merchant_id": None}):
			si = submitted_invoice([(make_item("_Test 應稅品項"), 100)])
		self.assertEqual(status(si), (None, None))


def lose_response(api, results):
	"""ECPay handles the request, but the answer never arrives; results gets what it said."""
	post = requests.post

	def lossy_post(url, **kwargs):
		response = post(url, **kwargs)
		if url.endswith(f"/B2CInvoice/{api}"):
			results.append(ecpay.decrypt(response.json()["Data"]))
			raise requests.ConnectionError("response lost")
		return response

	return patch("erpnext_tw.ecpay.requests.post", lossy_post)


@unittest.skipUnless(frappe.conf.get("ecpay_url") == STAGE["ecpay_url"], "site not configured for ECPay's test environment")
class TestEcpayStage(IntegrationTestCase):
	"""TAIWAN_ERP_SPEC.md §7: issue, void and allowance in the test environment; a retry after a lost
	answer makes no duplicate."""

	def test_issue_retry_and_void(self):
		si = submitted_invoice([(make_item("_Test 應稅品項"), 50), (make_item("_Test 應稅品項"), 33.33)])
		lost = []
		with lose_response("Issue", lost):
			upload(si.name)
		self.assertEqual(status(si), (None, FAILED))

		upload(si.name)
		self.assertEqual(status(si), (lost[0]["InvoiceNo"], UPLOADED))
		found = ecpay.call("GetIssue", {"RelateNumber": relate_number(si)})
		# The books' integer tax reached the invoice: 5% of 83.33 is 4.17.
		self.assertEqual((found["IIS_Sales_Amount"], found["IIS_Tax_Amount"]), (si.rounded_total, 4))

		si.reload()
		si.cancel()
		upload(si.name)
		self.assertEqual(status(si), (lost[0]["InvoiceNo"], UPLOADED))
		found = ecpay.call("GetIssue", {"RelateNumber": relate_number(si)})
		self.assertEqual(found["IIS_Invalid_Status"], "1")

	def test_exempt_invoice(self):
		si = submitted_invoice([(make_item("_Test 免稅品項", exempt=True), 100)])
		upload(si.name)
		self.assertEqual(status(si)[1], UPLOADED)
		self.assertEqual(ecpay.call("GetIssue", {"RelateNumber": relate_number(si)})["IIS_Tax_Type"], "3")

	def test_cancel_before_issue_voids_nothing(self):
		si = submitted_invoice([(make_item("_Test 應稅品項"), 100)])
		si.reload()
		si.cancel()
		upload(si.name)
		self.assertEqual(status(si), (None, None))

	def test_allowance_retry_and_void(self):
		si = submitted_invoice([(make_item("_Test 應稅品項"), 100)])
		upload(si.name)
		invoice_no = status(si)[0]

		credit_note = make_return_doc("Sales Invoice", si.name)
		credit_note.items[0].rate = 40
		credit_note.submit()
		lost = []
		with lose_response("Allowance", lost):
			upload(credit_note.name)
		self.assertEqual(status(credit_note), (None, FAILED))

		upload(credit_note.name)
		allowance_no = lost[0]["IA_Allow_No"]
		self.assertEqual(status(credit_note), (allowance_no, UPLOADED))
		listing = ecpay.call(
			"GetAllowanceList",
			{"SearchType": "1", "InvoiceNo": invoice_no, "Date": frappe.utils.nowdate()},
		)["AllowanceInfo"]
		self.assertEqual([(a["IA_Allow_No"], a["IA_Total_Tax_Amount"]) for a in listing], [(allowance_no, 42)])

		credit_note.reload()
		credit_note.cancel()
		upload(credit_note.name)
		self.assertEqual(status(credit_note), (allowance_no, UPLOADED))
		listing = ecpay.call(
			"GetAllowanceList",
			{"SearchType": "1", "InvoiceNo": invoice_no, "Date": frappe.utils.nowdate()},
		)["AllowanceInfo"]
		self.assertEqual([a["IA_Invalid_Status"] for a in listing], ["1"])
