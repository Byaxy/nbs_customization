# Test doubles for erpnext's SI/PI test helpers.
# Importing erpnext.*.test_* modules triggers their import-time master-data
# bootstrap, which collides with live-site data — these builders create the
# same documents directly via frappe.get_doc. Values mirror the erpnext
# defaults the suites assert against (SI 100x1, PI 5x50).

import frappe

COMPANY = "_Test Company"


def _pick(doctype, name, **fallback_filters):
	if frappe.db.exists(doctype, name):
		return name
	return frappe.db.get_value(doctype, fallback_filters, "name")


def _ensure(doctype, name, defaults):
	if frappe.db.exists(doctype, name):
		return name
	doc = frappe.get_doc({"doctype": doctype, "name": name, **defaults})
	doc.insert(ignore_permissions=True)
	return doc.name


def ensure_test_item(name="_Test Item"):
	return _ensure(
		"Item",
		name,
		{
			"item_code": name,
			"item_name": name,
			"item_group": "All Item Groups",
			"is_stock_item": 1,
			"stock_uom": "Nos",
		},
	)


def ensure_test_customer(name="_Test Customer"):
	if frappe.db.exists("Customer", name):
		return name
	existing = frappe.db.get_value("Customer", {"customer_name": name}, "name")
	if existing:
		return existing
	doc = frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": name,
			"customer_type": "Company",
			"customer_group": _pick("Customer Group", "Commercial")
			or frappe.db.get_all("Customer Group", pluck="name")[0],
			"territory": _pick("Territory", "Rest of the World")
			or frappe.db.get_all("Territory", pluck="name")[0],
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def ensure_test_supplier_group():
	# ERPNext rejects group-type supplier groups, so the double needs a leaf.
	name = "_Test Supplier Group"
	if not frappe.db.exists("Supplier Group", name):
		frappe.get_doc(
			{
				"doctype": "Supplier Group",
				"supplier_group_name": name,
				"parent_supplier_group": "All Supplier Groups",
				"is_group": 0,
			}
		).insert(ignore_permissions=True)
	return name


def ensure_test_supplier(name="_Test Supplier"):
	# Supplier autoname reads the global supp_master_name default (Naming Series
	# on this site) — flip it inside the test transaction (rolled back) so the
	# literal name can exist.
	if frappe.db.exists("Supplier", name):
		return name
	previous = frappe.defaults.get_global_default("supp_master_name")
	try:
		frappe.defaults.set_global_default("supp_master_name", "Supplier Name")
		doc = frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": name,
				"supplier_group": ensure_test_supplier_group(),
				"supplier_type": "Company",
			}
		)
		doc.insert(ignore_permissions=True)
		return doc.name
	finally:
		if previous:
			frappe.defaults.set_global_default("supp_master_name", previous)


def ensure_payment_term(name, **kwargs):
	if frappe.db.exists("Payment Term", name):
		return name
	frappe.get_doc(
		{
			"doctype": "Payment Term",
			"payment_term_name": name,
			**kwargs,
		}
	).insert(ignore_permissions=True)
	return name


def ensure_instalment_template(name="_NBS Test Instalments"):
	"""Two-term template: half due on invoice date, half due after 30 days."""
	if frappe.db.exists("Payment Terms Template", name):
		return name
	terms = []
	for idx, portion in enumerate((50, 50), 1):
		term = ensure_payment_term(f"{name} Term {idx}")
		terms.append(
			{
				"doctype": "Payment Terms Template Detail",
				"payment_term": term,
				"invoice_portion": portion,
				"due_date_based_on": "Day(s) after invoice date",
				"credit_days": 0 if idx == 1 else 30,
			}
		)
	frappe.get_doc(
		{
			"doctype": "Payment Terms Template",
			"template_name": name,
			"allocate_payment_based_on_payment_terms": 1,
			"terms": terms,
		}
	).insert(ignore_permissions=True)
	return name


