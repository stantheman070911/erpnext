"""ECPay B2C e-invoice API transport (TAIWAN_ERP_SPEC.md §3.4).

Configured per site in site_config.json: ecpay_url (https://einvoice-stage.ecpay.com.tw for the
test environment, https://einvoice.ecpay.com.tw for production), ecpay_merchant_id, ecpay_hash_key
and ecpay_hash_iv.
"""

import base64
import json
import time
from urllib.parse import quote_plus, unquote_plus

import frappe
import requests
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


class EcpayError(Exception):
	def __init__(self, api, code, message):
		super().__init__(f"綠界 {api} 失敗（{code}）：{message}")
		self.code = code


def is_enabled():
	return bool(frappe.conf.get("ecpay_merchant_id"))


def _cipher():
	return Cipher(algorithms.AES(frappe.conf.ecpay_hash_key.encode()), modes.CBC(frappe.conf.ecpay_hash_iv.encode()))


def encrypt(data):
	# URL-encode the JSON, then AES-128-CBC with PKCS7 padding, then base64.
	text = quote_plus(json.dumps(data, ensure_ascii=False, separators=(",", ":")), safe="-_.!*()")
	padder = padding.PKCS7(128).padder()
	encryptor = _cipher().encryptor()
	padded = padder.update(text.encode()) + padder.finalize()
	return base64.b64encode(encryptor.update(padded) + encryptor.finalize()).decode()


def decrypt(data):
	decryptor = _cipher().decryptor()
	unpadder = padding.PKCS7(128).unpadder()
	padded = decryptor.update(base64.b64decode(data)) + decryptor.finalize()
	return json.loads(unquote_plus((unpadder.update(padded) + unpadder.finalize()).decode()))


def call(api, data, ok=(1,)):
	"""POST to /B2CInvoice/<api> and return the decrypted result. Raise EcpayError unless RtnCode is in ok."""
	merchant_id = frappe.conf.ecpay_merchant_id
	response = requests.post(
		f"{frappe.conf.ecpay_url}/B2CInvoice/{api}",
		json={
			"MerchantID": merchant_id,
			# ECPay rejects a Timestamp more than 10 minutes off.
			"RqHeader": {"Timestamp": int(time.time())},
			"Data": encrypt({"MerchantID": merchant_id, **data}),
		},
		timeout=30,
	)
	response.raise_for_status()
	body = response.json()
	# TransCode 1 means the envelope was accepted; RtnCode is the result.
	if body.get("TransCode") != 1:
		raise EcpayError(api, f"TransCode {body.get('TransCode')}", body.get("TransMsg"))
	result = decrypt(body["Data"])
	if int(result.get("RtnCode", 0)) not in ok:
		raise EcpayError(api, result.get("RtnCode"), result.get("RtnMsg"))
	return result
