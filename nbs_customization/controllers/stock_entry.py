# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.desk.form.linked_with import cancel_all_linked_docs as _cancel_all_linked_docs


def before_cancel(doc, method=None):
	if doc.get("custom_stock_consumption"):
		if not getattr(frappe.flags, "allow_cancel_stock_consumption_entry", False):
			_throw_direct_stock_consumption_cancel_error(doc.custom_stock_consumption)

	if not getattr(doc, "custom_is_loan", 0):
		return

	if getattr(frappe.flags, "allow_cancel_loan_stock_entry", False):
		return

	frappe.throw(
		_(
			"This Stock Entry was created by a Loan Waybill and cannot be cancelled directly. "
			"Cancel the Loan Waybill instead."
		)
	)


@frappe.whitelist()
def cancel_all_linked_docs(docs=None, ignore_doctypes_on_cancel_all=None, root_doctype=None, root_name=None):
	parsed_docs = frappe.parse_json(docs) if isinstance(docs, str) else docs
	names = set()
	if root_doctype == "Stock Entry" and isinstance(root_name, str) and root_name:
		names.add(root_name)
	for docinfo in parsed_docs or []:
		if not isinstance(docinfo, dict) or docinfo.get("doctype") != "Stock Entry":
			continue
		name = docinfo.get("name")
		if isinstance(name, str) and name:
			names.add(name)

	if names:
		protected = frappe.get_all(
			"Stock Entry",
			filters={"name": ("in", sorted(names)), "custom_stock_consumption": ("is", "set")},
			fields=["custom_stock_consumption"],
			limit=1,
		)
		if protected:
			_throw_direct_stock_consumption_cancel_error(protected[0].custom_stock_consumption)

	return _cancel_all_linked_docs(
		docs=docs,
		ignore_doctypes_on_cancel_all=ignore_doctypes_on_cancel_all,
		root_doctype=root_doctype,
		root_name=root_name,
	)


def _throw_direct_stock_consumption_cancel_error(stock_consumption):
	frappe.throw(
		_(
			"This Stock Entry was created by Stock Consumption {0} and cannot be cancelled "
			"directly. Cancel the Stock Consumption instead."
		).format(frappe.bold(stock_consumption)),
		title=_("Not Permitted"),
	)
