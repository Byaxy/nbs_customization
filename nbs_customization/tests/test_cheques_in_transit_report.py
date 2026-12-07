# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe.tests import IntegrationTestCase

from nbs_customization.nbs_customization.report.cheques_in_transit.cheques_in_transit import execute
from nbs_customization.tests.test_check_clearing import (
	COMPANY,
	_account_balance,
	_ensure_test_setup,
	_make_check_pe,
)


class TestChequesInTransitReport(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		_ensure_test_setup()

	def _clear(self, pe):
		return frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_cleared",
			name=pe.name,
			destination_account="_Test Bank - _TC",
		)

	def _return(self, pe):
		return frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_returned",
			name=pe.name,
		)

	def test_open_cleared_returned_and_filters(self):
		open_in = _make_check_pe("Receive", reference_no="OPEN-IN")
		open_out = _make_check_pe("Pay", reference_no="OPEN-OUT")
		cleared = _make_check_pe("Receive", reference_no="CLEARED-IN")
		self._clear(cleared)
		returned = _make_check_pe("Pay", reference_no="RETURNED-OUT")
		self._return(returned)

		_columns, rows = execute({"company": COMPANY})
		names = {row["name"] for row in rows}
		self.assertIn(open_in.name, names)
		self.assertIn(open_out.name, names)
		self.assertNotIn(cleared.name, names)
		self.assertNotIn(returned.name, names)

		_columns, rows = execute({"company": COMPANY, "include_cleared": 1})
		cleared_row = next(row for row in rows if row["name"] == cleared.name)
		self.assertEqual(cleared_row["status"], "Cleared")

		_columns, rows = execute({"company": COMPANY, "include_returned": 1})
		returned_row = next(row for row in rows if row["name"] == returned.name)
		self.assertEqual(returned_row["status"], "Returned")

		_columns, rows = execute({"company": COMPANY, "payment_type": "Receive"})
		self.assertTrue(rows)
		self.assertTrue(all(row["direction"] == "Inward" for row in rows))

		_columns, rows = execute({"company": COMPANY, "reference_no": "OPEN-IN"})
		self.assertEqual({row["name"] for row in rows}, {open_in.name})

		inward = frappe.get_doc("Mode of Payment", "Check").clearing_account_inward
		_columns, rows = execute({"company": COMPANY, "account": inward})
		self.assertTrue(rows)
		self.assertTrue(all(row["clearing_account"] == inward for row in rows))

	def test_report_amount_ties_to_clearing_gl(self):
		pe = _make_check_pe("Receive", amount=1234.0, reference_no="GL-TIE")
		_columns, rows = execute({"company": COMPANY})
		row = next(row for row in rows if row["name"] == pe.name)
		self.assertEqual(row["amount"], 1234.0)
		clearing = frappe.get_doc("Mode of Payment", "Check").clearing_account_inward
		self.assertEqual(_account_balance(clearing, pe.name), 1234.0)
