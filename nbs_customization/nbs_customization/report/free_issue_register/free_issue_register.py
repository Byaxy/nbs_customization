# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import escape_html, flt, fmt_money, strip_html

from nbs_customization.stock.report_utils import (
	CONSUMPTION_TYPES,
	get_consumed_group_gl_balance,
	validate_filters,
)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	validate_filters(filters)
	rows = get_rows(filters)
	summary = get_summary(filters, rows)
	message = get_message(rows, summary, filters)
	return get_columns(), rows, message, None, summary


def get_rows(filters):
	conditions = [
		"sc.docstatus = 1",
		"sc.company = %(company)s",
		"sc.transaction_type in %(consumption_types)s",
	]
	params = {"company": filters.company, "consumption_types": CONSUMPTION_TYPES}

	if filters.get("from_date"):
		conditions.append("sc.posting_date >= %(from_date)s")
		params["from_date"] = filters.from_date
	if filters.get("to_date"):
		conditions.append("sc.posting_date <= %(to_date)s")
		params["to_date"] = filters.to_date
	if filters.get("stock_entry_type"):
		conditions.append("sc.transaction_type = %(stock_entry_type)s")
		params["stock_entry_type"] = filters.stock_entry_type
	if filters.get("reason"):
		conditions.append("sc.consumption_reason = %(reason)s")
		params["reason"] = filters.reason
	if filters.get("customer"):
		conditions.append("sc.customer = %(customer)s")
		params["customer"] = filters.customer
	if filters.get("analyzer_type"):
		conditions.append("sc.analyzer_type = %(analyzer_type)s")
		params["analyzer_type"] = filters.analyzer_type
	if filters.get("analyzer"):
		conditions.append("sc.analyzer = %(analyzer)s")
		params["analyzer"] = filters.analyzer
	if filters.get("item"):
		conditions.append("sci.item_code = %(item)s")
		params["item"] = filters.item
	if filters.get("trial_outcome"):
		conditions.append("sc.transaction_type = 'Free Trial Issue' and sc.trial_outcome = %(trial_outcome)s")
		params["trial_outcome"] = filters.trial_outcome

	rows = frappe.db.sql(
		f"""
		select
			sc.name as stock_consumption,
			sc.stock_entry,
			sc.posting_date,
			sc.company,
			sc.transaction_type as stock_entry_type,
			sc.consumption_reason as reason,
			sc.customer,
			sc.analyzer_type,
			sc.analyzer,
			case when sc.transaction_type = 'Free Trial Issue'
				then sc.trial_outcome end as trial_outcome,
			sc.converted_sales_order,
			sci.item_code as item,
			sci.item_name,
			coalesce(
				nullif(sci.description, ''), nullif(i.description, ''), sci.item_name, sci.item_code
			) as description,
			sci.qty,
			sci.uom,
			sci.stock_qty,
			sci.valuation_rate,
			coalesce(sci.amount, 0) as value,
			sci.batch_no as batch,
			coalesce(nullif(b.parent_batch, ''), sci.batch_no) as sealed_lot
		from `tabStock Consumption` sc
		inner join `tabStock Consumption Item` sci on sci.parent = sc.name
		left join `tabItem` i on i.name = sci.item_code
		left join `tabBatch` b on b.name = sci.batch_no
		where {" and ".join(conditions)}
		order by sc.posting_date, sc.creation, sci.idx
		""",
		params,
		as_dict=True,
	)
	for row in rows:
		row.description = strip_html(row.description or "")
	return rows


def get_summary(filters, rows):
	total_value = sum(flt(row.value) for row in rows)
	gl_balance = get_consumed_group_gl_balance(
		filters.company, filters.get("from_date"), filters.get("to_date")
	)
	pending_trials = {
		row.stock_consumption
		for row in rows
		if row.stock_entry_type == "Free Trial Issue" and row.trial_outcome == "Pending"
	}
	currency = frappe.get_cached_value("Company", filters.company, "default_currency")
	return [
		{
			"label": _("Total Issued Value"),
			"fieldname": "total_value",
			"value": flt(total_value),
			"datatype": "Currency",
			"currency": currency,
		},
		{
			"label": _("GL Balance"),
			"fieldname": "gl_balance",
			"value": flt(gl_balance),
			"datatype": "Currency",
			"currency": currency,
		},
		{
			"label": _("Difference"),
			"fieldname": "difference",
			"value": flt(total_value - gl_balance),
			"datatype": "Currency",
			"currency": currency,
		},
		{
			"label": _("Pending Trials"),
			"fieldname": "pending_trials",
			"value": len(pending_trials),
			"datatype": "Int",
		},
	]


