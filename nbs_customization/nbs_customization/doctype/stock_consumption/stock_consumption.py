# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import json
from collections import defaultdict

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, now_datetime, today

from nbs_customization.stock.consumption import (
	ANALYZER_TYPES,
	CONSUMPTION_TYPES,
	get_company_account_row,
	get_reason_for_entry,
	validate_company_account,
	validate_technician_requirement,
)
from nbs_customization.stock.uom import (
	get_batch_available_qty,
	get_conversion_factor,
	get_default_opened_uom,
	get_item_uom_details,
	get_openable_uoms,
	get_sealed_uom,
	get_units_per_pack,
	validate_uom_qty_for_stock,
)
from nbs_customization.stock.utils import (
	clean_item_description,
	get_item_description,
	get_opened_packs_warehouse,
	is_not_for_sale,
	is_opened_packs_warehouse,
	validate_batch_not_expired,
)


class StockConsumption(Document):
	def validate(self):
		self._block_amend()
		self._validate_common()
		if self.transaction_type == "Open Pack":
			self._validate_open_pack()
		elif self.transaction_type in CONSUMPTION_TYPES:
			self._validate_issue()
		else:
			frappe.throw(_("Select a valid Transaction Type."))

	def on_submit(self):
		se = self._build_stock_entry()
		se.flags.ignore_permissions = True
		se.insert(ignore_permissions=True)
		se.submit()
		self._sync_result(se)

	def before_update_after_submit(self):
		if self.transaction_type == "Free Trial Issue" and not self.trial_outcome:
			self.trial_outcome = "Pending"
		self._validate_converted_sales_order()

	def on_update_after_submit(self):
		if self.transaction_type != "Free Trial Issue" or not self.stock_entry:
			return
		frappe.db.set_value(
			"Stock Entry",
			self.stock_entry,
			{
				"custom_trial_outcome": self.trial_outcome,
				"custom_converted_sales_order": self.converted_sales_order,
			},
			update_modified=False,
		)

	def before_cancel(self):
		pass

	def on_cancel(self):
		self.ignore_linked_doctypes = ["Stock Entry"]
		self._cancel_stock_entry()

	def on_trash(self):
		if self.docstatus == 1:
			frappe.throw(_("Cannot delete a submitted Stock Consumption. Cancel it first."))
		if self.stock_entry and frappe.db.get_value("Stock Entry", self.stock_entry, "docstatus") == 1:
			frappe.throw(
				_("Cannot delete Stock Consumption {0}. Its Stock Entry {1} is still submitted.").format(
					frappe.bold(self.name), frappe.bold(self.stock_entry)
				)
			)

	# ------------------------------------------------------------------
	# Validation
	# ------------------------------------------------------------------

	def _block_amend(self):
		if self.amended_from:
			frappe.throw(
				_(
					"Amending a Stock Consumption is not permitted. "
					"Cancel the original and create a new Stock Consumption instead."
				)
			)

	def _validate_common(self):
		if self.docstatus == 0 and not self.stock_entry and not self.stock_entry_status:
			self.stock_entry_status = "Not Created"
		if not self.company:
			frappe.throw(_("Company is required."))
		if not self.posting_date:
			self.posting_date = today()
		if not self.source_warehouse:
			frappe.throw(_("Source Warehouse is required."))

		warehouse = frappe.db.get_value(
			"Warehouse",
			self.source_warehouse,
			["company", "is_group", "disabled"],
			as_dict=True,
		)
		if not warehouse:
			frappe.throw(_("Source Warehouse {0} does not exist.").format(frappe.bold(self.source_warehouse)))
		if warehouse.company != self.company:
			frappe.throw(
				_("Source Warehouse {0} does not belong to company {1}.").format(
					frappe.bold(self.source_warehouse), frappe.bold(self.company)
				)
			)
		if warehouse.is_group or warehouse.disabled:
			frappe.throw(
				_("Source Warehouse {0} must be an enabled ledger warehouse.").format(
					frappe.bold(self.source_warehouse)
				)
			)

	def _validate_issue(self):
		reason = get_reason_for_entry(self.transaction_type, self.consumption_reason)
		account_row = get_company_account_row(self, reason)
		validate_company_account(self.company, account_row.expense_account, account_row.cost_center)

		if reason.require_customer or self.transaction_type == "Free Trial Issue":
			if not self.customer:
				frappe.throw(_("Customer is required for {0}.").format(self.transaction_type))
		if reason.require_analyzer and not self.analyzer:
			frappe.throw(_("Analyzer is required for reason {0}.").format(frappe.bold(reason.name)))
		if self.analyzer_type and self.analyzer_type not in ANALYZER_TYPES:
			frappe.throw(_("Analyzer Type must be one of: {0}.").format(", ".join(ANALYZER_TYPES)))
		if bool(self.analyzer_type) != bool(self.analyzer):
			frappe.throw(_("Set both Analyzer Type and Analyzer, or clear both."))
		validate_technician_requirement(self.transaction_type, self.analyzer, self.technician)

		if self.transaction_type == "Free Trial Issue":
			if not self.trial_outcome:
				self.trial_outcome = "Pending"
			self._validate_converted_sales_order()
		else:
			self.trial_outcome = None
			self.converted_sales_order = None

		if self.transaction_type == "Opened Pack Write-off":
			opened_warehouse = get_opened_packs_warehouse(self.company)
			if not opened_warehouse:
				frappe.throw(
					_("Create an opened-packs warehouse for company {0} first.").format(
						frappe.bold(self.company)
					)
				)
			if self.source_warehouse != opened_warehouse:
				frappe.throw(
					_("Opened Pack Write-off must issue from {0}.").format(frappe.bold(opened_warehouse))
				)

		if is_not_for_sale(self.source_warehouse) and not is_opened_packs_warehouse(self.source_warehouse):
			frappe.throw(
				_("Source Warehouse {0} is marked Not For Sale.").format(frappe.bold(self.source_warehouse))
			)
		if not self.get("items"):
			frappe.throw(_("Add at least one item row."))

		batch_requests = defaultdict(float)
		for row in self.items:
			self._validate_issue_row(row, batch_requests)

	def _validate_issue_row(self, row, batch_requests):
		if not row.item_code:
			frappe.throw(_("Item is required on row {0}.").format(row.idx))
		item = frappe.get_cached_value(
			"Item",
			row.item_code,
			["stock_uom", "has_batch_no", "has_serial_no", "is_stock_item", "item_name", "description"],
			as_dict=True,
		)
		if not item or not item.is_stock_item:
			frappe.throw(_("Item {0} must be a stock item.").format(frappe.bold(row.item_code)))
		row.description = clean_item_description(item.description, item.item_name, row.item_code)
		if item.has_serial_no:
			frappe.throw(_("Serialized items are not supported on Stock Consumption."))
		if flt(row.qty) <= 0:
			frappe.throw(_("Row {0}: Quantity must be greater than zero.").format(row.idx))

		if not row.uom:
			row.uom = (
				get_default_opened_uom(row.item_code)
				if is_opened_packs_warehouse(self.source_warehouse)
				else item.stock_uom
			)
		validate_uom_qty_for_stock(row.item_code, row.uom, row.qty)
		row.warehouse = self.source_warehouse
		stock_qty = flt(row.qty) * get_conversion_factor(row.item_code, row.uom)

		if item.has_batch_no:
			if not row.batch_no:
				frappe.throw(
					_("Row {0}: Batch is required for Item {1}.").format(row.idx, frappe.bold(row.item_code))
				)
			batch = frappe.get_cached_value(
				"Batch", row.batch_no, ["item", "expiry_date", "disabled"], as_dict=True
			)
			if not batch:
				frappe.throw(_("Batch {0} does not exist.").format(frappe.bold(row.batch_no)))
			if batch.item != row.item_code:
				frappe.throw(
					_("Batch {0} does not belong to Item {1}.").format(
						frappe.bold(row.batch_no), frappe.bold(row.item_code)
					)
				)
			if batch.disabled:
				frappe.throw(_("Batch {0} is disabled.").format(frappe.bold(row.batch_no)))
			if self.transaction_type in ("Internal Consumption", "Free Trial Issue"):
				validate_batch_not_expired(row.batch_no, row.item_code, self.posting_date)
			batch_requests[(row.item_code, row.batch_no)] += stock_qty
			available = get_batch_available_qty(row.item_code, row.batch_no, self.source_warehouse)
			if available + 1e-6 < batch_requests[(row.item_code, row.batch_no)]:
				frappe.throw(
					_(
						"Insufficient stock for Item {0}, Batch {1} in {2}. Available: {3}, Requested: {4}."
					).format(
						frappe.bold(row.item_code),
						frappe.bold(row.batch_no),
						frappe.bold(self.source_warehouse),
						available,
						batch_requests[(row.item_code, row.batch_no)],
					)
				)
		else:
			if row.batch_no:
				frappe.throw(
					_("Row {0}: Item {1} is not batch tracked.").format(row.idx, frappe.bold(row.item_code))
				)
			available = flt(
				frappe.db.get_value(
					"Bin",
					{"item_code": row.item_code, "warehouse": self.source_warehouse},
					"actual_qty",
				)
			)
			if available + 1e-6 < stock_qty:
				frappe.throw(
					_("Insufficient stock for Item {0} in {1}. Available: {2}, Requested: {3}.").format(
						frappe.bold(row.item_code),
						frappe.bold(self.source_warehouse),
						available,
						stock_qty,
					)
				)

	def _validate_converted_sales_order(self):
		if not self.converted_sales_order:
			return
		sales_order = frappe.db.get_value(
			"Sales Order",
			self.converted_sales_order,
			["customer", "docstatus"],
			as_dict=True,
		)
		if not sales_order:
			frappe.throw(
				_("Converted Sales Order {0} does not exist.").format(frappe.bold(self.converted_sales_order))
			)
		if sales_order.customer != self.customer:
			frappe.throw(
				_("Converted Sales Order {0} does not belong to Customer {1}.").format(
					frappe.bold(self.converted_sales_order), frappe.bold(self.customer)
				)
			)
		if sales_order.docstatus != 1:
			frappe.throw(
				_("Converted Sales Order {0} must be submitted.").format(
					frappe.bold(self.converted_sales_order)
				)
			)

	def _validate_open_pack(self):
		if not self.sealed_item:
			frappe.throw(_("Sealed Item is required for Open Pack."))
		if not self.sealed_batch:
			frappe.throw(_("Sealed Batch is required for Open Pack."))
		if is_opened_packs_warehouse(self.source_warehouse):
			frappe.throw(_("Open Pack source warehouse cannot be the opened-packs warehouse."))
		if is_not_for_sale(self.source_warehouse):
			frappe.throw(
				_("Open Pack source warehouse {0} is marked Not For Sale.").format(
					frappe.bold(self.source_warehouse)
				)
			)

		item = frappe.get_cached_value(
			"Item",
			self.sealed_item,
			["stock_uom", "has_batch_no", "has_serial_no", "is_stock_item"],
			as_dict=True,
		)
		if not item or not item.is_stock_item:
			frappe.throw(_("Sealed Item {0} must be a stock item.").format(frappe.bold(self.sealed_item)))
		if item.has_serial_no:
			frappe.throw(_("Serialized items are not supported by Open Pack."))
		if not item.has_batch_no:
			frappe.throw(_("Sealed Item {0} must be batch tracked.").format(frappe.bold(self.sealed_item)))

		batch = frappe.get_cached_value(
			"Batch", self.sealed_batch, ["item", "expiry_date", "disabled"], as_dict=True
		)
		if not batch:
			frappe.throw(_("Sealed Batch {0} does not exist.").format(frappe.bold(self.sealed_batch)))
		if batch.item != self.sealed_item:
			frappe.throw(
				_("Batch {0} does not belong to Item {1}.").format(
					frappe.bold(self.sealed_batch), frappe.bold(self.sealed_item)
				)
			)
		if batch.disabled:
			frappe.throw(_("Batch {0} is disabled.").format(frappe.bold(self.sealed_batch)))
		validate_batch_not_expired(self.sealed_batch, self.sealed_item, self.posting_date)

		self.sealed_uom = self.sealed_uom or get_sealed_uom(self.sealed_item)
		openable_uoms = get_openable_uoms(self.sealed_item)
		if self.sealed_uom not in openable_uoms:
			frappe.throw(
				_("Sealed UOM {0} is not configured on Item {1}.").format(
					frappe.bold(self.sealed_uom), frappe.bold(self.sealed_item)
				)
			)
		if not self.opened_uom:
			self.opened_uom = get_default_opened_uom(self.sealed_item, self.sealed_uom)
		if self.opened_uom not in openable_uoms:
			frappe.throw(
				_("Opened UOM {0} is not configured on Item {1}.").format(
					frappe.bold(self.opened_uom), frappe.bold(self.sealed_item)
				)
			)
		if self.opened_uom == self.sealed_uom:
			frappe.throw(
				_(
					"Opened UOM must differ from Sealed UOM {0}. Add the sub-unit UOM to "
					"UOM Conversion Details on Item {1}."
				).format(frappe.bold(self.sealed_uom), frappe.bold(self.sealed_item))
			)

		sealed_factor = get_conversion_factor(self.sealed_item, self.sealed_uom)
		opened_factor = get_conversion_factor(self.sealed_item, self.opened_uom)
		if opened_factor >= sealed_factor:
			frappe.throw(
				_(
					"Opened UOM {0} must be a sub-unit of Sealed UOM {1} in "
					"UOM Conversion Details on Item {2}."
				).format(
					frappe.bold(self.opened_uom),
					frappe.bold(self.sealed_uom),
					frappe.bold(self.sealed_item),
				)
			)
		expected_qty = get_units_per_pack(self.sealed_item, self.sealed_uom, self.opened_uom)
		if not flt(self.opened_quantity):
			self.opened_quantity = expected_qty
		elif abs(flt(self.opened_quantity) - expected_qty) > 1e-6:
			frappe.throw(
				_(
					"Opened Quantity must be {0}. One {1} converts to {2} {3} from "
					"UOM Conversion Details on Item {4}."
				).format(
					flt(expected_qty, 6),
					self.sealed_uom,
					flt(expected_qty, 6),
					self.opened_uom,
					frappe.bold(self.sealed_item),
				)
			)
		self.opened_quantity = expected_qty
		if flt(self.opened_quantity) <= 0:
			frappe.throw(_("Opened Quantity must be greater than zero."))

		validate_uom_qty_for_stock(self.sealed_item, self.sealed_uom, 1)
		validate_uom_qty_for_stock(self.sealed_item, self.opened_uom, self.opened_quantity)

		opened_warehouse = get_opened_packs_warehouse(self.company)
		if not opened_warehouse:
			frappe.throw(
				_("Create an opened-packs warehouse for company {0} first.").format(frappe.bold(self.company))
			)
		self.opened_warehouse = opened_warehouse

		source_stock_qty = get_conversion_factor(self.sealed_item, self.sealed_uom)
		available = get_batch_available_qty(self.sealed_item, self.sealed_batch, self.source_warehouse)
		if available + 1e-6 < source_stock_qty:
			frappe.throw(
				_(
					"Insufficient stock for Item {0}, Batch {1} in {2}. Available: {3}, Requested: {4}."
				).format(
					frappe.bold(self.sealed_item),
					frappe.bold(self.sealed_batch),
					frappe.bold(self.source_warehouse),
					available,
					source_stock_qty,
				)
			)

	# ------------------------------------------------------------------
	# Submit and sync
	# ------------------------------------------------------------------

	def _build_stock_entry(self):
		data = {
			"doctype": "Stock Entry",
			"stock_entry_type": self.transaction_type,
			"company": self.company,
			"posting_date": self.posting_date,
			"custom_stock_consumption": self.name,
		}
		if self.transaction_type == "Open Pack":
			data["items"] = [
				{
					"item_code": self.sealed_item,
					"qty": 1,
					"uom": self.sealed_uom,
					"s_warehouse": self.source_warehouse,
					"batch_no": self.sealed_batch,
					"use_serial_batch_fields": 1,
					"conversion_factor": get_conversion_factor(self.sealed_item, self.sealed_uom),
				},
				{
					"item_code": self.sealed_item,
					"qty": flt(self.opened_quantity),
					"uom": self.opened_uom,
					"t_warehouse": self.opened_warehouse,
					"conversion_factor": get_conversion_factor(self.sealed_item, self.opened_uom),
				},
			]
		else:
			data.update(
				{
					"custom_consumption_reason": self.consumption_reason,
					"custom_customer": self.customer,
					"custom_analyzer_type": self.analyzer_type,
					"custom_analyzer": self.analyzer,
					"custom_technician": self.technician,
					"custom_trial_outcome": self.trial_outcome,
					"custom_converted_sales_order": self.converted_sales_order,
				}
			)
			items = []
			for row in self.items:
				row_data = {
					"item_code": row.item_code,
					"qty": flt(row.qty),
					"uom": row.uom,
					"s_warehouse": self.source_warehouse,
					"conversion_factor": get_conversion_factor(row.item_code, row.uom),
				}
				if row.batch_no:
					row_data.update({"batch_no": row.batch_no, "use_serial_batch_fields": 1})
				items.append(row_data)
			data["items"] = items
		return frappe.get_doc(data)

	def _sync_result(self, se):
		se.reload()
		updates = {
			"stock_entry": se.name,
			"stock_entry_date": se.posting_date,
			"stock_entry_status": "Submitted",
		}
		if self.transaction_type == "Open Pack":
			output_row = se.items[1] if len(se.items) > 1 else None
			updates.update(
				{
					"opened_batch": output_row.batch_no if output_row else None,
					"total_qty": flt(self.opened_quantity),
					"total_value": flt(output_row.amount) if output_row else 0.0,
				}
			)
		else:
			total_qty = 0.0
			total_value = 0.0
			for row, se_row in zip(self.items, se.items, strict=False):
				frappe.db.set_value(
					"Stock Consumption Item",
					row.name,
					{
						"valuation_rate": flt(se_row.valuation_rate),
						"stock_qty": flt(se_row.transfer_qty),
						"amount": flt(se_row.amount),
					},
					update_modified=False,
				)
				row.valuation_rate = flt(se_row.valuation_rate)
				row.stock_qty = flt(se_row.transfer_qty)
				row.amount = flt(se_row.amount)
				total_qty += flt(row.qty)
				total_value += flt(se_row.amount)
			updates.update({"total_qty": flt(total_qty), "total_value": flt(total_value)})

		frappe.db.set_value("Stock Consumption", self.name, updates, update_modified=False)
		for key, value in updates.items():
			self.set(key, value)

	def _cancel_stock_entry(self):
		status = "Cancelled"
		if self.stock_entry:
			se_docstatus = frappe.db.get_value("Stock Entry", self.stock_entry, "docstatus")
			if se_docstatus == 1:
				se = frappe.get_doc("Stock Entry", self.stock_entry)
				se.flags.ignore_permissions = True
				frappe.flags.allow_cancel_stock_consumption_entry = True
				try:
					se.cancel()
				finally:
					frappe.flags.allow_cancel_stock_consumption_entry = False
		frappe.db.set_value(
			"Stock Consumption", self.name, {"stock_entry_status": status}, update_modified=False
		)
		self.stock_entry_status = status


