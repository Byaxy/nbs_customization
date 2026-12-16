# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt, getdate, today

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


def get_opened_batch_balances(company, from_date=None, to_date=None, warehouse=None, opened_item=None):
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
	if opened_item:
		conditions.append("sle.item_code = %(opened_item)s")
		params["opened_item"] = opened_item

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
			fields=["name", "item", "parent_batch", "expiry_date"],
		)
	}
	sealed_batch_nos = {row.parent_batch for row in batch_info.values() if row.parent_batch} - set(batch_info)
	if sealed_batch_nos:
		batch_info.update(
			{
				row.name: row
				for row in frappe.get_all(
					"Batch",
					filters={"name": ("in", list(sealed_batch_nos))},
					fields=["name", "item", "parent_batch", "expiry_date"],
				)
			}
		)
	item_codes = {row.item_code for row in rows} | {batch.item for batch in batch_info.values()}
	item_info = {
		row.name: row
		for row in frappe.get_all(
			"Item",
			filters={"name": ("in", list(item_codes))},
			fields=["name", "item_name", "stock_uom", "custom_units_per_pack"],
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

	data = []
	now = getdate(today())
	for (item_code, batch_no), totals in grouped.items():
		batch = batch_info.get(batch_no)
		sealed_batch = batch.parent_batch if batch else None
		sealed_item = (
			batch_info.get(sealed_batch).item if sealed_batch and sealed_batch in batch_info else item_code
		)
		if from_date and totals.opened_date and totals.opened_date < getdate(from_date):
			continue

		expiry_date = getdate(batch.expiry_date) if batch and batch.expiry_date else None
		if totals.remaining_qty <= 0:
			status = "Finished"
		elif expiry_date and expiry_date < now:
			status = "Expired With Balance"
		else:
			status = "Open"

		opened_doc = item_info.get(item_code, frappe._dict())
		sealed_doc = item_info.get(sealed_item, frappe._dict())
		data.append(
			frappe._dict(
				{
					"opened_item": item_code,
					"opened_item_name": opened_doc.get("item_name"),
					"sealed_item": sealed_item,
					"sealed_item_name": sealed_doc.get("item_name"),
					"stock_uom": opened_doc.get("stock_uom"),
					"warehouse": warehouse_map.get((item_code, batch_no)),
					"opened_batch": batch_no,
					"sealed_batch": sealed_batch,
					"opened_date": totals.opened_date,
					"last_issue_date": totals.last_issue_date,
					"units_per_pack": flt(sealed_doc.get("custom_units_per_pack")),
					"quantity_opened": flt(totals.opened_qty),
					"quantity_used": flt(totals.used_qty),
					"quantity_written_off": flt(totals.written_off_qty),
					"quantity_remaining": flt(totals.remaining_qty),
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


def get_sealed_item_map():
	"""Map opened item code -> sealed item code."""
	return {
		row.custom_opened_item: row.name
		for row in frappe.get_all(
			"Item",
			filters={"custom_opened_item": ("is", "set")},
			fields=["name", "custom_opened_item"],
		)
	}
