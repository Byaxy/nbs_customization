# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe

STOCK_ENTRY_TYPES = {
	"Internal Consumption": "Material Issue",
	"Free Trial Issue": "Material Issue",
	"Open Pack": "Repack",
	"Opened Pack Write-off": "Material Issue",
}

ACCOUNT_GROUP = "Stock Consumed Not Sold"
ACCOUNT_NAMES = (
	"Internal Consumption",
	"Customer Trial Issues",
	"Opened Pack Residue",
)

SEED_REASONS = (
	{
		"reason_name": "Calibration",
		"stock_entry_type": "Internal Consumption",
		"require_analyzer": 1,
		"account_name": "Internal Consumption",
		"roles": ("Stock User", "Stock Manager"),
	},
	{
		"reason_name": "Repair and service",
		"stock_entry_type": "Internal Consumption",
		"account_name": "Internal Consumption",
		"roles": ("Stock User", "Stock Manager"),
	},
	{
		"reason_name": "Testing and QC",
		"stock_entry_type": "Internal Consumption",
		"account_name": "Internal Consumption",
		"roles": ("Stock User", "Stock Manager"),
	},
	{
		"reason_name": "Customer trial",
		"stock_entry_type": "Free Trial Issue",
		"require_customer": 1,
		"account_name": "Customer Trial Issues",
		"roles": ("Sales Manager", "Stock Manager"),
	},
	{
		"reason_name": "Residue write-off",
		"stock_entry_type": "Opened Pack Write-off",
		"account_name": "Opened Pack Residue",
		"roles": ("Stock Manager", "Accounts Manager"),
	},
	{
		"reason_name": "Expired or spoiled",
		"stock_entry_type": "Opened Pack Write-off",
		"account_name": "Opened Pack Residue",
		"roles": ("Stock Manager", "Accounts Manager"),
	},
)


def ensure_stock_consumption_setup():
	ensure_stock_entry_types()
	company_accounts = ensure_company_accounts()
	if company_accounts:
		ensure_reasons(company_accounts)
	ensure_opened_pack_warehouses()


def ensure_stock_entry_types():
	for name, purpose in STOCK_ENTRY_TYPES.items():
		if frappe.db.exists("Stock Entry Type", name):
			continue
		frappe.get_doc(
			{
				"doctype": "Stock Entry Type",
				"__newname": name,
				"purpose": purpose,
				"is_standard": 0,
			}
		).insert(ignore_permissions=True)


def ensure_opened_pack_warehouses():
	for company in frappe.get_all("Company", pluck="name"):
		_ensure_opened_pack_warehouse(company)


def _ensure_opened_pack_warehouse(company):
	existing = frappe.db.get_value(
		"Warehouse",
		{"company": company, "custom_is_opened_packs_warehouse": 1, "is_group": 0},
		"name",
	)
	if existing:
		return existing

	abbr = frappe.get_cached_value("Company", company, "abbr") or company
	name = f"Opened Packs - {abbr}"
	if frappe.db.exists("Warehouse", name):
		warehouse = frappe.get_doc("Warehouse", name)
		warehouse.custom_not_for_sale = 1
		warehouse.custom_is_opened_packs_warehouse = 1
		warehouse.flags.ignore_permissions = True
		warehouse.save()
		return warehouse.name

	parent = _warehouse_root(company)
	if not parent:
		return None

	warehouse = frappe.get_doc(
		{
			"doctype": "Warehouse",
			"warehouse_name": "Opened Packs",
			"company": company,
			"is_group": 0,
			"parent_warehouse": parent,
			"custom_not_for_sale": 1,
			"custom_is_opened_packs_warehouse": 1,
		}
	)
	warehouse.flags.ignore_inventory_account_validation = True
	warehouse.insert(ignore_permissions=True)
	return warehouse.name