# ----------------------------------------------------------------------
# Form helpers
# ----------------------------------------------------------------------


def _require_stock_form_access(warehouse=None, item_code=None):
	frappe.has_permission("Stock Consumption", "read", throw=True)
	if warehouse:
		frappe.has_permission("Warehouse", "read", doc=warehouse, throw=True)
	if item_code:
		frappe.has_permission("Item", "read", doc=item_code, throw=True)


@frappe.whitelist()
def get_item_uom_details_for_form(item_code, opened_uom=None, sealed_uom=None):
	if not isinstance(item_code, str) or not item_code:
		return {}
	_require_stock_form_access(item_code=item_code)
	return get_item_uom_details(item_code, opened_uom, sealed_uom)


@frappe.whitelist()
def get_item_uom_choices(item_code):
	if not isinstance(item_code, str) or not item_code:
		return []
	_require_stock_form_access(item_code=item_code)
	return get_openable_uoms(item_code)


@frappe.whitelist()
def get_consumption_defaults(item_code, warehouse):
	if not isinstance(item_code, str) or not isinstance(warehouse, str):
		return {}
	if not item_code or not warehouse:
		return {}
	_require_stock_form_access(warehouse=warehouse, item_code=item_code)
	is_opened = is_opened_packs_warehouse(warehouse)
	default_uom = (
		get_default_opened_uom(item_code)
		if is_opened
		else frappe.get_cached_value("Item", item_code, "stock_uom")
	)
	return {
		"default_uom": default_uom,
		"is_opened_warehouse": is_opened,
		"description": get_item_description(item_code),
	}


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_batches_with_stock(doctype, txt, searchfield, start, page_len, filters):
	if isinstance(filters, str):
		filters = json.loads(filters or "{}")
	if not isinstance(filters, dict):
		return []
	item_code = filters.get("item_code")
	warehouse = filters.get("warehouse")
	if not isinstance(item_code, str) or not isinstance(warehouse, str):
		return []
	if not item_code or not warehouse or not frappe.db.exists("Warehouse", warehouse):
		return []
	_require_stock_form_access(warehouse=warehouse, item_code=item_code)

	from erpnext.stock.doctype.serial_and_batch_bundle.serial_and_batch_bundle import (
		get_auto_batch_nos,
	)

	rows = get_auto_batch_nos(
		frappe._dict(
			{
				"item_code": item_code,
				"warehouse": warehouse,
				"posting_datetime": now_datetime(),
				"based_on": "Expiry",
			}
		)
	)
	results = []
	needle = (txt or "").lower()
	for row in rows:
		if flt(row.get("qty")) <= 0:
			continue
		if needle and needle not in (row.get("batch_no") or "").lower():
			continue
		results.append((row.get("batch_no"), row.get("expiry_date") or "", flt(row.get("qty"))))
	results.sort(key=lambda item: (item[1] == "", item[1], item[0]))
	return results[start : start + page_len]


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_items_with_stock(doctype, txt, searchfield, start, page_len, filters):
	if isinstance(filters, str):
		filters = json.loads(filters or "{}")
	if not isinstance(filters, dict):
		return []
	warehouse = filters.get("warehouse")
	if not isinstance(warehouse, str) or not warehouse or not frappe.db.exists("Warehouse", warehouse):
		return []
	_require_stock_form_access(warehouse=warehouse)
	frappe.has_permission("Item", "read", throw=True)

	rows = frappe.db.sql(
		"""
		select item.name, item.item_name, item.description, item.stock_uom, bin.actual_qty
		from `tabItem` item
		inner join `tabBin` bin
			on bin.item_code = item.name and bin.warehouse = %(warehouse)s
		where item.disabled = 0
			and item.is_stock_item = 1
			and bin.actual_qty > 0
			and (
				item.name like %(txt)s
				or item.item_name like %(txt)s
				or item.description like %(txt)s
			)
		order by if(locate(%(raw_txt)s, item.name), locate(%(raw_txt)s, item.name), 99999),
			item.name
		limit %(start)s, %(page_len)s
		""",
		{
			"warehouse": warehouse,
			"txt": f"%{txt}%",
			"raw_txt": txt,
			"start": start,
			"page_len": page_len,
		},
		as_dict=True,
	)
	item_names = [row.name for row in rows]
	if not item_names:
		return []
	allowed_items = set(
		frappe.get_list(
			"Item",
			filters={"name": ("in", item_names)},
			pluck="name",
			limit=0,
		)
	)
	results = []
	for row in rows:
		if row.name not in allowed_items:
			continue
		description = clean_item_description(row.description, row.item_name, row.name)
		available = _("Available: {0} {1}").format(f"{flt(row.actual_qty, 2):g}", row.stock_uom or "")
		results.append((row.name, description, available))
	return results
