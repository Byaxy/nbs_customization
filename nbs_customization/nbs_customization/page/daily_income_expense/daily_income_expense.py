import frappe
from frappe import _
from frappe.utils import flt, getdate

from nbs_customization.nbs_customization.page.daily_income_expense.balances import (
	get_cash_bank_balances,
	validate_company_access,
)


def _resolve_dates(from_date=None, to_date=None, report_date=None):
	start = from_date or report_date
	end = to_date or report_date
	return start, end


@frappe.whitelist()
def get_data(company=None, from_date=None, to_date=None, report_date=None):
	company = company or frappe.defaults.get_user_default("Company")
	validate_company_access(company)
	start, end = _resolve_dates(from_date, to_date, report_date)
	if not company or not start or not end:
		frappe.throw(_("Company, From Date and To Date are required."))
	if getdate(start) > getdate(end):
		frappe.throw(_("From Date cannot be after To Date."))

	company_currency = frappe.get_cached_value("Company", company, "default_currency")
	accounts, cash_bank_total = get_cash_bank_balances(company, start, end)

	return {
		"company": company,
		"from_date": start,
		"to_date": end,
		"report_date": end,
		"currency": company_currency,
		"accounts": [_account_card(row) for row in accounts],
		"cash_bank_total": {
			"brought_forward": flt(cash_bank_total["brought_forward"]),
			"day_movement": flt(cash_bank_total["day_movement"]),
			"carried_forward": flt(cash_bank_total["carried_forward"]),
		},
	}


def _account_card(row):
	return {
		"account": row.account,
		"currency": row.account_currency,
		"brought_forward": flt(row["brought_forward"]),
		"day_movement": flt(row["day_movement"]),
		"carried_forward": flt(row["carried_forward"]),
	}
