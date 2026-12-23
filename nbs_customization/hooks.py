app_name = "nbs_customization"
app_title = "NBS Customization"
app_publisher = "Charles Byakutaga/NBS"
app_description = "Custom app for Northland Biomedical Solutions"
app_email = "charlesbyaxy@gmail.com"
app_license = "mit"

# NBS navigation lives in ERPNext's module sidebars. Keep this module out of the
# dock while leaving its doctypes, reports, and pages reachable through its heirs.
code_only_modules = {
	"NBS Customization": ["Selling", "Buying", "Stock", "Assets", "Accounts", "Setup"],
}

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "nbs_customization",
# 		"logo": "/assets/nbs_customization/logo.png",
# 		"title": "NBS Customization",
# 		"route": "/nbs_customization",
# 		"has_permission": "nbs_customization.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = [
	"/assets/nbs_customization/css/nbs_theme.css",
	"/assets/nbs_customization/css/nbs_workspace.css",
	"/assets/nbs_customization/css/nbs_list_stats.css",
	"/assets/nbs_customization/css/list_view_row_number.css",
]
app_include_js = [
	"/assets/nbs_customization/js/nbs_logo_recolor.js",
	"/assets/nbs_customization/js/nbs_desk_icons.js",
	"/assets/nbs_customization/js/nbs_theme.js",
	"/assets/nbs_customization/js/nbs_card_tones.js",
	"/assets/nbs_customization/js/nbs_party_names.js",
	"/assets/nbs_customization/js/nbs_workspace.js",
	"/assets/nbs_customization/js/nbs_list_stats.js",
	"/assets/nbs_customization/js/nbs_status.js",
	"/assets/nbs_customization/js/list_view_row_number.js",
	"/assets/nbs_customization/js/report_row_number.js",
	"/assets/nbs_customization/js/payment_entry.js",
	"/assets/nbs_customization/js/bank_transaction.js",
	"/assets/nbs_customization/js/nbs_unique_items.js",
]

# include js, css files in header of web template
web_include_css = "/assets/nbs_customization/css/nbs_theme.css"
web_include_js = "/assets/nbs_customization/js/nbs_theme.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "nbs_customization/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
page_js = {
	"daily_income_expense": "public/js/daily_income_expense_account_movements.js",
}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "nbs_customization/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "nbs_customization.utils.jinja_methods",
# 	"filters": "nbs_customization.utils.jinja_filters"
# }

# Print Designer - default templates folder path (auto-installed by print_designer hooks)
pd_standard_format_folder = "default_templates"

# Installation
# ------------

# before_install = "nbs_customization.install.before_install"
# after_install = "nbs_customization.install.after_install"

after_migrate = ["nbs_customization.setup.after_migrate"]

override_whitelisted_methods = {
	"frappe.desk.query_report.run": "nbs_customization.report_customizer.run",
	"frappe.desk.query_report.export_query": "nbs_customization.report_customizer.export_query",
	"frappe.desk.form.linked_with.cancel_all_linked_docs": "nbs_customization.controllers.stock_entry.cancel_all_linked_docs",
}

# Uninstallation
# ------------

# before_uninstall = "nbs_customization.uninstall.before_uninstall"
# after_uninstall = "nbs_customization.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "nbs_customization.utils.before_app_install"
# after_app_install = "nbs_customization.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "nbs_customization.utils.before_app_uninstall"
# after_app_uninstall = "nbs_customization.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "nbs_customization.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

scheduler_events = {
	"monthly": [
		"nbs_customization.tasks.monthly_generate_reconciliations",
		"nbs_customization.tasks.monthly_generate_revenue_share",
	],
	"daily": [
		"nbs_customization.tasks.daily_process_amendments",
		"nbs_customization.tasks.daily_check_rlo_ownership",
	],
}

# Testing
# -------

# before_tests = "nbs_customization.install.before_tests"
before_tests = "nbs_customization.tests.bootstrap_guard.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "nbs_customization.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "nbs_customization.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "nbs_customization.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
before_request = ["nbs_customization.pdf_patch.apply_patches"]
# after_request = ["nbs_customization.utils.after_request"]

# Job Events
# ----------
# before_job = ["nbs_customization.utils.before_job"]
# after_job = ["nbs_customization.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"nbs_customization.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

# Fixtures

