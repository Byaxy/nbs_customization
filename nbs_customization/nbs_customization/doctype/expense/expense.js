// Copyright (c) 2024, NBS Solutions and contributors
// For license information, please see license.txt

frappe.ui.form.on("Expense", {
	setup(frm) {
		frm.set_query("mode_of_payment", () => ({
			filters: {
				enabled: 1,
			},
		}));
		frm.set_query("paid_from", () => ({
			filters: {
				company: frm.doc.company || frappe.defaults.get_user_default("Company"),
				is_group: 0,
			},
		}));
		frm.set_query("cost_center", () => ({
			filters: {
				company: frm.doc.company || frappe.defaults.get_user_default("Company"),
				is_group: 0,
			},
		}));
		frm.set_query("purchase_invoice", () => ({
			query: "nbs_customization.nbs_customization.doctype.expense.expense.get_purchase_invoices_search",
			filters: {
				company: frm.doc.company || frappe.defaults.get_user_default("Company"),
			},
		}));
		frm.set_query("expense_category", () => {
			if (!frm.doc.is_accompanying) return {};
			return {
				filters: {
					is_accompanying_expense: 1,
				},
			};
		});
		frm.set_query("linked_purchase", () => ({
			filters: {
				docstatus: 1,
				company: frm.doc.company || frappe.defaults.get_user_default("Company"),
			},
		}));
		frm.set_query("linked_purchase_order", () => ({
			query: "nbs_customization.nbs_customization.doctype.expense.expense.get_purchase_orders_search",
			filters: {
				company: frm.doc.company || frappe.defaults.get_user_default("Company"),
			},
		}));
		frm.set_query("purchase_order", "purchase_orders", () => ({
			query: "nbs_customization.nbs_customization.doctype.expense.expense.get_purchase_orders_search",
			filters: {
				company: frm.doc.company || frappe.defaults.get_user_default("Company"),
			},
		}));
		frm.set_query("linked_shipment", () => ({
			query: "nbs_customization.nbs_customization.doctype.inbound_shipment.inbound_shipment.get_shipments_search",
			filters: {
				company: frm.doc.company || frappe.defaults.get_user_default("Company"),
			},
		}));
	},

	refresh(frm) {
		lock_paid_from(frm);
		toggle_accompanying_fields(frm);
		toggle_payment_fields(frm);
		toggle_lcv_button(frm);
		resolve_paid_to(frm);
		toggle_reference_required(frm);
		update_paid_from_balance(frm);
		add_check_clearing_buttons(frm);
	},

	on_submit(frm) {
		frappe.set_route("List", "Expense");
	},

	validate(frm) {
		if (frm.doc.is_check) {
			if (!frm.doc.reference_no || !frm.doc.reference_date) {
				frappe.msgprint(
					__("Cheque/Reference No and Reference Date are mandatory for Check payments.")
				);
				frappe.validated = false;
			}
			if (!frm.doc.check_bank) {
				frappe.msgprint(__("Check Bank is mandatory for Check payments."));
				frappe.validated = false;
			}
		}
	},

	// ---------------------------------------------------------------- //
	// Field events                                                       //
	// ---------------------------------------------------------------- //

	company(frm) {
		frm.set_value("cost_center", null);
		frm.set_value("purchase_invoice", null);
		frm.set_value("linked_purchase_order", null);
		frm.clear_table("purchase_orders");
		frm.set_value("linked_shipment", null);
		frm.set_value("mode_of_payment", null);
		frm.set_value("paid_from", null);
		frm.set_value("paid_from_account_currency", null);
		frm.set_value("paid_to", null);
		frm.set_value("paid_to_account_currency", null);
		frm.refresh_fields([
			"cost_center",
			"purchase_invoice",
			"linked_purchase_order",
			"purchase_orders",
			"linked_shipment",
			"mode_of_payment",
			"paid_from",
			"paid_to",
		]);
	},

	payment_type(frm) {
		toggle_payment_fields(frm);
		if (frm.doc.payment_type === "Direct Payment") {
			frm.set_value("purchase_invoice", null);
		}
		frm.set_value("paid_to", null);
		frm.set_value("paid_to_account_currency", null);
		resolve_paid_to(frm);
	},

	mode_of_payment(frm) {
		if (!frm.doc.mode_of_payment) {
			frm.set_value("paid_from", null);
			frm.set_value("paid_from_account_currency", null);
			frm.doc.is_check = 0;
			toggle_reference_required(frm);
			return;
		}
		frappe.call({
			method: "nbs_customization.nbs_customization.doctype.expense.expense.get_payment_method_account",
			args: {
				mode_of_payment: frm.doc.mode_of_payment,
				company: frm.doc.company || frappe.defaults.get_user_default("Company"),
			},
			callback(r) {
				if (r.message) {
					frm.set_value("paid_from", r.message.account);
					frm.set_value("paid_from_account_currency", r.message.account_currency);
					if (r.message.is_check) {
						frm.doc.is_check = 1;
						if (r.message.clearing_account_outward) {
							frm.set_value("paid_from", r.message.clearing_account_outward);
						}
						if (
							r.message.default_clearing_destination &&
							!frm.doc.clearing_destination_account
						) {
							frm.set_value(
								"clearing_destination_account",
								r.message.default_clearing_destination
							);
						}
					} else {
						frm.doc.is_check = 0;
					}
					toggle_reference_required(frm);
					update_paid_from_balance(frm);
				}
			},
		});
	},

	paid_from(frm) {
		if (!frm.doc.paid_from) {
			frm.set_value("paid_from_account_currency", null);
			frm.set_df_property("paid_from", "description", "");
			toggle_reference_required(frm);
			return;
		}
		frappe.db.get_value(
			"Account",
			frm.doc.paid_from,
			["account_currency", "account_type"],
			(r) => {
				if (r) {
					frm.set_value("paid_from_account_currency", r.account_currency);
				}
				toggle_reference_required(frm);
				update_paid_from_balance(frm);
			}
		);
	},

	expense_date(frm) {
		update_paid_from_balance(frm);
	},

	is_accompanying(frm) {
		toggle_accompanying_fields(frm);
		if (!frm.doc.is_accompanying) {
			frm.set_value("expense_scope", null);
			frm.set_value("linked_purchase", null);
			frm.set_value("linked_purchase_order", null);
			frm.clear_table("purchase_orders");
			frm.set_value("linked_shipment", null);
			frm.set_value("landed_cost_voucher", null);
		}
		resolve_paid_to(frm);
	},

	expense_scope(frm) {
		toggle_accompanying_fields(frm);
		// Clear the unused link when switching scope — normalize legacy alias
		const normalized =
			frm.doc.expense_scope === "Single Purchase Order"
				? "Purchase Order"
				: frm.doc.expense_scope;
		if (normalized !== frm.doc.expense_scope) {
			frm.set_value("expense_scope", normalized);
			return;
		}
		if (normalized === "Purchase Order") {
			frm.set_value("linked_shipment", null);
		} else if (normalized === "Inbound Shipment") {
			frm.set_value("linked_purchase", null);
			frm.set_value("linked_purchase_order", null);
			frm.clear_table("purchase_orders");
		}
	},

	purchase_invoice(frm) {
		if (!frm.doc.purchase_invoice) {
			frm.set_value("paid_to", null);
			frm.set_value("paid_to_account_currency", null);
			return;
		}
		frappe.call({
			method: "nbs_customization.nbs_customization.doctype.expense.expense.get_invoice_details",
			args: { purchase_invoice: frm.doc.purchase_invoice },
			callback(r) {
				if (r.message) {
					const pi = r.message;
					frm.set_value("amount", pi.outstanding_amount);
					if (!frm.doc.payee) frm.set_value("payee", pi.supplier_name || pi.supplier);
					frappe.show_alert(
						{
							message: __(
								`Outstanding: ${frappe.format(pi.outstanding_amount, {
									fieldtype: "Currency",
								})}`
							),
							indicator: "blue",
						},
						5
					);
					resolve_paid_to(frm);
				}
			},
		});
	},

	expense_category(frm) {
		resolve_paid_to(frm);
	},

	linked_purchase(frm) {
		if (!frm.doc.linked_purchase || !frm.doc.company) return;
		frappe.db.get_value("Purchase Receipt", frm.doc.linked_purchase, "company", (r) => {
			if (r && r.company !== frm.doc.company) {
				frappe.msgprint(
					__("The selected Purchase Receipt belongs to a different company.")
				);
				frm.set_value("linked_purchase", null);
			}
		});
	},

	linked_purchase_order(frm) {
		if (!frm.doc.linked_purchase_order || !frm.doc.company) return;
		frappe.db.get_value("Purchase Order", frm.doc.linked_purchase_order, "company", (r) => {
			if (r && r.company !== frm.doc.company) {
				frappe.msgprint(__("The selected Purchase Order belongs to a different company."));
				frm.set_value("linked_purchase_order", null);
			}
		});
	},

	linked_shipment(frm) {
		if (!frm.doc.linked_shipment) {
			clear_shipment_info_panel(frm);
			return;
		}
		fetch_shipment_info(frm);
	},
});

