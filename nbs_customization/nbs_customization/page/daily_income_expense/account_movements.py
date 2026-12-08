# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt, formatdate, getdate

from nbs_customization.controllers.check_clearing import get_cheques_in_transit_accounts
from nbs_customization.nbs_customization.page.daily_income_expense.balances import (
	get_cash_bank_balances,
	validate_company_access,
)

CIT_LABEL = "Cheques in Transit"


@frappe.whitelist()
def get_account_movements(company=None, from_date=None, to_date=None):
	company, start, end = _validate(company, from_date, to_date)
	company_currency = frappe.get_cached_value("Company", company, "default_currency")
	abbr = frappe.get_cached_value("Company", company, "abbr")

	cash_rows, cash_total = get_cash_bank_balances(company, start, end)
	cit_accounts = get_cheques_in_transit_accounts(company)
	cit_names = [row.name for row in cit_accounts]
	cash_names = [row.account for row in cash_rows]
	all_names = cash_names + [name for name in cit_names if name not in cash_names]

	groups = _build_groups(cash_rows, cit_accounts, company_currency, abbr)
	physical = _build_physical_meta(cash_rows, cit_accounts)

	bf_by_account = {
		row.account: {
			"bf": flt(row["brought_forward"]),
			"bf_base": flt(row["brought_forward_base"]),
		}
		for row in cash_rows
	}
	if cit_names:
		bf_by_account.update(_cit_brought_forward(company, start, cit_names))

	rows = _get_movements(company, start, end, all_names)
	_tag_transfers(rows, physical, groups)
	links = _get_links(rows)
	for row in rows:
		_decorate_row(row, physical, groups, links, abbr)
	_compute_running(rows, bf_by_account, physical, groups, cit_names)

	summaries = _build_summaries(
		rows, bf_by_account, physical, groups, cash_names, cit_names, company_currency
	)
	balance_rows = _build_balance_rows(
		rows, cash_rows, cash_total, bf_by_account, groups, cit_names, company_currency
	)
	tabs = _build_tabs(rows, cash_names, groups, cit_names)
	cit_outstanding = _cit_outstanding(company, start, cit_names, groups, bf_by_account)

	date_label = _date_label(start, end)
	return {
		"company": company,
		"currency": company_currency,
		"from_date": str(start),
		"to_date": str(end),
		"from_label": formatdate(start),
		"to_label": formatdate(end),
		"date_label": date_label,
		"balance_rows": balance_rows,
		"tabs": tabs,
		"summaries": summaries,
		"summary": summaries.get("all"),
		"cit_outstanding": cit_outstanding,
		"movements": rows,
	}


# ------------------------------------------------------------------ #
# Validation and accounts                                            #
# ------------------------------------------------------------------ #


def _validate(company, from_date, to_date):
	company = company or frappe.defaults.get_user_default("Company")
	validate_company_access(company)
	if not frappe.has_permission("GL Entry", "read"):
		frappe.throw(_("Not permitted to read GL Entry."), frappe.PermissionError)

	start = getdate(from_date) if from_date else None
	end = getdate(to_date) if to_date else None
	if not start or not end:
		frappe.throw(_("From Date and To Date are required."))
	if start > end:
		frappe.throw(_("From Date cannot be after To Date."))
	return company, start, end


def _cit_currency(cit_accounts, company_currency):
	currencies = {row.account_currency for row in cit_accounts if row.account_currency}
	if len(currencies) == 1:
		return currencies.pop(), False
	return company_currency, True


def _build_groups(cash_rows, cit_accounts, company_currency, abbr):
	groups = {}
	for row in cash_rows:
		groups[row.account] = {
			"id": row.account,
			"name": row.account,
			"short_name": _short_name(row.account, abbr),
			"currency": row.account_currency,
			"display_base": False,
			"is_cit": False,
		}

	if cit_accounts:
		currency, mixed = _cit_currency(cit_accounts, company_currency)
		name = f"{CIT_LABEL} - {abbr}" if abbr else CIT_LABEL
		groups["cit"] = {
			"id": "cit",
			"name": name,
			"short_name": CIT_LABEL,
			"currency": currency,
			"display_base": mixed,
			"is_cit": True,
		}
	return groups


