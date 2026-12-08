app_name = "erpnext_tw"
app_title = "ERPNext TW"
app_publisher = "ERPNext TW"
app_description = "Taiwan localization, compliance, and AI extensions for ERPNext"
app_email = "dev@erpnext-tw.local"
app_license = "MIT"

required_apps = ["erpnext"]

after_install = "erpnext_tw.install.after_install"
before_tests = "erpnext_tw.tests.fixtures.before_tests"
setup_wizard_complete = "erpnext_tw.install.after_setup_wizard"

doc_events = {
	"User": {"validate": "erpnext_tw.install.set_module_profile"},
	"Customer": {"validate": "erpnext_tw.einvoice.validate_customer_tax_id"},
	"Sales Invoice": {
		"before_insert": "erpnext_tw.einvoice.clear_einvoice_fields",
		"validate": [
			"erpnext_tw.einvoice.validate_single_tax_category",
			"erpnext_tw.einvoice.validate_rounded_total",
		],
		"on_submit": "erpnext_tw.einvoice.queue_upload",
		"on_cancel": "erpnext_tw.einvoice.queue_upload",
	},
}

scheduler_events = {"cron": {"*/10 * * * *": ["erpnext_tw.einvoice.retry_uploads"]}}
