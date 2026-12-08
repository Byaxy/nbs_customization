# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, today

COMPANY = "_Test Company"


def _ensure_test_setup():
	"""Create the cheque clearing accounts for _Test Company and point the
	Check Mode of Payment at them. Runs inside the test transaction."""
	from nbs_customization.setup import _account_for, _ensure_check_clearing_setup

	_ensure_check_clearing_setup()
	mop = frappe.get_doc("Mode of Payment", "Check")
	mop.clearing_account_inward = _account_for(COMPANY, "Cheques in Transit - Inward")
	mop.clearing_account_outward = _account_for(COMPANY, "Cheques in Transit - Outward")
	mop.default_clearing_destination = None
	mop.flags.ignore_permissions = True
	mop.save()
	return mop


def _make_party(doctype, name):
	if frappe.db.exists(doctype, name):
		return name
	# check by *name field
	existing = frappe.db.get_value(
		doctype, {"customer_name": name} if doctype == "Customer" else {"supplier_name": name}, "name"
	)
	if existing:
		return existing
	if doctype == "Customer":
		doc = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": name,
				"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name")
				or "All Customer Groups",
				"territory": frappe.db.get_value("Territory", {"is_group": 0}, "name") or "All Territories",
			}
		)
	else:
		doc = frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": name,
				"supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")
				or "All Supplier Groups",
				"supplier_type": "Company",
			}
		)
	doc.insert(ignore_permissions=True)
	return doc.name


def _make_check_pe(payment_type, amount=1000.0, reference_no=None, party=None, check_bank=None):
	from erpnext.accounts.party import get_party_account

	party_type = "Customer" if payment_type == "Receive" else "Supplier"
	party = party or _make_party(
		party_type,
		"_Test Check Clearing " + party_type,
	)
	party_account = get_party_account(party_type, party, COMPANY)
	mop = frappe.get_doc("Mode of Payment", "Check")
	inward = mop.clearing_account_inward
	outward = mop.clearing_account_outward
	if not frappe.db.exists("Bank", "ECOBANK"):
		frappe.get_doc({"doctype": "Bank", "bank_name": "ECOBANK"}).insert(ignore_if_duplicate=True)
	check_bank = check_bank or "ECOBANK"

	pe = frappe.get_doc(
		{
			"doctype": "Payment Entry",
			"payment_type": payment_type,
			"posting_date": today(),
			"company": COMPANY,
			"mode_of_payment": "Check",
			"party_type": party_type,
			"party": party,
			"paid_from": party_account if payment_type == "Receive" else outward,
			"paid_to": inward if payment_type == "Receive" else party_account,
			"paid_amount": amount,
			"received_amount": amount,
			"reference_no": reference_no or f"CHQ-{frappe.generate_hash(length=6)}",
			"reference_date": today(),
			"check_bank": check_bank,
		}
	)
	pe.insert()
	pe.submit()
	return pe


def _make_invoice_check_pe(reference_doctype, reference_name):
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

	if not frappe.db.exists("Bank", "ECOBANK"):
		frappe.get_doc({"doctype": "Bank", "bank_name": "ECOBANK"}).insert(ignore_if_duplicate=True)

	pe = get_payment_entry(reference_doctype, reference_name)
	pe.mode_of_payment = "Check"
	pe.reference_no = f"CHQ-{frappe.generate_hash(length=6)}"
	pe.reference_date = today()
	pe.check_bank = "ECOBANK"
	pe.insert()
	pe.submit()
	return pe


def _make_partial_invoice_check_pe(reference_doctype, reference_name, amount):
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

	if not frappe.db.exists("Bank", "ECOBANK"):
		frappe.get_doc({"doctype": "Bank", "bank_name": "ECOBANK"}).insert(ignore_if_duplicate=True)

	pe = get_payment_entry(reference_doctype, reference_name)
	pe.mode_of_payment = "Check"
	pe.reference_no = f"CHQ-{frappe.generate_hash(length=6)}"
	pe.reference_date = today()
	pe.check_bank = "ECOBANK"
	pe.paid_amount = amount
	pe.received_amount = amount
	for ref in pe.references:
		ref.allocated_amount = amount
	pe.insert()
	pe.submit()
	return pe


