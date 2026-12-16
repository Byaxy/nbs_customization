# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, today

from nbs_customization.stock.utils import (
	get_opened_packs_warehouse,
	get_row_batches,
	is_opened_packs_warehouse,
	validate_batch_not_expired,
)

OPEN_PACK_TYPE = "Open Pack"


def before_validate(doc, method=None):
	if doc.get("stock_entry_type") != OPEN_PACK_TYPE:
		return

	doc.purpose = frappe.get_cached_value("Stock Entry Type", OPEN_PACK_TYPE, "purpose")
	_prefill_output_qty(doc)


def validate(doc, method=None):
	if doc.get("stock_entry_type") != OPEN_PACK_TYPE:
		return

	source_row, output_row = _get_source_and_output_rows(doc)
	_validate_source_row(doc, source_row)
	_validate_output_row(doc, source_row, output_row)


def before_submit(doc, method=None):
	if doc.get("stock_entry_type") != OPEN_PACK_TYPE:
		return

	source_row, output_row = _get_source_and_output_rows(doc)
	_create_opened_batch(doc, source_row, output_row)


def validate_item(doc, method=None):
	linked_opened_item = doc.get("custom_opened_item")
	if linked_opened_item:
		_validate_linked_opened_item(doc, linked_opened_item)

	sealed_item = frappe.db.get_value("Item", {"custom_opened_item": doc.name}, "name")
	if sealed_item:
		_validate_opened_item_usage(doc, sealed_item)


def _prefill_output_qty(doc):
	sources = [row for row in doc.get("items") or [] if row.get("s_warehouse") and not row.get("t_warehouse")]
	outputs = [row for row in doc.get("items") or [] if row.get("t_warehouse") and not row.get("s_warehouse")]
	if len(sources) != 1 or len(outputs) != 1:
		return

	output_row = outputs[0]
	if flt(output_row.get("qty")):
		return

	units = frappe.db.get_value("Item", sources[0].item_code, "custom_units_per_pack")
	if flt(units) > 0:
		output_row.qty = flt(units)
		output_row.transfer_qty = flt(units)


def _get_source_and_output_rows(doc):
	items = doc.get("items") or []
	sources = [row for row in items if row.get("s_warehouse") and not row.get("t_warehouse")]
	outputs = [row for row in items if row.get("t_warehouse") and not row.get("s_warehouse")]

	if len(items) != 2 or len(sources) != 1 or len(outputs) != 1:
		frappe.throw(
			_(
				"Open Pack needs exactly two rows: one sealed item row with a source warehouse "
				"and one opened item row with a target warehouse."
			)
		)

	return sources[0], outputs[0]


def _validate_source_row(doc, source_row):
	sealed_item = frappe.get_cached_value(
		"Item", source_row.item_code, ["has_batch_no", "custom_opened_item"], as_dict=True
	)
	if not sealed_item:
		frappe.throw(_("Item {0} does not exist.").format(frappe.bold(source_row.item_code)))
	if not sealed_item.has_batch_no:
		frappe.throw(_("Sealed item {0} must be batch tracked.").format(frappe.bold(source_row.item_code)))
	if not source_row.s_warehouse or is_opened_packs_warehouse(source_row.s_warehouse):
		frappe.throw(_("Sealed source warehouse cannot be the opened-packs warehouse."))
	if flt(source_row.qty) <= 0:
		frappe.throw(_("Sealed source quantity must be greater than zero."))

	batches = get_row_batches(source_row)
	if len(batches) != 1:
		frappe.throw(_("Select exactly one sealed batch on the source row."))

	batch_no = next(iter(batches))
	validate_batch_not_expired(batch_no, source_row.item_code, doc.posting_date)