def ensure_discount_template(name="_NBS Test Discount"):
	"""One term with 10% early-payment discount, valid for one day."""
	if frappe.db.exists("Payment Terms Template", name):
		return name
	term = ensure_payment_term(f"{name} Term")
	frappe.get_doc(
		{
			"doctype": "Payment Terms Template",
			"template_name": name,
			"allocate_payment_based_on_payment_terms": 1,
			"terms": [
				{
					"doctype": "Payment Terms Template Detail",
					"payment_term": term,
					"invoice_portion": 100,
					"due_date_based_on": "Day(s) after invoice date",
					"credit_days": 2,
					"discount_type": "Percentage",
					"discount": 10,
					"discount_validity_based_on": "Day(s) after invoice date",
					"discount_validity": 1,
				}
			],
		}
	).insert(ignore_permissions=True)
	return name


def ensure_mop_default(mode_of_payment, company, account):
	# Prod locks paid_from to the MoP default — ensure it in-test (rolled back).
	doc = frappe.get_doc("Mode of Payment", mode_of_payment)
	if not any(r.company == company and r.default_account == account for r in doc.accounts):
		if not any(r.company == company for r in doc.accounts):
			doc.append("accounts", {"company": company, "default_account": account})
			doc.save(ignore_permissions=True)


def make_test_sales_order(*, qty=1, rate=100, customer="_Test Customer", item_code="_Test Item"):
	item_code = ensure_test_item(item_code)
	uom = frappe.db.get_value("Item", item_code, "stock_uom") or "Nos"
	customer = ensure_test_customer(customer)
	so = frappe.new_doc("Sales Order")
	so.company = COMPANY
	so.customer = customer
	so.transaction_date = frappe.utils.today()
	so.delivery_date = frappe.utils.today()
	so.currency = frappe.db.get_value("Company", COMPANY, "default_currency") or "USD"
	so.conversion_rate = 1
	so.append(
		"items",
		{
			"item_code": item_code,
			"qty": qty,
			"uom": uom,
			"stock_uom": uom,
			"conversion_factor": 1,
			"rate": rate,
			"warehouse": _pick("Warehouse", "_Test Warehouse - _TC", company=COMPANY, is_group=0),
		},
	)
	so.insert(ignore_permissions=True)
	so.submit()
	return so


def make_test_sales_invoice(
	*,
	posting_date,
	rate=100,
	qty=1,
	customer="_Test Customer",
	payment_terms_template=None,
):
	# Backdated posting needs an explicit timestamp (core resets it otherwise).
	# Site mandates SO links on SI items, so every double ships with its order.
	item_code = ensure_test_item()
	uom = frappe.db.get_value("Item", item_code, "stock_uom") or "Nos"
	customer = _ensure(
		"Customer",
		customer,
		{
			"customer_name": customer,
			"customer_type": "Company",
			"customer_group": _pick("Customer Group", "Commercial")
			or frappe.db.get_all("Customer Group", pluck="name")[0],
			"territory": _pick("Territory", "Rest of the World")
			or frappe.db.get_all("Territory", pluck="name")[0],
		},
	)
	so = frappe.new_doc("Sales Order")
	so.company = COMPANY
	so.customer = customer
	so.transaction_date = posting_date
	so.delivery_date = posting_date
	so.currency = frappe.db.get_value("Company", COMPANY, "default_currency") or "USD"
	so.conversion_rate = 1
	so.append(
		"items",
		{
			"item_code": item_code,
			"qty": qty,
			"uom": uom,
			"stock_uom": uom,
			"conversion_factor": 1,
			"rate": rate,
			"warehouse": _pick("Warehouse", "_Test Warehouse - _TC", company=COMPANY, is_group=0),
		},
	)
	so.insert(ignore_permissions=True)
	so.submit()
	si = frappe.new_doc("Sales Invoice")
	si.set_posting_time = 1
	si.posting_date = posting_date
	si.company = COMPANY
	si.customer = customer
	si.debit_to = _pick("Account", "Debtors - _TC", company=COMPANY, account_type="Receivable")
	si.currency = frappe.db.get_value("Company", COMPANY, "default_currency") or "USD"
	si.conversion_rate = 1
	if payment_terms_template:
		si.payment_terms_template = payment_terms_template
	si.append(
		"items",
		{
			"item_code": item_code,
			"qty": qty,
			"uom": uom,
			"stock_uom": uom,
			"rate": rate,
			"price_list_rate": rate,
			"sales_order": so.name,
			"so_detail": so.items[0].name,
			"income_account": _pick(
				"Account", "Sales - _TC", company=COMPANY, root_type="Income", is_group=0
			),
			"expense_account": _pick(
				"Account",
				"Cost of Goods Sold - _TC",
				company=COMPANY,
				root_type="Expense",
				is_group=0,
			),
			"cost_center": _pick("Cost Center", "_Test Cost Center - _TC", company=COMPANY, is_group=0),
			"conversion_factor": 1,
		},
	)
	si.insert(ignore_permissions=True)
	si.submit()
	return si


