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
from nbs_customization.stock.report_utils import get_consumed_group_gl_balance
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


class TestStockReports(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		ensure_stock_consumption_setup()
		self.opened_warehouse = get_opened_packs_warehouse(COMPANY)
		self.assertIsNotNone(self.opened_warehouse)

	def test_opened_pack_balance_and_item_summary(self):
		item = self._make_item("_TST-RP1")
		sealed_batch = self._make_batch(item, "SEALED-RP1")
		self._receive_sealed(item, sealed_batch)
		pack = self._open_pack(item, sealed_batch)
		opened_batch = pack.opened_batch
		customer = make_customer("_TST-RP1")

		self._issue("Internal Consumption", "Testing and QC", item, 5, opened_batch)
		self._issue("Free Trial Issue", "Customer trial", item, 5, opened_batch, customer=customer.name)
		self._issue("Opened Pack Write-off", "Residue write-off", item, 1, opened_batch)

		pack_columns, pack_rows = execute_pack_balance({"company": COMPANY, "item": item})
		self._assert_item_columns(pack_columns)
		pack_row = next(row for row in pack_rows if row.opened_batch == opened_batch)
		self.assertEqual(pack_row.item, item)
		self.assertEqual(pack_row.description, f"{item} product description")
		self.assertEqual(pack_row.sealed_batch, sealed_batch)
		self.assertEqual(pack_row.stock_uom, SUB_UOM)
		self.assertEqual(pack_row.opened_uom, SUB_UOM)
		self.assertEqual(pack_row.conversion_factor, 1.0)
		self.assertEqual(pack_row.units_per_pack, 25.0)
		self.assertEqual(pack_row.quantity_opened, 25.0)
		self.assertEqual(pack_row.quantity_used, 10.0)
		self.assertEqual(pack_row.quantity_written_off, 1.0)
		self.assertEqual(pack_row.quantity_remaining, 14.0)
		self.assertEqual(pack_row.stock_qty_remaining, 14.0)
		self.assertEqual(pack_row.value_remaining, 140.0)
		self.assertEqual(getdate(pack_row.expiry_date), getdate(add_days(today(), 10)))
		self.assertEqual(pack_row.status, "Open")

		summary_columns, summary_rows = execute_item_summary({"company": COMPANY, "item": item})
		self._assert_item_columns(summary_columns)
		summary = next(row for row in summary_rows if row.item == item)
		self.assertEqual(summary.description, f"{item} product description")
		self.assertEqual(summary.packs_opened, 1)
		self.assertEqual(summary.units_opened, 25.0)
		self.assertEqual(summary.units_used, 10.0)
		self.assertEqual(summary.units_written_off, 1.0)
		self.assertEqual(summary.remaining_units, 14.0)
		self.assertEqual(summary.remaining_value, 140.0)
		self.assertEqual(summary.status, "With Balance")
		self.assertEqual(getdate(summary.last_issue_date), getdate(today()))

		zero = self._make_item("_TST-RP1Z")
		zero_columns, zero_rows = execute_item_summary({"company": COMPANY, "include_zero": 1, "item": zero})
		self._assert_item_columns(zero_columns)
		self.assertEqual(len(zero_rows), 1)
		self.assertEqual(zero_rows[0].item, zero)
		self.assertEqual(zero_rows[0].description, f"{zero} product description")
		self.assertEqual(zero_rows[0].opened_uom, SUB_UOM)
		self.assertEqual(zero_rows[0].conversion_factor, 1.0)
		self.assertEqual(zero_rows[0].units_per_pack, 25.0)
		self.assertEqual(zero_rows[0].status, "No Activity")

	def test_opened_pack_status_uses_report_as_of_date(self):
		item = self._make_item("_TST-RP-ASOF")
		sealed_batch = self._make_batch(item, "SEALED-RP-ASOF")
		self._receive_sealed(item, sealed_batch)
		pack = self._open_pack(item, sealed_batch)
		opened_batch = pack.opened_batch
		before_expiry = add_days(today(), 5)
		after_expiry = add_days(today(), 20)

		_columns, pack_rows = execute_pack_balance(
			{"company": COMPANY, "item": item, "to_date": before_expiry}
		)
		self.assertEqual(
			next(row for row in pack_rows if row.opened_batch == opened_batch).status,
			"Open",
		)
		_columns, open_rows = execute_pack_balance(
			{
				"company": COMPANY,
				"item": item,
				"to_date": before_expiry,
				"status": "Open",
			}
		)
		self.assertEqual([row.opened_batch for row in open_rows], [opened_batch])

		_columns, summary_rows = execute_item_summary(
			{"company": COMPANY, "item": item, "to_date": before_expiry}
		)
		self.assertEqual(next(row for row in summary_rows if row.item == item).status, "With Balance")

		_columns, current_rows = execute_pack_balance({"company": COMPANY, "item": item})
		self.assertEqual(
			next(row for row in current_rows if row.opened_batch == opened_batch).status,
			"Open",
		)

		_columns, expired_rows = execute_pack_balance(
			{"company": COMPANY, "item": item, "to_date": after_expiry}
		)
		self.assertEqual(
			next(row for row in expired_rows if row.opened_batch == opened_batch).status,
			"Expired With Balance",
		)
		_columns, expired_summary = execute_item_summary(
			{"company": COMPANY, "item": item, "to_date": after_expiry}
		)
		self.assertEqual(
			next(row for row in expired_summary if row.item == item).status,
			"Expired With Balance",
		)

	def test_free_issue_register_summary_filters_and_reconciliation(self):
		baseline_gl = get_consumed_group_gl_balance(COMPANY)
		item, pack, customer = self._setup_opened("_TST-RP2")
		opened_batch = pack.opened_batch

		internal = self._issue("Internal Consumption", "Testing and QC", item, 5, opened_batch)
		trial = self._issue(
			"Free Trial Issue", "Customer trial", item, 5, opened_batch, customer=customer.name
		)
		write_off = self._issue("Opened Pack Write-off", "Residue write-off", item, 1, opened_batch)

		register_columns, rows, message, _chart, summary = execute_register(
			{"company": COMPANY, "item": item}
		)
		self._assert_item_columns(register_columns)
		self.assertEqual(len(rows), 3)
		by_consumption = {row["stock_consumption"]: row for row in rows}
		self.assertEqual(by_consumption[trial.name]["description"], f"{item} product description")
		self.assertEqual(flt(by_consumption[internal.name]["value"]), 50.0)
		self.assertEqual(flt(by_consumption[trial.name]["value"]), 50.0)
		self.assertEqual(flt(by_consumption[write_off.name]["value"]), 10.0)
		self.assertEqual(by_consumption[trial.name]["customer"], customer.name)
		self.assertEqual(by_consumption[trial.name]["trial_outcome"], "Pending")
		self.assertEqual(by_consumption[trial.name]["batch"], opened_batch)
		self.assertEqual(by_consumption[trial.name]["sealed_lot"], pack.sealed_batch)
		self.assertEqual(by_consumption[trial.name]["item"], item)
		self.assertEqual(by_consumption[trial.name]["stock_entry"], trial.stock_entry)

		summary_map = {row["fieldname"]: row["value"] for row in summary}
		self.assertEqual(summary_map["total_value"], 110.0)
		self.assertAlmostEqual(summary_map["gl_balance"], baseline_gl + 110.0, places=2)
		self.assertAlmostEqual(summary_map["difference"], -baseline_gl, places=2)
		self.assertEqual(summary_map["pending_trials"], 1)
		self.assertIn("By Reason", message)
		self.assertIn("By Customer", message)

		_columns, customer_rows, _message, _chart, _summary = execute_register(
			{"company": COMPANY, "customer": customer.name, "item": item}
		)
		self.assertEqual({row["stock_consumption"] for row in customer_rows}, {trial.name})

		_columns, outcome_rows, _message, _chart, _summary = execute_register(
			{"company": COMPANY, "trial_outcome": "Pending", "item": item}
		)
		self.assertEqual({row["stock_consumption"] for row in outcome_rows}, {trial.name})

		_columns, type_rows, _message, _chart, _summary = execute_register(
			{"company": COMPANY, "stock_entry_type": "Internal Consumption", "item": item}
		)
		self.assertEqual({row["stock_consumption"] for row in type_rows}, {internal.name})

	def test_direct_stock_entry_is_excluded_and_exposed_by_difference(self):
		baseline_gl = get_consumed_group_gl_balance(COMPANY)
		item, pack, _customer = self._setup_opened("_TST-RP3")
		internal = self._issue("Internal Consumption", "Testing and QC", item, 5, pack.opened_batch)

		direct_item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": "_TST-RP3-DIRECT",
				"item_group": "Products",
				"is_stock_item": 1,
				"stock_uom": SUB_UOM,
				"is_sales_item": 1,
				"item_defaults": [{"company": COMPANY, "default_warehouse": WAREHOUSE}],
			}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"company": COMPANY,
				"to_warehouse": WAREHOUSE,
				"items": [
					{
						"item_code": direct_item.name,
						"qty": 1,
						"uom": SUB_UOM,
						"basic_rate": 10,
					}
				],
			}
		).insert(ignore_permissions=True).submit()

		direct = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Internal Consumption",
				"company": COMPANY,
				"custom_consumption_reason": "Testing and QC",
				"items": [
					{
						"item_code": direct_item.name,
						"qty": 1,
						"uom": SUB_UOM,
						"s_warehouse": WAREHOUSE,
					}
				],
			}
		)
		direct.insert(ignore_permissions=True)
		direct.submit()

		_columns, rows, _message, _chart, summary = execute_register({"company": COMPANY, "item": item})
		self.assertEqual({row["stock_consumption"] for row in rows}, {internal.name})
		summary_map = {row["fieldname"]: row["value"] for row in summary}
		self.assertEqual(summary_map["total_value"], 50.0)
		self.assertAlmostEqual(summary_map["gl_balance"], baseline_gl + 60.0, places=2)
		self.assertAlmostEqual(summary_map["difference"], -(baseline_gl + 10.0), places=2)

		_columns, summary_rows = execute_consumption_summary({"company": COMPANY, "item": item})
		self.assertAlmostEqual(sum(flt(row["value"]) for row in summary_rows), 50.0, places=2)

	def test_cancelled_wrapper_removed_from_all_reports_and_reconciliation(self):
		baseline_gl = get_consumed_group_gl_balance(COMPANY)
		item, pack, customer = self._setup_opened("_TST-RP4")
		opened_batch = pack.opened_batch

		self._issue("Internal Consumption", "Testing and QC", item, 5, opened_batch)
		trial = self._issue(
			"Free Trial Issue", "Customer trial", item, 5, opened_batch, customer=customer.name
		)
		self._issue("Opened Pack Write-off", "Residue write-off", item, 1, opened_batch)
		trial.cancel()

		_columns, rows, _message, _chart, summary = execute_register({"company": COMPANY, "item": item})
		self.assertEqual(len(rows), 2)
		self.assertNotIn(trial.name, {row["stock_consumption"] for row in rows})
		summary_map = {row["fieldname"]: row["value"] for row in summary}
		self.assertEqual(summary_map["total_value"], 60.0)
		self.assertAlmostEqual(summary_map["gl_balance"], baseline_gl + 60.0, places=2)
		self.assertAlmostEqual(summary_map["difference"], -baseline_gl, places=2)
		self.assertEqual(summary_map["pending_trials"], 0)

		_columns, pack_rows = execute_pack_balance({"company": COMPANY, "item": item})
		pack_row = next(row for row in pack_rows if row.opened_batch == opened_batch)
		self.assertEqual(pack_row.quantity_used, 5.0)
		self.assertEqual(pack_row.quantity_remaining, 19.0)
		self.assertEqual(pack_row.value_remaining, 190.0)

		_columns, item_rows = execute_item_summary({"company": COMPANY, "item": item})
		item_row = next(row for row in item_rows if row.item == item)
		self.assertEqual(item_row.remaining_units, 19.0)

		_columns, summary_rows = execute_consumption_summary({"company": COMPANY, "item": item})
		self.assertNotIn("Free Trial Issue", {row["stock_entry_type"] for row in summary_rows})
		self.assertAlmostEqual(sum(flt(row["value"]) for row in summary_rows), 60.0, places=2)

	def test_stock_consumption_summary_totals_and_link_column(self):
		item, pack, customer = self._setup_opened("_TST-RP5")
		opened_batch = pack.opened_batch

		self._issue("Internal Consumption", "Testing and QC", item, 5, opened_batch)
		trial_one = self._issue(
			"Free Trial Issue", "Customer trial", item, 5, opened_batch, customer=customer.name
		)
		trial_two = self._issue(
			"Free Trial Issue", "Customer trial", item, 2, opened_batch, customer=customer.name
		)
		self._issue("Opened Pack Write-off", "Residue write-off", item, 1, opened_batch)

		register_columns, register_rows, _message, _chart, register_summary = execute_register(
			{"company": COMPANY, "item": item}
		)
		self._assert_item_columns(register_columns)
		summary_columns, summary_rows = execute_consumption_summary({"company": COMPANY, "item": item})
		self._assert_item_columns(summary_columns)
		register_total = {row["fieldname"]: row["value"] for row in register_summary}["total_value"]
		self.assertAlmostEqual(sum(flt(row["value"]) for row in summary_rows), register_total, places=2)
		self.assertEqual(flt(sum(flt(row["value"]) for row in register_rows)), register_total)
		self.assertEqual(
			flt(sum(flt(row["stock_qty"]) for row in register_rows)),
			flt(sum(flt(row["qty"]) for row in summary_rows)),
		)

		internal_row = next(row for row in summary_rows if row["stock_entry_type"] == "Internal Consumption")
		self.assertTrue(internal_row["stock_consumption"])
		self.assertEqual(internal_row["description"], f"{item} product description")
		self.assertIsNone(internal_row["customer"])

		trial_row = next(row for row in summary_rows if row["stock_entry_type"] == "Free Trial Issue")
		self.assertEqual(trial_row["entry_count"], 2)
		self.assertIsNone(trial_row["stock_consumption"])
		self.assertEqual(trial_row["customer"], customer.name)
		self.assertEqual(
			{
				row["stock_consumption"]
				for row in register_rows
				if row["stock_entry_type"] == "Free Trial Issue"
			},
			{trial_one.name, trial_two.name},
		)

	def test_reports_are_company_scoped(self):
		item, pack, customer = self._setup_opened("_TST-RP6")
		self._issue("Free Trial Issue", "Customer trial", item, 1, pack.opened_batch, customer=customer.name)
		other_company = frappe.db.get_value("Company", {"name": ("!=", COMPANY)}, "name")
		if not other_company:
			return
		_columns, rows, _message, _chart, _summary = execute_register({"company": other_company})
		self.assertEqual(rows, [])
		_columns, rows = execute_pack_balance({"company": other_company})
		self.assertEqual(rows, [])
		_columns, rows = execute_consumption_summary({"company": other_company})
		self.assertEqual(rows, [])

	# ------------------------------------------------------------------
	# Helpers
	# ------------------------------------------------------------------

	def _assert_item_columns(self, columns):
		fieldnames = [column["fieldname"] for column in columns]
		item_index = fieldnames.index("item")
		self.assertEqual(fieldnames[item_index + 1], "description")
		self.assertEqual(
			[columns[item_index]["label"], columns[item_index + 1]["label"]],
			[frappe._("Item Code"), frappe._("Description")],
		)

	def _setup_opened(self, prefix):
		item = self._make_item(prefix)
		sealed_batch = self._make_batch(item, f"SEALED-{prefix[1:]}")
		self._receive_sealed(item, sealed_batch)
		pack = self._open_pack(item, sealed_batch)
		customer = make_customer(prefix)
		return item, pack, customer

	def _make_item(self, item_code):
		return (
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": item_code,
					"item_name": item_code,
					"description": f"<p>{item_code} product description</p>",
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

	def _make_batch(self, item, batch_id, expiry_date=None):
		batch = frappe.get_doc(
			{
				"doctype": "Batch",
				"batch_id": batch_id,
				"item": item,
				"expiry_date": expiry_date or add_days(today(), 60),
				"manufacturing_date": add_days(today(), -5),
			}
		)
		batch.flags.ignore_composite_batch_id = True
		batch.insert(ignore_permissions=True)
		return batch.name

	def _receive_sealed(self, item, batch_no, posting_date=None):
		factor = get_conversion_factor(item, PACK_UOM)
		data = {
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Receipt",
			"company": COMPANY,
			"to_warehouse": WAREHOUSE,
			"items": [
				{
					"item_code": item,
					"qty": 1,
					"uom": PACK_UOM,
					"conversion_factor": factor,
					"basic_rate": flt(250.0) / factor,
					"batch_no": batch_no,
					"use_serial_batch_fields": 1,
				}
			],
		}
		if posting_date:
			data["posting_date"] = posting_date
		se = frappe.get_doc(data).insert(ignore_permissions=True)
		se.submit()
		return se

	def _open_pack(self, item, sealed_batch, posting_date=None):
		pack = frappe.get_doc(
			{
				"doctype": "Stock Consumption",
				"naming_series": "NBSSC-.YYYY./.####",
				"company": COMPANY,
				"posting_date": posting_date or today(),
				"transaction_type": "Open Pack",
				"source_warehouse": WAREHOUSE,
				"sealed_item": item,
				"sealed_batch": sealed_batch,
				"sealed_uom": PACK_UOM,
			}
		)
		pack.insert(ignore_permissions=True)
		pack.submit()
		pack.reload()
		return pack

	def _issue(
		self,
		transaction_type,
		reason,
		item,
		qty,
		batch_no,
		customer=None,
	):
		doc = frappe.get_doc(
			{
				"doctype": "Stock Consumption",
				"naming_series": "NBSSC-.YYYY./.####",
				"company": COMPANY,
				"posting_date": today(),
				"transaction_type": transaction_type,
				"consumption_reason": reason,
				"source_warehouse": self.opened_warehouse,
				"customer": customer,
				"items": [
					{
						"item_code": item,
						"uom": SUB_UOM,
						"qty": qty,
						"batch_no": batch_no,
					}
				],
			}
		)
		doc.insert(ignore_permissions=True)
		doc.submit()
		doc.reload()
		return doc
