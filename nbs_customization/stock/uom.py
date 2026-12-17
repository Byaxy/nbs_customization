# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import cint, flt


def get_conversion_factor(item_code, uom):
	if not uom:
		frappe.throw(_("UOM is required for Item {0}.").format(frappe.bold(item_code)))
	item = frappe.get_cached_doc("Item", item_code)
	if uom == item.stock_uom:
		return 1.0

	for row in item.get("uoms") or []:
		if row.uom == uom and flt(row.conversion_factor) > 0:
			return flt(row.conversion_factor)

	frappe.throw(
		_("UOM {0} is not in UOM Conversion Details for Item {1}.").format(
			frappe.bold(uom), frappe.bold(item_code)
		)
	)


def get_pack_uom(item_code):
	item = frappe.get_cached_doc("Item", item_code)
	return item.purchase_uom or item.sales_uom or item.stock_uom


def get_sealed_uom(item_code, sealed_uom=None):
	return sealed_uom or frappe.get_cached_value("Item", item_code, "stock_uom")


def get_openable_uoms(item_code):
	item = frappe.get_cached_doc("Item", item_code)
	uoms = [item.stock_uom]
	for row in item.get("uoms") or []:
		if row.uom and row.uom not in uoms:
			uoms.append(row.uom)
	return uoms


def get_default_opened_uom(item_code, sealed_uom=None):
	item = frappe.get_cached_doc("Item", item_code)
	sealed_uom = sealed_uom or item.stock_uom
	sealed_factor = get_conversion_factor(item_code, sealed_uom)
	sub_rows = [
		row
		for row in item.get("uoms") or []
		if row.uom
		and row.uom != sealed_uom
		and flt(row.conversion_factor) > 0
		and flt(row.conversion_factor) < sealed_factor
	]
	if sub_rows:
		return min(sub_rows, key=lambda row: flt(row.conversion_factor)).uom
	if item.stock_uom != sealed_uom:
		return item.stock_uom
	return item.stock_uom


def get_units_per_pack(item_code, sealed_uom=None, opened_uom=None):
	sealed_uom = get_sealed_uom(item_code, sealed_uom)
	opened_uom = opened_uom or get_default_opened_uom(item_code, sealed_uom)
	sealed_factor = get_conversion_factor(item_code, sealed_uom)
	opened_factor = get_conversion_factor(item_code, opened_uom)
	if not opened_factor:
		frappe.throw(_("Conversion factor for UOM {0} is zero.").format(opened_uom))
	return sealed_factor / opened_factor


def get_item_uom_details(item_code, opened_uom=None, sealed_uom=None):
	item = frappe.get_cached_doc("Item", item_code)
	sealed_uom = get_sealed_uom(item_code, sealed_uom)
	opened_uom = opened_uom or get_default_opened_uom(item_code, sealed_uom)
	return {
		"stock_uom": item.stock_uom,
		"sealed_uom": sealed_uom,
		"pack_uom": sealed_uom,
		"opened_uom": opened_uom,
		"uoms": get_openable_uoms(item_code),
		"units_per_pack": get_units_per_pack(item_code, sealed_uom, opened_uom),
	}


def validate_uom_qty_for_stock(item_code, uom, qty):
	factor = get_conversion_factor(item_code, uom)
	if _is_whole_number_uom(uom) and not _is_whole_number(flt(qty)):
		frappe.throw(_("UOM {0} must be a whole number.").format(frappe.bold(uom)))

	stock_qty = flt(qty) * factor
	stock_uom = frappe.get_cached_value("Item", item_code, "stock_uom")
	if _is_whole_number_uom(stock_uom) and not _is_whole_number(stock_qty):
		frappe.throw(
			_(
				"Item {0} stock UOM {1} must hold whole numbers. Qty {2} {3} converts to "
				"{4} {1}. Set the Item stock UOM to the sub-unit UOM, or allow fractional "
				"stock in UOM {1}."
			).format(
				frappe.bold(item_code),
				frappe.bold(stock_uom),
				flt(qty),
				uom,
				flt(stock_qty),
			)
		)


def get_batch_available_qty(item_code, batch_no, warehouse):
	value = frappe.db.sql(
		"""
		select coalesce(sum(sbe.qty), 0)
		from `tabSerial and Batch Entry` sbe
		inner join `tabSerial and Batch Bundle` sbb on sbb.name = sbe.parent
		where sbb.item_code = %(item_code)s
			and sbb.warehouse = %(warehouse)s
			and sbe.batch_no = %(batch_no)s
			and sbb.docstatus = 1
			and ifnull(sbb.is_cancelled, 0) = 0
		""",
		{"item_code": item_code, "warehouse": warehouse, "batch_no": batch_no},
	)
	return flt(value[0][0]) if value else 0.0


def _is_whole_number_uom(uom):
	return bool(cint(frappe.get_cached_value("UOM", uom, "must_be_whole_number")))


def _is_whole_number(value):
	return abs(flt(value) - round(flt(value))) < 1e-6
