// Copyright (c) 2026, Charles Byakutaga/NBS and contributors
// For license information, please see license.txt

// ─────────────────────────────────────────────────────────────────────────────
//  Commission Payout Form
// ─────────────────────────────────────────────────────────────────────────────
frappe.ui.form.on("Commission Payout", {
	// ── Setup: static filters ────────────────────────────────────────────────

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
		frm.set_query("expense_category", () => ({
			filters: {
				is_accompanying_expense: 0,
			},
		}));
		frm.set_query("cost_center", () => ({
			filters: {
				company: frm.doc.company || frappe.defaults.get_user_default("Company"),
				is_group: 0,
			},
		}));
		frm.set_query("commission_recipient", function () {
			if (!frm.doc.commission) {
				return { filters: { name: "__nonexistent__" } };
			}
			return {
				query: "nbs_customization.nbs_customization.doctype.commission_payout.commission_payout.commission_recipient_query",
				filters: {
					commission: frm.doc.commission,
				},
			};
		});

		// Commission must be submitted and not fully paid
		frm.set_query("commission", function () {
			return {
				filters: {
					docstatus: 1,
					payment_status: ["not in", ["Paid", "Cancelled"]],
				},
			};
		});
	},

	// ── Refresh ──────────────────────────────────────────────────────────────

	refresh(frm) {
		if (frm.doc.commission_recipient) {
			_load_recipient_details(frm, false);
		} else {
			_clear_recipient_info_panel(frm);
		}

		if (frm.doc.docstatus === 1) {
			frm.set_intro(
				__("This payout has been <b>submitted</b> and a Journal Entry has been posted."),
				"green"
			);
		} else if (frm.doc.docstatus === 2) {
			frm.set_intro(
				__(
					"This payout has been <b>cancelled</b> and the Journal Entry has been reversed."
				),
				"red"
			);
		}

		// Show link to Journal Entry if exists
		if (frm.doc.journal_entry && frm.doc.docstatus === 1) {
			frm.add_custom_button(
				__("View Journal Entry"),
				function () {
					frappe.set_route("Form", "Journal Entry", frm.doc.journal_entry);
				},
				__("Links")
			);
		}
		toggle_reference_required(frm);
		lock_paid_from(frm);
		update_paid_from_balance(frm);
		add_check_clearing_buttons(frm);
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

	company(frm) {
		frm.set_value("cost_center", null);
		frm.set_value("mode_of_payment", null);
		frm.set_value("paid_from", null);
		frm.set_value("paid_from_account_currency", null);
		frm.set_value("paid_to", null);
		frm.set_value("paid_to_account_currency", null);
		frm.refresh_fields(["cost_center", "mode_of_payment", "paid_from", "paid_to"]);
	},

	// ── Commission selected ──────────────────────────────────────────────────

	commission(frm) {
		frm.set_value("commission_recipient", "");
		frm.set_value("sales_person", "");
		frm.set_value("amount_to_pay", 0);
		_clear_recipient_info_panel(frm);
	},

	// ── Recipient selected ───────────────────────────────────────────────────
	commission_recipient(frm) {
		if (frm.doc.commission_recipient) {
			_load_recipient_details(frm, true);
		} else {
			_clear_recipient_info_panel(frm);
			frm.set_value("amount_to_pay", 0);
		}
	},

	// ── Amount validation (live) ─────────────────────────────────────────────

	amount_to_pay(frm) {
		_validate_amount_live(frm);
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
			method: "nbs_customization.nbs_customization.doctype.commission_payout.commission_payout.get_payment_method_account",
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
				if (r) frm.set_value("paid_from_account_currency", r.account_currency);
				toggle_reference_required(frm);
				update_paid_from_balance(frm);
			}
		);
	},

	payout_date(frm) {
		update_paid_from_balance(frm);
	},

	expense_category(frm) {
		resolve_paid_to(frm);
	},

	// ── Before submit: final client-side gate ────────────────────────────────

	before_submit(frm) {
		const amount = flt(frm.doc.amount_to_pay);
		const remaining = flt(frm._recipient_remaining_due);

		if (amount <= 0) {
			frappe.msgprint({
				title: __("Invalid Amount"),
				message: __("Amount To Pay must be greater than zero."),
				indicator: "red",
			});
			frappe.validated = false;
			return;
		}

		if (frm._recipient_remaining_due !== undefined && amount > remaining + 0.01) {
			frappe.msgprint({
				title: __("Amount Exceeds Remaining Due"),
				message: __(
					"Amount To Pay ({0}) exceeds the Remaining Due ({1}) for this recipient.",
					[format_payout_currency(amount), format_payout_currency(remaining)]
				),
				indicator: "red",
			});
			frappe.validated = false;
			return;
		}
	},
});