def _account_balance(account, voucher_no=None):
	if not account or not frappe.db.exists("Account", account):
		return 0.0
	sql = """
		select ifnull(sum(debit) - sum(credit), 0)
		from `tabGL Entry`
		where account = %s and is_cancelled = 0
	"""
	params = [account]
	if voucher_no:
		sql += " and voucher_no = %s"
		params.append(voucher_no)
	return flt(frappe.db.sql(sql, params)[0][0])


def _schedule_snapshot(doc):
	rows = tuple(
		(
			term.idx,
			str(term.due_date),
			flt(term.outstanding),
			flt(term.paid_amount),
			flt(term.discounted_amount),
			flt(term.base_outstanding),
			flt(term.base_paid_amount),
		)
		for term in doc.get("payment_schedule") or []
	)
	return flt(doc.outstanding_amount), rows


def _check_bank():
	if not frappe.db.exists("Bank", "ECOBANK"):
		frappe.get_doc({"doctype": "Bank", "bank_name": "ECOBANK"}).insert(ignore_if_duplicate=True)
	return "ECOBANK"


def _check_expense_category():
	name = "_Test Check Expense Category"
	if frappe.db.exists("Expense Category", name):
		return name
	account = frappe.db.get_value(
		"Account",
		{"company": COMPANY, "root_type": "Expense", "is_group": 0},
		"name",
	)
	frappe.get_doc(
		{
			"doctype": "Expense Category",
			"category_name": name,
			"expense_account": account,
		}
	).insert(ignore_permissions=True)
	return name


def _make_check_expense(amount=500.0):
	mop = frappe.get_doc("Mode of Payment", "Check")
	doc = frappe.new_doc("Expense")
	doc.update(
		{
			"company": COMPANY,
			"expense_date": today(),
			"reference_date": today(),
			"amount": amount,
			"expense_description": "Check clear-then-return test",
			"payee": "Test Payee",
			"expense_category": _check_expense_category(),
			"payment_type": "Direct Payment",
			"mode_of_payment": "Check",
			"paid_from": mop.clearing_account_outward,
			"reference_no": f"CHQ-EXP-{frappe.generate_hash(length=6)}",
			"check_bank": _check_bank(),
		}
	)
	doc.insert()
	doc.submit()
	return doc


def _make_check_expense_against_pi(pi_name, amount):
	mop = frappe.get_doc("Mode of Payment", "Check")
	doc = frappe.new_doc("Expense")
	doc.update(
		{
			"company": COMPANY,
			"expense_date": today(),
			"reference_date": today(),
			"amount": amount,
			"expense_description": "Invoice-backed check clear-then-return test",
			"payee": "Test Payee",
			"expense_category": _check_expense_category(),
			"payment_type": "Against Purchase Invoice",
			"purchase_invoice": pi_name,
			"mode_of_payment": "Check",
			"paid_from": mop.clearing_account_outward,
			"reference_no": f"CHQ-EXPPI-{frappe.generate_hash(length=6)}",
			"check_bank": _check_bank(),
		}
	)
	doc.insert()
	doc.submit()
	return doc