frappe.ui.form.on("Expense Purchase Order", {
	purchase_order(frm, cdt, cdn) {
		const row = frappe.get_doc(cdt, cdn);
		if (!row.purchase_order) return;
		if (!frm.doc.company) return;
		// Duplicate check
		for (const r of frm.doc.purchase_orders || []) {
			if (r.name === cdn) continue;
			if (r.purchase_order === row.purchase_order) {
				frappe.msgprint(__("Purchase Order {0} already added.", [row.purchase_order]));
				frappe.model.set_value(cdt, cdn, "purchase_order", "");
				return;
			}
		}
		frappe.db.get_value("Purchase Order", row.purchase_order, "company", (r) => {
			if (r && r.company !== frm.doc.company) {
				frappe.msgprint(__("The selected Purchase Order belongs to a different company."));
				frappe.model.set_value(cdt, cdn, "purchase_order", "");
			}
		});
	},
});

// ------------------------------------------------------------------ //
// Field visibility helpers                                             //
// ------------------------------------------------------------------ //

function toggle_payment_fields(frm) {
	const is_invoice = frm.doc.payment_type === "Against Purchase Invoice";
	frm.set_df_property("purchase_invoice", "hidden", is_invoice ? 0 : 1);
	frm.set_df_property("purchase_invoice", "reqd", is_invoice ? 1 : 0);
	frm.refresh_fields(["purchase_invoice"]);
}