def _build_physical_meta(cash_rows, cit_accounts):
	physical = {}
	for row in cash_rows:
		physical[row.account] = {
			"currency": row.account_currency,
			"group_id": row.account,
			"is_cit": False,
		}
	for row in cit_accounts:
		physical[row.name] = {
			"currency": row.account_currency,
			"group_id": "cit",
			"is_cit": True,
		}
	return physical


def _short_name(account, abbr):
	suffix = f" - {abbr}" if abbr else None
	if suffix and account.endswith(suffix):
		return account[: -len(suffix)]
	return account


# ------------------------------------------------------------------ #
# GL data                                                            #
# ------------------------------------------------------------------ #


def _cit_brought_forward(company, start, cit_names):
	rows = frappe.db.sql(
		"""
		SELECT account,
			SUM(debit_in_account_currency - credit_in_account_currency) AS bf,
			SUM(debit - credit) AS bf_base
		FROM `tabGL Entry`
		WHERE company = %(company)s
			AND docstatus = 1
			AND is_cancelled = 0
			AND posting_date < %(from_date)s
			AND account IN %(accounts)s
		GROUP BY account
		""",
		{"company": company, "from_date": start, "accounts": tuple(cit_names)},
		as_dict=True,
	)
	return {row.account: {"bf": flt(row.bf), "bf_base": flt(row.bf_base)} for row in rows}


def _cit_outstanding(company, start, cit_names, groups, bf_by_account):
	if not cit_names:
		return None

	group = groups["cit"]
	candidates = _open_cheque_candidates(company, start, cit_names)
	nets = _cheque_gl_nets(company, start, cit_names, candidates)
	pe_names = sorted(
		{
			row["voucher_no"]
			for row in candidates
			if row["voucher_type"] == "Payment Entry" and row["voucher_no"]
		}
	)
	pe_refs = _payment_entry_refs(pe_names)

	cheques = []
	for row in candidates:
		if not _cheque_open_at(row, start):
			continue
		net_info = nets.get(row["net_key"])
		if not net_info:
			continue
		net = net_info["net_base"] if group["display_base"] else net_info["net"]
		if not net:
			continue

		refs = []
		if row["voucher_type"] == "Payment Entry":
			refs = pe_refs.get(row["voucher_no"], [])
		else:
			refs = [_ref(row["voucher_type"], row["voucher_no"])]

		cheques.append(
			{
				"voucher_type": row["voucher_type"],
				"voucher_no": row["voucher_no"],
				"posting_date": str(row["posting_date"]),
				"party": row.get("party") or "",
				"reference_no": row.get("reference_no") or "",
				"account": row.get("cit_account") or "",
				"direction": "In" if net > 0 else "Out",
				"amount": abs(net),
				"refs": refs,
			}
		)

	cheques.sort(key=lambda row: (row["posting_date"], row["voucher_no"]))
	total_in = sum(row["amount"] for row in cheques if row["direction"] == "In")
	total_out = sum(row["amount"] for row in cheques if row["direction"] == "Out")
	net_cheques = total_in - total_out

	if group["display_base"]:
		brought_forward = sum(flt(bf_by_account.get(name, {}).get("bf_base")) for name in cit_names)
	else:
		brought_forward = sum(flt(bf_by_account.get(name, {}).get("bf")) for name in cit_names)

	return {
		"count": len(cheques),
		"cheques": cheques,
		"total_in": flt(total_in),
		"total_out": flt(total_out),
		"other": flt(brought_forward - net_cheques),
		"brought_forward": flt(brought_forward),
		"currency": group["currency"],
		"display_base": group["display_base"],
	}


