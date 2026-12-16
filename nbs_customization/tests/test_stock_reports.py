# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, getdate, today

from nbs_customization.nbs_customization.report.free_issue_register.free_issue_register import (
	execute as execute_register,
)
from nbs_customization.nbs_customization.report.opened_item_summary.opened_item_summary import (
	execute as execute_item_summary,
)
from nbs_customization.nbs_customization.report.opened_pack_balance.opened_pack_balance import (
	execute as execute_pack_balance,
)
from nbs_customization.nbs_customization.report.stock_consumption_summary.stock_consumption_summary import (
	execute as execute_consumption_summary,
)
from nbs_customization.stock.setup import ensure_stock_consumption_setup
from nbs_customization.stock.utils import get_opened_packs_warehouse
from nbs_customization.tests.placement_fixtures import (
	COMPANY,
	WAREHOUSE,
	make_customer,
)

SEALED_UOM = "Box"
OPENED_UOM = "Nos"


class TestStockReports(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		ensure_stock_consumption_setup()
		self.opened_warehouse = get_opened_packs_warehouse(COMPANY)
		self.assertIsNotNone(self.opened_warehouse)

	def test_opened_pack_balance_and_item_summary(self):
		sealed, opened = self._make_opened_pair("_TST-RP1")
		sealed_batch = self._make_batch(sealed, "SEALED-RP1", add_days(today(), 60))
		self._receive_sealed(sealed, sealed_batch, qty=1, rate=250)
		open_entry = self._open_pack(sealed, opened, sealed_batch, qty=25)
		opened_batch = open_entry.items[1].batch_no
		customer = make_customer("_TST-RP1")

		self._issue("Internal Consumption", "Testing and QC", opened, 5, opened_batch)
		self._issue(
			"Free Trial Issue",
			"Customer trial",
			opened,
			5,
			opened_batch,
			custom_customer=customer.name,
		)
		self._issue("Opened Pack Write-off", "Residue write-off", opened, 1, opened_batch)

		_columns, pack_rows = execute_pack_balance({"company": COMPANY})
		pack_row = next(row for row in pack_rows if row.opened_batch == opened_batch)
		self.assertEqual(pack_row.sealed_batch, sealed_batch)
		self.assertEqual(pack_row.sealed_item, sealed)
		self.assertEqual(pack_row.opened_item, opened)
		self.assertEqual(pack_row.units_per_pack, 25.0)
		self.assertEqual(pack_row.quantity_opened, 25.0)
		self.assertEqual(pack_row.quantity_used, 10.0)
		self.assertEqual(pack_row.quantity_written_off, 1.0)
		self.assertEqual(pack_row.quantity_remaining, 14.0)
		self.assertEqual(pack_row.value_remaining, 140.0)
		self.assertEqual(getdate(pack_row.expiry_date), getdate(add_days(today(), 10)))
		self.assertEqual(pack_row.status, "Open")

		_columns, summary_rows = execute_item_summary({"company": COMPANY})
		summary = next(row for row in summary_rows if row.opened_item == opened)
		self.assertEqual(summary.packs_opened, 1)
		self.assertEqual(summary.units_opened, 25.0)
		self.assertEqual(summary.units_used, 10.0)
		self.assertEqual(summary.units_written_off, 1.0)
		self.assertEqual(summary.remaining_units, 14.0)
		self.assertEqual(summary.remaining_value, 140.0)
		self.assertEqual(summary.status, "With Balance")
		self.assertEqual(getdate(summary.last_issue_date), getdate(today()))

		zero_sealed, zero_opened = self._make_opened_pair("_TST-RP1Z")
		_columns, zero_rows = execute_item_summary(
			{"company": COMPANY, "include_zero": 1, "opened_item": zero_opened}
		)
		self.assertEqual(len(zero_rows), 1)
		self.assertEqual(zero_rows[0].sealed_item, zero_sealed)
		self.assertEqual(zero_rows[0].status, "No Activity")

	def test_free_issue_register_summary_filters_and_reconciliation(self):
		sealed, opened = self._make_opened_pair("_TST-RP2")
		sealed_batch = self._make_batch(sealed, "SEALED-RP2", add_days(today(), 60))
		self._receive_sealed(sealed, sealed_batch, qty=1, rate=250)
		open_entry = self._open_pack(sealed, opened, sealed_batch, qty=25)
		opened_batch = open_entry.items[1].batch_no
		customer = make_customer("_TST-RP2")

		internal = self._issue("Internal Consumption", "Testing and QC", opened, 5, opened_batch)
		trial = self._issue(
			"Free Trial Issue",
			"Customer trial",
			opened,
			5,
			opened_batch,
			custom_customer=customer.name,
		)
		write_off = self._issue("Opened Pack Write-off", "Residue write-off", opened, 1, opened_batch)

		_columns, rows, message, _chart, summary = execute_register({"company": COMPANY})
		self.assertEqual(len(rows), 3)
		by_entry = {row["stock_entry"]: row for row in rows}
		self.assertEqual(flt(by_entry[internal.name]["value"]), 50.0)
		self.assertEqual(flt(by_entry[trial.name]["value"]), 50.0)
		self.assertEqual(flt(by_entry[write_off.name]["value"]), 10.0)
		self.assertEqual(by_entry[trial.name]["customer"], customer.name)
		self.assertEqual(by_entry[trial.name]["trial_outcome"], "Pending")
		self.assertEqual(by_entry[trial.name]["batch"], opened_batch)
		self.assertEqual(by_entry[trial.name]["sealed_lot"], sealed_batch)
		self.assertEqual(by_entry[trial.name]["item"], opened)

		summary_map = {row["fieldname"]: row["value"] for row in summary}
		self.assertEqual(summary_map["total_value"], 110.0)
		self.assertEqual(summary_map["gl_balance"], 110.0)
		self.assertEqual(summary_map["difference"], 0.0)
		self.assertEqual(summary_map["pending_trials"], 1)
		self.assertIn("By Reason", message)
		self.assertIn("By Customer", message)

		_columns, customer_rows, _message, _chart, _summary = execute_register(
			{"company": COMPANY, "customer": customer.name}
		)
		self.assertEqual({row["stock_entry"] for row in customer_rows}, {trial.name})

		_columns, outcome_rows, _message, _chart, _summary = execute_register(
			{"company": COMPANY, "trial_outcome": "Pending"}
		)
		self.assertEqual({row["stock_entry"] for row in outcome_rows}, {trial.name})

		_columns, type_rows, _message, _chart, _summary = execute_register(
			{"company": COMPANY, "stock_entry_type": "Internal Consumption"}
		)
		self.assertEqual({row["stock_entry"] for row in type_rows}, {internal.name})

	def test_cancelled_entry_removed_from_all_reports_and_reconciliation(self):
		sealed, opened = self._make_opened_pair("_TST-RP3")
		sealed_batch = self._make_batch(sealed, "SEALED-RP3", add_days(today(), 60))
		self._receive_sealed(sealed, sealed_batch, qty=1, rate=250)
		open_entry = self._open_pack(sealed, opened, sealed_batch, qty=25)
		opened_batch = open_entry.items[1].batch_no
		customer = make_customer("_TST-RP3")

		self._issue("Internal Consumption", "Testing and QC", opened, 5, opened_batch)
		trial = self._issue(
			"Free Trial Issue",
			"Customer trial",
			opened,
			5,
			opened_batch,
			custom_customer=customer.name,
		)
		self._issue("Opened Pack Write-off", "Residue write-off", opened, 1, opened_batch)
		trial.cancel()

		_columns, rows, _message, _chart, summary = execute_register({"company": COMPANY})
		self.assertEqual(len(rows), 2)
		self.assertNotIn(trial.name, {row["stock_entry"] for row in rows})
		summary_map = {row["fieldname"]: row["value"] for row in summary}
		self.assertEqual(summary_map["total_value"], 60.0)
		self.assertEqual(summary_map["gl_balance"], 60.0)
		self.assertEqual(summary_map["difference"], 0.0)
		self.assertEqual(summary_map["pending_trials"], 0)

		_columns, pack_rows = execute_pack_balance({"company": COMPANY})
		pack_row = next(row for row in pack_rows if row.opened_batch == opened_batch)
		self.assertEqual(pack_row.quantity_used, 5.0)
		self.assertEqual(pack_row.quantity_remaining, 19.0)
		self.assertEqual(pack_row.value_remaining, 190.0)

		_columns, item_rows = execute_item_summary({"company": COMPANY})
		item_row = next(row for row in item_rows if row.opened_item == opened)
		self.assertEqual(item_row.remaining_units, 19.0)

		_columns, summary_rows = execute_consumption_summary({"company": COMPANY})
		self.assertNotIn("Free Trial Issue", {row["stock_entry_type"] for row in summary_rows})
		self.assertAlmostEqual(sum(flt(row["value"]) for row in summary_rows), 60.0, places=2)

	def test_stock_consumption_summary_totals_match_register(self):
		sealed, opened = self._make_opened_pair("_TST-RP4")
		sealed_batch = self._make_batch(sealed, "SEALED-RP4", add_days(today(), 60))
		self._receive_sealed(sealed, sealed_batch, qty=1, rate=250)
		open_entry = self._open_pack(sealed, opened, sealed_batch, qty=25)
		opened_batch = open_entry.items[1].batch_no
		customer = make_customer("_TST-RP4")

		self._issue("Internal Consumption", "Testing and QC", opened, 5, opened_batch)
		self._issue(
			"Free Trial Issue",
			"Customer trial",
			opened,
			5,
			opened_batch,
			custom_customer=customer.name,
		)
		self._issue("Opened Pack Write-off", "Residue write-off", opened, 1, opened_batch)

		_columns, register_rows, _message, _chart, register_summary = execute_register({"company": COMPANY})
		_columns, summary_rows = execute_consumption_summary({"company": COMPANY})
		register_total = {row["fieldname"]: row["value"] for row in register_summary}["total_value"]
		self.assertAlmostEqual(sum(flt(row["value"]) for row in summary_rows), register_total, places=2)
		self.assertEqual(
			flt(sum(flt(row["value"]) for row in register_rows)),
			register_total,
		)
		self.assertEqual(
			flt(sum(flt(row["stock_qty"]) for row in register_rows)),
			flt(sum(flt(row["qty"]) for row in summary_rows)),
		)
		for row in summary_rows:
			self.assertEqual(row["sealed_item"], sealed)
			if row["stock_entry_type"] == "Free Trial Issue":
				self.assertEqual(row["customer"], customer.name)
			else:
				self.assertIsNone(row["customer"])

		_columns, customer_rows = execute_consumption_summary({"company": COMPANY, "customer": customer.name})
		self.assertEqual(len(customer_rows), 1)
		self.assertEqual(customer_rows[0]["stock_entry_type"], "Free Trial Issue")

	def test_reports_are_company_scoped(self):
		sealed, opened = self._make_opened_pair("_TST-RP5")
		sealed_batch = self._make_batch(sealed, "SEALED-RP5", add_days(today(), 60))
		self._receive_sealed(sealed, sealed_batch, qty=1, rate=250)
		open_entry = self._open_pack(sealed, opened, sealed_batch, qty=25)
		opened_batch = open_entry.items[1].batch_no
		customer = make_customer("_TST-RP5")
		self._issue(
			"Free Trial Issue",
			"Customer trial",
			opened,
			1,
			opened_batch,
			custom_customer=customer.name,
		)

		other_company = frappe.db.get_value("Company", {"name": ("!=", COMPANY)}, "name")
		if other_company:
			_columns, rows, _message, _chart, _summary = execute_register({"company": other_company})
			self.assertEqual(rows, [])
			_columns, rows = execute_pack_balance({"company": other_company})
			self.assertEqual(rows, [])
			_columns, rows = execute_consumption_summary({"company": other_company})
			self.assertEqual(rows, [])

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
					"s_warehouse": self.opened_warehouse,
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
