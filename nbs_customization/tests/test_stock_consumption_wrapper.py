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
	make_analyzer,
	make_customer,
	make_serial,
)

PACK_UOM = "Box"
SUB_UOM = "Nos"


class TestStockConsumptionWrapper(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		ensure_stock_consumption_setup()
		self.opened_warehouse = get_opened_packs_warehouse(COMPANY)
		self.assertIsNotNone(self.opened_warehouse)

	def test_open_pack_and_issue_with_one_item(self):
		item = self._make_item("_TST-WRP1")
		sealed_batch = self._make_batch(item, "SEALED-WRP1")
		self._receive_sealed(item, sealed_batch, qty=1, rate=250)

		pack = self._open_pack(item, sealed_batch)
		self.assertEqual(pack.transaction_type, "Open Pack")
		self.assertEqual(pack.sealed_uom, PACK_UOM)
		self.assertEqual(pack.opened_uom, SUB_UOM)
		self.assertEqual(pack.opened_warehouse, self.opened_warehouse)
		self.assertEqual(flt(pack.opened_quantity), 25.0)
		self.assertTrue(pack.opened_batch)
		self.assertEqual(pack.stock_entry_status, "Submitted")
		self.assertEqual(pack.stock_entry, pack.stock_entry)

		stock_entry = frappe.get_doc("Stock Entry", pack.stock_entry)
		self.assertEqual(stock_entry.stock_entry_type, "Open Pack")
		self.assertEqual(stock_entry.custom_stock_consumption, pack.name)
		self.assertEqual([row.item_code for row in stock_entry.items], [item, item])
		self.assertEqual(stock_entry.items[0].batch_no, sealed_batch)
		self.assertEqual(stock_entry.items[1].batch_no, pack.opened_batch)

		opened_batch = frappe.get_doc("Batch", pack.opened_batch)
		self.assertEqual(opened_batch.item, item)
		self.assertEqual(opened_batch.parent_batch, sealed_batch)
		self.assertEqual(getdate(opened_batch.expiry_date), getdate(add_days(today(), 10)))

		incoming = frappe.get_all(
			"Stock Ledger Entry",
			filters={
				"item_code": item,
				"warehouse": self.opened_warehouse,
				"is_cancelled": 0,
			},
			fields=["incoming_rate", "actual_qty"],
			limit=1,
		)
		self.assertEqual(flt(incoming[0].incoming_rate), 10.0)
		self.assertEqual(flt(incoming[0].actual_qty), 25.0)

		customer = make_customer("_TST-WRP1")
		trial = self._issue(
			"Free Trial Issue",
			"Customer trial",
			item,
			5,
			pack.opened_batch,
			customer=customer.name,
		)
		self.assertEqual(trial.stock_entry_status, "Submitted")
		self.assertEqual(trial.items[0].description, f"{item} product description")
		self.assertEqual(trial.items[0].valuation_rate, 10.0)
		self.assertEqual(trial.items[0].stock_qty, 5.0)
		self.assertEqual(trial.items[0].amount, 50.0)
		self.assertEqual(trial.total_value, 50.0)

		second = self._issue("Internal Consumption", "Testing and QC", item, 10, pack.opened_batch)
		self.assertEqual(second.items[0].amount, 100.0)
		self.assertEqual(self._batch_available(item, pack.opened_batch), 10.0)

		with self.assertRaises(frappe.ValidationError):
			self._issue("Internal Consumption", "Testing and QC", item, 11, pack.opened_batch)

	def test_trial_outcome_edit_after_submit(self):
		item, pack, customer = self._setup_opened("_TST-WRP2")
		trial = self._issue(
			"Free Trial Issue", "Customer trial", item, 5, pack.opened_batch, customer=customer.name
		)
		self.assertEqual(trial.trial_outcome, "Pending")
		stock_entry = frappe.get_doc("Stock Entry", trial.stock_entry)
		self.assertEqual(stock_entry.custom_trial_outcome, "Pending")

		trial.reload()
		trial.trial_outcome = "Converted"
		trial.save(ignore_permissions=True)
		trial.reload()
		stock_entry.reload()
		self.assertEqual(trial.trial_outcome, "Converted")
		self.assertEqual(stock_entry.custom_trial_outcome, "Converted")

		stock_entry.custom_trial_outcome = "Declined"
		with self.assertRaises(frappe.ValidationError):
			stock_entry.save(ignore_permissions=True)
		stock_entry.reload()
		self.assertEqual(stock_entry.custom_trial_outcome, "Converted")

	def test_duplicate_clears_generated_fields_and_allows_delete(self):
		item, pack, customer = self._setup_opened("_TST-WRP2D")
		trial = self._issue(
			"Free Trial Issue", "Customer trial", item, 5, pack.opened_batch, customer=customer.name
		)
		duplicate = frappe.copy_doc(trial, ignore_no_copy=False)
		duplicate.docstatus = 0
		self.assertIsNone(duplicate.stock_entry)
		self.assertIsNone(duplicate.stock_entry_date)
		self.assertIsNone(duplicate.opened_batch)
		self.assertIsNone(duplicate.total_qty)
		self.assertIsNone(duplicate.total_value)
		self.assertIsNone(duplicate.items[0].valuation_rate)
		self.assertIsNone(duplicate.items[0].stock_qty)
		self.assertIsNone(duplicate.items[0].amount)

		duplicate.insert(ignore_permissions=True)
		self.assertIsNone(duplicate.stock_entry)
		self.assertEqual(duplicate.stock_entry_status, "Not Created")
		self.assertIsNone(duplicate.opened_batch)

		duplicate.delete()
		self.assertFalse(frappe.db.exists("Stock Consumption", duplicate.name))
		trial.reload()
		self.assertEqual(trial.docstatus, 1)
		self.assertEqual(frappe.db.get_value("Stock Entry", trial.stock_entry, "docstatus"), 1)

	def test_converted_sales_order_must_match_customer_and_be_submitted(self):
		item, pack, customer = self._setup_opened("_TST-WRP9")
		other_customer = make_customer("_TST-WRP9-OTHER")
		sales_order = self._make_sales_order(customer.name, item)
		other_sales_order = self._make_sales_order(other_customer.name, item)
		draft_sales_order = self._make_sales_order(customer.name, item, submit=False)

		trial = self._issue(
			"Free Trial Issue", "Customer trial", item, 5, pack.opened_batch, customer=customer.name
		)
		trial.reload()
		trial.converted_sales_order = sales_order
		trial.save(ignore_permissions=True)
		trial.reload()
		self.assertEqual(trial.converted_sales_order, sales_order)
		self.assertEqual(
			frappe.db.get_value("Stock Entry", trial.stock_entry, "custom_converted_sales_order"),
			sales_order,
		)

		for invalid_sales_order in (other_sales_order, draft_sales_order):
			trial.reload()
			trial.converted_sales_order = invalid_sales_order
			with self.assertRaises(frappe.ValidationError):
				trial.save(ignore_permissions=True)

		draft_trial = frappe.get_doc(
			{
				"doctype": "Stock Consumption",
				"naming_series": "NBSSC-.YYYY./.####",
				"company": COMPANY,
				"posting_date": today(),
				"transaction_type": "Free Trial Issue",
				"consumption_reason": "Customer trial",
				"source_warehouse": self.opened_warehouse,
				"customer": customer.name,
				"converted_sales_order": other_sales_order,
				"items": [
					{
						"item_code": item,
						"uom": SUB_UOM,
						"qty": 1,
						"batch_no": pack.opened_batch,
					}
				],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			draft_trial.insert(ignore_permissions=True)

	def test_direct_cancel_guard_and_wrapper_cancel(self):
		item, pack, _customer = self._setup_opened("_TST-WRP3")
		trial = self._issue(
			"Free Trial Issue", "Customer trial", item, 5, pack.opened_batch, customer=_customer.name
		)
		se = frappe.get_doc("Stock Entry", trial.stock_entry)
		with self.assertRaises(frappe.ValidationError) as context:
			se.cancel()
		self.assertIn(trial.name, str(context.exception))

		trial.reload()
		trial.cancel()
		self.assertEqual(frappe.db.get_value("Stock Entry", trial.stock_entry, "docstatus"), 2)
		self.assertEqual(trial.stock_entry_status, "Cancelled")
		self.assertEqual(trial.stock_entry, se.name)
		self.assertEqual(self._batch_available(item, pack.opened_batch), 25.0)

	def test_amend_and_delete_guards(self):
		item, pack, customer = self._setup_opened("_TST-WRP4")
		amended = frappe.get_doc(
			{
				"doctype": "Stock Consumption",
				"naming_series": "NBSSC-.YYYY./.####",
				"company": COMPANY,
				"posting_date": today(),
				"transaction_type": "Free Trial Issue",
				"consumption_reason": "Customer trial",
				"source_warehouse": self.opened_warehouse,
				"customer": customer.name,
				"amended_from": pack.name,
				"items": [
					{
						"item_code": item,
						"uom": SUB_UOM,
						"qty": 1,
						"batch_no": pack.opened_batch,
					}
				],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			amended.insert()

		with self.assertRaises(frappe.ValidationError):
			pack.delete()

	def test_validation_errors(self):
		item = self._make_item("_TST-WRP5")
		sealed_batch = self._make_batch(item, "SEALED-WRP5")
		self._receive_sealed(item, sealed_batch, qty=1, rate=250)

		missing_reason = frappe.get_doc(
			{
				"doctype": "Stock Consumption",
				"naming_series": "NBSSC-.YYYY./.####",
				"company": COMPANY,
				"posting_date": today(),
				"transaction_type": "Internal Consumption",
				"source_warehouse": WAREHOUSE,
				"items": [
					{
						"item_code": item,
						"uom": PACK_UOM,
						"qty": 1,
						"batch_no": sealed_batch,
					}
				],
			}
		)
		with self.assertRaises(frappe.ValidationError):
			missing_reason.insert()

		no_conversion_item = self._make_item("_TST-WRP5N", with_conversion=False)
		no_conv_batch = self._make_batch(no_conversion_item, "SEALED-WRP5N")
		self._receive_sealed(no_conversion_item, no_conv_batch, qty=1, rate=250, uom=SUB_UOM)
		open_pack = frappe.get_doc(
			{
				"doctype": "Stock Consumption",
				"naming_series": "NBSSC-.YYYY./.####",
				"company": COMPANY,
				"posting_date": today(),
				"transaction_type": "Open Pack",
				"source_warehouse": WAREHOUSE,
				"sealed_item": no_conversion_item,
				"sealed_batch": no_conv_batch,
			}
		)
		with self.assertRaises(frappe.ValidationError):
			open_pack.insert()

	def test_whole_number_pack_stock_uom_rejects_fractional_issue(self):
		item_code = "_TST-WRP6"
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": item_code,
				"item_group": "Products",
				"is_stock_item": 1,
				"stock_uom": PACK_UOM,
				"is_sales_item": 1,
				"has_batch_no": 1,
				"has_expiry_date": 1,
				"purchase_uom": PACK_UOM,
				"sales_uom": PACK_UOM,
				"uoms": [
					{"uom": PACK_UOM, "conversion_factor": 1},
					{"uom": SUB_UOM, "conversion_factor": 0.04},
				],
				"item_defaults": [{"company": COMPANY, "default_warehouse": WAREHOUSE}],
			}
		).insert(ignore_permissions=True)
		sealed_batch = self._make_batch(item.name, "SEALED-WRP6")
		se = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"company": COMPANY,
				"to_warehouse": WAREHOUSE,
				"items": [
					{
						"item_code": item.name,
						"qty": 1,
						"uom": PACK_UOM,
						"conversion_factor": 1,
						"basic_rate": 250,
						"batch_no": sealed_batch,
						"use_serial_batch_fields": 1,
					}
				],
			}
		).insert(ignore_permissions=True)
		se.submit()

		pack = self._open_pack(item.name, sealed_batch)
		self.assertEqual(pack.sealed_uom, PACK_UOM)
		self.assertEqual(pack.opened_uom, SUB_UOM)
		self.assertEqual(flt(pack.opened_quantity), 25.0)

		with self.assertRaises(frappe.ValidationError) as context:
			self._issue("Internal Consumption", "Testing and QC", item.name, 5, pack.opened_batch)
		self.assertIn("must hold whole numbers", str(context.exception))

	def test_batch_helper_lists_opened_batch_with_stock(self):
		from nbs_customization.nbs_customization.doctype.stock_consumption.stock_consumption import (
			get_batches_with_stock,
		)

		item, pack, _customer = self._setup_opened("_TST-WRP7")
		rows = get_batches_with_stock(
			"Batch", "", "name", 0, 20, {"item_code": item, "warehouse": self.opened_warehouse}
		)
		self.assertTrue(any(row[0] == pack.opened_batch and flt(row[2]) == 25.0 for row in rows))

	def test_item_picker_shows_description_and_available_stock(self):
		from nbs_customization.nbs_customization.doctype.stock_consumption.stock_consumption import (
			get_consumption_defaults,
			get_items_with_stock,
		)

		item, _pack, _customer = self._setup_opened("_TST-WRP10")
		rows = get_items_with_stock(
			"Item",
			"product description",
			"name",
			0,
			20,
			{"warehouse": self.opened_warehouse},
		)
		row = next(row for row in rows if row[0] == item)
		self.assertEqual(row[1], f"{item} product description")
		self.assertIn("Available:", row[2])
		self.assertIn("25", row[2])
		self.assertIn(SUB_UOM, row[2])
		self.assertEqual(
			get_consumption_defaults(item, self.opened_warehouse)["description"],
			f"{item} product description",
		)

	def test_linked_docs_cannot_cancel_protected_stock_entry(self):
		from nbs_customization.controllers.stock_entry import cancel_all_linked_docs

		item, pack, customer = self._setup_opened("_TST-WRP11")
		trial = self._issue(
			"Free Trial Issue", "Customer trial", item, 5, pack.opened_batch, customer=customer.name
		)
		docs = [
			{"doctype": "Stock Consumption", "name": trial.name, "docstatus": 1},
			{"doctype": "Stock Entry", "name": trial.stock_entry, "docstatus": 1},
		]
		with self.assertRaises(frappe.ValidationError):
			cancel_all_linked_docs(
				docs=frappe.as_json(docs),
				root_doctype="Stock Entry",
				root_name=trial.stock_entry,
			)
		trial.reload()
		self.assertEqual(trial.docstatus, 1)
		self.assertEqual(frappe.db.get_value("Stock Entry", trial.stock_entry, "docstatus"), 1)

		trial.cancel()
		self.assertEqual(trial.docstatus, 2)
		self.assertEqual(frappe.db.get_value("Stock Entry", trial.stock_entry, "docstatus"), 2)

	def test_form_helpers_require_permissions(self):
		from nbs_customization.nbs_customization.doctype.stock_consumption.stock_consumption import (
			get_batches_with_stock,
			get_consumption_defaults,
			get_items_with_stock,
		)

		item, _pack, _customer = self._setup_opened("_TST-WRP12")
		try:
			frappe.set_user("Guest")
			with self.assertRaises(frappe.PermissionError):
				get_items_with_stock("Item", "", "name", 0, 20, {"warehouse": self.opened_warehouse})
			with self.assertRaises(frappe.PermissionError):
				get_batches_with_stock(
					"Batch",
					"",
					"name",
					0,
					20,
					{"item_code": item, "warehouse": self.opened_warehouse},
				)
			with self.assertRaises(frappe.PermissionError):
				get_consumption_defaults(item, self.opened_warehouse)
		finally:
			frappe.set_user("Administrator")

	def test_cancellation_error_does_not_reveal_wrapper_without_read_access(self):
		from nbs_customization.controllers.stock_entry import (
			_throw_direct_stock_consumption_cancel_error,
			cancel_all_linked_docs,
		)

		item, pack, customer = self._setup_opened("_TST-WRP13")
		trial = self._issue(
			"Free Trial Issue", "Customer trial", item, 1, pack.opened_batch, customer=customer.name
		)
		try:
			frappe.set_user("Guest")
			with self.assertRaises(frappe.ValidationError) as context:
				_throw_direct_stock_consumption_cancel_error(trial.name)
			message = str(context.exception)
			self.assertNotIn(trial.name, message)
			self.assertIn("created by Stock Consumption", message)

			with self.assertRaises(frappe.PermissionError) as context:
				cancel_all_linked_docs(
					docs=None,
					root_doctype="Stock Entry",
					root_name=trial.stock_entry,
				)
			self.assertNotIn(trial.name, str(context.exception))
		finally:
			frappe.set_user("Administrator")

	def test_additional_context_and_batch_validation(self):
		item, pack, customer = self._setup_opened("_TST-WRP8")
		with self.assertRaises(frappe.ValidationError):
			self._issue("Free Trial Issue", "Customer trial", item, 1, pack.opened_batch)
		with self.assertRaises(frappe.ValidationError):
			self._issue("Internal Consumption", "Calibration", item, 1, pack.opened_batch)
		with self.assertRaises(frappe.ValidationError):
			self._issue(
				"Free Trial Issue", "Customer trial", item, 26, pack.opened_batch, customer=customer.name
			)

		sealed_item = self._make_item("_TST-WRP8-EXP")
		sealed_batch = self._make_batch(sealed_item, "SEALED-WRP8-EXP")
		self._receive_sealed(sealed_item, sealed_batch, qty=1, rate=250)
		frappe.db.set_value("Batch", sealed_batch, "expiry_date", add_days(today(), -1))
		with self.assertRaises(frappe.ValidationError):
			self._open_pack(sealed_item, sealed_batch)

	def test_permissions_matrix(self):
		meta_perms = frappe.get_meta("Stock Consumption").permissions
		self.assertFalse(any(row.amend for row in meta_perms))
		perms = {row.role: row for row in meta_perms}
		self.assertTrue(perms["Stock Manager"].create)
		self.assertTrue(perms["Stock Manager"].submit)
		self.assertTrue(perms["Stock Manager"].cancel)
		self.assertTrue(perms["Stock User"].create)
		self.assertTrue(perms["Stock User"].submit)
		self.assertFalse(perms["Sales Manager"].create)
		self.assertFalse(perms["Accounts Manager"].write)

	def test_role_is_not_checked_on_reason(self):
		reason = frappe.get_doc("Stock Consumption Reason", "Testing and QC")
		self.assertFalse(reason.meta.has_field("roles"))

	def test_open_pack_defaults_sealed_uom_to_stock_and_converts_sub_unit(self):
		item_code = "_TST-WRP15"
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": item_code,
				"item_group": "Products",
				"is_stock_item": 1,
				"stock_uom": PACK_UOM,
				"is_sales_item": 1,
				"has_batch_no": 1,
				"has_expiry_date": 1,
				"custom_in_use_days": 10,
				"uoms": [
					{"uom": PACK_UOM, "conversion_factor": 1},
					{"uom": SUB_UOM, "conversion_factor": 0.04},
				],
				"item_defaults": [{"company": COMPANY, "default_warehouse": WAREHOUSE}],
			}
		).insert(ignore_permissions=True)
		sealed_batch = self._make_batch(item.name, "SEALED-WRP15")
		self._receive_sealed(item.name, sealed_batch, qty=1, rate=250, uom=PACK_UOM)

		bad = frappe.get_doc(
			{
				"doctype": "Stock Consumption",
				"naming_series": "NBSSC-.YYYY./.####",
				"company": COMPANY,
				"posting_date": today(),
				"transaction_type": "Open Pack",
				"source_warehouse": WAREHOUSE,
				"sealed_item": item.name,
				"sealed_batch": sealed_batch,
				"opened_uom": SUB_UOM,
				"opened_quantity": 24,
			}
		)
		with self.assertRaises(frappe.ValidationError) as context:
			bad.insert(ignore_permissions=True)
		self.assertIn("Opened Quantity must be 25", str(context.exception))

		pack = frappe.get_doc(
			{
				"doctype": "Stock Consumption",
				"naming_series": "NBSSC-.YYYY./.####",
				"company": COMPANY,
				"posting_date": today(),
				"transaction_type": "Open Pack",
				"source_warehouse": WAREHOUSE,
				"sealed_item": item.name,
				"sealed_batch": sealed_batch,
			}
		)
		pack.insert(ignore_permissions=True)
		pack.submit()
		self.assertEqual(pack.sealed_uom, PACK_UOM)
		self.assertEqual(pack.opened_uom, SUB_UOM)
		self.assertEqual(flt(pack.opened_quantity), 25.0)

		stock_entry = frappe.get_doc("Stock Entry", pack.stock_entry)
		self.assertEqual(stock_entry.items[0].uom, PACK_UOM)
		self.assertEqual(stock_entry.items[1].uom, SUB_UOM)
		self.assertEqual(flt(stock_entry.items[1].qty), 25.0)
		self.assertEqual(flt(stock_entry.items[1].transfer_qty), 1.0)
		opened_qty = frappe.db.get_value(
			"Stock Ledger Entry",
			{
				"item_code": item.name,
				"warehouse": self.opened_warehouse,
				"is_cancelled": 0,
			},
			"actual_qty",
		)
		self.assertEqual(flt(opened_qty), 1.0)

	def test_internal_consumption_requires_technician_when_analyzer_set(self):
		item, pack, _customer = self._setup_opened("_TST-WRP14")
		employee = self._make_employee("_TST-WRP14-EMP")
		analyzer = make_analyzer("_TST-WRP14A")
		serial = make_serial(analyzer["item"].name, WAREHOUSE, "_TST-WRP14-SN")
		doc = frappe.get_doc(
			{
				"doctype": "Stock Consumption",
				"naming_series": "NBSSC-.YYYY./.####",
				"company": COMPANY,
				"posting_date": today(),
				"transaction_type": "Internal Consumption",
				"consumption_reason": "Repair and service",
				"source_warehouse": self.opened_warehouse,
				"analyzer_type": "Serial No",
				"analyzer": serial.serial_no,
				"items": [
					{
						"item_code": item,
						"uom": SUB_UOM,
						"qty": 1,
						"batch_no": pack.opened_batch,
					}
				],
			}
		)
		with self.assertRaises(frappe.ValidationError) as context:
			doc.insert(ignore_permissions=True)
		self.assertIn("Technician", str(context.exception))

		doc.technician = employee
		doc.insert(ignore_permissions=True)
		doc.submit()
		stock_entry = frappe.get_doc("Stock Entry", doc.stock_entry)
		self.assertEqual(stock_entry.custom_technician, employee)

	# ------------------------------------------------------------------
	# Helpers
	# ------------------------------------------------------------------

	def _setup_opened(self, prefix):
		item = self._make_item(prefix)
		sealed_batch = self._make_batch(item, f"SEALED-{prefix[1:]}")
		self._receive_sealed(item, sealed_batch, qty=1, rate=250)
		pack = self._open_pack(item, sealed_batch)
		customer = make_customer(prefix)
		return item, pack, customer

	def _make_item(self, item_code, with_conversion=True):
		kwargs = {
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
			"item_defaults": [{"company": COMPANY, "default_warehouse": WAREHOUSE}],
		}
		if with_conversion:
			kwargs["uoms"] = [
				{"uom": SUB_UOM, "conversion_factor": 1},
				{"uom": PACK_UOM, "conversion_factor": 25},
			]
		return frappe.get_doc(kwargs).insert(ignore_permissions=True).name

	def _make_batch(self, item, batch_id):
		batch = frappe.get_doc(
			{
				"doctype": "Batch",
				"batch_id": batch_id,
				"item": item,
				"expiry_date": add_days(today(), 60),
				"manufacturing_date": add_days(today(), -5),
			}
		)
		batch.flags.ignore_composite_batch_id = True
		batch.insert(ignore_permissions=True)
		return batch.name

	def _receive_sealed(self, item, batch_no, qty=1, rate=250, uom=PACK_UOM):
		factor = get_conversion_factor(item, uom)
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
						"uom": uom,
						"conversion_factor": factor,
						"basic_rate": flt(rate) / factor,
						"batch_no": batch_no,
						"use_serial_batch_fields": 1,
					}
				],
			}
		)
		se.insert(ignore_permissions=True)
		se.submit()
		return se

	def _make_employee(self, prefix):
		return (
			frappe.get_doc(
				{
					"doctype": "Employee",
					"first_name": prefix,
					"company": COMPANY,
					"status": "Active",
					"gender": "Male",
					"date_of_birth": add_days(today(), -10000),
					"date_of_joining": today(),
				}
			)
			.insert(ignore_if_duplicate=True)
			.name
		)

	def _open_pack(self, item, sealed_batch, sealed_uom=PACK_UOM):
		pack = frappe.get_doc(
			{
				"doctype": "Stock Consumption",
				"naming_series": "NBSSC-.YYYY./.####",
				"company": COMPANY,
				"posting_date": today(),
				"transaction_type": "Open Pack",
				"source_warehouse": WAREHOUSE,
				"sealed_item": item,
				"sealed_batch": sealed_batch,
				"sealed_uom": sealed_uom,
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

	def _make_sales_order(self, customer, item_code, submit=True):
		sales_order = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"company": COMPANY,
				"customer": customer,
				"transaction_date": today(),
				"delivery_date": add_days(today(), 1),
				"currency": frappe.db.get_value("Company", COMPANY, "default_currency") or "USD",
				"conversion_rate": 1,
				"items": [
					{
						"item_code": item_code,
						"qty": 1,
						"uom": SUB_UOM,
						"rate": 100,
						"warehouse": WAREHOUSE,
					}
				],
			}
		)
		sales_order.insert(ignore_permissions=True)
		if submit:
			sales_order.submit()
		return sales_order.name

	def _batch_available(self, item, batch_no):
		value = frappe.db.sql(
			"""
			select coalesce(sum(sbe.qty), 0)
			from `tabSerial and Batch Entry` sbe
			inner join `tabSerial and Batch Bundle` sbb on sbb.name = sbe.parent
			where sbb.item_code = %(item)s and sbb.warehouse = %(warehouse)s
				and sbe.batch_no = %(batch)s and sbb.docstatus = 1
				and ifnull(sbb.is_cancelled, 0) = 0
			""",
			{"item": item, "warehouse": self.opened_warehouse, "batch": batch_no},
		)
		return flt(value[0][0]) if value else 0.0
