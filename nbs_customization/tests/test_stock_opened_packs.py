# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, getdate, today

from nbs_customization.stock.setup import ensure_stock_consumption_setup
from nbs_customization.stock.uom import get_conversion_factor
from nbs_customization.stock.utils import get_opened_packs_warehouse
from nbs_customization.tests.placement_fixtures import (
	COMPANY,
	WAREHOUSE,
	make_customer,
)

PACK_UOM = "Box"
SUB_UOM = "Nos"


class TestOpenedPacks(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		ensure_stock_consumption_setup()
		self.opened_warehouse = get_opened_packs_warehouse(COMPANY)
		self.assertIsNotNone(self.opened_warehouse)

	def test_open_pack_creates_child_batch_and_cost_for_same_item(self):
		item = self._make_item("_TST-OP1")
		sealed_batch = self._make_batch(item, "SEALED-OP1", add_days(today(), 60))
		self._receive_sealed(item, sealed_batch, qty=1, rate=250)

		se = self._open_pack(item, sealed_batch, qty=25)
		output_row = se.items[1]
		opened_batch = output_row.batch_no
		self.assertEqual(opened_batch, f"{sealed_batch}-01")
		self.assertEqual(output_row.item_code, item)

		batch = frappe.get_doc("Batch", opened_batch)
		self.assertEqual(batch.parent_batch, sealed_batch)
		self.assertEqual(batch.item, item)
		self.assertEqual(getdate(batch.expiry_date), getdate(add_days(today(), 10)))

		sle = frappe.get_all(
			"Stock Ledger Entry",
			filters={"item_code": item, "warehouse": self.opened_warehouse, "is_cancelled": 0},
			fields=["incoming_rate", "actual_qty"],
			limit=1,
		)
		self.assertEqual(flt(sle[0].incoming_rate), 10.0)
		self.assertEqual(flt(sle[0].actual_qty), 25.0)

	def test_consumption_and_remaining_quantity(self):
		item = self._make_item("_TST-OP2")
		sealed_batch = self._make_batch(item, "SEALED-OP2", add_days(today(), 60))
		self._receive_sealed(item, sealed_batch, qty=1, rate=250)
		se = self._open_pack(item, sealed_batch, qty=25)
		opened_batch = se.items[1].batch_no

		self._issue("Internal Consumption", "Testing and QC", item, 5, opened_batch)
		self._issue("Internal Consumption", "Testing and QC", item, 5, opened_batch)
		self.assertEqual(self._batch_qty(opened_batch), 15.0)
		with self.assertRaises(frappe.ValidationError):
			self._issue("Internal Consumption", "Testing and QC", item, 16, opened_batch)

	def test_expired_opened_batch_blocks_issue_but_allows_write_off(self):
		item = self._make_item("_TST-OP3")
		sealed_batch = self._make_batch(item, "SEALED-OP3", add_days(today(), 60))
		self._receive_sealed(item, sealed_batch, qty=1, rate=250)
		se = self._open_pack(item, sealed_batch, qty=25)
		opened_batch = se.items[1].batch_no
		frappe.db.set_value("Batch", opened_batch, "expiry_date", add_days(today(), -1))

		with self.assertRaises(frappe.ValidationError):
			self._issue("Internal Consumption", "Testing and QC", item, 1, opened_batch)
		customer = make_customer("_TST-OP3")
		with self.assertRaises(frappe.ValidationError):
			self._issue(
				"Free Trial Issue",
				"Customer trial",
				item,
				1,
				opened_batch,
				customer=customer.name,
			)
		write_off = self._issue("Opened Pack Write-off", "Residue write-off", item, 1, opened_batch)
		self.assertEqual(write_off.docstatus, 1)

	def test_expired_sealed_batch_refuses_open_pack(self):
		item = self._make_item("_TST-OP4")
		sealed_batch = self._make_batch(item, "SEALED-OP4", add_days(today(), 60))
		self._receive_sealed(item, sealed_batch, qty=1, rate=250)
		frappe.db.set_value("Batch", sealed_batch, "expiry_date", add_days(today(), -1))
		with self.assertRaises(frappe.ValidationError):
			self._open_pack(item, sealed_batch, qty=25)

	def test_not_for_sale_warehouse_guards(self):
		item = self._make_item("_TST-OP5")
		sealed_batch = self._make_batch(item, "SEALED-OP5", add_days(today(), 60))
		self._receive_sealed(item, sealed_batch, qty=1, rate=250)
		se = self._open_pack(item, sealed_batch, qty=25)
		opened_batch = se.items[1].batch_no
		customer = make_customer("_TST-OP5")

		dn = frappe.get_doc(
			{
				"doctype": "Delivery Note",
				"company": COMPANY,
				"customer": customer.name,
				"posting_date": today(),
				"items": [{"item_code": item, "qty": 1, "rate": 100, "warehouse": self.opened_warehouse}],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			dn.insert()

		si = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": COMPANY,
				"customer": customer.name,
				"posting_date": today(),
				"update_stock": 1,
				"items": [{"item_code": item, "qty": 1, "rate": 100, "warehouse": self.opened_warehouse}],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			si.insert()

		transfer = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Transfer",
				"company": COMPANY,
				"items": [
					{
						"item_code": item,
						"qty": 1,
						"uom": SUB_UOM,
						"s_warehouse": self.opened_warehouse,
						"t_warehouse": WAREHOUSE,
						"batch_no": opened_batch,
						"use_serial_batch_fields": 1,
					}
				],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			transfer.insert()

		receipt = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"company": COMPANY,
				"t_warehouse": self.opened_warehouse,
				"items": [{"item_code": item, "qty": 1, "uom": SUB_UOM}],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			receipt.insert()

	def test_open_pack_requires_same_item_and_safe_cancel_suffix(self):
		item = self._make_item("_TST-OP6")
		other = self._make_item("_TST-OP6B")
		sealed_batch = self._make_batch(item, "SEALED-OP6", add_days(today(), 60))
		other_batch = self._make_batch(other, "SEALED-OP6B", add_days(today(), 60))
		self._receive_sealed(item, sealed_batch, qty=1, rate=250)
		self._receive_sealed(other, other_batch, qty=1, rate=250)

		bad = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Open Pack",
				"company": COMPANY,
				"items": [
					{
						"item_code": item,
						"qty": 1,
						"uom": PACK_UOM,
						"s_warehouse": WAREHOUSE,
						"batch_no": sealed_batch,
						"use_serial_batch_fields": 1,
					},
					{
						"item_code": other,
						"qty": 25,
						"uom": SUB_UOM,
						"t_warehouse": self.opened_warehouse,
					},
				],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			bad.insert()

		first = self._open_pack(item, sealed_batch, qty=25)
		frappe.get_doc("Stock Entry", first.name).cancel()
		self.assertEqual(self._batch_qty(first.items[1].batch_no), 0.0)
		second = self._open_pack(item, sealed_batch, qty=25)
		self.assertEqual(second.items[1].batch_no, f"{sealed_batch}-02")

	def test_open_pack_rejects_multiple_packs_or_non_pack_uom(self):
		item = self._make_item("_TST-OP7")
		sealed_batch = self._make_batch(item, "SEALED-OP7", add_days(today(), 60))
		self._receive_sealed(item, sealed_batch, qty=2, rate=250)

		for source_qty, source_uom, expected in (
			(2, PACK_UOM, "exactly one sealed pack"),
			(1, SUB_UOM, "Pack UOM"),
		):
			se = frappe.get_doc(
				{
					"doctype": "Stock Entry",
					"stock_entry_type": "Open Pack",
					"company": COMPANY,
					"items": [
						{
							"item_code": item,
							"qty": source_qty,
							"uom": source_uom,
							"s_warehouse": WAREHOUSE,
							"batch_no": sealed_batch,
							"use_serial_batch_fields": 1,
						},
						{
							"item_code": item,
							"qty": 25,
							"uom": SUB_UOM,
							"t_warehouse": self.opened_warehouse,
						},
					],
				}
			)
			with self.assertRaises(frappe.ValidationError) as context:
				se.insert(ignore_permissions=True)
			self.assertIn(expected, str(context.exception))

	# ------------------------------------------------------------------
	# Helpers
	# ------------------------------------------------------------------

	def _make_item(self, item_code):
		return (
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": item_code,
					"item_group": "Products",
					"is_stock_item": 1,
					"stock_uom": SUB_UOM,
					"is_sales_item": 1,
					"has_batch_no": 1,
					"has_expiry_date": 1,
					"custom_in_use_days": 10,
					"purchase_uom": PACK_UOM,
					"sales_uom": PACK_UOM,
					"uoms": [
						{"uom": SUB_UOM, "conversion_factor": 1},
						{"uom": PACK_UOM, "conversion_factor": 25},
					],
					"item_defaults": [{"company": COMPANY, "default_warehouse": WAREHOUSE}],
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def _make_batch(self, item, batch_id, expiry_date):
		batch = frappe.get_doc(
			{
				"doctype": "Batch",
				"batch_id": batch_id,
				"item": item,
				"expiry_date": expiry_date,
				"manufacturing_date": add_days(today(), -5),
			}
		)
		batch.flags.ignore_composite_batch_id = True
		batch.insert(ignore_permissions=True)
		return batch.name

	def _receive_sealed(self, item, batch_no, qty=1, rate=250):
		factor = get_conversion_factor(item, PACK_UOM)
		se = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"company": COMPANY,
				"to_warehouse": WAREHOUSE,
				"items": [
					{
						"item_code": item,
						"qty": qty,
						"uom": PACK_UOM,
						"conversion_factor": factor,
						"basic_rate": flt(rate) / factor,
						"batch_no": batch_no,
						"use_serial_batch_fields": 1,
					}
				],
			}
		).insert(ignore_permissions=True)
		se.submit()
		return se

	def _open_pack(self, item, sealed_batch, qty=25):
		se = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Open Pack",
				"company": COMPANY,
				"items": [
					{
						"item_code": item,
						"qty": 1,
						"uom": PACK_UOM,
						"s_warehouse": WAREHOUSE,
						"batch_no": sealed_batch,
						"use_serial_batch_fields": 1,
					},
					{
						"item_code": item,
						"qty": qty,
						"uom": SUB_UOM,
						"t_warehouse": self.opened_warehouse,
					},
				],
			}
		).insert(ignore_permissions=True)
		se.submit()
		se.reload()
		return se

	def _issue(
		self,
		stock_entry_type,
		reason,
		item,
		qty,
		batch_no,
		customer=None,
	):
		data = {
			"doctype": "Stock Entry",
			"stock_entry_type": stock_entry_type,
			"company": COMPANY,
			"custom_consumption_reason": reason,
			"items": [
				{
					"item_code": item,
					"qty": qty,
					"uom": SUB_UOM,
					"s_warehouse": self.opened_warehouse,
					"batch_no": batch_no,
					"use_serial_batch_fields": 1,
				}
			],
		}
		if customer:
			data["custom_customer"] = customer
		se = frappe.get_doc(data).insert(ignore_permissions=True)
		se.submit()
		return se

	def _batch_qty(self, batch_no):
		value = frappe.db.sql(
			"""
			select coalesce(sum(sbe.qty), 0)
			from `tabSerial and Batch Entry` sbe
			inner join `tabSerial and Batch Bundle` sbb on sbb.name = sbe.parent
			where sbe.batch_no = %(batch_no)s and sbb.docstatus = 1
				and ifnull(sbb.is_cancelled, 0) = 0
			""",
			{"batch_no": batch_no},
		)
		return flt(value[0][0]) if value else 0.0
