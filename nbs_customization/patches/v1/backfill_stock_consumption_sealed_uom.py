# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe


def execute():
	if not _has_column("tabStock Consumption", "pack_uom"):
		return
	frappe.db.sql(
		"""
		update `tabStock Consumption`
		set sealed_uom = pack_uom
		where ifnull(pack_uom, '') != ''
			and ifnull(sealed_uom, '') = ''
		"""
	)


def _has_column(table, column):
	return bool(
		frappe.db.sql(
			"""
			select 1
			from information_schema.columns
			where table_schema = database()
				and table_name = %s
				and column_name = %s
			""",
			(table, column),
		)
	)
