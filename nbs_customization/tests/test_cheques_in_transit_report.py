# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe.tests import IntegrationTestCase

from nbs_customization.controllers.check_clearing import get_cheques_in_transit_accounts
from nbs_customization.nbs_customization.report.cheques_in_transit.cheques_in_transit import (
	_returned_gl_condition,
	_returned_sources,
	execute,
)
from nbs_customization.tests.test_check_clearing import (
	COMPANY,
	_account_balance,
	_ensure_test_setup,
	_make_check_expense,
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

	def _clear_expense(self, exp):
		return frappe.call(
			"nbs_customization.nbs_customization.doctype.expense.expense.mark_expense_check_cleared",
			name=exp.name,
			destination_account="_Test Bank - _TC",
		)

	def _return_expense(self, exp):
		return frappe.call(
			"nbs_customization.nbs_customization.doctype.expense.expense.mark_expense_check_returned",
			name=exp.name,
		)

	def test_returned_direct_expense_appears_when_requested(self):
		exp = _make_check_expense()
		self._clear_expense(exp)
		self._return_expense(exp)

		_columns, rows = execute({"company": COMPANY})
		self.assertNotIn(exp.name, {row["name"] for row in rows})

		_columns, rows = execute({"company": COMPANY, "include_returned": 1})
		row = next(row for row in rows if row["name"] == exp.name)
		self.assertEqual(row["status"], "Returned")

	def test_returned_condition_matches_available_sources(self):
		self.assertEqual(_returned_sources(set()), ["pe.check_returned"])
		self.assertEqual(
			_returned_sources({"tabExpense"}),
			["pe.check_returned", "exp.check_returned"],
		)
		self.assertEqual(
			_returned_sources({"tabExpense", "tabCommission Payout"}),
			["pe.check_returned", "exp.check_returned", "cp.check_returned"],
		)

		condition = _returned_gl_condition(["pe.check_returned"])
		self.assertIn("pe.check_returned", condition)
		self.assertNotIn("exp.", condition)
		self.assertNotIn("cp.", condition)

	def test_open_cleared_returned_and_filters(self):
		open_in = _make_check_pe("Receive", reference_no="OPEN-IN")
		open_out = _make_check_pe("Pay", reference_no="OPEN-OUT")
		cleared = _make_check_pe("Receive", reference_no="CLEARED-IN")
		self._clear(cleared)
		cleared.reload()
		returned = _make_check_pe("Pay", reference_no="RETURNED-OUT")
		self._return(returned)

		_columns, rows = execute({"company": COMPANY})
		names = {row["name"] for row in rows}
		self.assertIn(open_in.name, names)
		self.assertIn(open_out.name, names)
		self.assertNotIn(cleared.name, names)
		self.assertNotIn(returned.name, names)
		self.assertNotIn(cleared.clearing_journal_entry, names)
		self.assertFalse(any(row["source_doctype"] == "Journal Entry" for row in rows))

		_columns, rows = execute({"company": COMPANY, "include_cleared": 1})
		cleared_row = next(row for row in rows if row["name"] == cleared.name)
		self.assertEqual(cleared_row["status"], "Cleared")
		self.assertNotIn(cleared.clearing_journal_entry, {row["name"] for row in rows})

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

	def test_clearing_accounts_are_company_scoped(self):
		accounts = get_cheques_in_transit_accounts(COMPANY)
		self.assertTrue(accounts)
		for account in accounts:
			self.assertEqual(
				frappe.db.get_value("Account", account.name, "company"),
				COMPANY,
			)

	def test_report_amount_ties_to_clearing_gl(self):
		pe = _make_check_pe("Receive", amount=1234.0, reference_no="GL-TIE")
		_columns, rows = execute({"company": COMPANY})
		row = next(row for row in rows if row["name"] == pe.name)
		self.assertEqual(row["amount"], 1234.0)
		clearing = frappe.get_doc("Mode of Payment", "Check").clearing_account_inward
		self.assertEqual(_account_balance(clearing, pe.name), 1234.0)
