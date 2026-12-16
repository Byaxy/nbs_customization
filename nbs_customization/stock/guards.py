# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe import _

from nbs_customization.stock.utils import (
	get_row_batches,
	is_not_for_sale,
	is_opened_packs_warehouse,
	validate_batch_not_expired,
)

ISSUE_TYPES = (
	"Internal Consumption",
	"Free Trial Issue",
	"Opened Pack Write-off",
)
EXPIRY_CHECK_TYPES = ("Internal Consumption", "Free Trial Issue")


def validate_sales_document(doc, method=None):
	for field in ("set_warehouse", "set_target_warehouse"):
		_check_not_for_sale(doc.get(field), doc)

	rows = doc.get("items") or doc.get("locations") or []
	for row in rows:
		_check_not_for_sale(row.get("warehouse"), doc, row.get("idx"))
		_check_not_for_sale(row.get("target_warehouse"), doc, row.get("idx"))


def validate_stock_entry(doc, method=None):
	if doc.get("stock_entry_type") in EXPIRY_CHECK_TYPES:
		for row in doc.get("items") or []:
			for batch_no in get_row_batches(row):
				validate_batch_not_expired(batch_no, row.item_code, doc.posting_date)

	for row in doc.get("items") or []:
		if is_not_for_sale(row.get("s_warehouse")) and doc.get("stock_entry_type") not in ISSUE_TYPES:
			frappe.throw(
				_("Warehouse {0} is Not For Sale. Use a consumption Stock Entry Type.").format(
					frappe.bold(row.s_warehouse)
				)
			)
		if is_opened_packs_warehouse(row.get("t_warehouse")) and doc.get("stock_entry_type") != "Open Pack":
			frappe.throw(
				_("Only Open Pack can move stock into opened-packs warehouse {0}.").format(
					frappe.bold(row.t_warehouse)
				)
			)


def validate_warehouse(doc, method=None):
	if not doc.get("custom_is_opened_packs_warehouse"):
		return

	doc.custom_not_for_sale = 1
	other = frappe.db.get_value(
		"Warehouse",
		{
			"company": doc.company,
			"custom_is_opened_packs_warehouse": 1,
			"name": ("!=", doc.name),
		},
		"name",
	)
	if other:
		frappe.throw(
			_("Company {0} already has opened-packs warehouse {1}.").format(
				frappe.bold(doc.company), frappe.bold(other)
			)
		)


def _check_not_for_sale(warehouse, doc, idx=None):
	if not is_not_for_sale(warehouse):
		return

	row = _(" at row #{0}").format(idx) if idx else ""
	frappe.throw(
		_("Warehouse {0} is marked Not For Sale and cannot be used in {1}{2}.").format(
			frappe.bold(warehouse), _(doc.doctype), row
		)
	)
