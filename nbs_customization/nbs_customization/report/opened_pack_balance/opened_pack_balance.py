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
		item_code=filters.get("item"),
	)
	status = filters.get("status")
	if status:
		data = [row for row in data if row.status == status]
	return get_columns(), data


def get_columns():
	return [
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
			"label": _("Sealed Lot"),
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
			"fieldname": "stock_uom",
			"label": _("Stock UOM"),
			"fieldtype": "Link",
			"options": "UOM",
			"width": 80,
		},
		{
			"fieldname": "opened_uom",
			"label": _("Sub Unit UOM"),
			"fieldtype": "Link",
			"options": "UOM",
			"width": 90,
		},
		{
			"fieldname": "conversion_factor",
			"label": _("Conversion Factor"),
			"fieldtype": "Float",
			"width": 90,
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
			"label": _("Qty Remaining (Sub Unit)"),
			"fieldtype": "Float",
			"width": 130,
		},
		{
			"fieldname": "stock_qty_remaining",
			"label": _("Stock UOM Qty Remaining"),
			"fieldtype": "Float",
			"width": 130,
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
