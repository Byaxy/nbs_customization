frappe.ui.form.on("Item Description Template", {
	onload(frm) {
		apply_new_document_defaults(frm);
	},

	refresh(frm) {
		apply_new_document_defaults(frm);
	},

	company(frm) {
		if (!frm.is_new() || !frm.doc.company) return;
		set_company_series(frm);
	},
});

function apply_new_document_defaults(frm) {
	if (!frm.is_new()) return;

	if (!frm.doc.company) {
		const company =
			frappe.defaults.get_user_default("company") ||
			frappe.defaults.get_global_default("company");
		if (company) {
			frm.set_value("company", company);
		}
		return;
	}

	set_company_series(frm);
}

function set_company_series(frm) {
	frappe.db.get_value("Company", frm.doc.company, "abbr").then((r) => {
		const abbr = r.message && r.message.abbr;
		if (!abbr || !frm.is_new()) return;
		frm.set_value("naming_series", `${abbr}IDT-.#####`);
	});
}
