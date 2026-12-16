# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, getdate, today

from nbs_customization.stock.setup import ensure_stock_consumption_setup
from nbs_customization.stock.utils import get_opened_packs_warehouse
from nbs_customization.tests.placement_fixtures import (
	COMPANY,
	WAREHOUSE,
	make_customer,
)

SEALED_UOM = "Box"
OPENED_UOM = "Nos"


class TestOpenedPacks(IntegrationTestCase):
	def setUp(self):
		ensure_stock_consumption_setup()
		self.opened_warehouse = get_opened_packs_warehouse(COMPANY)
		self.assertIsNotNone(self.opened_warehouse)

	def test_open_pack_creates_linked_batch_and_cost(self):
		sealed, opened = self._make_opened_pair("_TST-OP1")
		sealed_expiry = add_days(today(), 60)
		batch_no = self._make_batch(sealed, "SEALED-OP1", sealed_expiry)
		self._receive_sealed(sealed, batch_no, qty=1, rate=250)

		se = self._open_pack(sealed, opened, batch_no, qty=25)
		output_row = se.items[1]
		opened_batch = output_row.batch_no
		self.assertTrue(opened_batch)
		self.assertEqual(opened_batch, f"{batch_no}-01")

		batch = frappe.get_doc("Batch", opened_batch)
		self.assertEqual(batch.parent_batch, batch_no)
		self.assertEqual(batch.item, opened)
		self.assertEqual(getdate(batch.expiry_date), getdate(add_days(today(), 10)))

		sle = frappe.get_all(
			"Stock Ledger Entry",
			filters={
				"item_code": opened,
				"warehouse": self.opened_warehouse,
				"is_cancelled": 0,
			},
			fields=["incoming_rate", "actual_qty"],
			order_by="creation asc",
			limit=1,
		)
		self.assertEqual(len(sle), 1)
		self.assertEqual(flt(sle[0].incoming_rate), 10.0)
		self.assertEqual(flt(sle[0].actual_qty), 25.0)

	def test_opened_batch_consumption_and_remaining_qty(self):
		sealed, opened = self._make_opened_pair("_TST-OP2")
		sealed_batch = self._make_batch(sealed, "SEALED-OP2", add_days(today(), 60))
		self._receive_sealed(sealed, sealed_batch, qty=1, rate=250)
		se = self._open_pack(sealed, opened, sealed_batch, qty=25)
		opened_batch = se.items[1].batch_no

		self._issue("Internal Consumption", "Testing and QC", opened, 5, opened_batch)
		self._issue("Internal Consumption", "Testing and QC", opened, 5, opened_batch)
		self.assertEqual(self._batch_remaining(opened_batch), 15.0)

		with self.assertRaises(frappe.ValidationError):
			self._issue("Internal Consumption", "Testing and QC", opened, 16, opened_batch)

	def test_expired_opened_batch_blocks_issue_but_allows_write_off(self):
		sealed, opened = self._make_opened_pair("_TST-OP3")
		sealed_batch = self._make_batch(sealed, "SEALED-OP3", add_days(today(), 60))
		self._receive_sealed(sealed, sealed_batch, qty=1, rate=250)
		se = self._open_pack(sealed, opened, sealed_batch, qty=25)
		opened_batch = se.items[1].batch_no
		frappe.db.set_value("Batch", opened_batch, "expiry_date", add_days(today(), -1))

		with self.assertRaises(frappe.ValidationError):
			self._issue("Internal Consumption", "Testing and QC", opened, 1, opened_batch)

		customer = make_customer("_TST-OP3")
		with self.assertRaises(frappe.ValidationError):
			self._issue(
				"Free Trial Issue",
				"Customer trial",
				opened,
				1,
				opened_batch,
				custom_customer=customer.name,
			)

		write_off = self._issue("Opened Pack Write-off", "Residue write-off", opened, 1, opened_batch)
		self.assertEqual(write_off.docstatus, 1)

	def test_expired_sealed_batch_refuses_open_pack(self):
		sealed, opened = self._make_opened_pair("_TST-OP4")
		batch_no = self._make_batch(sealed, "SEALED-OP4", add_days(today(), 60))
		self._receive_sealed(sealed, batch_no, qty=1, rate=250)
		frappe.db.set_value("Batch", batch_no, "expiry_date", add_days(today(), -1))

		with self.assertRaises(frappe.ValidationError):
			self._open_pack(sealed, opened, batch_no, qty=25)

	def test_not_for_sale_warehouse_guards_sales_and_transfers(self):
		sealed, opened = self._make_opened_pair("_TST-OP5")
		self._make_batch(sealed, "SEALED-OP5", add_days(today(), 60))
		sealed_batch = "SEALED-OP5"
		self._receive_sealed(sealed, sealed_batch, qty=1, rate=250)
		se = self._open_pack(sealed, opened, sealed_batch, qty=25)
		opened_batch = se.items[1].batch_no

		customer = make_customer("_TST-OP5")

		dn = frappe.get_doc(
			{
				"doctype": "Delivery Note",
				"company": COMPANY,
				"customer": customer.name,
				"posting_date": today(),
				"items": [
					{
						"item_code": sealed,
						"qty": 1,
						"rate": 100,
						"warehouse": self.opened_warehouse,
					}
				],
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
				"items": [
					{
						"item_code": sealed,
						"qty": 1,
						"rate": 100,
						"warehouse": self.opened_warehouse,
					}
				],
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
						"item_code": opened,
						"qty": 1,
						"transfer_qty": 1,
						"uom": OPENED_UOM,
						"s_warehouse": self.opened_warehouse,
						"t_warehouse": WAREHOUSE,
						"use_serial_batch_fields": 1,
						"batch_no": opened_batch,
					}
				],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			transfer.insert()

		simple_item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": "_TST-OP5-SIMPLE",
				"item_group": "Products",
				"is_stock_item": 1,
				"stock_uom": OPENED_UOM,
			}
		).insert()

		receipt = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"company": COMPANY,
				"t_warehouse": self.opened_warehouse,
				"items": [
					{
						"item_code": simple_item.name,
						"qty": 1,
						"transfer_qty": 1,
						"uom": OPENED_UOM,
					}
				],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			receipt.insert()

	def test_cancel_open_pack_reverses_stock_and_next_batch_uses_next_suffix(self):
		sealed, opened = self._make_opened_pair("_TST-OP7")
		sealed_batch = self._make_batch(sealed, "SEALED-OP7", add_days(today(), 60))
		self._receive_sealed(sealed, sealed_batch, qty=1, rate=250)

		first = self._open_pack(sealed, opened, sealed_batch, qty=25)
		first_batch = first.items[1].batch_no
		first.cancel()

		remaining = frappe.db.sql(
			"""
			select coalesce(sum(sle.actual_qty), 0)
			from `tabStock Ledger Entry` sle
			where sle.item_code = %s and sle.warehouse = %s
				and ifnull(sle.is_cancelled, 0) = 0
			""",
			(opened, self.opened_warehouse),
		)[0][0]
		self.assertEqual(flt(remaining), 0.0)
		self.assertEqual(flt(self._batch_remaining(first_batch)), 0.0)

		second = self._open_pack(sealed, opened, sealed_batch, qty=25)
		self.assertEqual(second.items[1].batch_no, f"{sealed_batch}-02")

	def test_opened_item_setup_validation(self):
		bad_sales = self._make_item("_TST-OP6-SALES", stock_uom=OPENED_UOM, has_batch_no=1, is_sales_item=1)
		with self.assertRaises(frappe.ValidationError):
			self._make_item(
				"_TST-OP6-SEALED-A",
				stock_uom=SEALED_UOM,
				custom_opened_item=bad_sales.name,
			)

		bad_batch = self._make_item("_TST-OP6-NOBATCH", stock_uom=OPENED_UOM, has_batch_no=0, is_sales_item=0)
		with self.assertRaises(frappe.ValidationError):
			self._make_item(
				"_TST-OP6-SEALED-B",
				stock_uom=SEALED_UOM,
				custom_opened_item=bad_batch.name,
			)

		bad_uom = self._make_item("_TST-OP6-SAMEUOM", stock_uom=SEALED_UOM, has_batch_no=1, is_sales_item=0)
		with self.assertRaises(frappe.ValidationError):
			self._make_item(
				"_TST-OP6-SEALED-C",
				stock_uom=SEALED_UOM,
				custom_opened_item=bad_uom.name,
			)

		_sealed, opened = self._make_opened_pair("_TST-OP6")
		opened_doc = frappe.get_doc("Item", opened)
		opened_doc.is_sales_item = 1
		with self.assertRaises(frappe.ValidationError):
			opened_doc.save()

	# ------------------------------------------------------------------
	# Helpers
	# ------------------------------------------------------------------

	def _make_item(self, item_code, **kwargs):
		data = {
			"doctype": "Item",
			"item_code": item_code,
			"item_group": "Products",
			"is_stock_item": 1,
			"stock_uom": OPENED_UOM,
		}
		data.update(kwargs)
		return frappe.get_doc(data).insert()

	def _make_opened_pair(self, prefix):
		opened = self._make_item(
			f"{prefix}-OPENED",
			stock_uom=OPENED_UOM,
			has_batch_no=1,
			create_new_batch=1,
			is_sales_item=0,
		)
		sealed = self._make_item(
			f"{prefix}-SEALED",
			stock_uom=SEALED_UOM,
			has_batch_no=1,
			has_expiry_date=1,
			is_sales_item=1,
			custom_opened_item=opened.name,
			custom_units_per_pack=25,
			custom_in_use_days=10,
			item_defaults=[{"company": COMPANY, "default_warehouse": WAREHOUSE}],
		)
		return sealed.name, opened.name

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
						"transfer_qty": qty,
						"uom": SEALED_UOM,
						"basic_rate": rate,
						"use_serial_batch_fields": 1,
						"batch_no": batch_no,
					}
				],
			}
		).insert()
		se.submit()
		return se

	def _open_pack(self, sealed_item, opened_item, sealed_batch, qty=25):
		se = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Open Pack",
				"company": COMPANY,
				"items": [
					{
						"item_code": sealed_item,
						"qty": 1,
						"transfer_qty": 1,
						"uom": SEALED_UOM,
						"s_warehouse": WAREHOUSE,
						"use_serial_batch_fields": 1,
						"batch_no": sealed_batch,
					},
					{
						"item_code": opened_item,
						"qty": qty,
						"transfer_qty": qty,
						"uom": OPENED_UOM,
						"t_warehouse": self.opened_warehouse,
					},
				],
			}
		).insert()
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
		from_warehouse=None,
		custom_customer=None,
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
					"transfer_qty": qty,
					"uom": OPENED_UOM,
					"s_warehouse": from_warehouse or self.opened_warehouse,
					"use_serial_batch_fields": 1,
					"batch_no": batch_no,
				}
			],
		}
		if custom_customer:
			data["custom_customer"] = custom_customer
		se = frappe.get_doc(data).insert()
		se.submit()
		return se

	def _batch_remaining(self, batch_no):
		value = frappe.db.sql(
			"""
			select sum(sbe.qty)
			from `tabSerial and Batch Entry` sbe
			inner join `tabSerial and Batch Bundle` sbb on sbb.name = sbe.parent
			where sbe.batch_no = %s and sbb.docstatus = 1 and ifnull(sbb.is_cancelled, 0) = 0
			""",
			batch_no,
		)
		return flt(value[0][0]) if value and value[0] else 0.0
