import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter
from frappe.translate import set_default_language

# 營業稅法第 14 條 rounds half up; upstream defaults to Banker's Rounding (TAIWAN_ERP_SPEC.md §3.3).
COMMERCIAL_ROUNDING = "Commercial Rounding"
# Module Profile for everyone but System Managers (TAIWAN_ERP_SPEC.md §3.1).
CORE_MODULES = "核心模組"


def after_install():
	system_settings = {
		# MCP exposes delete, update and submit/cancel with the user's full permissions;
		# this product does not use it (TAIWAN_ERP_SPEC.md §0.4).
		"enable_mcp": 0,
		"language": "zh-TW",
		"rounding_method": COMMERCIAL_ROUNDING,
	}
	# Written directly: saving System Settings requires a time zone, which the setup wizard sets later.
	# A save would also copy each value into the defaults the desk boots with, so do that here.
	frappe.db.set_single_value("System Settings", system_settings)
	for key, value in system_settings.items():
		frappe.db.set_default(key, value)
	set_default_language("zh-TW")

	# Traditional Chinese, with English as the alternative (TAIWAN_ERP_SPEC.md §3.2). A guest whose
	# browser asks for zh-CN then gets the system language, not the simplified zh catalog.
	frappe.db.set_value("Language", {"name": ["not in", ["zh-TW", "en"]]}, "enabled", 0)

	frappe.db.set_value("Currency", "TWD", {"enabled": 1, "smallest_currency_fraction_value": 1})

	# Invoice tax is whole yuan. Each tax row's total is rounded with this field's precision
	# under rounding_method; unit prices and stock valuation keep the currency precision.
	for doctype in ("Sales Taxes and Charges", "Purchase Taxes and Charges"):
		make_property_setter(doctype, "tax_amount", "precision", "0", "Select")

	# A discount on the grand total splits it back into net and tax, and the rounded tax then no
	# longer adds up to the total. Taiwan prices are quoted before tax, so discount the net.
	for doctype in (
		"Quotation",
		"Sales Order",
		"Delivery Note",
		"Sales Invoice",
		"Purchase Order",
		"Purchase Receipt",
		"Purchase Invoice",
	):
		make_property_setter(doctype, "apply_discount_on", "default", "Net Total", "Text")

	# The 免稅 Item Tax Template names both 2281 and 1281; with this on, every sales invoice
	# with an exempt item gains a zero 1281 row. Saved, not set directly: validate also
	# writes the global default the form reads.
	accounts_settings = frappe.get_single("Accounts Settings")
	accounts_settings.add_taxes_from_item_tax_template = 0
	# Blocks a second Purchase Invoice with the same (supplier, bill_no) in a fiscal year (TAIWAN_ERP_SPEC.md §3.5).
	accounts_settings.check_supplier_invoice_uniqueness = 1
	accounts_settings.save()

	# Set by the e-invoice platform once the invoice is issued (TAIWAN_ERP_SPEC.md §3.4). no_copy: a copy
	# or an amendment gets its own number; allow_on_submit: the upload follows submission.
	create_custom_fields(
		{
			"Sales Invoice": [
				{
					"fieldname": "einvoice_number",
					"label": "發票號碼",
					"fieldtype": "Data",
					"insert_after": "tax_id",
					"read_only": 1,
					"no_copy": 1,
					"allow_on_submit": 1,
				},
				{
					"fieldname": "einvoice_status",
					"label": "發票上傳狀態",
					"fieldtype": "Select",
					"options": "\n待上傳\n已上傳\n上傳失敗",
					"insert_after": "einvoice_number",
					"read_only": 1,
					"no_copy": 1,
					"allow_on_submit": 1,
				},
			]
		}
	)

	# Without it a clerk's desk lists 23 modules, Manufacturing, CRM and Frappe's Build among them.
	keep = {"Accounts", "Buying", "Selling", "Stock", "Setup", "ERPNext TW"}
	if not frappe.db.exists("Module Profile", CORE_MODULES):
		frappe.get_doc(
			{
				"doctype": "Module Profile",
				"module_profile_name": CORE_MODULES,
				"block_modules": [
					{"module": m} for m in frappe.get_all("Module Def", pluck="name") if m not in keep
				],
			}
		).insert()