def _validate_output_row(doc, source_row, output_row):
	sealed_item = frappe.get_cached_value(
		"Item", source_row.item_code, ["stock_uom", "custom_opened_item"], as_dict=True
	)
	linked_opened_item = sealed_item.custom_opened_item
	if not linked_opened_item:
		frappe.throw(
			_("Sealed item {0} has no Opened Item configured.").format(frappe.bold(source_row.item_code))
		)
	if output_row.item_code != linked_opened_item:
		frappe.throw(
			_("Opened row item must be {0} for sealed item {1}.").format(
				frappe.bold(linked_opened_item), frappe.bold(source_row.item_code)
			)
		)

	opened_item = frappe.get_cached_value(
		"Item", output_row.item_code, ["has_batch_no", "is_sales_item", "stock_uom"], as_dict=True
	)
	if not opened_item:
		frappe.throw(_("Item {0} does not exist.").format(frappe.bold(output_row.item_code)))
	if not opened_item.has_batch_no:
		frappe.throw(_("Opened item {0} must be batch tracked.").format(frappe.bold(output_row.item_code)))
	if opened_item.is_sales_item:
		frappe.throw(_("Opened item {0} must not be a sales item.").format(frappe.bold(output_row.item_code)))
	if opened_item.stock_uom == sealed_item.stock_uom:
		frappe.throw(
			_("Opened item {0} must use a sub-unit stock UOM.").format(frappe.bold(output_row.item_code))
		)
	if flt(output_row.qty) <= 0:
		frappe.throw(_("Opened quantity must be greater than zero."))
	if output_row.get("serial_and_batch_bundle") or output_row.get("batch_no"):
		frappe.throw(_("Leave the opened row batch empty. The system creates it on submit."))

	opened_warehouse = get_opened_packs_warehouse(doc.company)
	if not opened_warehouse:
		frappe.throw(
			_("Create an opened-packs warehouse for company {0} first.").format(frappe.bold(doc.company))
		)
	if output_row.t_warehouse != opened_warehouse:
		frappe.throw(_("Opened item must go to warehouse {0}.").format(frappe.bold(opened_warehouse)))


def _create_opened_batch(doc, source_row, output_row):
	batches = get_row_batches(source_row)
	if len(batches) != 1:
		frappe.throw(_("Select exactly one sealed batch on the source row."))
	sealed_batch_no = next(iter(batches))
	sealed_batch = frappe.get_doc("Batch", sealed_batch_no)

	opened_item = output_row.item_code
	sequence = 1
	while frappe.db.exists("Batch", f"{sealed_batch_no}-{sequence:02d}"):
		sequence += 1
	batch_id = f"{sealed_batch_no}-{sequence:02d}"

	expiry_date = _in_use_expiry(
		sealed_batch.expiry_date,
		source_row.item_code,
		opened_item,
		doc.posting_date,
	)
	batch = frappe.get_doc(
		{
			"doctype": "Batch",
			"batch_id": batch_id,
			"item": opened_item,
			"parent_batch": sealed_batch_no,
			"manufacturing_date": sealed_batch.manufacturing_date,
			"expiry_date": expiry_date,
			"supplier": sealed_batch.supplier,
			"use_batchwise_valuation": sealed_batch.use_batchwise_valuation,
			"reference_doctype": "Stock Entry",
			"reference_name": doc.name,
			"custom_batch_no": sealed_batch.custom_batch_no or sealed_batch_no,
		}
	)
	batch.flags.ignore_composite_batch_id = True
	batch.insert(ignore_permissions=True)

	output_row.batch_no = batch.name
	output_row.use_serial_batch_fields = 1


def _in_use_expiry(sealed_expiry, sealed_item, opened_item, posting_date):
	dates = []
	if sealed_expiry:
		dates.append(getdate(sealed_expiry))

	in_use_days = cint(frappe.db.get_value("Item", sealed_item, "custom_in_use_days")) or cint(
		frappe.db.get_value("Item", opened_item, "custom_in_use_days")
	)
	if in_use_days > 0:
		dates.append(add_days(getdate(posting_date or today()), in_use_days))

	return min(dates) if dates else None


def _validate_linked_opened_item(sealed_item, opened_item_code):
	if sealed_item.name == opened_item_code:
		frappe.throw(_("An item cannot be its own Opened Item."))

	opened_item = frappe.db.get_value(
		"Item",
		opened_item_code,
		["has_batch_no", "is_sales_item", "stock_uom"],
		as_dict=True,
	)
	if not opened_item:
		frappe.throw(_("Opened Item {0} does not exist.").format(frappe.bold(opened_item_code)))
	if not opened_item.has_batch_no:
		frappe.throw(_("Opened Item {0} must be batch tracked.").format(frappe.bold(opened_item_code)))
	if opened_item.is_sales_item:
		frappe.throw(_("Opened Item {0} must not be a sales item.").format(frappe.bold(opened_item_code)))
	if opened_item.stock_uom == sealed_item.stock_uom:
		frappe.throw(
			_("Opened Item {0} must use a sub-unit stock UOM.").format(frappe.bold(opened_item_code))
		)


def _validate_opened_item_usage(opened_item, sealed_item):
	if opened_item.is_sales_item:
		frappe.throw(
			_("Item {0} is configured as the Opened Item of {1} and cannot be a sales item.").format(
				frappe.bold(opened_item.name), frappe.bold(sealed_item)
			)
		)
	if not opened_item.has_batch_no:
		frappe.throw(
			_("Item {0} is configured as an Opened Item and must be batch tracked.").format(
				frappe.bold(opened_item.name)
			)
		)
