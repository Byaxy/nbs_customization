# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt


def validate_company_access(company):
	if not company or not isinstance(company, str) or not frappe.db.exists("Company", company):
		frappe.throw(_("Company {0} not found.").format(company or ""))
	if not frappe.has_permission("Company", "read", doc=company):
		frappe.throw(
			_("Not permitted to access Company {0}.").format(company),
			frappe.PermissionError,
		)


CASH_BANK_CONDITION = """
	acc.is_group = 0
	AND (
		acc.account_type IN ('Bank', 'Cash')
		OR EXISTS (
			SELECT 1 FROM `tabAccount` pg
			WHERE pg.name = acc.parent_account
				AND pg.is_group = 1
				AND pg.account_type IN ('Bank', 'Cash')
		)
	)
"""


def get_cash_bank_balances(company, start_date, end_date=None):
	# Backward compat: single report_date
	if end_date is None:
		end_date = start_date
	rows = frappe.db.sql(
		f"""
		SELECT
			gle.account,
			acc.account_currency,
			SUM(CASE WHEN gle.posting_date < %(start_date)s
				THEN gle.debit_in_account_currency - gle.credit_in_account_currency ELSE 0 END) AS brought_forward,
			SUM(CASE WHEN gle.posting_date BETWEEN %(start_date)s AND %(end_date)s
				THEN gle.debit_in_account_currency - gle.credit_in_account_currency ELSE 0 END) AS day_movement,
			SUM(CASE WHEN gle.posting_date < %(start_date)s
				THEN gle.debit - gle.credit ELSE 0 END) AS brought_forward_base,
			SUM(CASE WHEN gle.posting_date BETWEEN %(start_date)s AND %(end_date)s
				THEN gle.debit - gle.credit ELSE 0 END) AS day_movement_base
		FROM `tabGL Entry` gle
		INNER JOIN `tabAccount` acc ON acc.name = gle.account
		WHERE gle.docstatus = 1
			AND gle.is_cancelled = 0
			AND gle.company = %(company)s
			AND gle.posting_date <= %(end_date)s
			AND {CASH_BANK_CONDITION}
		GROUP BY gle.account, acc.account_currency
		ORDER BY acc.account_currency, gle.account
		""",
		{"company": company, "start_date": start_date, "end_date": end_date},
		as_dict=True,
	)

	rows = _filter_permitted_accounts(rows)

	for row in rows:
		row["brought_forward"] = flt(row.brought_forward)
		row["day_movement"] = flt(row.day_movement)
		row["carried_forward"] = row["brought_forward"] + row["day_movement"]
		row["brought_forward_base"] = flt(row.brought_forward_base)
		row["day_movement_base"] = flt(row.day_movement_base)
		row["carried_forward_base"] = row["brought_forward_base"] + row["day_movement_base"]

	total = {
		"brought_forward": sum(row["brought_forward_base"] for row in rows),
		"day_movement": sum(row["day_movement_base"] for row in rows),
		"carried_forward": sum(row["carried_forward_base"] for row in rows),
	}

	return rows, total


def _filter_permitted_accounts(rows):
	names = [row.account for row in rows]
	if not names:
		return rows
	allowed = set(
		frappe.get_list(
			"Account",
			filters={"name": ("in", tuple(names))},
			pluck="name",
			limit=0,
			limit_page_length=0,
		)
	)
	return [row for row in rows if row.account in allowed]
