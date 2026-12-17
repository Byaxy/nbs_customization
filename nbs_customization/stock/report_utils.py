# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt, getdate, strip_html, today

from nbs_customization.stock.uom import (
	get_conversion_factor,
	get_default_opened_uom,
	get_openable_uoms,
	get_pack_uom,
	get_units_per_pack,
)

CONSUMPTION_TYPES = (
	"Internal Consumption",
	"Free Trial Issue",
	"Opened Pack Write-off",
)
WRITE_OFF_TYPE = "Opened Pack Write-off"


def validate_filters(filters):
	if not filters.get("company"):
		frappe.throw(_("Company is required"))
	if filters.get("from_date") and filters.get("to_date"):
		if getdate(filters.from_date) > getdate(filters.to_date):
			frappe.throw(_("From Date cannot be after To Date"))


def get_opened_batch_balances(company, from_date=None, to_date=None, warehouse=None, item_code=None):
	params = {"company": company}
	conditions = [
		"sle.is_cancelled = 0",
		"sle.company = %(company)s",
		"sle.warehouse in (select name from `tabWarehouse` where company = %(company)s and custom_is_opened_packs_warehouse = 1)",
	]

	if to_date:
		conditions.append("sle.posting_date <= %(to_date)s")
		params["to_date"] = to_date
	if warehouse:
		conditions.append("sle.warehouse = %(warehouse)s")
		params["warehouse"] = warehouse
	if item_code:
		conditions.append("sle.item_code = %(item_code)s")
		params["item_code"] = item_code

	where = " and ".join(conditions)
	rows = frappe.db.sql(
		f"""
		select
			sle.item_code,
			sle.warehouse,
			sle.posting_date,
			coalesce(nullif(sbe.batch_no, ''), sle.batch_no) as batch_no,
			coalesce(sbe.qty, sle.actual_qty) as qty,
			case
				when sbe.batch_no is not null and sbe.batch_no != '' and sle.actual_qty != 0
					then sle.stock_value_difference * (sbe.qty / sle.actual_qty)
				else sle.stock_value_difference
			end as stock_value_difference,
			se.stock_entry_type
		from `tabStock Ledger Entry` sle
		left join `tabSerial and Batch Entry` sbe
			on sbe.parent = sle.serial_and_batch_bundle and sbe.batch_no is not null
		left join `tabStock Entry` se
			on se.name = sle.voucher_no and sle.voucher_type = 'Stock Entry'
		where {where}
		order by sle.posting_date, sle.posting_time, sle.creation
		""",
		params,
		as_dict=True,
	)
	if not rows:
		return []

	batch_nos = {row.batch_no for row in rows if row.batch_no}
	batch_info = {
		row.name: row
		for row in frappe.get_all(
			"Batch",
			filters={"name": ("in", list(batch_nos))},
			fields=["name", "parent_batch", "expiry_date"],
		)
	}
	item_codes = {row.item_code for row in rows}
	item_info = {
		row.name: row
		for row in frappe.get_all(
			"Item",
			filters={"name": ("in", list(item_codes))},
			fields=["name", "item_name", "description", "stock_uom"],
		)
	}

	grouped = defaultdict(
		lambda: frappe._dict(
			{
				"opened_qty": 0.0,
				"used_qty": 0.0,
				"written_off_qty": 0.0,
				"remaining_qty": 0.0,
				"remaining_value": 0.0,
				"opened_date": None,
				"last_issue_date": None,
			}
		)
	)
	warehouse_map = {}
	for row in rows:
		key = (row.item_code, row.batch_no)
		entry = grouped[key]
		qty = flt(row.qty)
		entry.remaining_qty += qty
		entry.remaining_value += flt(row.stock_value_difference)
		warehouse_map[key] = row.warehouse
		posting_date = getdate(row.posting_date)
		if qty > 0:
			entry.opened_qty += qty
			if not entry.opened_date or posting_date < entry.opened_date:
				entry.opened_date = posting_date
		elif qty < 0:
			if row.stock_entry_type == WRITE_OFF_TYPE:
				entry.written_off_qty += -qty
			else:
				entry.used_qty += -qty
			if not entry.last_issue_date or posting_date > entry.last_issue_date:
				entry.last_issue_date = posting_date

	item_uom = {}
	for code in item_codes:
		sealed_uom = get_pack_uom(code)
		opened_uom = get_default_opened_uom(code, sealed_uom)
		item_uom[code] = {
			"opened_uom": opened_uom,
			"factor": get_conversion_factor(code, opened_uom),
			"units_per_pack": get_units_per_pack(code, sealed_uom, opened_uom),
		}

	data = []
	as_of_date = getdate(to_date) if to_date else getdate(today())
	for (item, batch_no), totals in grouped.items():
		batch = batch_info.get(batch_no)
		if from_date and totals.opened_date and totals.opened_date < getdate(from_date):
			continue

		expiry_date = getdate(batch.expiry_date) if batch and batch.expiry_date else None
		if totals.remaining_qty <= 0:
			status = "Finished"
		elif expiry_date and expiry_date < as_of_date:
			status = "Expired With Balance"
		else:
			status = "Open"

		doc = item_info.get(item, frappe._dict())
		description = strip_html(doc.get("description") or doc.get("item_name") or item)
		uom = item_uom.get(item, {"opened_uom": doc.stock_uom, "factor": 1, "units_per_pack": 1})
		factor = uom["factor"] or 1
		data.append(
			frappe._dict(
				{
					"item": item,
					"item_name": doc.get("item_name"),
					"description": description,
					"stock_uom": doc.get("stock_uom"),
					"opened_uom": uom["opened_uom"],
					"conversion_factor": factor,
					"units_per_pack": flt(uom["units_per_pack"]),
					"warehouse": warehouse_map.get((item, batch_no)),
					"opened_batch": batch_no,
					"sealed_batch": batch.parent_batch if batch else None,
					"opened_date": totals.opened_date,
					"last_issue_date": totals.last_issue_date,
					"quantity_opened": flt(totals.opened_qty / factor),
					"quantity_used": flt(totals.used_qty / factor),
					"quantity_written_off": flt(totals.written_off_qty / factor),
					"quantity_remaining": flt(totals.remaining_qty / factor),
					"stock_qty_remaining": flt(totals.remaining_qty),
					"value_remaining": flt(totals.remaining_value),
					"expiry_date": expiry_date,
					"status": status,
				}
			)
		)

	return data