function toggle_accompanying_fields(frm) {
	const show = frm.doc.is_accompanying ? 1 : 0;
	const raw = frm.doc.expense_scope || "Purchase Order";
	const scope = raw === "Single Purchase Order" ? "Purchase Order" : raw;
	// auto-migrate legacy value in-place
	if (raw !== scope) frm.set_value("expense_scope", scope);
	const is_single = scope === "Purchase Order";
	const is_shipment = scope === "Inbound Shipment";

	// Scope selector only when accompanying
	frm.set_df_property("expense_scope", "hidden", show ? 0 : 1);

	// Single PO fields — now multi-PO table, legacy field stays hidden
	frm.set_df_property("purchase_orders", "hidden", show && is_single ? 0 : 1);
	frm.set_df_property("purchase_orders", "reqd", show && is_single ? 1 : 0);
	// legacy field hidden always (server still syncs it)
	frm.set_df_property("linked_purchase_order", "hidden", 1);
	frm.set_df_property("linked_purchase_order", "reqd", 0);

	// Shipment fields
	frm.set_df_property("linked_shipment", "hidden", show && is_shipment ? 0 : 1);
	frm.set_df_property("linked_shipment", "reqd", show && is_shipment ? 1 : 0);

	frm.refresh_fields([
		"expense_scope",
		"purchase_orders",
		"linked_purchase_order",
		"linked_shipment",
	]);

	// Clear the info panel if not shipment scope
	if (!show || !is_shipment) {
		clear_shipment_info_panel(frm);
	}
}

// ------------------------------------------------------------------ //
// Paid-to resolution                                                   //
// ------------------------------------------------------------------ //

