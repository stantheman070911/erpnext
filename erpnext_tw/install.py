import frappe


def after_install():
	# MCP exposes delete, update and submit/cancel with the user's full permissions;
	# this product does not use it (TAIWAN_ERP_SPEC.md §0.4).
	frappe.db.set_single_value("System Settings", "enable_mcp", 0)