fixtures = [
	{
		"dt": "Custom Field",
		"filters": [
			[
				"name",
				"in",
				[
					"Item-custom_item_type",
					"Company-custom_bank_name",
					"Company-custom_bank_address",
					"Company-custom_account_number",
					"Company-custom_swift_code",
					"Company-custom_pdf_water_mark",
					"Company-custom_phone_no_2",
					"Company-custom_address_line_1",
					"Company-custom_address_line_2",
					"Quotation-custom_request_for_quotation_number",
					"Quotation-custom_nb_template",
					"Quotation-custom_nb",
					"Quotation-custom_company_contact",
					"Quotation Item-custom_description_template",
					"Quotation Item-custom_bid_description",
					"Quotation Item-custom_bid_image",
					"Sales Order Item-custom_bid_description",
					"Delivery Note Item-custom_bid_description",
					"Sales Invoice Item-custom_bid_description",
					"Delivery Note-custom_waybill_type",
					"Delivery Note-custom_officer_details",
					"Delivery Note-custom_loan_waybill_section",
					"Delivery Note-custom_source_loan_waybill",
					"Delivery Note-custom_loan_waybill_column_break",
					"Delivery Note-custom_conversion_date",
					"Delivery Note-custom_is_conversion",
					"Delivery Note-custom_delivered_by",
					"Delivery Note-custom_officer_column_break",
					"Delivery Note-custom_received_by",
					"Stock Entry-custom_is_loan",
					"Stock Entry-custom_stock_consumption",
					"Stock Entry-custom_consumption_section",
					"Stock Entry-custom_consumption_reason",
					"Stock Entry-custom_customer",
					"Stock Entry-custom_analyzer_type",
					"Stock Entry-custom_analyzer",
					"Stock Entry-custom_technician",
					"Stock Entry-custom_trial_section",
					"Stock Entry-custom_trial_outcome",
					"Stock Entry-custom_converted_sales_order",
					"Item-custom_opened_pack_section",
					"Item-custom_in_use_days",
					"Warehouse-custom_not_for_sale",
					"Warehouse-custom_is_opened_packs_warehouse",
					"Purchase Receipt-custom_inbound_shipment",
					"Landed Cost Voucher-custom_linked_shipment",
					"Landed Cost Voucher-custom_linked_purchase_order",
					"Landed Cost Voucher-custom_linked_purchase_orders",
					"Sales Invoice-custom_is_commission_applied",
					"Sales Invoice Item-custom_copied_tax_withholding_category",
					"Stock Reconciliation Item-custom_description",
					"Purchase Receipt-custom_purchase_order",
					"Sales Invoice-custom_sales_order",
					"Purchase Invoice-custom_purchase_order",
					"Delivery Note-custom_sales_order",
					"Batch-custom_batch_no",
					"Payment Entry-custom_receipt",
					"Mode of Payment-is_check",
					"Mode of Payment-clearing_account_inward",
					"Mode of Payment-clearing_account_outward",
					"Mode of Payment-default_clearing_destination",
					"Payment Entry-is_check",
					"Payment Entry-clearing_destination_account",
					"Payment Entry-check_cleared",
					"Payment Entry-check_clearing_date",
					"Payment Entry-check_cleared_source",
					"Payment Entry-clearing_journal_entry",
					"Payment Entry-check_returned",
					"Payment Entry-check_return_date",
					"Payment Entry-check_bank",
					"Payment Entry-cheque_details_section",
					"Item-custom_section_break_oapcm",
					"Item-custom_is_placement_item",
					"Item-custom_analyzer_profile",
					"Item-custom_reagent_specification",
					"Asset-custom_current_placement_contract",
					"Asset-custom_current_deployment_status",
					"Asset-custom_analyzer_profile",
					"Asset-custom_serial_no",
					"Sales Order-custom_instrument_placement_contract",
					"Sales Order-custom_placement_transaction_type",
					"Delivery Note-custom_instrument_placement_contract",
					"Delivery Note-custom_placement_transaction_type",
					"Sales Invoice-custom_section_break_10gbf",
					"Sales Invoice-custom_instrument_placement_contract",
					"Sales Invoice-custom_counts_toward_recovery",
					"Sales Invoice-custom_column_break_sjbwk",
					"Sales Invoice-custom_placement_transaction_type",
				],
			]
		],
	},
	{
		"dt": "Carrier",
	},
	{
		"dt": "Analyzer Type",
	},
]


