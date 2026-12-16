# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe import _

from nbs_customization.stock.report_utils import (
	get_opened_batch_balances,
	validate_filters,
)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	validate_filters(filters)
	data = get_opened_batch_balances(
		filters.company,
		from_date=filters.get("from_date"),
		to_date=filters.get("to_date"),
		warehouse=filters.get("warehouse"),
		opened_item=filters.get("opened_item"),
	)
	status = filters.get("status")
	if status:
		data = [row for row in data if row.status == status]
	return get_columns(), data


def get_columns():
	return [
		{
			"fieldname": "opened_item",
			"label": _("Opened Item"),
			"fieldtype": "Link",
			"options": "Item",
			"width": 180,
		},
		{
			"fieldname": "opened_item_name",
			"label": _("Opened Item Name"),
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
			"fieldname": "sealed_item_name",
			"label": _("Sealed Item Name"),
			"fieldtype": "Data",
			"width": 150,
		},
		{
			"fieldname": "warehouse",
			"label": _("Opened Warehouse"),
			"fieldtype": "Link",
			"options": "Warehouse",
			"width": 140,
		},
		{
			"fieldname": "opened_batch",
			"label": _("Opened Batch"),
			"fieldtype": "Link",
			"options": "Batch",
			"width": 150,
		},
		{
			"fieldname": "sealed_batch",
			"label": _("Sealed Batch"),
			"fieldtype": "Link",
			"options": "Batch",
			"width": 150,
		},
		{
			"fieldname": "opened_date",
			"label": _("Opened Date"),
			"fieldtype": "Date",
			"width": 100,
		},
		{
			"fieldname": "units_per_pack",
			"label": _("Units per Pack"),
			"fieldtype": "Float",
			"width": 100,
		},
		{
			"fieldname": "quantity_opened",
			"label": _("Qty Opened"),
			"fieldtype": "Float",
			"width": 100,
		},
		{
			"fieldname": "quantity_used",
			"label": _("Qty Used"),
			"fieldtype": "Float",
			"width": 100,
		},
		{
			"fieldname": "quantity_written_off",
			"label": _("Qty Written Off"),
			"fieldtype": "Float",
			"width": 110,
		},
		{
			"fieldname": "quantity_remaining",
			"label": _("Qty Remaining"),
			"fieldtype": "Float",
			"width": 110,
		},
		{
			"fieldname": "value_remaining",
			"label": _("Value Remaining"),
			"fieldtype": "Currency",
			"width": 120,
		},
		{
			"fieldname": "expiry_date",
			"label": _("In-Use Expiry"),
			"fieldtype": "Date",
			"width": 100,
		},
		{
			"fieldname": "status",
			"label": _("Status"),
			"fieldtype": "Data",
			"width": 140,
		},
	]
