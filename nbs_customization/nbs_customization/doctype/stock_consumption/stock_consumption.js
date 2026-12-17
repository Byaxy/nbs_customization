// Copyright (c) 2026, Charles Byakutaga/NBS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Stock Consumption", {
	setup(frm) {
		set_warehouse_queries(frm);
		set_item_queries(frm);
		set_batch_queries(frm);
		set_uom_queries(frm);
		set_converted_sales_order_query(frm);
	},

	onload(frm) {
		disallow_amend(frm);
	},

	refresh(frm) {
		set_warehouse_queries(frm);
		set_batch_queries(frm);
		set_converted_sales_order_query(frm);
		update_transaction_type_visibility(frm);
		disallow_amend(frm);
		load_item_uom_choices(frm);

		if (frm.doc.stock_entry) {
			frm.add_custom_button(
				__("Stock Entry"),
				() => {
					frappe.set_route("Form", "Stock Entry", frm.doc.stock_entry);
				},
				__("View")
			);
			if (frm.doc.docstatus > 0) {
				frm.add_custom_button(
					__("Accounting Ledger"),
					() => {
						open_accounting_ledger(frm);
					},
					__("View")
				);
			}
		}
	},

	company(frm) {
		set_warehouse_queries(frm);
		if (frm.doc.source_warehouse) {
			frappe.db.get_value("Warehouse", frm.doc.source_warehouse, "company", (r) => {
				if (!r || r.company !== frm.doc.company) {
					frm.set_value("source_warehouse", "");
				}
			});
		}
	},

	transaction_type(frm) {
		update_transaction_type_visibility(frm);
		configure_source_warehouse(frm);
		if (frm.doc.transaction_type === "Open Pack") {
			set_opened_warehouse(frm);
		}
	},

	customer(frm) {
		if (frm.doc.converted_sales_order) {
			frm.set_value("converted_sales_order", "");
		}
	},

	source_warehouse(frm) {
		if (!frm.doc.source_warehouse) return;
		(frm.doc.items || []).forEach((row) => {
			frappe.model.set_value(row.doctype, row.name, "warehouse", frm.doc.source_warehouse);
		});
		set_batch_queries(frm);
	},

	sealed_item(frm) {
		if (!frm.doc.sealed_item) {
			frm._item_uoms = [];
			frm.set_value({
				sealed_uom: "",
				opened_uom: "",
				opened_quantity: 0,
				opened_warehouse: "",
				opened_batch: "",
			});
			return;
		}
		frappe.call({
			method: "nbs_customization.nbs_customization.doctype.stock_consumption.stock_consumption.get_item_uom_details_for_form",
			args: { item_code: frm.doc.sealed_item },
			callback(r) {
				const data = r.message || {};
				frm._item_uoms = data.uoms || [];
				frm.set_value("sealed_uom", data.sealed_uom || "");
				frm.set_value("opened_uom", data.opened_uom || "");
				frm.set_value("opened_quantity", data.units_per_pack || 0);
				set_opened_warehouse(frm);
				set_batch_queries(frm);
			},
		});
	},

	sealed_uom(frm) {
		refresh_uom_conversion(frm);
	},

	opened_uom(frm) {
		refresh_uom_conversion(frm);
	},
});

frappe.ui.form.on("Stock Consumption Item", {
	item_code(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.item_code) {
			frappe.model.set_value(cdt, cdn, {
				uom: "",
				batch_no: "",
				warehouse: "",
				description: "",
			});
			return;
		}
		frappe.call({
			method: "nbs_customization.nbs_customization.doctype.stock_consumption.stock_consumption.get_consumption_defaults",
			args: { item_code: row.item_code, warehouse: frm.doc.source_warehouse },
			callback(r) {
				const data = r.message || {};
				frappe.model.set_value(cdt, cdn, {
					uom: data.default_uom || "",
					warehouse: frm.doc.source_warehouse || "",
					batch_no: "",
					description: data.description || "",
				});
			},
		});
	},
});

function set_warehouse_queries(frm) {
	frm.set_query("source_warehouse", () => {
		const filters = { company: frm.doc.company, is_group: 0, disabled: 0 };
		if (frm.doc.transaction_type === "Open Pack") {
			filters.custom_is_opened_packs_warehouse = 0;
		}
		if (frm.doc.transaction_type === "Opened Pack Write-off") {
			filters.custom_is_opened_packs_warehouse = 1;
		}
		return { filters };
	});
}

function set_item_queries(frm) {
	const item_query = () => {
		if (!frm.doc.source_warehouse) {
			return { filters: { is_stock_item: 1 } };
		}
		return {
			query: "nbs_customization.nbs_customization.doctype.stock_consumption.stock_consumption.get_items_with_stock",
			filters: { warehouse: frm.doc.source_warehouse },
		};
	};
	frm.set_query("item_code", "items", item_query);
	frm.set_query("sealed_item", item_query);
}