def _open_cheque_candidates(company, start, cit_names):
	params = {
		"company": company,
		"from_date": start,
		"accounts": tuple(cit_names),
	}
	queries = [
		"""
		SELECT
			'Payment Entry' AS voucher_type,
			pe.name AS voucher_no,
			pe.posting_date,
			pe.party_name AS party,
			pe.reference_no,
			CASE WHEN pe.paid_to IN %(accounts)s THEN pe.paid_to ELSE pe.paid_from END AS cit_account,
			pe.check_cleared,
			pe.check_clearing_date,
			pe.check_returned,
			pe.check_return_date,
			pe.clearing_journal_entry,
			cje.posting_date AS clearing_je_date,
			'Payment Entry' AS net_type,
			pe.name AS net_no
		FROM `tabPayment Entry` pe
		LEFT JOIN `tabJournal Entry` cje ON cje.name = pe.clearing_journal_entry
		WHERE pe.company = %(company)s
			AND pe.docstatus = 1
			AND pe.is_check = 1
			AND pe.posting_date < %(from_date)s
			AND (pe.paid_to IN %(accounts)s OR pe.paid_from IN %(accounts)s)
		""",
		"""
		SELECT
			'Expense' AS voucher_type,
			e.name AS voucher_no,
			e.expense_date AS posting_date,
			e.payee AS party,
			e.reference_no,
			e.paid_from AS cit_account,
			e.check_cleared,
			e.check_clearing_date,
			e.check_returned,
			e.check_return_date,
			e.clearing_journal_entry,
			cje.posting_date AS clearing_je_date,
			'Journal Entry' AS net_type,
			e.journal_entry AS net_no
		FROM `tabExpense` e
		LEFT JOIN `tabJournal Entry` cje ON cje.name = e.clearing_journal_entry
		WHERE e.company = %(company)s
			AND e.docstatus = 1
			AND e.is_check = 1
			AND e.expense_date < %(from_date)s
			AND e.paid_from IN %(accounts)s
			AND e.journal_entry IS NOT NULL
			AND e.journal_entry != ''
		""",
		"""
		SELECT
			'Commission Payout' AS voucher_type,
			cp.name AS voucher_no,
			cp.payout_date AS posting_date,
			cp.sales_person AS party,
			cp.reference_no,
			cp.paid_from AS cit_account,
			cp.check_cleared,
			cp.check_clearing_date,
			cp.check_returned,
			cp.check_return_date,
			cp.clearing_journal_entry,
			cje.posting_date AS clearing_je_date,
			'Journal Entry' AS net_type,
			cp.journal_entry AS net_no
		FROM `tabCommission Payout` cp
		LEFT JOIN `tabJournal Entry` cje ON cje.name = cp.clearing_journal_entry
		WHERE cp.company = %(company)s
			AND cp.docstatus = 1
			AND cp.is_check = 1
			AND cp.payout_date < %(from_date)s
			AND cp.paid_from IN %(accounts)s
			AND cp.journal_entry IS NOT NULL
			AND cp.journal_entry != ''
		""",
	]

	candidates = []
	for query in queries:
		for row in frappe.db.sql(query, params, as_dict=True):
			if not row.net_no:
				continue
			row["net_key"] = (row.pop("net_type"), row.pop("net_no"))
			candidates.append(row)
	return candidates


def _cheque_gl_nets(company, start, cit_names, candidates):
	pe_names = sorted({row["net_key"][1] for row in candidates if row["net_key"][0] == "Payment Entry"})
	je_names = sorted({row["net_key"][1] for row in candidates if row["net_key"][0] == "Journal Entry"})
	if not pe_names and not je_names:
		return {}

	conditions = []
	params = {
		"company": company,
		"from_date": start,
		"accounts": tuple(cit_names),
	}
	if pe_names:
		conditions.append("(voucher_type = 'Payment Entry' AND voucher_no IN %(pe_names)s)")
		params["pe_names"] = tuple(pe_names)
	if je_names:
		conditions.append("(voucher_type = 'Journal Entry' AND voucher_no IN %(je_names)s)")
		params["je_names"] = tuple(je_names)

	rows = frappe.db.sql(
		f"""
		SELECT voucher_type, voucher_no,
			SUM(debit_in_account_currency - credit_in_account_currency) AS net,
			SUM(debit - credit) AS net_base
		FROM `tabGL Entry`
		WHERE company = %(company)s
			AND docstatus = 1
			AND is_cancelled = 0
			AND posting_date < %(from_date)s
			AND account IN %(accounts)s
			AND ({" OR ".join(conditions)})
		GROUP BY voucher_type, voucher_no
		""",
		params,
		as_dict=True,
	)
	return {
		(row.voucher_type, row.voucher_no): {
			"net": flt(row.net),
			"net_base": flt(row.net_base),
		}
		for row in rows
	}