def _make_check_commission_payout(amount=500.0):
	from nbs_customization.tests.sales_doubles import make_test_sales_invoice

	si = make_test_sales_invoice(posting_date=today(), rate=amount)
	sales_person = "Test Check Sales Person"
	if not frappe.db.exists("Sales Person", sales_person):
		frappe.get_doc(
			{
				"doctype": "Sales Person",
				"sales_person_name": sales_person,
				"enabled": 1,
			}
		).insert(ignore_permissions=True)

	sc = frappe.new_doc("Sales Commission")
	sc.company = COMPANY
	sc.customer = si.customer
	sc.commission_date = today()
	sc.append("commission_sales", {"sale": si.name, "commission_rate": 100})
	sc.append(
		"commission_recipients",
		{"sales_person": sales_person, "allocated_amount": flt(si.grand_total)},
	)
	sc.insert(ignore_permissions=True)
	sc.submit()

	mop = frappe.get_doc("Mode of Payment", "Check")
	cp = frappe.new_doc("Commission Payout")
	cp.update(
		{
			"company": COMPANY,
			"commission": sc.name,
			"commission_recipient": sc.commission_recipients[0].name,
			"payout_date": today(),
			"amount_to_pay": flt(si.grand_total),
			"expense_category": _check_expense_category(),
			"mode_of_payment": "Check",
			"paid_from": mop.clearing_account_outward,
			"reference_no": f"CHQ-CP-{frappe.generate_hash(length=6)}",
			"reference_date": today(),
			"check_bank": _check_bank(),
		}
	)
	cp.insert(ignore_permissions=True)
	cp.submit()
	return cp


def _section_owners(meta):
	"""Map each fieldname to the Section/Tab Break it renders under."""
	section = None
	owner = {}
	for df in meta.fields:
		if df.fieldtype in ("Section Break", "Tab Break"):
			section = df.fieldname
		owner[df.fieldname] = section
	return owner


