const BID_ITEM_FIELDS = [
	"custom_description_template",
	"custom_bid_description",
	"custom_bid_image",
];

frappe.ui.form.on("Quotation", {
	refresh(frm) {
		set_bid_template_queries(frm);
		add_save_row_as_template_button(frm);
	},

	custom_nb_template(frm) {
		apply_note_template(frm);
	},
});

frappe.ui.form.on("Quotation Item", {
	custom_description_template(frm, cdt, cdn) {
		apply_description_template(frm, cdt, cdn);
	},

	item_code(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row) return;

		const updates = {};
		for (const fieldname of BID_ITEM_FIELDS) {
			if (row[fieldname]) updates[fieldname] = "";
		}
		if (Object.keys(updates).length) {
			frappe.model.set_value(cdt, cdn, updates);
		}
	},
});

function set_bid_template_queries(frm) {
	frm.set_query("custom_description_template", "items", function (doc, cdt, cdn) {
		const row = locals[cdt] && locals[cdt][cdn];
		return {
			filters: {
				disabled: 0,
				item_code: row ? row.item_code : "",
				company: doc.company,
			},
		};
	});

	frm.set_query("custom_nb_template", function (doc) {
		return {
			filters: [
				["disabled", "=", 0],
				["company", "in", [doc.company || "", ""]],
			],
		};
	});
}

function apply_description_template(frm, cdt, cdn) {
	const row = locals[cdt] && locals[cdt][cdn];
	if (!row || !row.custom_description_template) return;

	const requested_template = row.custom_description_template;
	const requested_item = row.item_code;

	frappe.db
		.get_value("Item Description Template", requested_template, ["description", "image"])
		.then((r) => {
			const current_row = locals[cdt] && locals[cdt][cdn];
			if (!current_row) return;
			if (current_row.custom_description_template !== requested_template) return;
			if (current_row.item_code !== requested_item) return;

			const template = r.message;
			if (!template) return;

			frappe.model.set_value(cdt, cdn, {
				custom_bid_description: template.description || "",
				custom_bid_image: template.image || "",
			});
		});
}

function apply_note_template(frm) {
	if (!frm.doc.custom_nb_template) return;

	const requested_template = frm.doc.custom_nb_template;

	frappe.db.get_value("Quotation Note Template", requested_template, "content").then((r) => {
		if (frm.doc.custom_nb_template !== requested_template) return;

		const content = (r.message && r.message.content) || "";
		const current = frm.doc.custom_nb || "";

		if (hasText(current) && normalizeRichHtml(current) !== normalizeRichHtml(content)) {
			frappe.confirm(
				__("Replace the current NB text with the selected template content?"),
				() => frm.set_value("custom_nb", content)
			);
			return;
		}

		frm.set_value("custom_nb", content);
	});
}

function add_save_row_as_template_button(frm) {
	if (frm.doc.docstatus !== 0) return;

	frm.add_custom_button(
		__("Save Row as Template"),
		() => save_selected_row_as_template(frm),
		__("Actions")
	);
}

function save_selected_row_as_template(frm) {
	const grid = frm.fields_dict.items && frm.fields_dict.items.grid;
	const row = grid && grid.get_selected_children()[0];

	if (!row) {
		frappe.msgprint(__("Select one quotation item row first."));
		return;
	}

	if (!hasText(row.custom_bid_description)) {
		frappe.msgprint(__("The selected row has no Bid Description to save."));
		return;
	}

	frappe.prompt(
		{
			fieldname: "title",
			fieldtype: "Data",
			label: __("Title"),
			reqd: 1,
		},
		(values) => {
			frappe
				.call({
					method: "nbs_customization.bid_quotation.create_item_description_template",
					args: {
						title: values.title,
						item_code: row.item_code,
						company: frm.doc.company,
						description: row.custom_bid_description,
						image: row.custom_bid_image || "",
					},
					freeze: true,
					freeze_message: __("Saving template..."),
				})
				.then((r) => {
					if (r.message) {
						frappe.show_alert({
							message: __("Template {0} created.", [r.message]),
							indicator: "green",
						});
					}
				});
		},
		__("Save Row as Template"),
		__("Create")
	);
}

function hasText(html) {
	return Boolean(normalizeHtml(html));
}

function normalizeHtml(html) {
	return strip_html(html || "")
		.replace(/&nbsp;/g, " ")
		.trim();
}

function normalizeRichHtml(html) {
	return (html || "").replace(/&nbsp;/g, " ").trim();
}