def _cheque_open_at(row, start):
	start_date = getdate(start)
	if row.get("check_returned") and row.get("check_return_date"):
		if getdate(row.check_return_date) < start_date:
			return False

	clear_date = row.get("check_clearing_date") or row.get("clearing_je_date")
	return not (clear_date and getdate(clear_date) < start_date)


def _get_movements(company, start, end, accounts):
	if not accounts:
		return []

	rows = frappe.db.sql(
		"""
		SELECT
			gle.account,
			gle.voucher_type,
			gle.voucher_no,
			gle.posting_date,
			MIN(gle.creation) AS creation,
			MIN(gle.name) AS gl_name,
			SUM(gle.debit_in_account_currency - gle.credit_in_account_currency) AS amount,
			SUM(gle.debit - gle.credit) AS amount_base,
			MAX(gle.party) AS party,
			MAX(gle.party_type) AS party_type,
			MAX(gle.against_voucher_type) AS reference_type,
			MAX(gle.against_voucher) AS reference_name
		FROM `tabGL Entry` gle
		WHERE gle.company = %(company)s
			AND gle.docstatus = 1
			AND gle.is_cancelled = 0
			AND gle.posting_date BETWEEN %(from_date)s AND %(to_date)s
			AND gle.account IN %(accounts)s
		GROUP BY gle.account, gle.voucher_type, gle.voucher_no, gle.posting_date
		ORDER BY gle.posting_date, MIN(gle.creation), MIN(gle.name)
		""",
		{
			"company": company,
			"from_date": start,
			"to_date": end,
			"accounts": tuple(accounts),
		},
		as_dict=True,
	)
	return [row for row in rows if flt(row.amount) or flt(row.amount_base)]


def _tag_transfers(rows, physical, groups):
	by_voucher = {}
	for row in rows:
		by_voucher.setdefault((row.voucher_type, row.voucher_no), []).append(row)

	for legs in by_voucher.values():
		positives = [leg for leg in legs if flt(leg.amount_base) > 0]
		negatives = [leg for leg in legs if flt(leg.amount_base) < 0]
		total_in = sum(flt(leg.amount_base) for leg in positives)
		total_out = sum(-flt(leg.amount_base) for leg in negatives)
		transfer_total = min(total_in, total_out)
		if transfer_total <= 0:
			continue

		_allocate_transfer(positives, transfer_total)
		_allocate_transfer(negatives, transfer_total)

		for leg in legs:
			amount = flt(leg.amount)
			amount_base = flt(leg.amount_base)
			transfer_base = flt(leg.pop("_transfer_base", 0))
			if not amount or not amount_base:
				continue

			transfer_acct = abs(amount) * (transfer_base / abs(amount_base))
			transfer_acct = min(abs(amount), transfer_acct)
			if amount > 0:
				leg["transfer_money_in"] = transfer_acct
				leg["transfer_money_out"] = 0.0
				leg["transfer_money_in_base"] = transfer_base
				leg["transfer_money_out_base"] = 0.0
			elif amount < 0:
				leg["transfer_money_in"] = 0.0
				leg["transfer_money_out"] = transfer_acct
				leg["transfer_money_in_base"] = 0.0
				leg["transfer_money_out_base"] = transfer_base
			else:
				continue
			leg["is_transfer"] = 1 if transfer_base > 0 else 0

		for leg in legs:
			if not leg.get("is_transfer"):
				continue
			amount = flt(leg.amount)
			other_accounts = []
			for peer in legs:
				if not (flt(peer.get("transfer_money_in")) or flt(peer.get("transfer_money_out"))):
					continue
				peer_amount = flt(peer.amount)
				if (amount > 0 and peer_amount < 0) or (amount < 0 and peer_amount > 0):
					other_accounts.append(_account_label(peer.account, physical, groups))

			leg["other_accounts"] = list(dict.fromkeys(other_accounts))
			leg["dir_label"] = "From" if amount > 0 else "To"


