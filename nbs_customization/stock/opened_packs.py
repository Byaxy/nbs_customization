# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, today

from nbs_customization.stock.uom import (
	get_conversion_factor,
	get_default_opened_uom,
	get_openable_uoms,
	get_sealed_uom,
)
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
	_validate_rows(doc, source_row, output_row)


def before_submit(doc, method=None):
	if doc.get("stock_entry_type") != OPEN_PACK_TYPE:
		return

	source_row, output_row = _get_source_and_output_rows(doc)
	_create_opened_batch(doc, source_row, output_row)


def _prefill_output_qty(doc):
	sources = [row for row in doc.get("items") or [] if row.get("s_warehouse") and not row.get("t_warehouse")]
	outputs = [row for row in doc.get("items") or [] if row.get("t_warehouse") and not row.get("s_warehouse")]
	if len(sources) != 1 or len(outputs) != 1:
		return

	source_row, output_row = sources[0], outputs[0]
	if not output_row.item_code:
		return
	source_uom = source_row.uom or get_sealed_uom(source_row.item_code)
	if not output_row.uom:
		output_row.uom = get_default_opened_uom(output_row.item_code, source_uom)
	if flt(output_row.qty):
		return

	source_factor = get_conversion_factor(source_row.item_code, source_uom)
	output_factor = get_conversion_factor(output_row.item_code, output_row.uom)
	if output_factor:
		output_row.qty = flt(source_row.qty) * source_factor / output_factor
		output_row.conversion_factor = output_factor
		output_row.transfer_qty = flt(output_row.qty) * output_factor


def _get_source_and_output_rows(doc):
	items = doc.get("items") or []
	sources = [row for row in items if row.get("s_warehouse") and not row.get("t_warehouse")]
	outputs = [row for row in items if row.get("t_warehouse") and not row.get("s_warehouse")]

	if len(items) != 2 or len(sources) != 1 or len(outputs) != 1:
		frappe.throw(
			_(
				"Open Pack needs exactly two rows: one sealed source row with a source warehouse "
				"and one opened output row with a target warehouse."
			)
		)

	return sources[0], outputs[0]