function load_item_uom_choices(frm) {
	if (!frm.doc.sealed_item) {
		frm._item_uoms = [];
		return;
	}
	frappe.call({
		method: "nbs_customization.nbs_customization.doctype.stock_consumption.stock_consumption.get_item_uom_choices",
		args: { item_code: frm.doc.sealed_item },
		callback(r) {
			frm._item_uoms = r.message || [];
		},
	});
}

function set_uom_queries(frm) {
	const uom_query = () => {
		if (!frm.doc.sealed_item) {
			return { filters: { name: ["=", ""] } };
		}
		return { filters: { name: ["in", frm._item_uoms || []] } };
	};
	frm.set_query("sealed_uom", uom_query);
	frm.set_query("opened_uom", uom_query);
}

function refresh_uom_conversion(frm) {
	if (!frm.doc.sealed_item || !frm.doc.sealed_uom || !frm.doc.opened_uom) return;
	frappe.call({
		method: "nbs_customization.nbs_customization.doctype.stock_consumption.stock_consumption.get_item_uom_details_for_form",
		args: {
			item_code: frm.doc.sealed_item,
			sealed_uom: frm.doc.sealed_uom,
			opened_uom: frm.doc.opened_uom,
		},
		callback(r) {
			const data = r.message || {};
			if (data.units_per_pack) {
				frm.set_value("opened_quantity", data.units_per_pack);
			}
		},
	});
}

function disallow_amend(frm) {
	if (frm.doc.docstatus !== 2) return;
	if (frm.perm && frm.perm[0]) frm.perm[0].amend = 0;
	if (frm.toolbar) frm.toolbar.can_amend = () => false;
	if (frm.page && frm.page.btn_primary && frm.page.btn_primary.text().trim() === __("Amend")) {
		frm.page.clear_primary_action();
	}
}

function set_converted_sales_order_query(frm) {
	frm.set_query("converted_sales_order", () => {
		if (!frm.doc.customer) {
			return { filters: { name: ["=", ""] } };
		}
		return { filters: { customer: frm.doc.customer, docstatus: 1 } };
	});
}

function update_transaction_type_visibility(frm) {
	const has_type = Boolean(frm.doc.transaction_type);
	const is_open_pack = frm.doc.transaction_type === "Open Pack";
	[
		"open_pack_section",
		"sealed_item",
		"sealed_batch",
		"sealed_uom",
		"column_break_open_pack",
		"opened_uom",
		"opened_quantity",
		"opened_warehouse",
		"opened_batch",
	].forEach((fieldname) => frm.toggle_display(fieldname, is_open_pack));
	frm.toggle_display("items_section", has_type && !is_open_pack);
	frm.toggle_display("items", has_type && !is_open_pack);
}

function set_batch_queries(frm) {
	const batch_query = (item_code) => {
		if (!item_code || !frm.doc.source_warehouse) {
			return { filters: { name: ["=", ""] } };
		}
		return {
			query: "nbs_customization.nbs_customization.doctype.stock_consumption.stock_consumption.get_batches_with_stock",
			filters: { item_code, warehouse: frm.doc.source_warehouse },
		};
	};
	frm.set_query("sealed_batch", () => batch_query(frm.doc.sealed_item));
	frm.set_query("batch_no", "items", (doc, cdt, cdn) => {
		const row = locals[cdt][cdn];
		return batch_query(row.item_code);
	});
}

function configure_source_warehouse(frm) {
	if (frm.doc.transaction_type === "Opened Pack Write-off") {
		fetch_opened_warehouse(frm, (warehouse) => {
			if (warehouse) frm.set_value("source_warehouse", warehouse);
		});
	} else if (frm.doc.transaction_type === "Open Pack") {
		set_opened_warehouse(frm);
	}
}

function set_opened_warehouse(frm) {
	fetch_opened_warehouse(frm, (warehouse) => {
		frm.set_value("opened_warehouse", warehouse || "");
	});
}

function fetch_opened_warehouse(frm, callback) {
	if (!frm.doc.company) {
		callback("");
		return;
	}
	frappe.db.get_value(
		"Warehouse",
		{
			company: frm.doc.company,
			custom_is_opened_packs_warehouse: 1,
			is_group: 0,
		},
		"name",
		(r) => callback(r && r.name)
	);
}

function open_accounting_ledger(frm) {
	frappe.route_options = {
		voucher_no: frm.doc.stock_entry,
		from_date: frm.doc.posting_date,
		to_date: moment(frm.doc.modified).format("YYYY-MM-DD"),
		company: frm.doc.company,
		categorize_by: "Categorize by Voucher (Consolidated)",
		show_cancelled_entries: frm.doc.docstatus === 2,
		ignore_prepared_report: true,
	};
	frappe.set_route("query-report", "General Ledger");
}