def set_module_profile(doc, method=None):
	# A User validate hook: roles from the form or a Role Profile are in place by now.
	# System Managers keep every module: they create users and run Data Import.
	is_system_manager = "System Manager" in {r.role for r in doc.roles}
	if is_system_manager and doc.module_profile == CORE_MODULES:
		doc.module_profile = None
		doc.block_modules = []
	elif not is_system_manager and doc.is_new() and not doc.module_profile:
		doc.module_profile = CORE_MODULES
		doc.validate_allowed_modules()


def after_setup_wizard(args):
	# The wizard writes Banker's Rounding and the language picked on its first page.
	system_settings = frappe.get_single("System Settings")
	system_settings.language = "zh-TW"
	system_settings.rounding_method = COMMERCIAL_ROUNDING
	system_settings.save()

	# The Chart of Accounts Importer deletes every account, and this template's link to the
	# wizard's VAT account stops it. setup_company removes the rest of the wizard's tax setup.
	for name in frappe.get_all("Item Tax Template", {"title": "Taiwan Tax"}, pluck="name"):
		frappe.delete_doc("Item Tax Template", name)

	# 1 台斤 = 0.6 公斤 (TAIWAN_ERP_SPEC.md §3.6). The wizard installs Kg and the Mass category.
	if not frappe.db.exists("UOM", "台斤"):
		frappe.get_doc({"doctype": "UOM", "uom_name": "台斤", "category": "Mass"}).insert()
		frappe.get_doc(
			{
				"doctype": "UOM Conversion Factor",
				"category": "Mass",
				"from_uom": "台斤",
				"to_uom": "Kg",
				"value": 0.6,
			}
		).insert()


def setup_company(company):
	"""Run once per client after the final chart of accounts is in place (TAIWAN_ERP_SPEC.md §3.3).

	bench --site <site> execute erpnext_tw.install.setup_company --args '["<company>"]'
	"""
	doc = frappe.get_doc("Company", company)
	doc.valuation_method = "Moving Average"
	doc.save()

	# The wizard and the Chart of Accounts Importer both add a generic "VAT" account and
	# "Taiwan Tax" templates; Taiwan VAT posts to 2281 銷項稅額 and 1281 進項稅額.
	for doctype in (
		"Sales Taxes and Charges Template",
		"Purchase Taxes and Charges Template",
		"Item Tax Template",
	):
		for name in frappe.get_all(doctype, {"company": company, "title": "Taiwan Tax"}, pluck="name"):
			frappe.delete_doc(doctype, name)
	for name in frappe.get_all("Account", {"company": company, "account_name": "VAT"}, pluck="name"):
		frappe.delete_doc("Account", name)

	tax_accounts = []
	for number in ("2281", "1281"):
		account = frappe.get_value("Account", {"company": company, "account_number": number, "is_group": 0})
		if not account:
			frappe.throw(f"Account {number} not found in {company}")
		frappe.db.set_value("Account", account, "account_type", "Tax")
		tax_accounts.append(account)
	output_tax, input_tax = tax_accounts

	for doctype, account in (
		("Sales Taxes and Charges Template", output_tax),
		("Purchase Taxes and Charges Template", input_tax),
	):
		if not frappe.db.exists(doctype, {"company": company, "title": "營業稅 5%"}):
			frappe.get_doc(
				{
					"doctype": doctype,
					"title": "營業稅 5%",
					"company": company,
					"is_default": 1,
					"taxes": [
						{
							"charge_type": "On Net Total",
							"account_head": account,
							"rate": 5,
							"description": "營業稅 5%",
						}
					],
				}
			).insert()

	# Items without an Item Tax Template are taxed at the template's 5%.
	if not frappe.db.exists("Item Tax Template", {"company": company, "title": "免稅"}):
		frappe.get_doc(
			{
				"doctype": "Item Tax Template",
				"title": "免稅",
				"company": company,
				"taxes": [{"tax_type": output_tax, "tax_rate": 0}, {"tax_type": input_tax, "tax_rate": 0}],
			}
		).insert()
