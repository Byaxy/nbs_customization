# Copyright (c) 2026, Charles Byakutaga/NBS and Contributors
# See license.txt

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, getdate

from nbs_customization.nbs_customization.page.daily_income_expense.account_movements import (
	get_account_movements,
)
from nbs_customization.nbs_customization.page.daily_income_expense.balances import (
	_filter_permitted_accounts,
	get_cash_bank_balances,
)
from nbs_customization.nbs_customization.page.daily_income_expense.daily_income_expense import (
	get_data,
)
from nbs_customization.tests.sales_doubles import (
	ensure_mop_default,
	ensure_test_customer,
	make_test_sales_invoice,
)
from nbs_customization.tests.test_check_clearing import _ensure_test_setup


class IntegrationTestAccountMovements(IntegrationTestCase):
	COMPANY = "_Test Company"
	BANK = "_Test Bank - _TC"
	CASH = "Cash - _TC"
	CIT_IN = "Cheques in Transit - Inward - _TC"
	CIT_OUT = "Cheques in Transit - Outward - _TC"
	EQUITY = "Opening Balance Equity - _TC"
	EXPENSE_ACCOUNT = "Loyalty - _TC"
	FROM_DATE = getdate("2026-01-15")
	TO_DATE = getdate("2026-01-15")
	BEFORE_DATE = getdate("2026-01-14")

	def setUp(self):
		super().setUp()
		_ensure_test_setup()
		ensure_mop_default("Wire Transfer", self.COMPANY, self.BANK)
		self.created = []

	def _track(self, doc):
		self.created.append(doc)
		return doc

	def _opening(self):
		je = frappe.new_doc("Journal Entry")
		je.voucher_type = "Journal Entry"
		je.company = self.COMPANY
		je.posting_date = self.BEFORE_DATE
		je.user_remark = "Account movements opening"
		je.append(
			"accounts",
			{
				"account": self.BANK,
				"debit_in_account_currency": 1000,
				"credit_in_account_currency": 0,
			},
		)
		je.append(
			"accounts",
			{
				"account": self.CASH,
				"debit_in_account_currency": 500,
				"credit_in_account_currency": 0,
			},
		)
		je.append(
			"accounts",
			{
				"account": self.EQUITY,
				"debit_in_account_currency": 0,
				"credit_in_account_currency": 1500,
			},
		)
		je.insert(ignore_permissions=True)
		je.submit()
		return self._track(je)

	def _open_check(self, amount=200, reference_no="OPEN-BF"):
		from erpnext.accounts.party import get_party_account

		if not frappe.db.exists("Bank", "ECOBANK"):
			frappe.get_doc({"doctype": "Bank", "bank_name": "ECOBANK"}).insert(ignore_if_duplicate=True)

		customer = ensure_test_customer("_Test Customer")
		party_account = get_party_account("Customer", customer, self.COMPANY)
		pe = frappe.get_doc(
			{
				"doctype": "Payment Entry",
				"payment_type": "Receive",
				"posting_date": self.BEFORE_DATE,
				"company": self.COMPANY,
				"mode_of_payment": "Check",
				"party_type": "Customer",
				"party": customer,
				"paid_from": party_account,
				"paid_to": self.CIT_IN,
				"paid_amount": amount,
				"received_amount": amount,
				"reference_no": reference_no,
				"reference_date": self.BEFORE_DATE,
				"check_bank": "ECOBANK",
			}
		)
		pe.insert(ignore_permissions=True)
		pe.submit()
		return self._track(pe)

	def _receipt(self, amount=100):
		si = make_test_sales_invoice(posting_date=self.FROM_DATE, rate=amount, qty=1)
		self._track(si)

		from erpnext.accounts.doctype.payment_entry.payment_entry import (
			get_payment_entry,
		)

		pe = get_payment_entry("Sales Invoice", si.name)
		pe.posting_date = self.FROM_DATE
		pe.paid_to = self.BANK
		pe.mode_of_payment = "Wire Transfer"
		pe.reference_no = "MOV-RCV-001"
		pe.reference_date = self.FROM_DATE
		pe.insert(ignore_permissions=True)
		pe.submit()
		return self._track(pe)

	def _direct_expense(self, amount=30):
		category = "Test Account Movements Category"
		if not frappe.db.exists("Expense Category", category):
			doc = frappe.get_doc(
				{
					"doctype": "Expense Category",
					"category_name": category,
					"expense_account": self.EXPENSE_ACCOUNT,
				}
			)
			doc.insert(ignore_permissions=True)

		doc = frappe.new_doc("Expense")
		doc.update(
			{
				"company": self.COMPANY,
				"expense_date": self.FROM_DATE,
				"expense_description": "Test Account Movements Expense",
				"amount": amount,
				"payee": "Test Movement Payee",
				"expense_category": category,
				"payment_type": "Direct Payment",
				"mode_of_payment": "Cash",
				"paid_from": self.CASH,
			}
		)
		doc.insert(ignore_permissions=True)
		doc.submit()
		return self._track(doc)

	def _transfer(self, amount=50):
		je = frappe.new_doc("Journal Entry")
		je.voucher_type = "Journal Entry"
		je.company = self.COMPANY
		je.posting_date = self.FROM_DATE
		je.user_remark = "Move to cash"
		je.append(
			"accounts",
			{
				"account": self.CASH,
				"debit_in_account_currency": amount,
				"credit_in_account_currency": 0,
			},
		)
		je.append(
			"accounts",
			{
				"account": self.BANK,
				"debit_in_account_currency": 0,
				"credit_in_account_currency": amount,
			},
		)
		je.insert(ignore_permissions=True)
		je.submit()
		return self._track(je)

	def _transfer_with_fee(self, amount=100, fee=5):
		je = frappe.new_doc("Journal Entry")
		je.voucher_type = "Journal Entry"
		je.company = self.COMPANY
		je.posting_date = self.FROM_DATE
		je.user_remark = "Move to cash with fee"
		je.append(
			"accounts",
			{
				"account": self.CASH,
				"debit_in_account_currency": amount,
				"credit_in_account_currency": 0,
			},
		)
		je.append(
			"accounts",
			{
				"account": self.EXPENSE_ACCOUNT,
				"debit_in_account_currency": fee,
				"credit_in_account_currency": 0,
			},
		)
		je.append(
			"accounts",
			{
				"account": self.BANK,
				"debit_in_account_currency": 0,
				"credit_in_account_currency": amount + fee,
			},
		)
		je.insert(ignore_permissions=True)
		je.submit()
		return self._track(je)

	def _cheque_receipt(self, amount=500):
		je = frappe.new_doc("Journal Entry")
		je.voucher_type = "Journal Entry"
		je.company = self.COMPANY
		je.posting_date = self.FROM_DATE
		je.user_remark = "Cheque receipt"
		je.append(
			"accounts",
			{
				"account": self.CIT_IN,
				"debit_in_account_currency": amount,
				"credit_in_account_currency": 0,
			},
		)
		je.append(
			"accounts",
			{
				"account": self.EQUITY,
				"debit_in_account_currency": 0,
				"credit_in_account_currency": amount,
			},
		)
		je.insert(ignore_permissions=True)
		je.submit()
		return self._track(je)

	def _cheque_clearing(self, amount=500):
		je = frappe.new_doc("Journal Entry")
		je.voucher_type = "Bank Entry"
		je.company = self.COMPANY
		je.posting_date = self.FROM_DATE
		je.cheque_no = "MOV-CHQ-001"
		je.cheque_date = self.FROM_DATE
		je.user_remark = "Cheque clearing test"
		je.append(
			"accounts",
			{
				"account": self.BANK,
				"debit_in_account_currency": amount,
				"credit_in_account_currency": 0,
			},
		)
		je.append(
			"accounts",
			{
				"account": self.CIT_IN,
				"debit_in_account_currency": 0,
				"credit_in_account_currency": amount,
			},
		)
		je.insert(ignore_permissions=True)
		je.submit()
		return self._track(je)

	def _payload(self):
		return get_account_movements(self.COMPANY, str(self.FROM_DATE), str(self.TO_DATE))

	def _row(self, payload, account, voucher_no):
		match = [
			row
			for row in payload["movements"]
			if row["account"] == account and row["voucher_no"] == voucher_no
		]
		self.assertEqual(len(match), 1, f"expected one row for {account} / {voucher_no}, got {match}")
		return match[0]

	def test_balances_transfers_and_cit(self):
		opening = self._opening()
		open_check = self._open_check()
		receipt = self._receipt()
		expense = self._direct_expense()
		transfer = self._transfer()
		self._cheque_receipt()
		clearing = self._cheque_clearing()

		try:
			payload = self._payload()
			summaries = payload["summaries"]

			self.assertEqual(flt(summaries["all"]["money_in"]), 600)
			self.assertEqual(flt(summaries["all"]["money_out"]), 30)
			self.assertEqual(flt(summaries["all"]["transfers_in"]), 550)
			self.assertEqual(flt(summaries["all"]["transfers_out"]), 550)
			self.assertEqual(
				flt(summaries["all"]["carried_forward"]), flt(summaries["all"]["brought_forward"]) + 570
			)

			bank = summaries[self.BANK]
			self.assertEqual(flt(bank["money_in"]), 100)
			self.assertEqual(flt(bank["money_out"]), 0)
			self.assertEqual(flt(bank["transfers_in"]), 500)
			self.assertEqual(flt(bank["transfers_out"]), 50)

			cash = summaries[self.CASH]
			self.assertEqual(flt(cash["money_in"]), 0)
			self.assertEqual(flt(cash["money_out"]), 30)
			self.assertEqual(flt(cash["transfers_in"]), 50)
			self.assertEqual(flt(cash["transfers_out"]), 0)

			cit = summaries["cit"]
			self.assertEqual(flt(cit["money_in"]), 500)
			self.assertEqual(flt(cit["money_out"]), 0)
			self.assertEqual(flt(cit["transfers_in"]), 0)
			self.assertEqual(flt(cit["transfers_out"]), 500)

			# Transfers stay out of the money in/out cards; they are in their own card.
			self.assertEqual(flt(bank["carried_forward"]), flt(bank["brought_forward"]) + 550)
			self.assertEqual(flt(cash["carried_forward"]), flt(cash["brought_forward"]) + 20)
			self.assertEqual(flt(cit["carried_forward"]), flt(cit["brought_forward"]))

			# Each side of a transfer is rendered with the other tracked account.
			bank_transfer = self._row(payload, self.BANK, transfer.name)
			self.assertEqual(bank_transfer["is_transfer"], 1)
			self.assertEqual(bank_transfer["dir_label"], "To")
			self.assertEqual(bank_transfer["other_accounts"], [self.CASH])
			self.assertEqual(bank_transfer["description"], "Move to cash")

			cash_transfer = self._row(payload, self.CASH, transfer.name)
			self.assertEqual(cash_transfer["is_transfer"], 1)
			self.assertEqual(cash_transfer["dir_label"], "From")
			self.assertEqual(cash_transfer["other_accounts"], [self.BANK])

			# Cheque clearing is a transfer from CIT to bank.
			bank_clearing = self._row(payload, self.BANK, clearing.name)
			self.assertEqual(bank_clearing["is_transfer"], 1)
			self.assertEqual(bank_clearing["other_accounts"], [payload["tabs"][-1]["name"]])
			cit_clearing = self._row(payload, self.CIT_IN, clearing.name)
			self.assertEqual(cit_clearing["is_transfer"], 1)
			self.assertEqual(cit_clearing["other_accounts"], [self.BANK])

			# Open cheques before the period are disclosed from the CIT BF row.
			outstanding = payload["cit_outstanding"]
			self.assertEqual(outstanding["count"], 1)
			self.assertEqual(flt(outstanding["total_in"]), 200)
			self.assertEqual(outstanding["cheques"][0]["voucher_no"], open_check.name)
			self.assertEqual(outstanding["cheques"][0]["direction"], "In")
			self.assertAlmostEqual(
				flt(outstanding["other"]),
				flt(outstanding["brought_forward"]) - flt(outstanding["total_in"]),
			)

			# CIT combines inward and outward into one synthetic row/tab.
			cit_balance = next(row for row in payload["balance_rows"] if row["id"] == "cit")
			self.assertEqual(flt(cit_balance["money_in"]), 500)
			self.assertEqual(flt(cit_balance["money_out"]), 500)
			self.assertEqual(flt(cit_balance["carried_forward"]), flt(cit_balance["brought_forward"]))

			grand = next(row for row in payload["balance_rows"] if row["kind"] == "grand")
			self.assertEqual(
				flt(grand["carried_forward"]),
				flt(summaries["all"]["carried_forward"]),
			)

			# Linked refs and expense description.
			receipt_row = self._row(payload, self.BANK, receipt.name)
			self.assertEqual(receipt_row["refs"][0]["ref_doctype"], "Sales Invoice")
			self.assertEqual(receipt_row["refs"][0]["ref_name"], receipt.references[0].reference_name)

			expense_row = self._row(payload, self.CASH, expense.journal_entry)
			self.assertEqual(expense_row["description"], "Test Account Movements Expense")
			self.assertEqual(expense_row["refs"][0]["ref_doctype"], "Expense")
			self.assertEqual(expense_row["refs"][0]["ref_name"], expense.name)

			# Balance table money in/out must equal the old day movement.
			balances, _total = get_cash_bank_balances(self.COMPANY, self.FROM_DATE, self.TO_DATE)
			for balance in balances:
				table_row = next(row for row in payload["balance_rows"] if row["id"] == balance.account)
				self.assertAlmostEqual(
					flt(table_row["money_in"]) - flt(table_row["money_out"]),
					flt(balance["day_movement"]),
					places=2,
				)

			# Last running balance ties to the GL for each physical account.
			last_bank = self._row(payload, self.BANK, clearing.name)
			self.assertEqual(
				flt(last_bank["balance"]),
				flt(summaries[self.BANK]["carried_forward"]),
			)
			last_cash = self._row(payload, self.CASH, transfer.name)
			self.assertEqual(
				flt(last_cash["balance"]),
				flt(summaries[self.CASH]["carried_forward"]),
			)
			self.assertEqual(
				flt(cit_clearing["group_balance"]),
				flt(summaries["cit"]["carried_forward"]),
			)
			self._assert_gl_balance(self.BANK, summaries[self.BANK]["carried_forward"])
			self._assert_gl_balance(self.CASH, summaries[self.CASH]["carried_forward"])
		finally:
			self._cleanup(opening)

	def test_transfer_with_fee_is_split(self):
		opening = self._opening()
		transfer = self._transfer_with_fee()

		try:
			payload = self._payload()
			summaries = payload["summaries"]

			self.assertEqual(flt(summaries["all"]["money_out"]), 5)
			self.assertEqual(flt(summaries["all"]["transfers_in"]), 100)
			self.assertEqual(flt(summaries["all"]["transfers_out"]), 100)
			self.assertEqual(
				flt(summaries["all"]["carried_forward"]),
				flt(summaries["all"]["brought_forward"]) - 5,
			)

			bank = summaries[self.BANK]
			self.assertEqual(flt(bank["money_out"]), 5)
			self.assertEqual(flt(bank["transfers_out"]), 100)

			cash = summaries[self.CASH]
			self.assertEqual(flt(cash["money_in"]), 0)
			self.assertEqual(flt(cash["transfers_in"]), 100)

			bank_row = self._row(payload, self.BANK, transfer.name)
			self.assertEqual(bank_row["is_transfer"], 1)
			self.assertEqual(flt(bank_row["money_out"]), 105)
			self.assertEqual(flt(bank_row["transfer_money_out"]), 100)
			self.assertEqual(flt(bank_row["external_money_out"]), 5)
			self.assertEqual(bank_row["other_accounts"], [self.CASH])

			cash_row = self._row(payload, self.CASH, transfer.name)
			self.assertEqual(flt(cash_row["transfer_money_in"]), 100)
			self.assertEqual(flt(cash_row["external_money_in"]), 0)

			balance_bank = next(row for row in payload["balance_rows"] if row["id"] == self.BANK)
			self.assertEqual(flt(balance_bank["money_out"]), 105)
		finally:
			self._cleanup(opening)

	def test_permitted_account_filter_keeps_more_than_twenty(self):
		names = frappe.get_all("Account", pluck="name", limit=25)
		self.assertGreaterEqual(len(names), 25)

		rows = [frappe._dict(account=name) for name in names]
		filtered = _filter_permitted_accounts(rows)
		self.assertEqual(len(filtered), len(names))

	def test_company_permission_enforced(self):
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": "movement-permission@example.com",
				"first_name": "Movement Permission",
				"send_welcome_email": 0,
				"roles": [{"role": "Accounts User"}],
			}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": user.name,
				"allow": "Company",
				"for_value": "_Test Company 1",
			}
		).insert(ignore_permissions=True)

		try:
			frappe.set_user(user.name)
			with self.assertRaises(frappe.PermissionError):
				get_account_movements(self.COMPANY, str(self.FROM_DATE), str(self.TO_DATE))
			with self.assertRaises(frappe.PermissionError):
				get_data(self.COMPANY, str(self.FROM_DATE), str(self.TO_DATE))
		finally:
			frappe.set_user("Administrator")

	def _assert_gl_balance(self, account, expected):
		actual = frappe.db.sql(
			"""
			SELECT SUM(debit_in_account_currency - credit_in_account_currency)
			FROM `tabGL Entry`
			WHERE company = %(company)s
				AND docstatus = 1
				AND is_cancelled = 0
				AND posting_date <= %(to_date)s
				AND account = %(account)s
			""",
			{"company": self.COMPANY, "to_date": self.TO_DATE, "account": account},
		)[0][0]
		self.assertAlmostEqual(flt(actual), flt(expected), places=2)

	def _cleanup(self, opening):
		for doc in reversed(self.created):
			try:
				if doc.doctype == "Expense":
					if doc.docstatus == 1:
						doc.cancel()
					continue
				doc.reload()
				if doc.docstatus == 1:
					doc.cancel()
			except Exception:
				pass
