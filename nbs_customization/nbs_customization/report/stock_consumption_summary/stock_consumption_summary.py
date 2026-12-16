# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt, strip_html

from nbs_customization.stock.report_utils import (
	CONSUMPTION_TYPES,
	validate_filters,
)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	validate_filters(filters)
	return get_columns(), get_data(filters)


def get_data(filters):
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
	if filters.get("item"):
		conditions.append("sci.item_code = %(item)s")
		params["item"] = filters.item
	if filters.get("trial_outcome"):
		conditions.append("sc.transaction_type = 'Free Trial Issue' and sc.trial_outcome = %(trial_outcome)s")
		params["trial_outcome"] = filters.trial_outcome

	customer_expr = "case when sc.transaction_type = 'Free Trial Issue' then sc.customer end"
	rows = frappe.db.sql(
		f"""
		select
			sc.transaction_type as stock_entry_type,
			sc.consumption_reason as reason,
			{customer_expr} as customer,
			sci.item_code as item,
			max(
				coalesce(
					nullif(sci.description, ''), nullif(i.description, ''), sci.item_name, sci.item_code
				)
			) as description,
			sum(sci.stock_qty) as qty,
			sum(coalesce(sci.amount, 0)) as value,
			count(distinct sc.name) as entry_count,
			case when count(distinct sc.name) = 1 then min(sc.name) end as stock_consumption
		from `tabStock Consumption` sc
		inner join `tabStock Consumption Item` sci on sci.parent = sc.name
		left join `tabItem` i on i.name = sci.item_code
		where {" and ".join(conditions)}
		group by
			sc.transaction_type,
			sc.consumption_reason,
			{customer_expr},
			sci.item_code,
			sci.item_name
		order by
			sc.transaction_type,
			sc.consumption_reason,
			sci.item_code,
			customer
		""",
		params,
		as_dict=True,
	)
	for row in rows:
		row["description"] = strip_html(row.get("description") or "")
		row["qty"] = flt(row.qty)
		row["value"] = flt(row.value)
	return rows


def get_columns():
	return [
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
			"fieldname": "item",
			"label": _("Item Code"),
			"fieldtype": "Link",
			"options": "Item",
			"width": 170,
		},
		{
			"fieldname": "description",
			"label": _("Description"),
			"fieldtype": "Data",
			"width": 220,
		},
		{
			"fieldname": "customer",
			"label": _("Customer"),
			"fieldtype": "Link",
			"options": "Customer",
			"width": 150,
		},
		{
			"fieldname": "qty",
			"label": _("Qty (Stock UOM)"),
			"fieldtype": "Float",
			"width": 120,
		},
		{
			"fieldname": "value",
			"label": _("Value"),
			"fieldtype": "Currency",
			"width": 120,
		},
		{
			"fieldname": "entry_count",
			"label": _("Entries"),
			"fieldtype": "Int",
			"width": 80,
		},
		{
			"fieldname": "stock_consumption",
			"label": _("Stock Consumption"),
			"fieldtype": "Link",
			"options": "Stock Consumption",
			"width": 150,
		},
	]
