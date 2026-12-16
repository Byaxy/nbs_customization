# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe

from nbs_customization.stock.utils import clean_item_description


def execute():
	item_codes = frappe.get_all("Stock Consumption Item", pluck="item_code", distinct=True)
	item_codes = [code for code in item_codes if code]
	if not item_codes:
		return

	items = frappe.get_all(
		"Item",
		filters={"name": ("in", item_codes)},
		fields=["name", "description", "item_name"],
	)
	descriptions = {
		item.name: clean_item_description(item.description, item.item_name, item.name) for item in items
	}
	for item_code in item_codes:
		description = descriptions.get(item_code) or clean_item_description(None, None, item_code)
		frappe.db.sql(
			"update `tabStock Consumption Item` set description = %s where item_code = %s",
			(description, item_code),
		)
