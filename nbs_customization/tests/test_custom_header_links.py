# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import today

from nbs_customization.tests.sales_doubles import (
	COMPANY,
	_pick,
	ensure_test_customer,
	ensure_test_item,
	ensure_test_supplier,
	make_test_purchase_order,
	make_test_sales_order,
)


class TestCustomHeaderLinks(IntegrationTestCase):
	def _sales_invoice(self, orders):
		si = frappe.new_doc("Sales Invoice")
		si.company = COMPANY
		si.customer = ensure_test_customer("_Test Header Customer")
		si.posting_date = today()
		si.set_posting_time = 1
		si.currency = frappe.db.get_value("Company", COMPANY, "default_currency") or "INR"
		si.conversion_rate = 1
		for order in orders:
			si.append(
				"items",
				{
					"item_code": order.items[0].item_code,
					"qty": 1,
					"rate": 100,
					"price_list_rate": 100,
					"uom": order.items[0].uom,
					"stock_uom": order.items[0].stock_uom,
					"conversion_factor": order.items[0].conversion_factor,
					"sales_order": order.name,
					"so_detail": order.items[0].name,
					"income_account": _pick(
						"Account", "Sales - _TC", company=COMPANY, root_type="Income", is_group=0
					),
					"cost_center": _pick(
						"Cost Center", "_Test Cost Center - _TC", company=COMPANY, is_group=0
					),
				},
			)
		si.insert(ignore_permissions=True)
		si.submit()
		return si

	def _purchase_invoice(self, orders):
		ensure_test_supplier()
		pi = frappe.new_doc("Purchase Invoice")
		pi.company = COMPANY
		pi.supplier = "_Test Supplier"
		pi.posting_date = today()
		pi.set_posting_time = 1
		pi.currency = "INR"
		pi.conversion_rate = 1
		for order in orders:
			pi.append(
				"items",
				{
					"item_code": order.items[0].item_code,
					"qty": 1,
					"rate": 100,
					"price_list_rate": 100,
					"uom": order.items[0].uom,
					"stock_uom": order.items[0].stock_uom,
					"conversion_factor": order.items[0].conversion_factor,
					"purchase_order": order.name,
					"po_detail": order.items[0].name,
					"expense_account": _pick(
						"Account",
						"Cost of Goods Sold - _TC",
						company=COMPANY,
						root_type="Expense",
						is_group=0,
					),
					"cost_center": _pick(
						"Cost Center", "_Test Cost Center - _TC", company=COMPANY, is_group=0
					),
				},
			)
		pi.insert(ignore_permissions=True)
		pi.submit()
		return pi

	def test_sales_invoice_keeps_first_sales_order(self):
		first = make_test_sales_order(
			rate=100, customer="_Test Header Customer", item_code="_Test Header Item 1"
		)
		second = make_test_sales_order(
			rate=100, customer="_Test Header Customer", item_code="_Test Header Item 2"
		)
		si = self._sales_invoice([first, second])
		self.assertEqual(si.custom_sales_order, first.name)

	def test_purchase_invoice_keeps_first_purchase_order(self):
		ensure_test_supplier()
		first = make_test_purchase_order(rate=100, item_code="_Test Header Item 1")
		second = make_test_purchase_order(rate=100, item_code="_Test Header Item 2")
		pi = self._purchase_invoice([first, second])
		self.assertEqual(pi.custom_purchase_order, first.name)

	def test_zero_refs_clear_header_links(self):
		from nbs_customization.controllers.purchase_invoice import _set_custom_purchase_order
		from nbs_customization.controllers.sales_invoice import _set_custom_sales_order

		si = frappe.new_doc("Sales Invoice")
		si.custom_sales_order = "stale"
		pi = frappe.new_doc("Purchase Invoice")
		pi.custom_purchase_order = "stale"
		_set_custom_sales_order(si)
		_set_custom_purchase_order(pi)
		self.assertIsNone(si.custom_sales_order)
		self.assertIsNone(pi.custom_purchase_order)
