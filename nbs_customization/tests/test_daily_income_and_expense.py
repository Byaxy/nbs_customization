# Copyright (c) 2026, Charles Byakutaga/NBS and Contributors
# See license.txt

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, getdate

from nbs_customization.nbs_customization.page.daily_income_expense.daily_income_expense import (
	get_data,
)
from nbs_customization.tests.sales_doubles import ensure_mop_default


class IntegrationTestDailyIncomeAndExpense(IntegrationTestCase):
	COMPANY = "_Test Company"
	BANK = "_Test Bank - _TC"
	CASH = "Cash - _TC"
	EXPENSE_ACCOUNT = "Loyalty - _TC"
	EQUITY = "Opening Balance Equity - _TC"
	REPORT_DATE = getdate("2026-01-15")

	# ------------------------------------------------------------------ #
	# Fixtures                                                            #
	# ------------------------------------------------------------------ #

	def setUp(self):
		super().setUp()
		# Prod locks paid_from to the MoP default account — the report needs
		# two paying accounts, so Wire Transfer defaults to bank in-test.
		ensure_mop_default("Wire Transfer", self.COMPANY, self.BANK)

	def _seed_bank(self, amount=10000):
		je = frappe.new_doc("Journal Entry")
		je.voucher_type = "Journal Entry"
		je.company = self.COMPANY
		je.posting_date = add_days(self.REPORT_DATE, -1)
		je.user_remark = "seed bank balance for Daily Income and Expense tests"
		je.append(
			"accounts",
			{
				"account": self.EQUITY,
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
		return je

	def _expense_category(self):
		name = "Test Expense Category"
		if not frappe.db.exists("Expense Category", name):
			doc = frappe.new_doc("Expense Category")
			doc.name = name
			doc.category_name = name
			doc.expense_account = self.EXPENSE_ACCOUNT
			doc.insert(ignore_permissions=True)
		return name

	def _direct_expense(self, amount=100):
		doc = frappe.new_doc("Expense")
		doc.update(
			{
				"company": self.COMPANY,
				"expense_date": self.REPORT_DATE,
				"expense_description": "Test Direct Expense",
				"amount": amount,
				"payee": "Test Payee",
				"expense_category": self._expense_category(),
				"payment_type": "Direct Payment",
				"mode_of_payment": "Cash",
				"paid_from": self.CASH,
			}
		)
		doc.insert()
		doc.submit()
		return doc

	def _against_pi_expense(self, pi, amount=150):
		doc = frappe.new_doc("Expense")
		doc.update(
			{
				"company": self.COMPANY,
				"expense_date": self.REPORT_DATE,
				"expense_description": "Test Invoice Payment",
				"amount": amount,
				"payee": "_Test Supplier",
				"payment_type": "Against Purchase Invoice",
				"purchase_invoice": pi.name,
				"mode_of_payment": "Wire Transfer",
				"paid_from": self.BANK,
				"reference_no": "BANK-TRF-001",
				"reference_date": self.REPORT_DATE,
			}
		)
		doc.insert()
		doc.submit()
		return doc

	def _receive_pe(self, si):
		from erpnext.accounts.doctype.payment_entry.payment_entry import (
			get_payment_entry,
		)

		pe = get_payment_entry("Sales Invoice", si.name)
		pe.posting_date = self.REPORT_DATE
		pe.paid_to = self.BANK
		pe.mode_of_payment = "Wire Transfer"
		pe.reference_no = "BANK-RCV-001"
		pe.reference_date = self.REPORT_DATE
		pe.insert(ignore_permissions=True)
		pe.submit()
		return pe

	def _commission_payout(self, si, amount=90.09):
		sales_person = "Test Sales Person"
		if not frappe.db.exists("Sales Person", sales_person):
			frappe.get_doc(
				{
					"doctype": "Sales Person",
					"sales_person_name": sales_person,
					"enabled": 1,
				}
			).insert(ignore_permissions=True)

		sc = frappe.new_doc("Sales Commission")
		sc.company = self.COMPANY
		sc.customer = si.customer
		sc.commission_date = self.REPORT_DATE
		sc.append("commission_sales", {"sale": si.name, "commission_rate": 100})
		sc.append(
			"commission_recipients",
			{"sales_person": sales_person, "allocated_amount": flt(si.grand_total)},
		)
		sc.insert(ignore_permissions=True)
		sc.submit()

		cp = frappe.new_doc("Commission Payout")
		cp.update(
			{
				"company": self.COMPANY,
				"commission": sc.name,
				"commission_recipient": sc.commission_recipients[0].name,
				"payout_date": self.REPORT_DATE,
				"amount_to_pay": amount,
				"expense_category": self._expense_category(),
				"mode_of_payment": "Wire Transfer",
				"paid_from": self.BANK,
				"reference_no": "BANK-PAY-001",
				"reference_date": self.REPORT_DATE,
			}
		)
		cp.insert(ignore_permissions=True)
		cp.submit()
		cp.reload()
		return cp, sc

	# ------------------------------------------------------------------ #
	# Tests                                                               #
	# ------------------------------------------------------------------ #

	def test_dashboard_get_data(self):
		from nbs_customization.tests.sales_doubles import (
			make_test_purchase_invoice,
			make_test_sales_invoice,
		)

		seed = self._seed_bank()

		try:
			si = make_test_sales_invoice(posting_date=self.REPORT_DATE, rate=100, qty=1)
			received = self._receive_pe(si)
			direct = self._direct_expense()
			pi = make_test_purchase_invoice()
			against = self._against_pi_expense(pi)
			commission_payout, commission = self._commission_payout(si)

			payload = get_data(company=self.COMPANY, report_date=str(self.REPORT_DATE))

			self.assertEqual(payload["company"], self.COMPANY)
			self.assertEqual(payload["report_date"], str(self.REPORT_DATE))

			# ---- Cash & Bank accounts ----
			bank = next(a for a in payload["accounts"] if a["account"] == self.BANK)
			self.assertAlmostEqual(flt(bank["day_movement"]), -140.09, places=2)
			self.assertEqual(
				flt(bank["carried_forward"]), flt(bank["brought_forward"]) + flt(bank["day_movement"])
			)

			cash = next(a for a in payload["accounts"] if a["account"] == self.CASH)
			self.assertEqual(flt(cash["day_movement"]), -100)
			self.assertEqual(
				flt(cash["carried_forward"]), flt(cash["brought_forward"]) + flt(cash["day_movement"])
			)

			# ---- Totals ----
			self.assertAlmostEqual(flt(payload["cash_bank_total"]["day_movement"]), -240.09, places=2)
			self.assertEqual(
				flt(payload["cash_bank_total"]["carried_forward"]),
				flt(payload["cash_bank_total"]["brought_forward"])
				+ flt(payload["cash_bank_total"]["day_movement"]),
			)

			# The page payload no longer carries P&L data.
			self.assertNotIn("income", payload)
			self.assertNotIn("expenses", payload)
			self.assertNotIn("net", payload)
		finally:
			received.cancel()
			against.cancel()
			pi.reload()
			if pi.docstatus == 1:
				pi.cancel()
			frappe.delete_doc("Purchase Invoice", pi.name, force=True)
			direct.cancel()
			commission_payout.cancel()
			commission.cancel()
			si.reload()
			if si.docstatus == 1:
				si.cancel()
			seed.cancel()
