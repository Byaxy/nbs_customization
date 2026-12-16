# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import getdate, strip_html, today


def get_row_batches(row):
	batches = set()
	bundle = row.get("serial_and_batch_bundle")
	if bundle:
		for batch_no in frappe.get_all(
			"Serial and Batch Entry",
			filters={"parent": bundle, "batch_no": ("is", "set")},
			pluck="batch_no",
		):
			if batch_no:
				batches.add(batch_no)
	if row.get("batch_no"):
		batches.add(row.get("batch_no"))
	return batches


def validate_batch_not_expired(batch_no, item_code, posting_date):
	expiry_date = frappe.db.get_value("Batch", batch_no, "expiry_date")
	if not expiry_date:
		return
	if getdate(posting_date or today()) > getdate(expiry_date):
		frappe.throw(
			_("Batch {0} of Item {1} has expired.").format(frappe.bold(batch_no), frappe.bold(item_code))
		)


def get_opened_packs_warehouse(company):
	return frappe.db.get_value(
		"Warehouse",
		{"company": company, "custom_is_opened_packs_warehouse": 1, "is_group": 0},
		"name",
		order_by="name asc",
	)


def is_not_for_sale(warehouse):
	return bool(warehouse and frappe.db.get_value("Warehouse", warehouse, "custom_not_for_sale"))


def is_opened_packs_warehouse(warehouse):
	return bool(warehouse and frappe.db.get_value("Warehouse", warehouse, "custom_is_opened_packs_warehouse"))


def clean_item_description(description, item_name=None, item_code=None):
	return strip_html(description or item_name or item_code or "").strip()


def get_item_description(item_code, item_name=None):
	if not item_code:
		return ""
	description = frappe.get_cached_value("Item", item_code, "description")
	return clean_item_description(description, item_name, item_code)
