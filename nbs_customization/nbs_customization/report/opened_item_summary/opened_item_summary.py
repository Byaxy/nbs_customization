# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt, strip_html

from nbs_customization.stock.report_utils import (
	get_configured_openable_items,
	get_opened_batch_balances,
	validate_filters,
)
from nbs_customization.stock.uom import (
	get_conversion_factor,
	get_item_uom_details,
	get_pack_uom,
)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	validate_filters(filters)
	data = _build_data(filters)
	status = filters.get("status")
	if status:
		data = [row for row in data if row.status == status]
	return get_columns(), data


def _build_data(filters):
	batch_rows = get_opened_batch_balances(
		filters.company,
		from_date=filters.get("from_date"),
		to_date=filters.get("to_date"),
		item_code=filters.get("item"),
	)

	grouped = defaultdict(
		lambda: frappe._dict(
			{
				"item": None,
				"item_name": None,
				"description": None,
				"stock_uom": None,
				"opened_uom": None,
				"conversion_factor": 1.0,
				"units_per_pack": 0.0,
				"packs_opened": 0,
				"units_opened": 0.0,
				"units_used": 0.0,
				"units_written_off": 0.0,
				"remaining_units": 0.0,
				"stock_qty_remaining": 0.0,
				"remaining_value": 0.0,
				"last_issue_date": None,
				"expired_with_balance": False,
			}
		)
	)
	for row in batch_rows:
		entry = grouped[row.item]
		entry.update(
			{
				"item": row.item,
				"item_name": row.item_name,
				"description": row.description,
				"stock_uom": row.stock_uom,
				"opened_uom": row.opened_uom,
				"conversion_factor": row.conversion_factor,
				"units_per_pack": row.units_per_pack,
			}
		)
		if row.quantity_opened > 0:
			entry.packs_opened += 1
		entry.units_opened += flt(row.quantity_opened)
		entry.units_used += flt(row.quantity_used)
		entry.units_written_off += flt(row.quantity_written_off)
		entry.remaining_units += flt(row.quantity_remaining)
		entry.stock_qty_remaining += flt(row.stock_qty_remaining)
		entry.remaining_value += flt(row.value_remaining)
		if row.last_issue_date and (not entry.last_issue_date or row.last_issue_date > entry.last_issue_date):
			entry.last_issue_date = row.last_issue_date
		if row.status == "Expired With Balance" and row.quantity_remaining > 0:
			entry.expired_with_balance = True

	if filters.get("include_zero"):
		_include_configured_zero_rows(grouped, filters)

	data = []
	for entry in grouped.values():
		if entry.units_opened <= 0 and entry.remaining_units <= 0:
			status = "No Activity"
		elif entry.remaining_units <= 0:
			status = "Fully Consumed"
		elif entry.expired_with_balance:
			status = "Expired With Balance"
		else:
			status = "With Balance"
		data.append(
			frappe._dict(
				{
					"item": entry.item,
					"item_name": entry.item_name,
					"description": entry.description,
					"stock_uom": entry.stock_uom,
					"opened_uom": entry.opened_uom,
					"conversion_factor": entry.conversion_factor,
					"units_per_pack": entry.units_per_pack,
					"packs_opened": entry.packs_opened,
					"units_opened": entry.units_opened,
					"units_used": entry.units_used,
					"units_written_off": entry.units_written_off,
					"remaining_units": entry.remaining_units,
					"stock_qty_remaining": entry.stock_qty_remaining,
					"remaining_value": entry.remaining_value,
					"last_issue_date": entry.last_issue_date,
					"status": status,
				}
			)
		)

	data.sort(key=lambda row: row.item or "")
	return data


def _include_configured_zero_rows(grouped, filters):
	for item in get_configured_openable_items():
		if filters.get("item") and item.name != filters.item:
			continue
		if item.name in grouped:
			continue
		try:
			pack_uom = get_pack_uom(item.name)
			uom_details = get_item_uom_details(item.name, sealed_uom=pack_uom)
			opened_uom = uom_details.get("opened_uom")
			conversion_factor = get_conversion_factor(item.name, opened_uom) if opened_uom else 1.0
		except Exception:
			continue
		grouped[item.name] = frappe._dict(
			{
				"item": item.name,
				"item_name": item.item_name,
				"description": strip_html(item.description or item.item_name or item.name),
				"stock_uom": item.stock_uom,
				"opened_uom": opened_uom,
				"conversion_factor": conversion_factor,
				"units_per_pack": flt(uom_details.get("units_per_pack")),
				"packs_opened": 0,
				"units_opened": 0.0,
				"units_used": 0.0,
				"units_written_off": 0.0,
				"remaining_units": 0.0,
				"stock_qty_remaining": 0.0,
				"remaining_value": 0.0,
				"last_issue_date": None,
				"expired_with_balance": False,
			}
		)


def get_columns():
	return [
		{
			"fieldname": "item",
			"label": _("Item Code"),
			"fieldtype": "Link",
			"options": "Item",
			"width": 180,
		},
		{
			"fieldname": "description",
			"label": _("Description"),
			"fieldtype": "Data",
			"width": 220,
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
			"fieldname": "packs_opened",
			"label": _("Packs Opened"),
			"fieldtype": "Int",
			"width": 100,
		},
		{
			"fieldname": "units_opened",
			"label": _("Units Opened"),
			"fieldtype": "Float",
			"width": 100,
		},
		{
			"fieldname": "units_used",
			"label": _("Units Used"),
			"fieldtype": "Float",
			"width": 100,
		},
		{
			"fieldname": "units_written_off",
			"label": _("Units Written Off"),
			"fieldtype": "Float",
			"width": 110,
		},
		{
			"fieldname": "remaining_units",
			"label": _("Remaining Units"),
			"fieldtype": "Float",
			"width": 110,
		},
		{
			"fieldname": "stock_qty_remaining",
			"label": _("Stock UOM Qty Remaining"),
			"fieldtype": "Float",
			"width": 130,
		},
		{
			"fieldname": "remaining_value",
			"label": _("Remaining Value"),
			"fieldtype": "Currency",
			"width": 120,
		},
		{
			"fieldname": "last_issue_date",
			"label": _("Last Issue Date"),
			"fieldtype": "Date",
			"width": 110,
		},
		{
			"fieldname": "status",
			"label": _("Status"),
			"fieldtype": "Data",
			"width": 140,
		},
	]
