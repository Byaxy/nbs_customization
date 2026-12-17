// Copyright (c) 2026, Charles Byakutaga/NBS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Stock Entry", {
	setup(frm) {
		configure_linked_stock_consumption(frm);
	},

	refresh(frm) {
		configure_linked_stock_consumption(frm);
	},
});

function configure_linked_stock_consumption(frm) {
	if (!frm.doc.custom_stock_consumption) return;
	const ignored = frm.ignore_doctypes_on_cancel_all || [];
	if (!ignored.includes("Stock Consumption")) {
		frm.ignore_doctypes_on_cancel_all = [...ignored, "Stock Consumption"];
	}
	frm.set_df_property("custom_trial_outcome", "read_only", 1);
	frm.set_df_property("custom_converted_sales_order", "read_only", 1);
	frm.set_df_property("custom_technician", "read_only", 1);
}