def make_test_purchase_invoice(
	*,
	qty=5,
	rate=50,
	supplier="_Test Supplier",
	currency="INR",
	conversion_rate=1,
	credit_to=None,
	payment_terms_template=None,
):
	pi = frappe.new_doc("Purchase Invoice")
	pi.posting_date = frappe.utils.today()
	pi.set_posting_time = 1
	pi.company = COMPANY
	pi.supplier = ensure_test_supplier(supplier)
	pi.currency = currency
	pi.conversion_rate = conversion_rate
	if credit_to:
		pi.credit_to = credit_to
	if payment_terms_template:
		pi.payment_terms_template = payment_terms_template
	pi.append(
		"items",
		{
			"item_code": ensure_test_item(),
			"warehouse": _pick("Warehouse", "_Test Warehouse - _TC", company=COMPANY, is_group=0),
			"qty": qty,
			"rate": rate,
			"price_list_rate": rate,
			"expense_account": _pick(
				"Account",
				"Cost of Goods Sold - _TC",
				company=COMPANY,
				root_type="Expense",
				is_group=0,
			),
			"conversion_factor": 1,
			"stock_uom": "Nos",
			"cost_center": _pick("Cost Center", "_Test Cost Center - _TC", company=COMPANY, is_group=0),
		},
	)
	pi.insert(ignore_permissions=True)
	pi.submit()
	return pi


def make_test_purchase_order(*, qty=1, rate=100, supplier="_Test Supplier", item_code="_Test Item"):
	item_code = ensure_test_item(item_code)
	po = frappe.new_doc("Purchase Order")
	po.company = COMPANY
	po.supplier = ensure_test_supplier(supplier)
	po.transaction_date = frappe.utils.today()
	po.schedule_date = frappe.utils.today()
	po.currency = "INR"
	po.conversion_rate = 1
	po.append(
		"items",
		{
			"item_code": item_code,
			"qty": qty,
			"rate": rate,
			"schedule_date": frappe.utils.today(),
			"warehouse": _pick("Warehouse", "_Test Warehouse - _TC", company=COMPANY, is_group=0),
		},
	)
	po.insert(ignore_permissions=True)
	po.submit()
	return po


def ensure_test_service_item(name="_Test Service Item"):
	return _ensure(
		"Item",
		name,
		{
			"item_code": name,
			"item_name": name,
			"item_group": "All Item Groups",
			"is_stock_item": 0,
			"stock_uom": "Nos",
		},
	)


def make_valuation_purchase_invoice(
	*, expense_account="Expenses Included In Valuation - _TC", qty=1, rate=100
):
	"""A service-item PI whose cost books to a valuation expense account.

	Accompanying expenses paid against an invoice require the invoice to book to
	the category's account so the LCV can clear it. A non-stock item keeps the
	row-level expense_account; a stock item is forced to "Stock Received But Not
	Billed" (purchase_invoice.py:set_expense_account).
	"""
	pi = frappe.new_doc("Purchase Invoice")
	pi.posting_date = frappe.utils.today()
	pi.set_posting_time = 1
	pi.company = COMPANY
	pi.supplier = ensure_test_supplier()
	pi.currency = "INR"
	pi.conversion_rate = 1
	pi.append(
		"items",
		{
			"item_code": ensure_test_service_item(),
			"qty": qty,
			"rate": rate,
			"price_list_rate": rate,
			"expense_account": expense_account,
			"conversion_factor": 1,
			"stock_uom": "Nos",
			"cost_center": _pick("Cost Center", "_Test Cost Center - _TC", company=COMPANY, is_group=0),
		},
	)
	pi.insert(ignore_permissions=True)
	pi.submit()
	return pi