function resolve_paid_to(frm) {
	// Against Purchase Invoice → the supplier's payable account
	if (frm.doc.payment_type === "Against Purchase Invoice") {
		if (!frm.doc.purchase_invoice) {
			frm.set_value("paid_to", null);
			frm.set_value("paid_to_account_currency", null);
			return;
		}
		frappe.db.get_value("Purchase Invoice", frm.doc.purchase_invoice, "supplier", (r) => {
			if (!r || !r.supplier) return;
			frappe.call({
				method: "nbs_customization.nbs_customization.doctype.expense.expense.get_supplier_payable_details",
				args: {
					supplier: r.supplier,
					company: frm.doc.company || frappe.defaults.get_user_default("Company"),
				},
				callback(pr) {
					if (pr.message) {
						frm.set_value("paid_to", pr.message.paid_to);
						frm.set_value("paid_to_account_currency", pr.message.account_currency);
					}
				},
			});
		});
		return;
	}

	// Direct Payment → the category's expense account (JE debit side)
	if (!frm.doc.expense_category) {
		frm.set_value("paid_to", null);
		frm.set_value("paid_to_account_currency", null);
		return;
	}
	frappe.db.get_value("Expense Category", frm.doc.expense_category, "expense_account", (r) => {
		if (r && r.expense_account) {
			frm.set_value("paid_to", r.expense_account);
			frappe.db.get_value("Account", r.expense_account, "account_currency", (cr) => {
				frm.set_value("paid_to_account_currency", cr ? cr.account_currency : null);
			});
		}
	});
}

// ------------------------------------------------------------------ //
// Shipment info panel                                                  //
// ------------------------------------------------------------------ //

function fetch_shipment_info(frm) {
	frappe.call({
		method: "nbs_customization.nbs_customization.doctype.inbound_shipment.inbound_shipment.get_shipment_summary",
		args: { shipment_name: frm.doc.linked_shipment },
		callback(r) {
			if (r.message) render_shipment_info_panel(frm, r.message);
		},
	});
}

function render_shipment_info_panel(frm, s) {
	// Find or create a notification area below the linked_shipment field
	const $field = frm.get_field("linked_shipment").$wrapper;
	$field.find(".shipment-info-panel").remove();
	$field.append(`
        <div class="shipment-info-panel alert alert-info mt-2 mb-0" style="font-size:12px;">
            <strong>${frm.doc.linked_shipment}</strong> —
            ${s.shipping_mode} | ${s.carrier} |
            ${s.pr_count} Purchase Receipt(s) |
            ${flt(s.total_chargeable_weight, 2)} kg chargeable |
            Status: <b>${s.status}</b>
        </div>
    `);
}

function clear_shipment_info_panel(frm) {
	const field = frm.get_field("linked_shipment");
	if (field) field.$wrapper.find(".shipment-info-panel").remove();
}

// ------------------------------------------------------------------ //
// Custom action buttons                                                //
// ------------------------------------------------------------------ //

function set_reference_required(frm, required) {
	frm.set_df_property("reference_no", "reqd", required);
	frm.set_df_property("reference_date", "reqd", required);
	frm.set_df_property("check_bank", "reqd", required);
	frm.toggle_display("check_bank", required);
}

// paid_from is driven solely by Mode of Payment — never user-editable.
function lock_paid_from(frm) {
	frm.set_df_property("paid_from", "read_only", 1);
}

// Live balance under paid_from; green when positive, red when negative.
function update_paid_from_balance(frm) {
	if (!frm.doc.paid_from) {
		frm.set_df_property("paid_from", "description", "");
		return;
	}
	const account = frm.doc.paid_from;
	const as_of = frm.doc.expense_date || frappe.datetime.get_today();
	frappe.call({
		method: "nbs_customization.controllers.check_clearing.get_account_balance",
		args: {
			account: account,
			company: frm.doc.company,
			date: as_of,
		},
		callback(r) {
			// ignore stale responses after the user switched account
			if (!r.message || frm.doc.paid_from !== account) return;
			const balance = flt(r.message.balance);
			const color = balance > 0 ? "#10b981" : balance < 0 ? "#ef4444" : "#6b7280";
			const formatted = format_currency(balance, r.message.account_currency);
			frm.set_df_property(
				"paid_from",
				"description",
				`<span style="color:${color};font-weight:600;">${__(
					"Balance"
				)} (${as_of}): ${formatted}</span>`
			);
		},
	});
}

function toggle_reference_required(frm) {
	// Check is_check first (clearing account has no account_type)
	if (frm.doc.is_check) {
		set_reference_required(frm, true);
		return;
	}
	if (frm.doc.mode_of_payment) {
		frappe.db.get_value("Mode of Payment", frm.doc.mode_of_payment, "is_check", (mr) => {
			if (mr && mr.is_check) {
				frm.doc.is_check = 1;
				set_reference_required(frm, true);
				return;
			}
			// fallback to Bank check
			if (!frm.doc.paid_from) {
				set_reference_required(frm, false);
				return;
			}
			frappe.db.get_value("Account", frm.doc.paid_from, "account_type", (r) => {
				set_reference_required(frm, !!r && r.account_type === "Bank");
			});
		});
		return;
	}
	if (!frm.doc.paid_from) {
		set_reference_required(frm, false);
		return;
	}
	frappe.db.get_value("Account", frm.doc.paid_from, "account_type", (r) => {
		set_reference_required(frm, !!r && r.account_type === "Bank");
	});
}

