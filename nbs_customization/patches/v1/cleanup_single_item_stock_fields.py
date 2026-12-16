# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe


def execute():
	drop_old_role_schema()
	drop_old_item_fields()


def drop_old_role_schema():
	for doctype in ("Stock Consumption Role",):
		if frappe.db.exists("DocType", doctype):
			frappe.delete_doc("DocType", doctype, ignore_permissions=True, force=True)
	frappe.db.sql_ddl("DROP TABLE IF EXISTS `tabStock Consumption Role`")

	reason_doctype = "Stock Consumption Reason"
	if frappe.db.exists("DocType", reason_doctype):
		frappe.db.sql(
			"DELETE FROM `tabDocField` WHERE parent = %s AND fieldname IN ('roles', 'section_break_roles')",
			reason_doctype,
		)


def drop_old_item_fields():
	for name in ("Item-custom_opened_item", "Item-custom_units_per_pack"):
		if frappe.db.exists("Custom Field", name):
			frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)

	for column in ("custom_opened_item", "custom_units_per_pack"):
		exists = frappe.db.sql(
			"SELECT 1 FROM information_schema.COLUMNS "
			"WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'tabItem' AND COLUMN_NAME = %s",
			column,
		)
		if exists:
			frappe.db.sql_ddl(f"ALTER TABLE `tabItem` DROP COLUMN `{column}`")