def _validate_rows(doc, source_row, output_row):
	if not source_row.item_code or source_row.item_code != output_row.item_code:
		frappe.throw(_("Open Pack source and output rows must use the same Item."))

	item = frappe.get_cached_value(
		"Item", source_row.item_code, ["has_batch_no", "has_serial_no", "is_stock_item"], as_dict=True
	)
	if not item:
		frappe.throw(_("Item {0} does not exist.").format(frappe.bold(source_row.item_code)))
	if not item.is_stock_item:
		frappe.throw(_("Item {0} must be a stock item.").format(frappe.bold(source_row.item_code)))
	if item.has_serial_no:
		frappe.throw(_("Serialized items are not supported by Open Pack."))
	if not item.has_batch_no:
		frappe.throw(_("Item {0} must be batch tracked.").format(frappe.bold(source_row.item_code)))
	if is_opened_packs_warehouse(source_row.s_warehouse):
		frappe.throw(_("Open Pack source warehouse cannot be the opened-packs warehouse."))
	if flt(source_row.qty) <= 0:
		frappe.throw(_("Sealed source quantity must be greater than zero."))
	if flt(output_row.qty) <= 0:
		frappe.throw(_("Opened quantity must be greater than zero."))

	openable_uoms = get_openable_uoms(source_row.item_code)
	source_uom = source_row.uom or get_sealed_uom(source_row.item_code)
	source_row.uom = source_uom
	if source_uom not in openable_uoms:
		frappe.throw(
			_("Sealed UOM {0} is not configured on Item {1}.").format(
				frappe.bold(source_uom), frappe.bold(source_row.item_code)
			)
		)
	if flt(source_row.qty) != 1:
		frappe.throw(_("Open Pack must open exactly one sealed pack."))

	batches = get_row_batches(source_row)
	if len(batches) != 1:
		frappe.throw(_("Select exactly one sealed batch on the source row."))
	batch_no = next(iter(batches))
	batch = frappe.get_doc("Batch", batch_no)
	if batch.item != source_row.item_code:
		frappe.throw(
			_("Batch {0} does not belong to Item {1}.").format(
				frappe.bold(batch_no), frappe.bold(source_row.item_code)
			)
		)
	validate_batch_not_expired(batch_no, source_row.item_code, doc.posting_date)

	if output_row.get("serial_and_batch_bundle") or output_row.get("batch_no"):
		frappe.throw(_("Leave the opened row batch empty. The system creates it on submit."))

	output_uom = output_row.uom or get_default_opened_uom(source_row.item_code, source_uom)
	output_row.uom = output_uom
	if output_uom not in openable_uoms:
		frappe.throw(
			_("Opened UOM {0} is not configured on Item {1}.").format(
				frappe.bold(output_uom), frappe.bold(source_row.item_code)
			)
		)
	if source_uom == output_uom:
		frappe.throw(
			_(
				"Open Pack needs a sub-unit UOM. Add the sub-unit to UOM Conversion Details "
				"on Item {0} and select it on the output row."
			).format(frappe.bold(source_row.item_code))
		)
	source_factor = get_conversion_factor(source_row.item_code, source_uom)
	output_factor = get_conversion_factor(source_row.item_code, output_uom)
	if output_factor >= source_factor:
		frappe.throw(
			_(
				"Opened UOM {0} must be a sub-unit of Sealed UOM {1} in UOM Conversion Details on Item {2}."
			).format(
				frappe.bold(output_uom),
				frappe.bold(source_uom),
				frappe.bold(source_row.item_code),
			)
		)
	expected_qty = flt(source_row.qty) * source_factor / output_factor
	if abs(flt(output_row.qty) - expected_qty) > 1e-6:
		frappe.throw(
			_(
				"Opened Quantity must be {0} {1}. One {2} converts to {0} {1} from "
				"UOM Conversion Details on Item {3}."
			).format(
				flt(expected_qty, 6),
				output_uom,
				source_uom,
				frappe.bold(source_row.item_code),
			)
		)
	source_row.conversion_factor = source_factor
	output_row.conversion_factor = output_factor

	opened_warehouse = get_opened_packs_warehouse(doc.company)
	if not opened_warehouse:
		frappe.throw(
			_("Create an opened-packs warehouse for company {0} first.").format(frappe.bold(doc.company))
		)
	if output_row.t_warehouse != opened_warehouse:
		frappe.throw(_("Opened stock must go to warehouse {0}.").format(frappe.bold(opened_warehouse)))


def _create_opened_batch(doc, source_row, output_row):
	batches = get_row_batches(source_row)
	if len(batches) != 1:
		frappe.throw(_("Select exactly one sealed batch on the source row."))
	sealed_batch_no = next(iter(batches))
	sealed_batch = frappe.get_doc("Batch", sealed_batch_no)
	item_code = output_row.item_code

	sequence = 1
	while frappe.db.exists("Batch", f"{sealed_batch_no}-{sequence:02d}"):
		sequence += 1
	batch_id = f"{sealed_batch_no}-{sequence:02d}"

	batch = frappe.get_doc(
		{
			"doctype": "Batch",
			"batch_id": batch_id,
			"item": item_code,
			"parent_batch": sealed_batch_no,
			"manufacturing_date": sealed_batch.manufacturing_date,
			"expiry_date": _in_use_expiry(sealed_batch.expiry_date, item_code, doc.posting_date),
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


def _in_use_expiry(sealed_expiry, item_code, posting_date):
	dates = []
	if sealed_expiry:
		dates.append(getdate(sealed_expiry))

	in_use_days = cint(frappe.db.get_value("Item", item_code, "custom_in_use_days"))
	if in_use_days > 0:
		dates.append(add_days(getdate(posting_date or today()), in_use_days))

	return min(dates) if dates else None