def _allocate_transfer(legs, transfer_total):
	remaining = transfer_total
	for leg in sorted(legs, key=lambda row: (str(row.get("posting_date") or ""), row.get("gl_name") or "")):
		allocated = 0.0
		if remaining > 0:
			allocated = min(abs(flt(leg.amount_base)), remaining)
			remaining -= allocated
		leg["_transfer_base"] = allocated


def _account_label(account, physical, groups):
	meta = physical.get(account)
	if meta and meta.get("is_cit"):
		return groups["cit"]["name"]
	return account


# ------------------------------------------------------------------ #
# Linked documents                                                   #
# ------------------------------------------------------------------ #


def _get_links(rows):
	pe_names = sorted({row.voucher_no for row in rows if row.voucher_type == "Payment Entry"})
	je_names = sorted({row.voucher_no for row in rows if row.voucher_type == "Journal Entry"})

	return {
		"pe_refs": _payment_entry_refs(pe_names),
		"exp_by_je": _expenses(je_names, "journal_entry"),
		"exp_by_pe": _expenses(pe_names, "payment_entry"),
		"cp_by_je": _commission_payouts(je_names),
		"pe": _payment_entries(pe_names),
		"je": _journal_entries(je_names),
	}


def _payment_entry_refs(names):
	if not names:
		return {}
	rows = frappe.db.sql(
		"""
		SELECT parent, reference_doctype, reference_name
		FROM `tabPayment Entry Reference`
		WHERE parent IN %(parents)s
		ORDER BY parent, idx
		""",
		{"parents": tuple(names)},
		as_dict=True,
	)
	refs = {}
	for row in rows:
		if not row.reference_doctype or not row.reference_name:
			continue
		refs.setdefault(row.parent, []).append(_ref(row.reference_doctype, row.reference_name))
	for parent in refs:
		refs[parent] = _unique_refs(refs[parent])
	return refs


def _expenses(names, fieldname):
	if not names:
		return {}
	if fieldname not in ("journal_entry", "payment_entry"):
		return {}
	query = """
		SELECT name, {0} AS linked, expense_description, payee
		FROM `tabExpense`
		WHERE docstatus = 1 AND {0} IN %(names)s
		ORDER BY name
	""".format(fieldname)
	rows = frappe.db.sql(query, {"names": tuple(names)}, as_dict=True)
	return {row.linked: row for row in rows if row.linked}


def _commission_payouts(names):
	if not names:
		return {}
	rows = frappe.db.sql(
		"""
		SELECT name, journal_entry, sales_person
		FROM `tabCommission Payout`
		WHERE journal_entry IN %(names)s
		ORDER BY name
		""",
		{"names": tuple(names)},
		as_dict=True,
	)
	return {row.journal_entry: row for row in rows if row.journal_entry}


def _payment_entries(names):
	if not names:
		return {}
	return {
		row.name: row
		for row in frappe.get_all(
			"Payment Entry",
			filters={"name": ("in", tuple(names))},
			fields=["name", "party_name", "remarks"],
		)
	}


def _journal_entries(names):
	if not names:
		return {}
	return {
		row.name: row
		for row in frappe.get_all(
			"Journal Entry",
			filters={"name": ("in", tuple(names))},
			fields=["name", "user_remark"],
		)
	}


