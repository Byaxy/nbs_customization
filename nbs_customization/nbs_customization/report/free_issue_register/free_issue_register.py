# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import escape_html, flt, fmt_money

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
		"se.docstatus = 1",
		"se.company = %(company)s",
		"se.stock_entry_type in %(consumption_types)s",
	]
	params = {"company": filters.company, "consumption_types": CONSUMPTION_TYPES}

	if filters.get("from_date"):
		conditions.append("se.posting_date >= %(from_date)s")
		params["from_date"] = filters.from_date
	if filters.get("to_date"):
		conditions.append("se.posting_date <= %(to_date)s")
		params["to_date"] = filters.to_date
	if filters.get("stock_entry_type"):
		conditions.append("se.stock_entry_type = %(stock_entry_type)s")
		params["stock_entry_type"] = filters.stock_entry_type
	if filters.get("reason"):
		conditions.append("se.custom_consumption_reason = %(reason)s")
		params["reason"] = filters.reason
	if filters.get("customer"):
		conditions.append("se.custom_customer = %(customer)s")
		params["customer"] = filters.customer
	if filters.get("analyzer_type"):
		conditions.append("se.custom_analyzer_type = %(analyzer_type)s")
		params["analyzer_type"] = filters.analyzer_type
	if filters.get("analyzer"):
		conditions.append("se.custom_analyzer = %(analyzer)s")
		params["analyzer"] = filters.analyzer
	if filters.get("item"):
		conditions.append("sei.item_code = %(item)s")
		params["item"] = filters.item
	if filters.get("trial_outcome"):
		conditions.append(
			"se.stock_entry_type = 'Free Trial Issue' and se.custom_trial_outcome = %(trial_outcome)s"
		)
		params["trial_outcome"] = filters.trial_outcome

	rows = frappe.db.sql(
		f"""
		select
			se.name as stock_entry,
			se.posting_date,
			se.company,
			se.stock_entry_type,
			se.custom_consumption_reason as reason,
			se.custom_customer as customer,
			se.custom_analyzer_type as analyzer_type,
			se.custom_analyzer as analyzer,
			case when se.stock_entry_type = 'Free Trial Issue'
				then se.custom_trial_outcome end as trial_outcome,
			se.custom_converted_sales_order as converted_sales_order,
			sei.item_code as item,
			sei.item_name,
			sei.qty,
			sei.uom,
			sei.transfer_qty as stock_qty,
			coalesce(sei.amount, 0) as value,
			sei.batch_no,
			sei.serial_and_batch_bundle
		from `tabStock Entry` se
		inner join `tabStock Entry Detail` sei on sei.parent = se.name
		where {" and ".join(conditions)}
		order by se.posting_date, se.posting_time, se.name, sei.idx
		""",
		params,
		as_dict=True,
	)
	_enrich_batches(rows)
	return rows


def _enrich_batches(rows):
	bundles = {row.serial_and_batch_bundle for row in rows if row.serial_and_batch_bundle}
	bundle_batches = defaultdict(set)
	if bundles:
		for entry in frappe.get_all(
			"Serial and Batch Entry",
			filters={"parent": ("in", list(bundles)), "batch_no": ("is", "set")},
			fields=["parent", "batch_no"],
			order_by="idx asc",
		):
			bundle_batches[entry.parent].add(entry.batch_no)

	row_batches = {}
	all_batches = set()
	for index, row in enumerate(rows):
		batches = set(bundle_batches.get(row.serial_and_batch_bundle, set()))
		if row.batch_no:
			batches.add(row.batch_no)
		row_batches[index] = sorted(batches)
		all_batches.update(batches)

	batch_map = {}
	if all_batches:
		batch_map = {
			row.name: row
			for row in frappe.get_all(
				"Batch",
				filters={"name": ("in", list(all_batches))},
				fields=["name", "parent_batch"],
			)
		}

	for index, row in enumerate(rows):
		batches = row_batches[index]
		sealed_lots = sorted(
			{
				(batch_map.get(batch).parent_batch if batch in batch_map else None) or batch
				for batch in batches
			}
		)
		row["batch"] = ", ".join(batches)
		row["sealed_lot"] = ", ".join(sealed_lots)


def get_summary(filters, rows):
	total_value = sum(flt(row.value) for row in rows)
	gl_balance = get_consumed_group_gl_balance(
		filters.company, filters.get("from_date"), filters.get("to_date")
	)
	pending_trials = {
		row.stock_entry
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
		by_item[row.item_name or row.item] += value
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
			"fieldname": "stock_entry_type",
			"label": _("Stock Entry Type"),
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
			"label": _("Item"),
			"fieldtype": "Link",
			"options": "Item",
			"width": 160,
		},
		{
			"fieldname": "item_name",
			"label": _("Item Name"),
			"fieldtype": "Data",
			"width": 160,
		},
		{
			"fieldname": "batch",
			"label": _("Batch"),
			"fieldtype": "Data",
			"width": 160,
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
		{
			"fieldname": "stock_entry",
			"label": _("Stock Entry"),
			"fieldtype": "Link",
			"options": "Stock Entry",
			"width": 150,
		},
	]
