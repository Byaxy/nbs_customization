# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, today

from nbs_customization.stock.consumption import before_validate
from nbs_customization.stock.setup import ensure_stock_consumption_setup
from nbs_customization.tests.placement_fixtures import (
	COMPANY,
	WAREHOUSE,
	make_analyzer,
	make_customer,
	make_serial,
)


def _account_for(company, account_name):
	return frappe.db.get_value("Account", {"company": company, "account_name": account_name}, "name")


def _reason_account_row(reason_name, company=COMPANY):
	reason = frappe.get_doc("Stock Consumption Reason", reason_name)
	for row in reason.accounts:
		if row.company == company:
			return row
	frappe.throw(f"Missing account row for {reason_name} and {company}")


class TestStockConsumption(IntegrationTestCase):
	def setUp(self):
		ensure_stock_consumption_setup()

	def test_setup_seeds_types_reasons_and_accounts(self):
		for stock_entry_type, purpose in (
			("Internal Consumption", "Material Issue"),
			("Free Trial Issue", "Material Issue"),
			("Open Pack", "Repack"),
			("Opened Pack Write-off", "Material Issue"),
		):
			self.assertEqual(frappe.db.get_value("Stock Entry Type", stock_entry_type, "purpose"), purpose)

		self.assertEqual(frappe.db.get_value("Stock Entry Type", "Internal Consumption", "is_standard"), 0)
		self.assertTrue(frappe.db.exists("Stock Consumption Reason", "Calibration"))
		self.assertTrue(frappe.db.exists("Stock Consumption Reason", "Customer trial"))

		for account_name in ("Internal Consumption", "Customer Trial Issues", "Opened Pack Residue"):
			account = _account_for(COMPANY, account_name)
			self.assertTrue(account)
			self.assertEqual(frappe.db.get_value("Account", account, "is_group"), 0)
			self.assertEqual(
				frappe.db.get_value("Account", account, "parent_account"),
				_account_for(COMPANY, "Stock Consumed Not Sold"),
			)

	def test_reason_resolves_company_accounts(self):
		reason = frappe.get_doc("Stock Consumption Reason", "Customer trial")
		companies = [row.company for row in reason.accounts]
		self.assertIn(COMPANY, companies)
		if len(frappe.get_all("Company", limit=2)) > 1:
			self.assertGreaterEqual(len(companies), 2)

		for company in companies:
			row = _reason_account_row("Customer trial", company)
			self.assertEqual(frappe.db.get_value("Account", row.expense_account, "company"), company)
			self.assertEqual(frappe.db.get_value("Cost Center", row.cost_center, "company"), company)

	def test_free_trial_issue_posts_and_cancel_reverses(self):
		item = self._make_item("_TST-SC-FT")
		self._receive_stock(item, qty=10, rate=100)
		customer = make_customer("_TST-SC-FT")

		se = self._make_consumption_entry(
			"Free Trial Issue",
			"Customer trial",
			item,
			qty=5,
			custom_customer=customer.name,
		)
		expected_account = _reason_account_row("Customer trial").expense_account
		expected_cost_center = _reason_account_row("Customer trial").cost_center

		rows = se.items
		self.assertEqual(rows[0].expense_account, expected_account)
		self.assertEqual(rows[0].cost_center, expected_cost_center)

		gl = self._get_gl(se.name)
		expense_debit = sum(flt(row.debit) for row in gl if row.account == expected_account)
		inventory_credit = sum(flt(row.credit) for row in gl if row.account != expected_account)
		self.assertEqual(flt(expense_debit), 500.0)
		self.assertEqual(flt(inventory_credit), 500.0)
		self.assertTrue(
			all(row.cost_center == expected_cost_center for row in gl if row.account == expected_account)
		)

		se.cancel()
		active_gl = self._get_gl(se.name)
		for row in active_gl:
			self.assertEqual(flt(row.debit) - flt(row.credit), 0.0)

	def test_internal_consumption_sets_reason_account(self):
		item = self._make_item("_TST-SC-IC")
		self._receive_stock(item, qty=10, rate=50)

		se = self._make_consumption_entry(
			"Internal Consumption",
			"Repair and service",
			item,
			qty=2,
		)
		row = _reason_account_row("Repair and service")
		self.assertEqual(se.items[0].expense_account, row.expense_account)
		self.assertEqual(se.items[0].cost_center, row.cost_center)

	def test_reason_account_overrides_stock_adjustment(self):
		item = self._make_item("_TST-SC-OVR")
		self._receive_stock(item, qty=5, rate=20)
		stock_adjustment = frappe.get_cached_value("Company", COMPANY, "stock_adjustment_account")

		doc = self._draft_consumption(
			"Internal Consumption",
			"Testing and QC",
			item,
			qty=1,
		)
		doc.items[0].expense_account = stock_adjustment
		doc.insert()
		reason_row = _reason_account_row("Testing and QC")
		self.assertEqual(doc.items[0].expense_account, reason_row.expense_account)

	def test_plain_material_issue_keeps_stock_adjustment(self):
		item = self._make_item("_TST-SC-PLAIN")
		self._receive_stock(item, qty=5, rate=20)
		stock_adjustment = frappe.get_cached_value("Company", COMPANY, "stock_adjustment_account")

		se = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Issue",
				"company": COMPANY,
				"items": [
					{
						"item_code": item,
						"qty": 1,
						"transfer_qty": 1,
						"uom": "Nos",
						"s_warehouse": WAREHOUSE,
						"expense_account": stock_adjustment,
					}
				],
			}
		).insert()
		self.assertEqual(se.items[0].expense_account, stock_adjustment)

	def test_missing_context_is_refused(self):
		item = self._make_item("_TST-SC-MIS")
		self._receive_stock(item, qty=5, rate=20)

		doc = self._draft_consumption("Internal Consumption", "Repair and service", item, qty=1)
		doc.custom_consumption_reason = None
		with self.assertRaises(frappe.ValidationError):
			doc.insert()

		customer_doc = self._draft_consumption("Free Trial Issue", "Customer trial", item, qty=1)
		with self.assertRaises(frappe.ValidationError):
			customer_doc.insert()

		calibration_doc = self._draft_consumption("Internal Consumption", "Calibration", item, qty=1)
		with self.assertRaises(frappe.ValidationError):
			calibration_doc.insert()

		mismatch_doc = self._draft_consumption("Internal Consumption", "Customer trial", item, qty=1)
		with self.assertRaises(frappe.ValidationError):
			mismatch_doc.insert()

	def test_trial_outcome_is_editable_after_submit(self):
		item = self._make_item("_TST-SC-ED")
		self._receive_stock(item, qty=5, rate=100)
		customer = make_customer("_TST-SC-ED")

		se = self._make_consumption_entry(
			"Free Trial Issue",
			"Customer trial",
			item,
			qty=1,
			custom_customer=customer.name,
		)
		se.reload()
		self.assertEqual(se.custom_trial_outcome, "Pending")

		se.custom_trial_outcome = "Converted"
		se.save(ignore_permissions=True)
		se.reload()
		self.assertEqual(se.custom_trial_outcome, "Converted")

	def test_internal_consumption_stock_entry_requires_technician_with_analyzer(self):
		item = self._make_item("_TST-SC-TECH")
		self._receive_stock(item, qty=5, rate=20)
		analyzer = make_analyzer("_TST-SC-TECHA")
		serial = make_serial(analyzer["item"].name, WAREHOUSE, "_TST-SC-TECH-SN")
		employee = frappe.get_doc(
			{
				"doctype": "Employee",
				"first_name": "_TST-SC-TECH-EMP",
				"company": COMPANY,
				"status": "Active",
				"gender": "Male",
				"date_of_birth": "1990-01-01",
				"date_of_joining": today(),
			}
		).insert(ignore_if_duplicate=True)

		doc = self._draft_consumption(
			"Internal Consumption",
			"Repair and service",
			item,
			qty=1,
			custom_analyzer_type="Serial No",
			custom_analyzer=serial.serial_no,
		)
		with self.assertRaises(frappe.ValidationError) as context:
			doc.insert()
		self.assertIn("Technician", str(context.exception))

		doc.custom_technician = employee.name
		doc.insert()
		self.assertEqual(doc.custom_technician, employee.name)

	def test_asset_repair_material_issue_is_tagged(self):
		doc = frappe._dict(
			{
				"asset_repair": "AR-TEST",
				"stock_entry_type": "Material Issue",
				"custom_consumption_reason": None,
				"purpose": None,
				"company": COMPANY,
				"items": [frappe._dict(expense_account=None, cost_center=None)],
			}
		)
		before_validate(doc)

		row = _reason_account_row("Repair and service")
		self.assertEqual(doc.stock_entry_type, "Internal Consumption")
		self.assertEqual(doc.custom_consumption_reason, "Repair and service")
		self.assertEqual(doc.purpose, "Material Issue")
		self.assertEqual(doc["items"][0].expense_account, row.expense_account)
		self.assertEqual(doc["items"][0].cost_center, row.cost_center)

	# ------------------------------------------------------------------
	# Helpers
	# ------------------------------------------------------------------

	def _make_item(self, prefix):
		item_code = f"{prefix}-ITEM"
		if frappe.db.exists("Item", item_code):
			return item_code
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": item_code,
				"item_group": "Products",
				"is_stock_item": 1,
				"stock_uom": "Nos",
				"is_sales_item": 1,
				"item_defaults": [{"company": COMPANY, "default_warehouse": WAREHOUSE}],
			}
		).insert()
		return item.name

	def _receive_stock(self, item_code, qty=10, rate=100):
		se = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"company": COMPANY,
				"to_warehouse": WAREHOUSE,
				"items": [
					{
						"item_code": item_code,
						"qty": qty,
						"transfer_qty": qty,
						"uom": "Nos",
						"basic_rate": rate,
					}
				],
			}
		).insert()
		se.submit()
		return se

	def _draft_consumption(self, stock_entry_type, reason, item_code, qty=1, **kwargs):
		data = {
			"doctype": "Stock Entry",
			"stock_entry_type": stock_entry_type,
			"company": COMPANY,
			"custom_consumption_reason": reason,
			"posting_date": today(),
			"items": [
				{
					"item_code": item_code,
					"qty": qty,
					"transfer_qty": qty,
					"uom": "Nos",
					"s_warehouse": WAREHOUSE,
				}
			],
			**kwargs,
		}
		return frappe.get_doc(data)

	def _make_consumption_entry(self, stock_entry_type, reason, item_code, qty=1, **kwargs):
		doc = self._draft_consumption(stock_entry_type, reason, item_code, qty, **kwargs)
		doc.insert()
		doc.submit()
		return doc

	def _get_gl(self, stock_entry_name):
		return frappe.get_all(
			"GL Entry",
			filters={
				"voucher_type": "Stock Entry",
				"voucher_no": stock_entry_name,
				"is_cancelled": 0,
			},
			fields=["account", "debit", "credit", "cost_center"],
		)