# ------------------------------------------------------------------ #
# Row decoration and balances                                        #
# ------------------------------------------------------------------ #


def _decorate_row(row, physical, groups, links, abbr):
	meta = physical[row.account]
	group = groups[meta["group_id"]]
	row["group_id"] = meta["group_id"]
	row["account_short"] = group["short_name"] if meta["is_cit"] else _short_name(row.account, abbr)
	row["currency"] = meta["currency"]
	row["group_currency"] = group["currency"]
	row["is_transfer"] = int(row.get("is_transfer") or 0)
	row["amount"] = flt(row.amount)
	row["amount_base"] = flt(row.amount_base)

	exp = _linked_expense(row, links)
	cp = links["cp_by_je"].get(row.voucher_no) if row.voucher_type == "Journal Entry" else None
	pe = links["pe"].get(row.voucher_no) if row.voucher_type == "Payment Entry" else None
	je = links["je"].get(row.voucher_no) if row.voucher_type == "Journal Entry" else None

	refs = []
	if row.voucher_type == "Payment Entry":
		refs.extend(links["pe_refs"].get(row.voucher_no, []))
		if not refs and exp:
			refs.append(_ref("Expense", exp.name))
	elif row.voucher_type == "Journal Entry":
		if exp:
			refs.append(_ref("Expense", exp.name))
		if cp:
			refs.append(_ref("Commission Payout", cp.name))
	if not refs and row.reference_type and row.reference_name:
		refs.append(_ref(row.reference_type, row.reference_name))
	row["refs"] = _unique_refs(refs)

	if row.is_transfer:
		row["type"] = "Transfer"
		row["party"] = ", ".join(row.get("other_accounts") or [])
		row["description"] = _transfer_remark(pe, je)
	else:
		row["type"] = "Commission Payout" if cp else row.voucher_type
		row["party"] = _party(row, exp, cp, pe)
		row["description"] = (exp.expense_description or "") if exp else ""

	row["description_muted"] = not row["description"]
	row["posting_date"] = str(row.posting_date)
	row["money_in"] = row["amount"] if row["amount"] > 0 else 0.0
	row["money_out"] = -row["amount"] if row["amount"] < 0 else 0.0
	row["money_in_base"] = row["amount_base"] if row["amount_base"] > 0 else 0.0
	row["money_out_base"] = -row["amount_base"] if row["amount_base"] < 0 else 0.0
	row["transfer_money_in"] = flt(row.get("transfer_money_in"))
	row["transfer_money_out"] = flt(row.get("transfer_money_out"))
	row["transfer_money_in_base"] = flt(row.get("transfer_money_in_base"))
	row["transfer_money_out_base"] = flt(row.get("transfer_money_out_base"))
	row["external_money_in"] = row["money_in"] - row["transfer_money_in"]
	row["external_money_out"] = row["money_out"] - row["transfer_money_out"]
	row["external_money_in_base"] = row["money_in_base"] - row["transfer_money_in_base"]
	row["external_money_out_base"] = row["money_out_base"] - row["transfer_money_out_base"]
	row["has_external"] = bool(row["external_money_in"] or row["external_money_out"])


def _linked_expense(row, links):
	if row.voucher_type == "Journal Entry":
		return links["exp_by_je"].get(row.voucher_no)
	if row.voucher_type == "Payment Entry":
		return links["exp_by_pe"].get(row.voucher_no)
	return None


def _party(row, exp, cp, pe):
	if exp:
		return exp.payee or row.party or (pe.party_name if pe else "") or ""
	if cp:
		return cp.sales_person or row.party or ""
	if pe:
		return pe.party_name or row.party or ""
	return row.party or ""


def _transfer_remark(pe, je):
	if pe:
		return pe.remarks or ""
	if je:
		return je.user_remark or ""
	return ""


