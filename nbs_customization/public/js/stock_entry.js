// Copyright (c) 2026, Charles Byakutaga/NBS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Stock Entry", {
	setup(frm) {
		ignore_linked_stock_consumption(frm);
	},

	refresh(frm) {
		ignore_linked_stock_consumption(frm);
	},
});

function ignore_linked_stock_consumption(frm) {
	if (!frm.doc.custom_stock_consumption) return;
	const ignored = frm.ignore_doctypes_on_cancel_all || [];
	if (!ignored.includes("Stock Consumption")) {
		frm.ignore_doctypes_on_cancel_all = [...ignored, "Stock Consumption"];
	}
}
