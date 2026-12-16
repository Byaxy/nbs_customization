# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt

from nbs_customization.stock.report_utils import (
	get_opened_batch_balances,
	validate_filters,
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
		opened_item=filters.get("opened_item"),
	)
	if filters.get("sealed_item"):
		batch_rows = [row for row in batch_rows if row.sealed_item == filters.sealed_item]

	grouped = defaultdict(
		lambda: frappe._dict(
			{
				"sealed_item": None,
				"sealed_item_name": None,
				"opened_item": None,
				"opened_item_name": None,
				"stock_uom": None,
				"units_per_pack": 0.0,
				"packs_opened": 0,
				"units_opened": 0.0,
				"units_used": 0.0,
				"units_written_off": 0.0,
				"remaining_units": 0.0,
				"remaining_value": 0.0,
				"last_issue_date": None,
				"expired_with_balance": False,
			}
		)
	)
	for row in batch_rows:
		key = (row.sealed_item, row.opened_item)
		entry = grouped[key]
		entry.update(
			{
				"sealed_item": row.sealed_item,
				"sealed_item_name": row.sealed_item_name,
				"opened_item": row.opened_item,
				"opened_item_name": row.opened_item_name,
				"stock_uom": row.stock_uom,
				"units_per_pack": row.units_per_pack,
			}
		)
		if row.quantity_opened > 0:
			entry.packs_opened += 1
		entry.units_opened += flt(row.quantity_opened)
		entry.units_used += flt(row.quantity_used)
		entry.units_written_off += flt(row.quantity_written_off)
		entry.remaining_units += flt(row.quantity_remaining)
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
					"sealed_item": entry.sealed_item,
					"sealed_item_name": entry.sealed_item_name,
					"opened_item": entry.opened_item,
					"opened_item_name": entry.opened_item_name,
					"stock_uom": entry.stock_uom,
					"units_per_pack": entry.units_per_pack,
					"packs_opened": entry.packs_opened,
					"units_opened": entry.units_opened,
					"units_used": entry.units_used,
					"units_written_off": entry.units_written_off,
					"remaining_units": entry.remaining_units,
					"remaining_value": entry.remaining_value,
					"last_issue_date": entry.last_issue_date,
					"status": status,
				}
			)
		)

	data.sort(key=lambda row: (row.sealed_item or "", row.opened_item or ""))
	return data


def _include_configured_zero_rows(grouped, filters):
	configured = frappe.get_all(
		"Item",
		filters={"custom_opened_item": ("is", "set")},
		fields=["name", "item_name", "custom_opened_item", "custom_units_per_pack"],
	)
	opened_codes = {row.custom_opened_item for row in configured if row.custom_opened_item}
	opened_items = {
		row.name: row
		for row in frappe.get_all(
			"Item",
			filters={"name": ("in", list(opened_codes))},
			fields=["name", "item_name", "stock_uom"],
		)
	}
	for row in configured:
		if filters.get("sealed_item") and row.name != filters.sealed_item:
			continue
		if filters.get("opened_item") and row.custom_opened_item != filters.opened_item:
			continue
		key = (row.name, row.custom_opened_item)
		if key in grouped:
			continue
		opened = opened_items.get(row.custom_opened_item, frappe._dict())
		grouped[key] = frappe._dict(
			{
				"sealed_item": row.name,
				"sealed_item_name": row.item_name,
				"opened_item": row.custom_opened_item,
				"opened_item_name": opened.get("item_name"),
				"stock_uom": opened.get("stock_uom"),
				"units_per_pack": flt(row.custom_units_per_pack),
				"packs_opened": 0,
				"units_opened": 0.0,
				"units_used": 0.0,
				"units_written_off": 0.0,
				"remaining_units": 0.0,
				"remaining_value": 0.0,
				"last_issue_date": None,
				"expired_with_balance": False,
			}
		)


def get_columns():
	return [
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
			"width": 160,
		},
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
			"fieldname": "stock_uom",
			"label": _("Sub-Unit UOM"),
			"fieldtype": "Link",
			"options": "UOM",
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