def get_message(rows, summary, filters):
	by_reason = defaultdict(float)
	by_item = defaultdict(float)
	by_customer = defaultdict(float)
	by_month = defaultdict(float)
	for row in rows:
		value = flt(row.value)
		by_reason[row.reason or _("Unspecified")] += value
		by_item[row.description or row.item_name or row.item] += value
		if row.customer:
			by_customer[row.customer] += value
		if row.posting_date:
			by_month[frappe.utils.getdate(row.posting_date).strftime("%Y-%m")] += value

	currency = frappe.get_cached_value("Company", filters.company, "default_currency")
	parts = [
		_reconciliation_line(summary, currency),
		_breakdown_table(_("By Reason"), by_reason, currency),
		_breakdown_table(_("By Item"), by_item, currency),
		_breakdown_table(_("By Customer"), by_customer, currency),
		_breakdown_table(_("By Month"), by_month, currency),
	]
	return "".join(parts)


def _reconciliation_line(summary, currency):
	values = {row["fieldname"]: row["value"] for row in summary}
	return ("<p><b>{0}:</b> {1} &nbsp;|&nbsp; <b>{2}:</b> {3} &nbsp;|&nbsp; <b>{4}:</b> {5}</p>").format(
		_("Reconciliation"),
		_("Register") + " " + fmt_money(values["total_value"], currency=currency),
		_("GL"),
		fmt_money(values["gl_balance"], currency=currency),
		_("Difference"),
		fmt_money(values["difference"], currency=currency),
	)


def _breakdown_table(title, values, currency):
	if not values:
		return ""
	rows = "".join(
		f"<tr><td>{escape_html(str(label))}</td><td style='text-align:right'>"
		f"{fmt_money(flt(value), currency=currency)}</td></tr>"
		for label, value in sorted(values.items(), key=lambda item: item[1], reverse=True)
	)
	return (
		f"<div style='margin-top:10px'><b>{escape_html(title)}</b>"
		"<table class='table table-bordered table-condensed' "
		"style='width:auto;min-width:320px;margin-top:4px'>"
		f"{rows}</table></div>"
	)


def get_columns():
	return [
		{
			"fieldname": "posting_date",
			"label": _("Posting Date"),
			"fieldtype": "Date",
			"width": 100,
		},
		{
			"fieldname": "stock_consumption",
			"label": _("Stock Consumption"),
			"fieldtype": "Link",
			"options": "Stock Consumption",
			"width": 150,
		},
		{
			"fieldname": "stock_entry",
			"label": _("Stock Entry"),
			"fieldtype": "Link",
			"options": "Stock Entry",
			"width": 150,
		},
		{
			"fieldname": "stock_entry_type",
			"label": _("Transaction Type"),
			"fieldtype": "Link",
			"options": "Stock Entry Type",
			"width": 150,
		},
		{
			"fieldname": "reason",
			"label": _("Reason"),
			"fieldtype": "Link",
			"options": "Stock Consumption Reason",
			"width": 150,
		},
		{
			"fieldname": "customer",
			"label": _("Customer"),
			"fieldtype": "Link",
			"options": "Customer",
			"width": 140,
		},
		{
			"fieldname": "analyzer_type",
			"label": _("Analyzer Type"),
			"fieldtype": "Data",
			"width": 110,
		},
		{
			"fieldname": "analyzer",
			"label": _("Analyzer"),
			"fieldtype": "Data",
			"width": 140,
		},
		{
			"fieldname": "item",
			"label": _("Item Code"),
			"fieldtype": "Link",
			"options": "Item",
			"width": 160,
		},
		{
			"fieldname": "description",
			"label": _("Description"),
			"fieldtype": "Data",
			"width": 220,
		},
		{
			"fieldname": "batch",
			"label": _("Batch"),
			"fieldtype": "Link",
			"options": "Batch",
			"width": 150,
		},
		{
			"fieldname": "sealed_lot",
			"label": _("Sealed Lot"),
			"fieldtype": "Data",
			"width": 160,
		},
		{
			"fieldname": "qty",
			"label": _("Qty"),
			"fieldtype": "Float",
			"width": 80,
		},
		{
			"fieldname": "uom",
			"label": _("UOM"),
			"fieldtype": "Link",
			"options": "UOM",
			"width": 70,
		},
		{
			"fieldname": "stock_qty",
			"label": _("Stock UOM Qty"),
			"fieldtype": "Float",
			"width": 100,
		},
		{
			"fieldname": "valuation_rate",
			"label": _("Valuation Rate"),
			"fieldtype": "Currency",
			"width": 110,
		},
		{
			"fieldname": "value",
			"label": _("Value"),
			"fieldtype": "Currency",
			"width": 110,
		},
		{
			"fieldname": "trial_outcome",
			"label": _("Trial Outcome"),
			"fieldtype": "Data",
			"width": 110,
		},
		{
			"fieldname": "converted_sales_order",
			"label": _("Converted Sales Order"),
			"fieldtype": "Link",
			"options": "Sales Order",
			"width": 150,
		},
	]