def _compute_running(rows, bf_by_account, physical, groups, cit_names):
	running = {name: flt(bf_by_account.get(name, {}).get("bf")) for name in physical}
	running_base = {name: flt(bf_by_account.get(name, {}).get("bf_base")) for name in physical}
	combined_base = sum(running_base.values())

	for row in rows:
		account = row.account
		running[account] += row["amount"]
		running_base[account] += row["amount_base"]
		combined_base += row["amount_base"]

		row["balance"] = running[account]
		row["balance_base"] = running_base[account]
		if row.group_id == "cit":
			row["group_balance"] = sum(running[name] for name in cit_names)
			row["group_balance_base"] = sum(running_base[name] for name in cit_names)
		else:
			row["group_balance"] = row["balance"]
			row["group_balance_base"] = row["balance_base"]
		row["combined_balance_base"] = combined_base


def _sum_value(row, fieldname, display_base):
	return flt(row.get(f"{fieldname}_base" if display_base else fieldname))


def _build_summaries(rows, bf_by_account, physical, groups, cash_names, cit_names, company_currency):
	by_group = {}
	for row in rows:
		by_group.setdefault(row.group_id, []).append(row)

	summaries = {}
	all_bf_base = sum(flt(bf_by_account.get(name, {}).get("bf_base")) for name in physical)
	summaries["all"] = _summary(
		rows,
		all_bf_base,
		company_currency,
		summary_id="all",
		is_all=True,
		is_cit=False,
		display_base=True,
		account_count=len(cash_names) + (1 if cit_names else 0),
	)

	for account in cash_names:
		meta = groups[account]
		group_rows = by_group.get(account, [])
		summaries[account] = _summary(
			group_rows,
			flt(bf_by_account.get(account, {}).get("bf")),
			meta["currency"],
			summary_id=account,
			is_all=False,
			is_cit=False,
			display_base=False,
		)

	if cit_names:
		meta = groups["cit"]
		group_rows = by_group.get("cit", [])
		if meta["display_base"]:
			bf = sum(flt(bf_by_account.get(name, {}).get("bf_base")) for name in cit_names)
		else:
			bf = sum(flt(bf_by_account.get(name, {}).get("bf")) for name in cit_names)
		summaries["cit"] = _summary(
			group_rows,
			bf,
			meta["currency"],
			summary_id="cit",
			is_all=False,
			is_cit=True,
			display_base=meta["display_base"],
		)
	return summaries


def _summary(rows, brought_forward, currency, summary_id, is_all, is_cit, display_base, account_count=0):
	money_in = sum(_sum_value(row, "external_money_in", display_base) for row in rows)
	money_out = sum(_sum_value(row, "external_money_out", display_base) for row in rows)
	transfers_in = sum(_sum_value(row, "transfer_money_in", display_base) for row in rows)
	transfers_out = sum(_sum_value(row, "transfer_money_out", display_base) for row in rows)
	all_in = sum(_sum_value(row, "money_in", display_base) for row in rows)
	all_out = sum(_sum_value(row, "money_out", display_base) for row in rows)

	return {
		"id": summary_id,
		"currency": currency,
		"display_base": display_base,
		"is_all": is_all,
		"is_cit": is_cit,
		"account_count": account_count,
		"brought_forward": flt(brought_forward),
		"money_in": flt(money_in),
		"money_out": flt(money_out),
		"transfers_in": flt(transfers_in),
		"transfers_out": flt(transfers_out),
		"carried_forward": flt(brought_forward + all_in - all_out),
		"in_count": len([row for row in rows if _sum_value(row, "external_money_in", display_base) > 0]),
		"out_count": len([row for row in rows if _sum_value(row, "external_money_out", display_base) > 0]),
		"row_count": len(rows),
	}


