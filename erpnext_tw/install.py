import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter
from frappe.translate import set_default_language

# 營業稅法第 14 條 rounds half up; upstream defaults to Banker's Rounding (TAIWAN_ERP_SPEC.md §3.3).
COMMERCIAL_ROUNDING = "Commercial Rounding"
# Module Profile for everyone but System Managers (TAIWAN_ERP_SPEC.md §3.1).
CORE_MODULES = "核心模組"


def after_install():
	# Written directly: saving System Settings requires a time zone, which the setup wizard sets later.
	frappe.db.set_single_value(
		"System Settings",
		{
			# MCP exposes delete, update and submit/cancel with the user's full permissions;
			# this product does not use it (TAIWAN_ERP_SPEC.md §0.4).
			"enable_mcp": 0,
			"language": "zh-TW",
			"rounding_method": COMMERCIAL_ROUNDING,
		},
	)
	set_default_language("zh-TW")
	frappe.db.set_value("Currency", "TWD", {"enabled": 1, "smallest_currency_fraction_value": 1})

	# Invoice tax is whole yuan. Each tax row's total is rounded with this field's precision
	# under rounding_method; unit prices and stock valuation keep the currency precision.
	for doctype in ("Sales Taxes and Charges", "Purchase Taxes and Charges"):
		make_property_setter(doctype, "tax_amount", "precision", "0", "Select")

	# The 免稅 Item Tax Template names both 2281 and 1281; with this on, every sales invoice
	# with an exempt item gains a zero 1281 row. Saved, not set directly: validate also
	# writes the global default the form reads.
	accounts_settings = frappe.get_single("Accounts Settings")
	accounts_settings.add_taxes_from_item_tax_template = 0
	accounts_settings.save()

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
	# System Managers keep every module: they create users and run Data Import.
	if not doc.module_profile and "System Manager" not in {r.role for r in doc.roles}:
		doc.module_profile = CORE_MODULES


def after_setup_wizard(args):
	# The setup wizard writes Banker's Rounding into System Settings.
	frappe.db.set_single_value("System Settings", "rounding_method", COMMERCIAL_ROUNDING)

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