function add_check_clearing_buttons(frm) {
	if (frm.doc.docstatus !== 1 || !frm.doc.is_check || frm.doc.check_returned) return;

	if (!frm.doc.check_cleared && !frm.doc.clearing_journal_entry) {
		frm.add_custom_button(
			__("Mark Check Cleared"),
			() => expense_clearing_dialog(frm),
			__("Cheque")
		);
	}

	frm.add_custom_button(
		__("Mark Check Returned"),
		() => {
			frappe.confirm(
				__(
					"Mark this cheque as returned/bounced? This reverses any clearing and cancels the Expense, re-opening allocations."
				),
				() => {
					frappe.call({
						method: "nbs_customization.nbs_customization.doctype.expense.expense.mark_expense_check_returned",
						args: { name: frm.doc.name },
						freeze: true,
						freeze_message: __("Marking cheque as returned..."),
						callback(r) {
							if (!r.exc) {
								frappe.msgprint(
									__("Expense {0} cancelled as returned.", [frm.doc.name])
								);
								frm.reload_doc();
							}
						},
					});
				}
			);
		},
		__("Cheque")
	);
}

function expense_clearing_dialog(frm) {
	let d = new frappe.ui.Dialog({
		title: __("Mark Check Cleared"),
		fields: [
			{
				fieldtype: "Link",
				fieldname: "clearing_destination_account",
				label: __("Destination Account"),
				options: "Account",
				default: frm.doc.clearing_destination_account,
				reqd: 1,
				get_query() {
					return {
						filters: {
							company: frm.doc.company,
							is_group: 0,
							account_type: ["in", ["Bank", "Cash"]],
						},
					};
				},
			},
			{
				fieldtype: "Date",
				fieldname: "clearing_date",
				label: __("Clearing Date"),
				default: frappe.datetime.get_today(),
				reqd: 1,
			},
		],
		primary_action_label: __("Clear"),
		primary_action(values) {
			frappe.call({
				method: "nbs_customization.nbs_customization.doctype.expense.expense.mark_expense_check_cleared",
				args: {
					name: frm.doc.name,
					destination_account: values.clearing_destination_account,
					clearing_date: values.clearing_date,
				},
				freeze: true,
				freeze_message: __("Clearing cheque..."),
				callback(r) {
					if (!r.exc) {
						frappe.msgprint(
							__("Cheque cleared. Journal Entry {0} created.", [
								r.message.journal_entry,
							])
						);
						d.hide();
						frm.reload_doc();
					}
				},
			});
		},
	});
	d.show();
}