def _build_balance_rows(rows, cash_rows, cash_total, bf_by_account, groups, cit_names, company_currency):
	rows_by_account = {}
	for row in rows:
		rows_by_account.setdefault(row.account, []).append(row)

	balance_rows = []
	for cash_row in cash_rows:
		account_rows = rows_by_account.get(cash_row.account, [])
		money_in = sum(flt(row.money_in) for row in account_rows)
		money_out = sum(flt(row.money_out) for row in account_rows)
		balance_rows.append(
			{
				"kind": "account",
				"id": cash_row.account,
				"name": cash_row.account,
				"short_name": groups[cash_row.account]["short_name"],
				"is_cit": False,
				"currency": cash_row.account_currency,
				"brought_forward": flt(cash_row["brought_forward"]),
				"money_in": money_in,
				"money_out": money_out,
				"carried_forward": flt(cash_row["carried_forward"]),
			}
		)

	cash_rows_in_period = [row for row in rows if not (row.group_id == "cit")]
	balance_rows.append(
		{
			"kind": "subtotal",
			"id": "cash_total",
			"name": _("Total Cash & Bank"),
			"short_name": _("Total Cash & Bank"),
			"is_cit": False,
			"currency": company_currency,
			"brought_forward": flt(cash_total["brought_forward"]),
			"money_in": sum(flt(row.money_in_base) for row in cash_rows_in_period),
			"money_out": sum(flt(row.money_out_base) for row in cash_rows_in_period),
			"carried_forward": flt(cash_total["carried_forward"]),
		}
	)

	if cit_names:
		meta = groups["cit"]
		cit_rows = [row for row in rows if row.group_id == "cit"]
		use_base = meta["display_base"]
		bf = (
			sum(flt(bf_by_account.get(name, {}).get("bf_base")) for name in cit_names)
			if use_base
			else sum(flt(bf_by_account.get(name, {}).get("bf")) for name in cit_names)
		)
		money_in = sum(flt(row.money_in_base) if use_base else flt(row.money_in) for row in cit_rows)
		money_out = sum(flt(row.money_out_base) if use_base else flt(row.money_out) for row in cit_rows)
		balance_rows.append(
			{
				"kind": "account",
				"id": "cit",
				"name": meta["name"],
				"short_name": meta["short_name"],
				"is_cit": True,
				"currency": meta["currency"],
				"brought_forward": bf,
				"money_in": money_in,
				"money_out": money_out,
				"carried_forward": bf + money_in - money_out,
			}
		)

	grand_bf = sum(flt(bf_by_account.get(name, {}).get("bf_base")) for name in bf_by_account)
	grand_in = sum(flt(row.money_in_base) for row in rows)
	grand_out = sum(flt(row.money_out_base) for row in rows)
	balance_rows.append(
		{
			"kind": "grand",
			"id": "grand",
			"name": _("Total incl. Cheques in Transit"),
			"short_name": _("Total incl. Cheques in Transit"),
			"is_cit": False,
			"currency": company_currency,
			"brought_forward": grand_bf,
			"money_in": grand_in,
			"money_out": grand_out,
			"carried_forward": grand_bf + grand_in - grand_out,
		}
	)
	return balance_rows


def _build_tabs(rows, cash_names, groups, cit_names):
	tabs = [{"id": "all", "name": _("All Accounts"), "count": len(rows)}]
	for account in cash_names:
		tabs.append(
			{
				"id": account,
				"name": account,
				"count": len([row for row in rows if row.group_id == account]),
			}
		)
	if cit_names:
		tabs.append(
			{
				"id": "cit",
				"name": groups["cit"]["name"],
				"count": len([row for row in rows if row.group_id == "cit"]),
			}
		)
	return tabs


# ------------------------------------------------------------------ #
# Utilities                                                          #
# ------------------------------------------------------------------ #


def _ref(doctype, name):
	return {"ref_doctype": doctype, "ref_name": name}


def _unique_refs(refs):
	seen = set()
	out = []
	for ref in refs:
		key = (ref.get("ref_doctype"), ref.get("ref_name"))
		if not all(key) or key in seen:
			continue
		seen.add(key)
		out.append(ref)
	return out


def _date_label(start, end):
	if getdate(start) == getdate(end):
		return formatdate(start)
	return f"{formatdate(start)} to {formatdate(end)}"