class TestCheckClearing(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		_ensure_test_setup()

	def test_check_mop_rows_use_bank_or_cash_accounts(self):
		mop = frappe.get_doc("Mode of Payment", "Check")
		self.assertTrue(mop.accounts)
		for row in mop.accounts:
			details = frappe.db.get_value(
				"Account",
				row.default_account,
				["company", "is_group", "account_type", "disabled"],
				as_dict=1,
			)
			self.assertEqual(details.company, row.company)
			self.assertFalse(details.is_group)
			self.assertFalse(details.disabled)
			self.assertIn(details.account_type, ("Bank", "Cash"))

	def test_check_mop_repairs_legacy_clearing_row(self):
		from nbs_customization.setup import _ensure_check_clearing_setup

		mop = frappe.get_doc("Mode of Payment", "Check")
		legacy_account = mop.clearing_account_inward
		row = next(row for row in mop.accounts if row.company == COMPANY)
		frappe.db.set_value("Mode of Payment Account", row.name, "default_account", legacy_account)

		_ensure_check_clearing_setup()

		mop.reload()
		row = next(row for row in mop.accounts if row.company == COMPANY)
		self.assertNotEqual(row.default_account, legacy_account)
		self.assertIn(
			frappe.db.get_value("Account", row.default_account, "account_type"),
			("Bank", "Cash"),
		)

	def test_receive_check_forced_to_clearing_and_cleared_to_bank(self):
		pe = _make_check_pe("Receive")
		pe.reload()
		self.assertEqual(pe.is_check, 1)
		self.assertEqual(pe.paid_to, frappe.get_doc("Mode of Payment", "Check").clearing_account_inward)

		res = frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_cleared",
			name=pe.name,
			destination_account="_Test Bank - _TC",
		)
		self.assertTrue(res["cleared"])

		pe.reload()
		self.assertEqual(pe.check_cleared, 1)
		self.assertEqual(pe.clearing_journal_entry, res["journal_entry"])
		self.assertEqual(pe.check_cleared_source, "Button")
		self.assertEqual(str(pe.clearance_date), today())

		# bank +1000 (debit), clearing account nets back to zero
		self.assertEqual(_account_balance("_Test Bank - _TC", res["journal_entry"]), 1000)
		self.assertEqual(
			_account_balance(frappe.get_doc("Mode of Payment", "Check").clearing_account_inward),
			0,
		)

	def test_clear_to_cash_keeps_bank_clearance_blank(self):
		pe = _make_check_pe("Receive")
		res = frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_cleared",
			name=pe.name,
			destination_account="Cash - _TC",
		)
		pe.reload()
		self.assertEqual(pe.check_cleared, 1)
		self.assertFalse(pe.clearance_date)
		self.assertEqual(_account_balance("Cash - _TC", res["journal_entry"]), 1000)

	def test_pay_cheque_cleared_to_bank(self):
		pe = _make_check_pe("Pay")
		pe.reload()
		self.assertEqual(pe.is_check, 1)
		self.assertEqual(pe.paid_from, frappe.get_doc("Mode of Payment", "Check").clearing_account_outward)

		res = frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_cleared",
			name=pe.name,
			destination_account="_Test Bank - _TC",
		)
		pe.reload()
		self.assertEqual(pe.check_cleared, 1)
		# clearing account debited +1000, bank credited -1000
		self.assertEqual(
			_account_balance(frappe.get_doc("Mode of Payment", "Check").clearing_account_outward),
			0,
		)
		self.assertEqual(_account_balance("_Test Bank - _TC", res["journal_entry"]), -1000)

	def test_double_clear_raises(self):
		pe = _make_check_pe("Receive")
		frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_cleared",
			name=pe.name,
			destination_account="_Test Bank - _TC",
		)
		with self.assertRaises(frappe.ValidationError):
			frappe.call(
				"nbs_customization.controllers.payment_entry.mark_check_cleared",
				name=pe.name,
				destination_account="_Test Bank - _TC",
			)

	def test_destination_must_be_bank_or_cash(self):
		pe = _make_check_pe("Receive")
		with self.assertRaises(frappe.ValidationError):
			frappe.call(
				"nbs_customization.controllers.payment_entry.mark_check_cleared",
				name=pe.name,
				destination_account="Debtors - _TC",
			)

	def test_returned_check_cancels_pe_and_reverses_gl(self):
		pe = _make_check_pe("Receive", reference_no="RETURNED-001")
		res = frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_cleared",
			name=pe.name,
			destination_account="_Test Bank - _TC",
		)

		frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_returned",
			name=pe.name,
		)

		pe.reload()
		self.assertEqual(pe.docstatus, 2)
		self.assertEqual(pe.check_returned, 1)
		self.assertEqual(pe.check_cleared, 0)
		self.assertFalse(pe.clearing_journal_entry)
		self.assertFalse(pe.clearing_destination_account)
		je = frappe.get_doc("Journal Entry", res["journal_entry"])
		self.assertEqual(je.docstatus, 2)
		self.assertEqual(
			_account_balance(frappe.get_doc("Mode of Payment", "Check").clearing_account_inward),
			0,
		)

	def test_returned_check_before_clear(self):
		pe = _make_check_pe("Receive")
		frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_returned",
			name=pe.name,
		)
		pe.reload()
		self.assertEqual(pe.docstatus, 2)
		self.assertEqual(pe.check_returned, 1)
		self.assertEqual(pe.check_cleared, 0)

	def test_receive_cheque_with_payment_terms_clear_then_return(self):
		from nbs_customization.tests.sales_doubles import (
			ensure_instalment_template,
			make_test_sales_invoice,
		)

		si = make_test_sales_invoice(
			posting_date=today(),
			payment_terms_template=ensure_instalment_template(),
		)
		before = _schedule_snapshot(si)

		pe = _make_invoice_check_pe("Sales Invoice", si.name)
		self.assertEqual(pe.paid_to, frappe.get_doc("Mode of Payment", "Check").clearing_account_inward)

		frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_cleared",
			name=pe.name,
			destination_account="_Test Bank - _TC",
		)
		frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_returned",
			name=pe.name,
		)

		si.reload()
		self.assertEqual(si.docstatus, 1)
		self.assertEqual(si.outstanding_amount, before[0])
		self.assertEqual(_schedule_snapshot(si), before)

	def test_pay_cheque_against_pi_with_payment_terms_clear_then_return(self):
		from nbs_customization.tests.sales_doubles import (
			ensure_instalment_template,
			make_test_purchase_invoice,
		)

		pi = make_test_purchase_invoice(payment_terms_template=ensure_instalment_template())
		before = _schedule_snapshot(pi)

		pe = _make_invoice_check_pe("Purchase Invoice", pi.name)
		self.assertEqual(pe.paid_from, frappe.get_doc("Mode of Payment", "Check").clearing_account_outward)

		frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_cleared",
			name=pe.name,
			destination_account="_Test Bank - _TC",
		)
		frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_returned",
			name=pe.name,
		)

		pi.reload()
		self.assertEqual(pi.docstatus, 1)
		self.assertEqual(pi.outstanding_amount, before[0])
		self.assertEqual(_schedule_snapshot(pi), before)

	def test_returned_cheque_restores_only_its_allocation(self):
		from nbs_customization.tests.sales_doubles import make_test_sales_invoice

		si = make_test_sales_invoice(posting_date=today(), rate=2000)
		first = _make_partial_invoice_check_pe("Sales Invoice", si.name, 1000)
		second = _make_partial_invoice_check_pe("Sales Invoice", si.name, 1000)

		si.reload()
		self.assertEqual(flt(si.outstanding_amount), 0)

		frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_returned",
			name=second.name,
		)

		si.reload()
		self.assertEqual(flt(si.outstanding_amount), 1000)
		first.reload()
		self.assertEqual(first.docstatus, 1)

	def test_expense_check_clear_then_return(self):
		doc = _make_check_expense()
		self.assertEqual(doc.docstatus, 1)
		self.assertEqual(doc.paid_from, frappe.get_doc("Mode of Payment", "Check").clearing_account_outward)

		cleared = frappe.call(
			"nbs_customization.nbs_customization.doctype.expense.expense.mark_expense_check_cleared",
			name=doc.name,
			destination_account="_Test Bank - _TC",
		)
		doc.reload()
		self.assertEqual(doc.check_cleared, 1)
		self.assertEqual(doc.clearing_journal_entry, cleared["journal_entry"])

		frappe.call(
			"nbs_customization.nbs_customization.doctype.expense.expense.mark_expense_check_returned",
			name=doc.name,
		)
		doc.reload()
		self.assertEqual(doc.docstatus, 2)
		self.assertEqual(doc.check_returned, 1)
		self.assertEqual(doc.check_cleared, 0)
		self.assertFalse(doc.clearing_journal_entry)
		self.assertEqual(frappe.get_doc("Journal Entry", cleared["journal_entry"]).docstatus, 2)

	def test_expense_against_pi_check_clear_then_return(self):
		from nbs_customization.tests.sales_doubles import make_test_purchase_invoice

		pi = make_test_purchase_invoice()
		outstanding = flt(pi.outstanding_amount)
		exp = _make_check_expense_against_pi(pi.name, outstanding)
		pe = frappe.get_doc("Payment Entry", exp.payment_entry)

		cleared = frappe.call(
			"nbs_customization.nbs_customization.doctype.expense.expense.mark_expense_check_cleared",
			name=exp.name,
			destination_account="_Test Bank - _TC",
		)
		frappe.call(
			"nbs_customization.nbs_customization.doctype.expense.expense.mark_expense_check_returned",
			name=exp.name,
		)
		exp.reload()
		pe.reload()
		pi.reload()
		self.assertEqual(exp.docstatus, 2)
		self.assertEqual(exp.check_returned, 1)
		self.assertEqual(exp.check_cleared, 0)
		self.assertEqual(pe.docstatus, 2)
		self.assertEqual(flt(pi.outstanding_amount), outstanding)
		self.assertEqual(frappe.get_doc("Journal Entry", cleared["journal_entry"]).docstatus, 2)

	def test_commission_payout_check_clear_then_return(self):
		cp = _make_check_commission_payout()
		self.assertEqual(cp.docstatus, 1)
		self.assertEqual(cp.paid_from, frappe.get_doc("Mode of Payment", "Check").clearing_account_outward)

		cleared = frappe.call(
			"nbs_customization.nbs_customization.doctype.commission_payout.commission_payout.mark_commission_check_cleared",
			name=cp.name,
			destination_account="_Test Bank - _TC",
		)
		cp.reload()
		self.assertEqual(cp.check_cleared, 1)
		self.assertEqual(cp.clearing_journal_entry, cleared["journal_entry"])

		frappe.call(
			"nbs_customization.nbs_customization.doctype.commission_payout.commission_payout.mark_commission_check_returned",
			name=cp.name,
		)
		cp.reload()
		self.assertEqual(cp.docstatus, 2)
		self.assertEqual(cp.check_returned, 1)
		self.assertEqual(cp.check_cleared, 0)
		self.assertFalse(cp.clearing_journal_entry)
		self.assertEqual(frappe.get_doc("Journal Entry", cleared["journal_entry"]).docstatus, 2)

	def test_candidates_and_bank_transaction_clear(self):
		uniq = frappe.generate_hash(length=6)

		bank_gl = frappe.get_doc(
			{
				"doctype": "Account",
				"company": COMPANY,
				"account_name": "_Test Bank Clearing " + uniq,
				"parent_account": "Current Assets - _TC",
				"account_type": "Bank",
				"is_group": 0,
			}
		).insert(ignore_permissions=True)

		if not frappe.db.exists("Bank", "Citi Bank"):
			frappe.get_doc({"doctype": "Bank", "bank_name": "Citi Bank"}).insert(ignore_if_duplicate=True)
		bank_account = frappe.get_doc(
			{
				"doctype": "Bank Account",
				"account_name": "Checking " + uniq,
				"bank": "Citi Bank",
				"account": bank_gl.name,
			}
		).insert(ignore_if_duplicate=True)

		bt = frappe.get_doc(
			{
				"doctype": "Bank Transaction",
				"description": "cheque deposit",
				"date": today(),
				"deposit": 1000,
				"currency": "INR",
				"bank_account": bank_account.name,
				"reference_number": "CHQBT-" + uniq,
			}
		).insert()
		bt.submit()

		pe = _make_check_pe("Receive", reference_no="CHQBT-" + uniq)
		candidates = frappe.call(
			"nbs_customization.controllers.bank_transaction.get_uncleared_check_candidates",
			bank_transaction_name=bt.name,
		)
		self.assertTrue(any(c["name"] == pe.name for c in candidates))

		res = frappe.call(
			"nbs_customization.controllers.bank_transaction.clear_check_from_bank_transaction",
			bank_transaction_name=bt.name,
			payment_entry_name=pe.name,
		)
		bt.reload()
		pe.reload()
		self.assertEqual(flt(bt.unallocated_amount), 0)
		self.assertEqual(pe.check_cleared, 1)
		self.assertEqual(pe.check_cleared_source, "Bank Statement")
		self.assertEqual(pe.clearing_journal_entry, res["journal_entry"])
		self.assertEqual(_account_balance(bank_gl.name, res["journal_entry"]), 1000)

	def test_cheques_in_transit_report(self):
		from nbs_customization.nbs_customization.report.cheques_in_transit.cheques_in_transit import execute

		pe = _make_check_pe("Receive", reference_no="REPORT-001")
		_columns, data = execute(filters={"company": COMPANY})
		self.assertTrue(any(row["name"] == pe.name for row in data))

		frappe.call(
			"nbs_customization.controllers.payment_entry.mark_check_cleared",
			name=pe.name,
			destination_account="_Test Bank - _TC",
		)
		_columns, data = execute(filters={"company": COMPANY})
		self.assertFalse(any(row["name"] == pe.name for row in data))

		_columns, data = execute(filters={"company": COMPANY, "include_cleared": 1})
		row = next((r for r in data if r["name"] == pe.name), None)
		self.assertIsNotNone(row)
		self.assertEqual(row["check_cleared"], 1)

	def test_clearing_accounts_under_receivable_payable_groups(self):
		from nbs_customization.setup import _account_for

		inward = _account_for(COMPANY, "Cheques in Transit - Inward")
		outward = _account_for(COMPANY, "Cheques in Transit - Outward")
		self.assertEqual(
			frappe.db.get_value("Account", inward, "parent_account"), "Accounts Receivable - _TC"
		)
		self.assertEqual(frappe.db.get_value("Account", outward, "parent_account"), "Accounts Payable - _TC")

	def test_cheque_fields_render_outside_tds_section(self):
		"""Regression: a stale field_order override used to push reference and
		cheque fields into the Tax Withholding section, hiding them by default."""
		meta = frappe.get_meta("Payment Entry")
		owner = _section_owners(meta)

		self.assertEqual(owner.get("reference_no"), "payment_accounts_section")
		self.assertEqual(owner.get("reference_date"), "payment_accounts_section")
		self.assertEqual(owner.get("check_bank"), "cheque_details_section")
		self.assertNotEqual(owner.get("reference_no"), "section_tax_withholding_entry")

		cheque_section = meta.get_field("cheque_details_section")
		self.assertIsNotNone(cheque_section)
		self.assertIn("is_check", cheque_section.depends_on or "")

	def test_stale_field_order_override_is_repaired(self):
		"""The upgrade repair must remove the legacy layout override, not just
		coincide with correct metadata on a clean site."""
		from nbs_customization.patches.v1.fix_payment_entry_field_order import execute

		meta = frappe.get_meta("Payment Entry")
		order = [df.fieldname for df in meta.fields]
		order.remove("reference_no")
		order.insert(order.index("section_tax_withholding_entry") + 1, "reference_no")

		override = frappe.get_doc(
			{
				"doctype": "Property Setter",
				"doctype_or_field": "DocType",
				"doc_type": "Payment Entry",
				"property": "field_order",
				"value": json.dumps(order),
				"is_system_generated": 0,
			}
		)
		override.flags.ignore_permissions = True
		override.flags.ignore_validate = True
		override.insert()
		self.addCleanup(frappe.clear_cache, doctype="Payment Entry")

		frappe.clear_cache(doctype="Payment Entry")
		self.assertEqual(
			_section_owners(frappe.get_meta("Payment Entry")).get("reference_no"),
			"section_tax_withholding_entry",
		)

		execute()
		frappe.clear_cache(doctype="Payment Entry")

		self.assertFalse(
			frappe.db.exists(
				"Property Setter",
				{
					"doc_type": "Payment Entry",
					"property": "field_order",
					"field_name": ("is", "not set"),
				},
			)
		)
		owner = _section_owners(frappe.get_meta("Payment Entry"))
		self.assertEqual(owner.get("reference_no"), "payment_accounts_section")
		self.assertEqual(owner.get("check_bank"), "cheque_details_section")

		execute()  # idempotent re-run must not raise

	def test_check_pe_requires_reference_and_bank(self):
		from erpnext.accounts.party import get_party_account

		party = _make_party("Customer", "_Test Check Clearing Customer")
		mop = frappe.get_doc("Mode of Payment", "Check")
		doc = frappe.get_doc(
			{
				"doctype": "Payment Entry",
				"payment_type": "Receive",
				"posting_date": today(),
				"company": COMPANY,
				"mode_of_payment": "Check",
				"party_type": "Customer",
				"party": party,
				"paid_from": get_party_account("Customer", party, COMPANY),
				"paid_to": mop.clearing_account_inward,
				"paid_amount": 100,
				"received_amount": 100,
			}
		)
		with self.assertRaises(frappe.ValidationError):
			doc.insert()