doctype_js = {
	"Quotation": "public/js/quotation.js",
	"Sales Order": "public/js/sales_order.js",
	"Delivery Note": "public/js/delivery_note.js",
	"Landed Cost Voucher": "public/js/landed_cost_voucher.js",
	"Purchase Receipt": "public/js/purchase_receipt.js",
	"Sales Invoice": "public/js/sales_invoice.js",
	"Batch": "public/js/batch.js",
	"Payment Entry": "public/js/payment_entry.js",
	"Item": "public/js/item.js",
	"Asset": "public/js/asset.js",
	"Bank Transaction": "public/js/bank_transaction.js",
	"Stock Entry": "public/js/stock_entry.js",
}

doctype_list_js = {"Expense": "public/js/expense_list.js"}

doc_events = {
	"Analyzer Profile": {
		"after_insert": "nbs_customization.utils.placement.analyzer_menu.clear_analyzer_menu_cache",
		"on_update": "nbs_customization.utils.placement.analyzer_menu.clear_analyzer_menu_cache",
		"on_trash": "nbs_customization.utils.placement.analyzer_menu.clear_analyzer_menu_cache",
	},
	"Test Panel": {
		"after_insert": "nbs_customization.utils.placement.analyzer_menu.clear_analyzer_menu_cache",
		"on_update": "nbs_customization.utils.placement.analyzer_menu.clear_analyzer_menu_cache",
		"on_trash": "nbs_customization.utils.placement.analyzer_menu.clear_analyzer_menu_cache",
	},
	"Test Parameter": {
		"after_insert": "nbs_customization.utils.placement.analyzer_menu.clear_analyzer_menu_cache",
		"on_update": "nbs_customization.utils.placement.analyzer_menu.clear_analyzer_menu_cache",
		"on_trash": "nbs_customization.utils.placement.analyzer_menu.clear_analyzer_menu_cache",
	},
	"Reagent Specification": {
		"after_insert": "nbs_customization.utils.placement.analyzer_menu.clear_analyzer_menu_cache",
		"on_update": "nbs_customization.utils.placement.analyzer_menu.clear_analyzer_menu_cache",
		"on_trash": "nbs_customization.utils.placement.analyzer_menu.clear_analyzer_menu_cache",
	},
	"Item Price": {
		"on_update": "nbs_customization.utils.placement.analyzer_menu.clear_analyzer_menu_cache",
		"on_trash": "nbs_customization.utils.placement.analyzer_menu.clear_analyzer_menu_cache",
	},
	"Company": {
		"after_insert": "nbs_customization.bid_quotation.refresh_description_template_naming_series",
		"on_update": "nbs_customization.bid_quotation.refresh_description_template_naming_series",
		"after_delete": "nbs_customization.bid_quotation.refresh_description_template_naming_series",
	},
	"Quotation": {
		"before_validate": "nbs_customization.controllers.validations.sales.validate_unique_items",
		"validate": "nbs_customization.bid_quotation.validate_quotation_bid",
		"before_submit": "nbs_customization.bid_quotation.snapshot_bid_images",
		"before_test_insert": "nbs_customization.controllers.validations.sales.prepare_quotation_test_record",
	},
	"Sales Order": {
		"before_validate": "nbs_customization.controllers.validations.sales.validate_unique_items",
		"validate": [
			"nbs_customization.controllers.placement.sales_validate.validate_placement_transaction",
			"nbs_customization.controllers.placement.sales_validate.validate_free_issue_zero_rates",
			"nbs_customization.stock.guards.validate_sales_document",
		],
	},
	"Delivery Note": {
		"before_save": "nbs_customization.controllers.delivery_note.before_save",
		"validate": [
			"nbs_customization.controllers.validations.stock.validate_unique_item_batch",
			"nbs_customization.controllers.delivery_note.validate",
			"nbs_customization.controllers.placement.sales_validate.validate_placement_transaction",
			"nbs_customization.controllers.placement.sales_validate.validate_free_issue_zero_rates",
			"nbs_customization.stock.guards.validate_sales_document",
		],
		"before_submit": "nbs_customization.controllers.delivery_note.before_submit",
		"on_submit": "nbs_customization.controllers.delivery_note.on_submit",
		"on_cancel": "nbs_customization.controllers.delivery_note.on_cancel",
	},
	"Sales Invoice": {
		"before_validate": "nbs_customization.controllers.sales_invoice.before_validate",
		"validate": [
			"nbs_customization.controllers.validations.stock.validate_unique_item_batch",
			"nbs_customization.controllers.placement.sales_invoice.validate",
			"nbs_customization.controllers.placement.sales_validate.validate_free_issue_zero_rates",
			"nbs_customization.stock.guards.validate_sales_document",
		],
		"before_save": [
			"nbs_customization.controllers.sales_invoice.before_save",
		],
		"before_submit": "nbs_customization.controllers.sales_invoice.before_submit",
		"on_submit": [
			"nbs_customization.controllers.placement.sales_invoice.on_submit",
		],
		"on_cancel": [
			"nbs_customization.controllers.placement.sales_invoice.on_cancel",
		],
	},
	"Stock Entry": {
		"before_validate": [
			"nbs_customization.stock.consumption.before_validate",
			"nbs_customization.stock.opened_packs.before_validate",
		],
		"before_update_after_submit": "nbs_customization.controllers.stock_entry.validate_linked_trial_update",
		"validate": [
			"nbs_customization.controllers.validations.stock.validate_unique_item_batch",
			"nbs_customization.stock.consumption.validate",
			"nbs_customization.stock.opened_packs.validate",
			"nbs_customization.stock.guards.validate_stock_entry",
		],
		"before_submit": "nbs_customization.stock.opened_packs.before_submit",
		"before_cancel": "nbs_customization.controllers.stock_entry.before_cancel",
	},
	"Loan Waybill": {
		"before_validate": "nbs_customization.controllers.validations.sales.validate_unique_items"
	},
	"Purchase Receipt": {
		"before_save": "nbs_customization.controllers.purchase_receipt.before_save",
		"before_submit": "nbs_customization.controllers.purchase_receipt.before_submit",
		"validate": "nbs_customization.nbs_customization.doctype.inbound_shipment.inbound_shipment.validate_purchase_receipt_shipment_link",
		"on_submit": [
			"nbs_customization.nbs_customization.doctype.inbound_shipment.inbound_shipment.on_purchase_receipt_submit",
			"nbs_customization.utils.pricing.on_purchase_receipt_submit",
		],
		"on_cancel": "nbs_customization.nbs_customization.doctype.inbound_shipment.inbound_shipment.on_purchase_receipt_cancel",
	},
	"Landed Cost Voucher": {
		"on_submit": "nbs_customization.utils.pricing.on_landed_cost_voucher_submit",
	},
	"Purchase Invoice": {
		"before_save": "nbs_customization.controllers.purchase_invoice.before_save",
		"before_submit": "nbs_customization.controllers.purchase_invoice.before_submit",
	},
	"Purchase Order": {
		"before_validate": "nbs_customization.controllers.validations.sales.validate_unique_items",
	},
	"Request for Quotation": {
		"before_validate": "nbs_customization.controllers.validations.sales.validate_unique_items",
		"before_save": "nbs_customization.controllers.request_for_quotation.before_save",
		"before_submit": "nbs_customization.controllers.request_for_quotation.before_submit",
	},
	"Shipment": {
		"validate": "nbs_customization.controllers.shipment.validate",
	},
	"Batch": {
		"before_insert": "nbs_customization.controllers.batch.before_insert",
	},
	"Payment Entry": {
		"validate": [
			"nbs_customization.controllers.payment_entry.validate_check_payment_entry",
			"nbs_customization.controllers.placement.payment_entry.validate_placement_date",
		],
		"on_submit": "nbs_customization.controllers.placement.payment_entry.on_submit",
		"on_cancel": "nbs_customization.controllers.placement.payment_entry.on_cancel",
	},
	"Print Format": {
		"validate": "nbs_customization.print_designer.fix_layout_sort.validate_print_format",
	},
	"Item": {
		"validate": "nbs_customization.controllers.item.validate",
	},
	"Warehouse": {
		"validate": "nbs_customization.stock.guards.validate_warehouse",
	},
	"Pick List": {
		"validate": "nbs_customization.stock.guards.validate_sales_document",
	},
	"POS Invoice": {
		"validate": "nbs_customization.stock.guards.validate_sales_document",
	},
}