// ─────────────────────────────────────────────────────────────────────────────
//  Private helpers
// ─────────────────────────────────────────────────────────────────────────────

/**
 * After a recipient is selected, load their payment details and:
 * - Show an informational panel (allocated / paid / remaining)
 * - Pre-fill amount_to_pay ONLY if force_fill is true or field is empty
 */
function _load_recipient_details(frm, force_fill = false) {
	if (!frm.doc.commission_recipient) return;

	frappe.call({
		method: "nbs_customization.nbs_customization.doctype.commission_payout.commission_payout.get_recipient_summary",
		args: {
			recipient: frm.doc.commission_recipient,
		},
		callback: function (r) {
			if (!r.message) return;

			const data = r.message;

			// Cache for validation
			frm._recipient_remaining_due = flt(data.remaining_due);

			// ALWAYS update amount if:
			// - forced OR
			// - current amount is zero OR
			// - exceeds remaining (fix stale values)
			if (
				frm.doc.docstatus === 0 &&
				(force_fill ||
					!frm.doc.amount_to_pay ||
					frm.doc.amount_to_pay > data.remaining_due)
			) {
				frm.set_value("amount_to_pay", flt(data.remaining_due));
			}

			_render_recipient_info_panel(frm, data);
		},
	});
}

function _render_recipient_info_panel(frm, data) {
	const status_colors = {
		Pending: "#f59e0b",
		Partial: "#3b82f6",
		Paid: "#10b981",
		Cancelled: "#ef4444",
	};

	const color = status_colors[data.payment_status] || "#6b7280";

	const card = (label, value, highlight = false) => `
		<div style="
			flex:1;
			background:white;
			border-radius:10px;
			padding:12px 14px;
			box-shadow:0 2px 8px rgba(0, 0, 0, 0.25);
			display:flex;
			flex-direction:column;
			gap:4px;
		">
			<div style="
				font-size:11px;
				color:#6b7280;
				text-transform:uppercase;
				letter-spacing:0.4px;
			">
				${label}
			</div>
			<div style="
				font-size:${highlight ? "16px" : "14px"};
				font-weight:600;
				color:${highlight ? "#111827" : "#374151"};
			">
				${value}
			</div>
		</div>
	`;

	const html = `
		<div style="
			display:flex;
			flex-direction:column;
			gap:10px;
			margin-top:15px;
			margin-bottom:15px;
		">

			<!-- Header -->
			<div style="
				display:flex;
				justify-content:space-between;
				align-items:center;
			">
				<div style="font-weight:600; font-size:14px;">
					${data.sales_person}
				</div>
				<div style="
					background:${color}15;
					color:${color};
					padding:4px 10px;
					border-radius:20px;
					font-size:12px;
					font-weight:600;
				">
					${__(data.payment_status)}
				</div>
			</div>

			<!-- Cards -->
			<div style="display:flex; gap:20px;">
				${card(__("Allocated"), badge(format_payout_currency(data.allocated_amount), "#111827"))}
				${card(
					__("Paid So Far"),
					badge(
						format_payout_currency(data.paid_amount),
						get_paid_color(data.paid_amount, data.allocated_amount)
					)
				)}
				${card(
					__("Remaining Due"),
					badge(
						format_payout_currency(data.remaining_due),
						get_remaining_color(data.remaining_due, data.allocated_amount)
					)
				)}
				${card(__("Status"), badge(data.payment_status, color))}
			</div>
		</div>
	`;

	if (frm.dashboard) {
		frm.dashboard.reset();
		frm.dashboard.add_section(html);
		frm.dashboard.show();
	}
}