def _warehouse_root(company):
	return frappe.db.get_value(
		"Warehouse",
		{"company": company, "warehouse_name": "All Warehouses", "is_group": 1},
		"name",
	) or frappe.db.get_value(
		"Warehouse",
		{"company": company, "is_group": 1},
		"name",
		order_by="lft asc",
	)


def ensure_company_accounts():
	company_accounts = {}
	for company in frappe.get_all("Company", pluck="name"):
		parent_group = _find_expense_group(company)
		cost_center = _default_cost_center(company)
		if not parent_group or not cost_center:
			continue

		group_account = _ensure_account(company, ACCOUNT_GROUP, parent_group, "Expense", is_group=1)
		accounts = {"cost_center": cost_center}
		for account_name in ACCOUNT_NAMES:
			accounts[account_name] = _ensure_account(company, account_name, group_account, "Expense")
		company_accounts[company] = accounts

	return company_accounts


def ensure_reasons(company_accounts):
	for seed in SEED_REASONS:
		if frappe.db.exists("Stock Consumption Reason", seed["reason_name"]):
			_ensure_missing_company_rows(seed, company_accounts)
			continue

		frappe.get_doc(
			{
				"doctype": "Stock Consumption Reason",
				"reason_name": seed["reason_name"],
				"stock_entry_type": seed["stock_entry_type"],
				"require_customer": seed.get("require_customer", 0),
				"require_analyzer": seed.get("require_analyzer", 0),
				"roles": [{"role": role} for role in _existing_roles(seed["roles"])],
				"accounts": _account_rows(seed, company_accounts),
			}
		).insert(ignore_permissions=True)


def _ensure_missing_company_rows(seed, company_accounts):
	reason = frappe.get_doc("Stock Consumption Reason", seed["reason_name"])
	existing_companies = {row.company for row in reason.accounts}
	changed = False
	for company in company_accounts:
		if company in existing_companies:
			continue
		reason.append(
			"accounts",
			{
				"company": company,
				"expense_account": company_accounts[company][seed["account_name"]],
				"cost_center": company_accounts[company]["cost_center"],
			},
		)
		changed = True

	if changed:
		reason.flags.ignore_permissions = True
		reason.save()


def _account_rows(seed, company_accounts):
	return [
		{
			"company": company,
			"expense_account": accounts[seed["account_name"]],
			"cost_center": accounts["cost_center"],
		}
		for company, accounts in company_accounts.items()
	]


def _existing_roles(roles):
	found = [role for role in roles if frappe.db.exists("Role", role)]
	return found or ["System Manager"]


def _find_expense_group(company):
	for account_name in ("Indirect Expenses", "Expenses"):
		account = frappe.db.get_value(
			"Account",
			{"company": company, "account_name": account_name, "is_group": 1},
			"name",
		)
		if account:
			return account

	return frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Expense", "is_group": 1},
		"name",
		order_by="lft asc",
	)


def _default_cost_center(company):
	cost_center = frappe.db.get_value("Company", company, "cost_center")
	if cost_center and frappe.db.exists("Cost Center", cost_center):
		return cost_center

	return frappe.db.get_value(
		"Cost Center",
		{"company": company, "is_group": 0, "disabled": 0},
		"name",
		order_by="name asc",
	)


def _ensure_account(company, account_name, parent_account, root_type, is_group=0):
	existing = frappe.db.get_value(
		"Account",
		{"company": company, "account_name": account_name, "is_group": is_group},
		"name",
	)
	if existing:
		if frappe.db.get_value("Account", existing, "parent_account") != parent_account:
			account = frappe.get_doc("Account", existing)
			account.parent_account = parent_account
			account.flags.ignore_permissions = True
			account.save()
		return existing

	account = frappe.get_doc(
		{
			"doctype": "Account",
			"account_name": account_name,
			"parent_account": parent_account,
			"root_type": root_type,
			"is_group": is_group,
			"company": company,
			"account_currency": frappe.get_cached_value("Company", company, "default_currency"),
		}
	)
	account.insert(ignore_permissions=True)
	return account.name