function toggle_lcv_button(frm) {
	frm.remove_custom_button(__("Make Landed Cost Voucher"), __("Create"));
	frm.remove_custom_button(__("View Landed Cost Voucher"), __("View"));
	frm.remove_custom_button(__("View Inbound Shipment"), __("View"));
	frm.remove_custom_button(__("View Purchase Order"), __("View"));
	frm.remove_custom_button(__("View Purchase Orders"), __("View"));
	frm.remove_custom_button(__("View Payment Entry"), __("View"));

	const submitted = frm.doc.docstatus === 1;
	const is_acc = frm.doc.is_accompanying;
	const lcv_not_made = !frm.doc.landed_cost_voucher;
	const raw_scope = frm.doc.expense_scope || "Purchase Order";
	const scope = raw_scope === "Single Purchase Order" ? "Purchase Order" : raw_scope;
	const po_names = (frm.doc.purchase_orders || []).map((r) => r.purchase_order).filter(Boolean);
	const legacy_po = frm.doc.linked_purchase_order;
	const has_po = scope === "Purchase Order" && (po_names.length > 0 || !!legacy_po);
	const has_ship = scope === "Inbound Shipment" && !!frm.doc.linked_shipment;

	// "Make LCV" button — available when no LCV yet
	if (submitted && is_acc && lcv_not_made && (has_po || has_ship)) {
		const effective_pos = po_names.length ? po_names : legacy_po ? [legacy_po] : [];
		const scope_label = has_ship
			? `Inbound Shipment <b>${frm.doc.linked_shipment}</b>`
			: `Purchase Order${effective_pos.length > 1 ? "s" : ""} <b>${effective_pos.join(
					", "
			  )}</b>`;

		frm.add_custom_button(
			__("Landed Cost Voucher"),
			function () {
				// Pre-flight receiving check — warning not block for PO scope
				const check_method = has_ship
					? "check_shipment_fully_received"
					: "check_purchase_orders_fully_received";
				const check_args = has_ship
					? { shipment_name: frm.doc.linked_shipment }
					: { po_names: effective_pos };
				frappe.call({
					method: `nbs_customization.nbs_customization.doctype.expense.expense.${check_method}`,
					args: check_args,
					freeze: true,
					freeze_message: __("Checking receiving status..."),
					callback(r) {
						if (!r.message) return;

						if (!r.message.ready) {
							// Show warning but allow proceed on confirm
							frappe.msgprint({
								title: has_ship
									? __("Not Fully Received")
									: __("Partially Received — Proceed?"),
								message: r.message.message,
								indicator: "orange",
							});
							if (has_ship) {
								// Shipment still blocks — do not proceed
								return;
							}
							// PO scope: ask to proceed with already-received PRs
							frappe.confirm(
								__(
									`Some Purchase Orders are partially received (see warning above).<br>Create LCV for <b>${frm.doc.name}</b> with already-received PRs only?<br>Scope: ${scope_label}`
								),
								() => confirm_and_create_lcv(frm, scope_label)
							);
							return;
						}
						// All items received — proceed to confirm
						confirm_and_create_lcv(frm, scope_label);
					},
				});
			},
			__("Create")
		);
	}

	// View LCV
	if (submitted && is_acc && frm.doc.landed_cost_voucher) {
		frm.add_custom_button(
			__("View Landed Cost Voucher"),
			() => {
				frappe.set_route("Form", "Landed Cost Voucher", frm.doc.landed_cost_voucher);
			},
			__("View")
		);
	}

	// View Inbound Shipment
	if (frm.doc.linked_shipment) {
		frm.add_custom_button(
			__("View Inbound Shipment"),
			() => {
				frappe.set_route("Form", "Inbound Shipment", frm.doc.linked_shipment);
			},
			__("View")
		);
	}

	// View Purchase Order(s)
	const view_pos = (frm.doc.purchase_orders || []).map((r) => r.purchase_order).filter(Boolean);
	if (view_pos.length) {
		for (const po of view_pos) {
			frm.add_custom_button(
				__(`View PO: ${po}`),
				() => {
					frappe.set_route("Form", "Purchase Order", po);
				},
				__("View")
			);
		}
	} else if (frm.doc.linked_purchase_order) {
		frm.add_custom_button(
			__("View Purchase Order"),
			() => {
				frappe.set_route("Form", "Purchase Order", frm.doc.linked_purchase_order);
			},
			__("View")
		);
	}

	// View Payment Entry (Flow B)
	if (submitted && frm.doc.payment_entry) {
		frm.add_custom_button(
			__("View Payment Entry"),
			() => {
				frappe.set_route("Form", "Payment Entry", frm.doc.payment_entry);
			},
			__("View")
		);
	}
}

function confirm_and_create_lcv(frm, scope_label) {
	frappe.confirm(
		__(`Create a Landed Cost Voucher for <b>${frm.doc.name}</b>?<br>
            Scope: ${scope_label}<br><br>
            After creation, click <b>Get Items</b> on the LCV, then
            use the <b>Distribution Calculator</b> (By Weight) before submitting.`),
		() => {
			frappe.call({
				method: "nbs_customization.nbs_customization.doctype.expense.expense.make_landed_cost_voucher",
				args: { expense_name: frm.doc.name },
				freeze: true,
				freeze_message: __("Creating Landed Cost Voucher..."),
				callback(r) {
					if (r.message) {
						frm.reload_doc();
						frappe.show_alert(
							{
								message: __(
									`LCV <b>${r.message}</b> created. ` +
										`Click Get Items, run the Distribution Calculator (By Weight), then submit.`
								),
								indicator: "green",
							},
							8
						);
						frappe.set_route("Form", "Landed Cost Voucher", r.message);
					}
				},
			});
		}
	);
}