def get_consumed_group_gl_balance(company, from_date=None, to_date=None):
	group = frappe.db.get_value(
		"Account",
		{"company": company, "account_name": "Stock Consumed Not Sold", "is_group": 1},
		["lft", "rgt"],
		as_dict=True,
	)
	if not group:
		return 0.0

	accounts = frappe.get_all(
		"Account",
		filters={
			"company": company,
			"lft": [">=", group.lft],
			"rgt": ["<=", group.rgt],
			"is_group": 0,
		},
		pluck="name",
	)
	if not accounts:
		return 0.0

	conditions = ["company = %(company)s", "is_cancelled = 0", "account in %(accounts)s"]
	params = {"company": company, "accounts": tuple(accounts)}
	if from_date:
		conditions.append("posting_date >= %(from_date)s")
		params["from_date"] = from_date
	if to_date:
		conditions.append("posting_date <= %(to_date)s")
		params["to_date"] = to_date

	value = frappe.db.sql(
		f"""
		select coalesce(sum(debit), 0) - coalesce(sum(credit), 0)
		from `tabGL Entry`
		where {" and ".join(conditions)}
		""",
		params,
	)
	return flt(value[0][0]) if value else 0.0


def get_configured_openable_items():
	parents = frappe.get_all(
		"UOM Conversion Detail",
		filters={"parenttype": "Item"},
		fields=["parent"],
		pluck="parent",
		distinct=True,
	)
	if not parents:
		return []
	items = frappe.get_all(
		"Item",
		filters={"name": ("in", parents), "has_batch_no": 1, "is_stock_item": 1, "disabled": 0},
		fields=["name", "item_name", "description", "stock_uom"],
	)
	return [row for row in items if len(get_openable_uoms(row.name)) > 1]
