import frappe

REPORT = "Daily Income and Expense"


def execute():
	if not frappe.db.exists("Report", REPORT):
		return

	frappe.delete_doc(
		"Report",
		REPORT,
		force=True,
		ignore_permissions=True,
		ignore_missing=True,
	)
	frappe.db.commit()
	frappe.clear_cache()
