# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

ALLOWED_STOCK_ENTRY_TYPES = (
	"Internal Consumption",
	"Free Trial Issue",
	"Opened Pack Write-off",
)


class StockConsumptionReason(Document):
	def validate(self):
		self._validate_entry_type()
		self._validate_roles()
		self._validate_accounts()

	def _validate_entry_type(self):
		if self.stock_entry_type not in ALLOWED_STOCK_ENTRY_TYPES:
			frappe.throw(
				_("Stock Entry Type must be one of: {0}.").format(", ".join(ALLOWED_STOCK_ENTRY_TYPES))
			)

	def _validate_roles(self):
		if not self.get("roles"):
			frappe.throw(_("Select at least one allowed role."))

		seen = set()
		for row in self.roles:
			if row.role in seen:
				frappe.throw(_("Role {0} is duplicated.").format(frappe.bold(row.role)))
			seen.add(row.role)

	def _validate_accounts(self):
		if not self.get("accounts"):
			frappe.throw(_("Add at least one company account row."))

		seen = set()
		for row in self.accounts:
			if row.company in seen:
				frappe.throw(_("Company {0} is duplicated.").format(frappe.bold(row.company)))
			seen.add(row.company)
			self._validate_account_row(row)

	def _validate_account_row(self, row):
		account = frappe.db.get_value(
			"Account",
			row.expense_account,
			["company", "is_group", "disabled", "report_type", "account_type"],
			as_dict=True,
		)
		if not account:
			frappe.throw(_("Account {0} does not exist.").format(frappe.bold(row.expense_account)))
		if account.company != row.company:
			frappe.throw(
				_("Account {0} does not belong to company {1}.").format(
					frappe.bold(row.expense_account), frappe.bold(row.company)
				)
			)
		if account.is_group or account.disabled:
			frappe.throw(
				_("Account {0} must be an enabled ledger account.").format(frappe.bold(row.expense_account))
			)
		if account.account_type == "Stock" or account.report_type != "Profit and Loss":
			frappe.throw(
				_("Account {0} must be a Profit and Loss expense account, not a Stock account.").format(
					frappe.bold(row.expense_account)
				)
			)

		stock_adjustment = frappe.get_cached_value("Company", row.company, "stock_adjustment_account")
		if stock_adjustment and row.expense_account == stock_adjustment:
			frappe.throw(
				_("Account {0} cannot be the company Stock Adjustment account.").format(
					frappe.bold(row.expense_account)
				)
			)

		cost_center = frappe.db.get_value(
			"Cost Center", row.cost_center, ["company", "is_group", "disabled"], as_dict=True
		)
		if not cost_center:
			frappe.throw(_("Cost Center {0} does not exist.").format(frappe.bold(row.cost_center)))
		if cost_center.company != row.company:
			frappe.throw(
				_("Cost Center {0} does not belong to company {1}.").format(
					frappe.bold(row.cost_center), frappe.bold(row.company)
				)
			)
		if cost_center.is_group or cost_center.disabled:
			frappe.throw(
				_("Cost Center {0} must be an enabled cost center.").format(frappe.bold(row.cost_center))
			)