function _clear_recipient_info_panel(frm) {
	frm._recipient_remaining_due = 0;
	if (frm.dashboard) {
		frm.dashboard.reset();
		frm.dashboard.hide();
	}
}

function _validate_amount_live(frm) {
	const amount = flt(frm.doc.amount_to_pay);
	const remaining = flt(frm._recipient_remaining_due);

	if (frm.doc.commission_recipient && amount > remaining + 0.01) {
		frm.set_df_property(
			"amount_to_pay",
			"description",
			`<b style="color:var(--red-600);">${__("Warning: Exceeds remaining due of {0}", [
				format_payout_currency(remaining),
			])}</b>`
		);
	} else {
		frm.set_df_property("amount_to_pay", "description", "");
	}
}

function format_payout_currency(value) {
	return frappe.format(value || 0, { fieldtype: "Currency" });
}

function resolve_paid_to(frm) {
	// Payouts are always a Journal Entry: paid_to is the category's expense account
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
	const as_of = frm.doc.payout_date || frappe.datetime.get_today();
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
			() => commission_clearing_dialog(frm),
			__("Cheque")
		);
	}

	frm.add_custom_button(
		__("Mark Check Returned"),
		() => {
			frappe.confirm(
				__(
					"Mark this cheque as returned/bounced? This reverses any clearing and cancels the Commission Payout."
				),
				() => {
					frappe.call({
						method: "nbs_customization.nbs_customization.doctype.commission_payout.commission_payout.mark_commission_check_returned",
						args: { name: frm.doc.name },
						freeze: true,
						freeze_message: __("Marking cheque as returned..."),
						callback(r) {
							if (!r.exc) {
								frappe.msgprint(
									__("Commission Payout {0} cancelled as returned.", [
										frm.doc.name,
									])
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

function commission_clearing_dialog(frm) {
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
				method: "nbs_customization.nbs_customization.doctype.commission_payout.commission_payout.mark_commission_check_cleared",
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

function badge(value, color) {
	return `
		<span style="
			display:inline-block;
			padding:3px 8px;
			border-radius:12px;
			font-size:12px;
			font-weight:600;
			background:${color}15;
			color:${color};
		">
			${value}
		</span>
	`;
}

function get_remaining_color(remaining, allocated) {
	if (!allocated || allocated <= 0) {
		return "#6b7280"; // gray fallback
	}

	// Overpaid → still treat as critical
	if (remaining < 0) {
		return "#ef4444"; // red
	}

	if (remaining === 0) {
		return "#10b981"; // green → nothing left
	}

	const ratio = remaining / allocated;

	// Mostly unpaid
	if (ratio > 0.5) {
		return "#ef4444"; // red
	}

	// Partially remaining
	return "#f59e0b"; // orange
}

function get_paid_color(paid, allocated) {
	if (!allocated || allocated <= 0) {
		return "#6b7280"; // gray fallback
	}

	if (paid < 0 || paid > allocated) {
		return "#ef4444"; // red → invalid / overpaid
	}

	if (paid === 0) {
		return "#ef4444"; // red → nothing paid
	}

	if (paid === allocated) {
		return "#10b981"; // green → fully paid
	}

	const ratio = paid / allocated;

	// Less than half paid
	if (ratio < 0.5) {
		return "#ef4444"; // red
	}

	// Partial progress
	return "#f59e0b"; // orange
}
