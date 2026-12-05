import frappe
from frappe.translate import set_default_language

# 營業稅法第 14 條 rounds half up; upstream defaults to Banker's Rounding (TAIWAN_ERP_SPEC.md §3.3).
COMMERCIAL_ROUNDING = "Commercial Rounding"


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


def after_setup_wizard(args):
	# The setup wizard writes Banker's Rounding into System Settings.
	frappe.db.set_single_value("System Settings", "rounding_method", COMMERCIAL_ROUNDING)
