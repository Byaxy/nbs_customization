# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe import _

CONSUMPTION_TYPES = (
	"Internal Consumption",
	"Free Trial Issue",
	"Opened Pack Write-off",
)
ANALYZER_TYPES = ("Serial No", "Asset", "Analyzer Deployment")
ASSET_REPAIR_REASON = "Repair and service"


def before_validate(doc, method=None):
	_tag_asset_repair(doc)
	if doc.get("stock_entry_type") not in CONSUMPTION_TYPES:
		return

	_force_purpose(doc)
	reason = _get_reason(doc)
	_apply_reason_accounts(doc, reason)


def validate(doc, method=None):
	if doc.get("stock_entry_type") not in CONSUMPTION_TYPES:
		return

	reason = _get_reason(doc)
	_validate_context(doc, reason)
	_validate_accounts(doc, reason)
	if doc.docstatus == 1:
		_validate_submit_role(doc, reason)


def _tag_asset_repair(doc):
	if not doc.get("asset_repair") or doc.get("stock_entry_type") != "Material Issue":
		return

	if not frappe.db.exists("Stock Consumption Reason", ASSET_REPAIR_REASON):
		frappe.throw(
			_(
				"Stock Consumption Reason {0} is missing. Run bench migrate to seed stock consumption setup."
			).format(frappe.bold(ASSET_REPAIR_REASON))
		)

	doc.stock_entry_type = "Internal Consumption"
	doc.custom_consumption_reason = ASSET_REPAIR_REASON
	_force_purpose(doc)


def _force_purpose(doc):
	purpose = frappe.get_cached_value("Stock Entry Type", doc.stock_entry_type, "purpose")
	if purpose:
		doc.purpose = purpose


def _get_reason(doc):
	reason_name = doc.get("custom_consumption_reason")
	if not reason_name:
		frappe.throw(
			_("Consumption Reason is required for Stock Entry Type {0}.").format(
				frappe.bold(doc.get("stock_entry_type"))
			)
		)

	reason = frappe.get_doc("Stock Consumption Reason", reason_name)
	if reason.stock_entry_type != doc.get("stock_entry_type"):
		frappe.throw(
			_("Consumption Reason {0} belongs to Stock Entry Type {1}, not {2}.").format(
				frappe.bold(reason_name),
				frappe.bold(reason.stock_entry_type),
				frappe.bold(doc.get("stock_entry_type")),
			)
		)
	return reason


def _apply_reason_accounts(doc, reason):
	row = _company_account_row(doc, reason)
	for item in doc.get("items") or []:
		item.expense_account = row.expense_account
		item.cost_center = row.cost_center


def _validate_context(doc, reason):
	if reason.require_customer or doc.get("stock_entry_type") == "Free Trial Issue":
		if not doc.get("custom_customer"):
			frappe.throw(_("Customer is required for {0}.").format(doc.get("stock_entry_type")))

	analyzer_type = doc.get("custom_analyzer_type")
	analyzer = doc.get("custom_analyzer")
	if reason.require_analyzer and not analyzer:
		frappe.throw(_("Analyzer is required for reason {0}.").format(frappe.bold(reason.name)))

	if analyzer_type and analyzer_type not in ANALYZER_TYPES:
		frappe.throw(_("Analyzer Type must be one of: {0}.").format(", ".join(ANALYZER_TYPES)))

	if bool(analyzer_type) != bool(analyzer):
		frappe.throw(_("Set both Analyzer Type and Analyzer, or clear both."))


def _validate_accounts(doc, reason):
	row = _company_account_row(doc, reason)
	_validate_company_account(doc.company, row.expense_account, row.cost_center)
	for item in doc.get("items") or []:
		_validate_company_account(doc.company, item.expense_account, item.cost_center)


def _validate_company_account(company, expense_account, cost_center):
	if not expense_account:
		frappe.throw(_("Expense Account is required on every row."))
	if not cost_center:
		frappe.throw(_("Cost Center is required on every row."))

	account = frappe.db.get_value(
		"Account",
		expense_account,
		["company", "is_group", "disabled", "report_type", "account_type"],
		as_dict=True,
	)
	if not account:
		frappe.throw(_("Account {0} does not exist.").format(frappe.bold(expense_account)))
	if account.company != company:
		frappe.throw(
			_("Account {0} does not belong to company {1}.").format(
				frappe.bold(expense_account), frappe.bold(company)
			)
		)
	if account.is_group or account.disabled:
		frappe.throw(_("Account {0} must be an enabled ledger account.").format(frappe.bold(expense_account)))

	stock_adjustment = frappe.get_cached_value("Company", company, "stock_adjustment_account")
	if stock_adjustment and expense_account == stock_adjustment:
		frappe.throw(_("Expense Account cannot be the company Stock Adjustment account."))
	if account.account_type == "Stock" or account.report_type != "Profit and Loss":
		frappe.throw(
			_("Expense Account {0} must be a Profit and Loss expense account.").format(
				frappe.bold(expense_account)
			)
		)

	center = frappe.db.get_value(
		"Cost Center", cost_center, ["company", "is_group", "disabled"], as_dict=True
	)
	if not center:
		frappe.throw(_("Cost Center {0} does not exist.").format(frappe.bold(cost_center)))
	if center.company != company:
		frappe.throw(
			_("Cost Center {0} does not belong to company {1}.").format(
				frappe.bold(cost_center), frappe.bold(company)
			)
		)
	if center.is_group or center.disabled:
		frappe.throw(_("Cost Center {0} must be an enabled cost center.").format(frappe.bold(cost_center)))


def _validate_submit_role(doc, reason):
	if frappe.session.user == "Administrator":
		return

	allowed_roles = {row.role for row in reason.roles}
	user_roles = set(frappe.get_roles(frappe.session.user))
	if not (allowed_roles & user_roles):
		frappe.throw(
			_("You need one of these roles to submit {0}: {1}.").format(
				frappe.bold(doc.stock_entry_type), ", ".join(sorted(allowed_roles))
			),
			title=_("Not Permitted"),
		)


def _company_account_row(doc, reason):
	for row in reason.accounts:
		if row.company == doc.company:
			return row
	frappe.throw(
		_("Consumption Reason {0} has no account row for company {1}.").format(
			frappe.bold(reason.name), frappe.bold(doc.company)
		)
	)
