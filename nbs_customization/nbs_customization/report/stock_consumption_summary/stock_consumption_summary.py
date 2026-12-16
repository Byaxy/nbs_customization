# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt

from nbs_customization.stock.report_utils import (
	CONSUMPTION_TYPES,
	get_sealed_item_map,
	validate_filters,
)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	validate_filters(filters)
	return get_columns(), get_data(filters)


def get_data(filters):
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
	if filters.get("item"):
		conditions.append("sei.item_code = %(item)s")
		params["item"] = filters.item
	if filters.get("trial_outcome"):
		conditions.append(
			"se.stock_entry_type = 'Free Trial Issue' and se.custom_trial_outcome = %(trial_outcome)s"
		)
		params["trial_outcome"] = filters.trial_outcome

	customer_expr = "case when se.stock_entry_type = 'Free Trial Issue' then se.custom_customer end"
	rows = frappe.db.sql(
		f"""
		select
			se.stock_entry_type,
			se.custom_consumption_reason as reason,
			{customer_expr} as customer,
			sei.item_code as item,
			sei.item_name,
			sum(sei.transfer_qty) as qty,
			sum(coalesce(sei.amount, 0)) as value,
			count(distinct se.name) as entry_count
		from `tabStock Entry` se
		inner join `tabStock Entry Detail` sei on sei.parent = se.name
		where {" and ".join(conditions)}
		group by
			se.stock_entry_type,
			se.custom_consumption_reason,
			{customer_expr},
			sei.item_code,
			sei.item_name
		order by
			se.stock_entry_type,
			se.custom_consumption_reason,
			sei.item_code,
			customer
		""",
		params,
		as_dict=True,
	)
	sealed_item_map = get_sealed_item_map()
	for row in rows:
		row["sealed_item"] = sealed_item_map.get(row.item, row.item)
		row["qty"] = flt(row.qty)
		row["value"] = flt(row.value)
	return rows


def get_columns():
	return [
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
			"fieldname": "sealed_item",
			"label": _("Sealed Item"),
			"fieldtype": "Link",
			"options": "Item",
			"width": 160,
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
	]
