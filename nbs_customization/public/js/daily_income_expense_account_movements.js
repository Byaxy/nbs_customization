// Account Movements section for the Daily Income and Expense page.
// Loaded through hooks.page_js; page-level state stays here so re-renders and
// the side-panel preview do not reset the selected tab, pill or grouping.

frappe.provide("frappe.nbs.account_movements");

frappe.nbs.account_movements = (function () {
	const state = { account: "all", filter: "all", group: true, cit_bf_open: false };
	let payload = null;
	let $host = null;

	function reset() {
		state.account = "all";
		state.filter = "all";
		state.group = true;
		state.cit_bf_open = false;
	}

	function get_state() {
		return { ...state };
	}

	function render(host, data) {
		payload = data;
		$host = $(host);
		if (!payload || !payload.balance_rows) {
			$host.empty();
			return;
		}
		if (!payload.summaries[state.account]) {
			state.account = "all";
		}

		$host.empty();
		const $section = $('<section class="diem-section" data-print-root></section>').appendTo(
			$host
		);
		render_header($section);
		render_tabs($section);
		render_cards($section);
		render_toolbar($section);
		render_table($section);
		sync_balance_active();
	}

	function select_account(account_id, scroll, focus) {
		if (!payload || !payload.summaries[account_id]) return;
		state.account = account_id;
		render($host, payload);
		if (focus) {
			setTimeout(() => {
				$host
					.find(".diem-tab")
					.filter((_index, element) => $(element).attr("data-account-id") === account_id)
					.trigger("focus");
			}, 0);
		}
		if (scroll && $host && $host[0]) {
			$host[0].scrollIntoView({ behavior: "smooth", block: "start" });
		}
	}

	function set_filter(filter) {
		state.filter = filter;
		render($host, payload);
	}

	function toggle_group() {
		state.group = !state.group;
		render($host, payload);
	}

	// ---------------------------------------------------------------- //
	// Header, tabs, cards, toolbar                                      //
	// ---------------------------------------------------------------- //

	function render_header($section) {
		const $head = $('<div class="diem-head"></div>').appendTo($section);
		$("<h2></h2>")
			.text(__("Account Movements — {0}", [payload.date_label]))
			.appendTo($head);
		$("<p></p>")
			.text(
				__(
					"Every transaction that moved money in or out, with the account balance after each one."
				)
			)
			.appendTo($head);
	}

	function render_tabs($section) {
		const $tabs = $(
			'<div class="diem-tabs" role="tablist" aria-label="Accounts"></div>'
		).appendTo($section);

		payload.tabs.forEach((tab) => {
			const active = tab.id === state.account;
			const $button = $('<button type="button" role="tab"></button>')
				.attr("aria-selected", active ? "true" : "false")
				.attr("tabindex", active ? 0 : -1)
				.attr("data-account-id", tab.id)
				.addClass(active ? "diem-tab is-active" : "diem-tab")
				.append($('<span class="diem-tab-name"></span>').text(tab.name))
				.append($('<span class="diem-tab-count"></span>').text(tab.count))
				.on("click", () => select_account(tab.id, false, true));
			$tabs.append($button);
		});

		$tabs.on("keydown", (event) => {
			if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
			const $buttons = $tabs.find('[role="tab"]');
			const current = $buttons.index(document.activeElement);
			if (current < 0) return;
			event.preventDefault();
			let next = current;
			if (event.key === "ArrowLeft")
				next = (current - 1 + $buttons.length) % $buttons.length;
			if (event.key === "ArrowRight") next = (current + 1) % $buttons.length;
			if (event.key === "Home") next = 0;
			if (event.key === "End") next = $buttons.length - 1;
			select_account($buttons.eq(next).attr("data-account-id"), false, true);
		});
	}

	function render_cards($section) {
		const summary = payload.summaries[state.account];
		const currency = summary.currency;
		const $cards = $('<div class="diem-cards"></div>').appendTo($section);

		card(
			$cards,
			__("Brought forward"),
			signed_amount(summary.brought_forward, currency),
			summary.is_all
				? __("All {0} accounts combined", [summary.account_count])
				: __("Opening on {0}", [payload.from_label])
		);

		card(
			$cards,
			__("Money in"),
			amount_in(summary.money_in, currency),
			note_with_transfer(summary.in_count, "receipt", summary.transfers_in, "in", currency),
			"diem-card-in"
		);

		card(
			$cards,
			__("Money out"),
			amount_out(summary.money_out, currency),
			note_with_transfer(
				summary.out_count,
				"payment",
				summary.transfers_out,
				"out",
				currency
			),
			"diem-card-out"
		);

		card(
			$cards,
			transfer_label(),
			transfer_value(summary),
			transfer_note(summary),
			"diem-card-transfer"
		);

		card(
			$cards,
			__("Carried forward"),
			signed_amount(summary.carried_forward, currency),
			summary.is_all
				? __("Includes cheques not yet cleared")
				: __("Closing on {0}", [payload.to_label]),
			"diem-card-cf"
		);
	}

	function card($cards, label, value, note, extra_class) {
		const $card = $('<div class="diem-card"></div>').appendTo($cards);
		if (extra_class) $card.addClass(extra_class);
		$('<span class="diem-card-label"></span>').html(label).appendTo($card);
		$('<span class="diem-card-value"></span>').text(value).appendTo($card);
		$('<span class="diem-card-note"></span>')
			.text(note || "")
			.appendTo($card);
	}

	function transfer_label() {
		return `
			<svg width="14" height="14" viewBox="0 0 16 16" fill="none"
				stroke="currentColor" stroke-width="1.8" aria-hidden="true">
				<path d="M2 5h11M10 2l3 3-3 3M14 11H3M6 8l-3 3 3 3"></path>
			</svg>
			${__("Transfers")}
		`;
	}

	function transfer_value(summary) {
		const currency = summary.currency;
		const in_amount = flt(summary.transfers_in);
		const out_amount = flt(summary.transfers_out);
		if (in_amount && out_amount) {
			return `${amount_in(in_amount, currency)} / ${amount_out(out_amount, currency)}`;
		}
		if (in_amount) return amount_in(in_amount, currency);
		if (out_amount) return amount_out(out_amount, currency);
		return amount(0, currency);
	}

	function transfer_note(summary) {
		const in_amount = flt(summary.transfers_in);
		const out_amount = flt(summary.transfers_out);
		if (in_amount && out_amount) {
			let note = `${__("Received")} ${amount(in_amount, summary.currency)} · ${__(
				"Sent"
			)} ${amount(out_amount, summary.currency)}`;
			if (summary.is_all) note += ` · ${__("nets to zero")}`;
			return note;
		}
		if (in_amount) {
			return summary.is_all
				? __("Moved between accounts · nets to zero")
				: __("Received from another account");
		}
		if (out_amount) return __("Sent to another account");
		return __("No transfers this period");
	}

	function note_with_transfer(count, word, transfer_amount, direction, currency) {
		let note = `${count} ${word}${count === 1 ? "" : "s"}`;
		if (transfer_amount) {
			note += ` · ${amount(transfer_amount, currency)} ${__("transferred")} ${direction}`;
		}
		return note;
	}

	function render_toolbar($section) {
		const $toolbar = $('<div class="diem-toolbar"></div>').appendTo($section);

		const $pills = $('<div class="diem-pills" role="group" aria-label="Show"></div>').appendTo(
			$toolbar
		);
		[
			["all", __("All movements")],
			["in", __("Money in")],
			["out", __("Money out")],
			["tr", __("Transfers")],
		].forEach(([id, label]) => {
			const active = state.filter === id;
			$("<button type='button'></button>")
				.attr("aria-pressed", active ? "true" : "false")
				.addClass(active ? "diem-pill is-active" : "diem-pill")
				.text(label)
				.on("click", () => set_filter(id))
				.appendTo($pills);
		});

		const $actions = $('<div class="diem-actions"></div>').appendTo($toolbar);

		const $group = $("<button type='button' class='diem-action'></button>")
			.attr("aria-pressed", state.group ? "true" : "false")
			.on("click", toggle_group)
			.appendTo($actions);
		$group.append(group_icon(state.group));
		$group.append($("<span></span>").text(__("Group by day")));
	}

	function group_icon(active) {
		return active
			? `<svg width="16" height="16" viewBox="0 0 16 16" fill="none"
					stroke="currentColor" stroke-width="2" aria-hidden="true">
					<rect x="1.5" y="1.5" width="13" height="13" rx="3"></rect>
					<path d="M4.5 8.2l2.3 2.3 4.7-5"></path>
				</svg>`
			: `<svg width="16" height="16" viewBox="0 0 16 16" fill="none"
					stroke="currentColor" stroke-width="1.5" aria-hidden="true">
					<rect x="1.5" y="1.5" width="13" height="13" rx="3"></rect>
				</svg>`;
	}

	// ---------------------------------------------------------------- //
	// Table                                                             //
	// ---------------------------------------------------------------- //

	function render_table($section) {
		const summary = payload.summaries[state.account];
		const is_all = state.account === "all";
		const group_rows = payload.movements.filter(
			(row) => is_all || row.group_id === state.account
		);
		const shown = group_rows.filter((row) => matches_filter(row, summary));
		const columns = is_all ? 10 : 9;
		const before_balance = is_all ? 8 : 7;
		const before_money = is_all ? 6 : 5;

		const $card = $('<div class="diem-table-card"></div>').appendTo($section);
		const $scroll = $('<div class="diem-table-scroll"></div>').appendTo($card);
		const $table = $('<table class="diem-table"></table>').appendTo($scroll);
		const widths = is_all
			? [96, 150, 205, 110, 140, 205, 160, 105, 105, 125]
			: [96, 215, 110, 140, 225, 160, 105, 105, 125];
		const $colgroup = $("<colgroup></colgroup>").appendTo($table);
		widths.forEach((width) => $("<col></col>").attr("width", width).appendTo($colgroup));
		$table.css("min-width", `${widths.reduce((sum, width) => sum + width, 0)}px`);

		const $head = $("<thead></thead>").appendTo($table);
		const $head_row = $("<tr></tr>").appendTo($head);
		[
			__("Date"),
			is_all ? __("Account") : null,
			__("Voucher No"),
			__("Type"),
			__("Party / Payee"),
			__("Description"),
			__("Linked Ref"),
			__("Money In"),
			__("Money Out"),
			is_all ? __("Account Balance") : __("Balance"),
		]
			.filter(Boolean)
			.forEach((label, index, all) => {
				const $th = $("<th></th>").text(label);
				if (index >= all.length - 3) $th.addClass("text-right");
				$head_row.append($th);
			});

		const $body = $("<tbody></tbody>").appendTo($table);
		append_brought_forward($body, summary, before_balance, is_all, columns);

		let last_date = null;
		shown.forEach((row) => {
			if (state.group && row.posting_date !== last_date) {
				append_day_row($body, group_rows, row.posting_date, columns, summary);
				last_date = row.posting_date;
			}
			append_movement_row($body, row, is_all, summary);
		});

		if (!shown.length) {
			$("<tr class='diem-empty'></tr>")
				.append($("<td></td>").attr("colspan", columns).text(empty_text(summary)))
				.appendTo($body);
		}

		append_totals($body, summary, columns, before_money);
		attach_preview_handler($table);
	}

	function matches_filter(row, summary) {
		if (state.filter === "in") {
			return row_external_money_in(row, summary) > 0;
		}
		if (state.filter === "out") {
			return row_external_money_out(row, summary) > 0;
		}
		if (state.filter === "tr") return Boolean(row.is_transfer);
		return true;
	}

	function append_brought_forward($body, summary, span, is_all, columns) {
		const $row = $("<tr class='diem-bf-row'></tr>").appendTo($body);
		$("<td></td>").text(payload.from_date).appendTo($row);

		const outstanding = payload.cit_outstanding;
		const can_expand = summary.is_cit && outstanding && outstanding.count > 0;
		const $label = $("<td></td>").attr("colspan", span);

		if (can_expand) {
			const count = outstanding.count;
			const text = `${__("Brought forward")} · ${count} ${
				count === 1 ? __("outstanding cheque") : __("outstanding cheques")
			}`;
			const $button = $("<button type='button' class='diem-bf-toggle'></button>")
				.attr("aria-expanded", state.cit_bf_open ? "true" : "false")
				.on("click", () => {
					state.cit_bf_open = !state.cit_bf_open;
					render($host, payload);
				});
			if (state.cit_bf_open) $button.addClass("is-open");
			$button.append(chevron_icon());
			$button.append($("<span></span>").text(text));
			$label.append($button);
		} else {
			$label.text(is_all ? __("Brought forward · all accounts") : __("Brought forward"));
		}

		$row.append($label);
		$("<td class='text-right diem-balance'></td>")
			.text(signed_amount(summary.brought_forward, summary.currency))
			.appendTo($row);

		if (can_expand && state.cit_bf_open) {
			append_bf_details($body, outstanding, columns);
		}
	}

	function chevron_icon() {
		return `
			<svg width="14" height="14" viewBox="0 0 16 16" fill="none"
				stroke="currentColor" stroke-width="2" aria-hidden="true">
				<path d="M6 3l5 5-5 5"></path>
			</svg>
		`;
	}

	function append_bf_details($body, outstanding, columns) {
		const $row = $("<tr class='diem-bf-details-row'></tr>").appendTo($body);
		const $cell = $("<td></td>").attr("colspan", columns).appendTo($row);
		const $wrap = $("<div class='diem-bf-details'></div>").appendTo($cell);
		const $table = $("<table class='diem-bf-cheques'></table>").appendTo($wrap);
		const $head = $("<thead><tr></tr></thead>").appendTo($table);
		[
			__("Date"),
			__("Voucher"),
			__("Party"),
			__("Cheque Ref"),
			__("Linked Ref"),
			__("Direction"),
			__("Amount"),
		].forEach((label, index, all) => {
			const $th = $("<th></th>").text(label);
			if (index === all.length - 1) $th.addClass("text-right");
			$head.append($th);
		});

		const $tbody = $("<tbody></tbody>").appendTo($table);
		outstanding.cheques.forEach((cheque) => {
			const $tr = $("<tr></tr>").appendTo($tbody);
			$("<td></td>").text(cheque.posting_date).appendTo($tr);
			$("<td></td>").append(doc_link(cheque.voucher_type, cheque.voucher_no)).appendTo($tr);
			$("<td></td>")
				.text(cheque.party || "—")
				.appendTo($tr);
			$("<td></td>")
				.text(cheque.reference_no || "—")
				.appendTo($tr);
			$("<td></td>").append(linked_refs(cheque)).appendTo($tr);
			$("<td></td>")
				.text(cheque.direction === "In" ? __("In") : __("Out"))
				.appendTo($tr);
			const is_in = cheque.direction === "In";
			$("<td class='text-right'></td>")
				.addClass(is_in ? "diem-in" : "diem-out")
				.text(
					is_in
						? amount_in(cheque.amount, outstanding.currency)
						: amount_out(cheque.amount, outstanding.currency)
				)
				.appendTo($tr);
		});

		const $summary = $("<div class='diem-bf-total'></div>").appendTo($wrap);
		if (Math.abs(flt(outstanding.other)) > 0.005) {
			const $other = $("<div class='diem-bf-total-line'></div>").appendTo($summary);
			$other.append($("<span></span>").text(__("Other CIT movements")));
			$other.append(
				$("<strong></strong>").text(signed_amount(outstanding.other, outstanding.currency))
			);
		}
		const $total = $("<div class='diem-bf-total-line is-total'></div>").appendTo($summary);
		$total.append($("<span></span>").text(__("Brought forward")));
		$total.append(
			$("<strong></strong>").text(
				signed_amount(outstanding.brought_forward, outstanding.currency)
			)
		);
	}

	function append_day_row($body, group_rows, date, columns, summary) {
		const day_rows = group_rows.filter((row) => row.posting_date === date);
		const in_total = day_rows.reduce((sum, row) => sum + row_money_in(row, summary), 0);
		const out_total = day_rows.reduce((sum, row) => sum + row_money_out(row, summary), 0);
		const last = day_rows[day_rows.length - 1];
		const closing = last
			? summary.is_all
				? flt(last.combined_balance_base)
				: row_balance(last, summary)
			: summary.carried_forward;

		const $row = $("<tr class='diem-day-row'></tr>").appendTo($body);
		const $cell = $("<td></td>").attr("colspan", columns).appendTo($row);
		const $inner = $("<div class='diem-day-inner'></div>").appendTo($cell);
		$("<span class='diem-day-label'></span>").text(day_label(date)).appendTo($inner);
		const $stats = $("<span class='diem-day-stats'></span>").appendTo($inner);
		$stats.append(`${__("In")} `);
		$("<strong class='diem-in'></strong>")
			.text(amount_in(in_total, summary.currency))
			.appendTo($stats);
		$stats.append(" · ");
		$stats.append(`${__("Out")} `);
		$("<strong class='diem-out'></strong>")
			.text(amount_out(out_total, summary.currency))
			.appendTo($stats);
		$stats.append(" · ");
		$stats.append(`${__("Closing")} `);
		$("<strong></strong>").text(signed_amount(closing, summary.currency)).appendTo($stats);
	}

	function append_movement_row($body, row, is_all, summary) {
		const $row = $("<tr class='diem-movement-row'></tr>").appendTo($body);
		if (row.is_transfer) $row.addClass("is-transfer");

		$("<td class='diem-date'></td>").text(row.posting_date).appendTo($row);
		if (is_all) {
			$("<td class='diem-account'></td>").text(row.account_short).appendTo($row);
		}
		$("<td class='diem-voucher'></td>")
			.append(doc_link(row.voucher_type, row.voucher_no))
			.appendTo($row);
		$("<td class='diem-type'></td>")
			.append(row.is_transfer ? transfer_chip() : $("<span></span>").text(row.type || ""))
			.appendTo($row);
		$("<td class='diem-party'></td>")
			.append(transfer_party(row) || $("<span></span>").text(row.party || ""))
			.appendTo($row);
		$("<td class='diem-description'></td>").append(description(row)).appendTo($row);
		$("<td class='diem-refs'></td>").append(linked_refs(row)).appendTo($row);

		const currency = row_currency(row, summary);
		const money_in = row_money_in(row, summary);
		const money_out = row_money_out(row, summary);
		const external_in = row_external_money_in(row, summary);
		const external_out = row_external_money_out(row, summary);

		const $in = $("<td class='text-right diem-in'></td>").appendTo($row);
		if (money_in > 0) $in.text(amount_in(money_in, currency));
		if (row.is_transfer && external_in > 0) {
			$in.append(
				$("<span class='diem-amount-note diem-note-in'></span>").text(
					`${__("other")} ${amount_in(external_in, currency)}`
				)
			);
		}

		const $out = $("<td class='text-right diem-out'></td>").appendTo($row);
		if (money_out > 0) $out.text(amount_out(money_out, currency));
		if (row.is_transfer && external_out > 0) {
			$out.append(
				$("<span class='diem-amount-note diem-note-out'></span>").text(
					`${__("fee")} ${amount_out(external_out, currency)}`
				)
			);
		}

		$("<td class='text-right diem-balance'></td>")
			.text(signed_amount(row_balance(row, summary), currency))
			.appendTo($row);
	}

	function append_totals($body, summary, columns, span) {
		const $row = $("<tr class='diem-totals-row'></tr>").appendTo($body);
		$("<td></td>").text(payload.to_date).appendTo($row);
		$("<td></td>").attr("colspan", span).text(__("Totals · Carried forward")).appendTo($row);
		$("<td class='text-right diem-in'></td>")
			.text(amount_in(summary.money_in, summary.currency))
			.appendTo($row);
		$("<td class='text-right diem-out'></td>")
			.text(amount_out(summary.money_out, summary.currency))
			.appendTo($row);
		$("<td class='text-right diem-balance'></td>")
			.text(signed_amount(summary.carried_forward, summary.currency))
			.appendTo($row);
	}

	function transfer_chip() {
		return $(`
			<span class="diem-transfer-chip">
				<svg width="12" height="12" viewBox="0 0 16 16" fill="none"
					stroke="currentColor" stroke-width="2" aria-hidden="true">
					<path d="M2 5h11M10 2l3 3-3 3M14 11H3M6 8l-3 3 3 3"></path>
				</svg>
				${__("Transfer")}
			</span>
		`);
	}

	function transfer_party(row) {
		if (!row.is_transfer) return null;
		const $wrap = $('<div class="diem-transfer-party"></div>');
		$("<span class='diem-transfer-dir'></span>")
			.text(row.dir_label || "")
			.appendTo($wrap);
		$("<span></span>")
			.text(row.party || "")
			.appendTo($wrap);
		return $wrap;
	}

	function description(row) {
		if (!row.description) {
			return $("<span class='diem-muted'></span>").text("—");
		}
		return $("<span></span>").text(row.description);
	}

	function linked_refs(row) {
		const refs = row.refs || [];
		if (!refs.length) {
			return $("<span class='diem-muted'></span>").text("—");
		}
		const $wrap = $('<div class="diem-ref-list"></div>');
		refs.forEach((ref) => {
			$("<div></div>").append(doc_link(ref.ref_doctype, ref.ref_name)).appendTo($wrap);
		});
		return $wrap;
	}

	function empty_text(summary) {
		const scope = summary.is_all
			? __("any account")
			: payload.tabs.find((tab) => tab.id === state.account)?.name || state.account;
		const what = {
			all: __("No money moved in or out of "),
			in: __("No money came into "),
			out: __("No money went out of "),
			tr: __("No transfers involved "),
		}[state.filter];
		return `${what}${scope} ${__("between")} ${payload.from_label} ${__("and")} ${
			payload.to_label
		}.`;
	}

	function doc_link(doctype, name) {
		if (!doctype || !name) {
			return $("<span class='diem-muted'></span>").text("—");
		}
		return $("<a></a>")
			.attr("href", frappe.utils.get_form_link(doctype, name))
			.attr("data-doctype", doctype)
			.attr("data-name", name)
			.text(name);
	}

	// ---------------------------------------------------------------- //
	// Values, preview, balance-table sync                              //
	// ---------------------------------------------------------------- //

	function use_base(row, summary) {
		if (summary.is_all) return true;
		return row.group_id === "cit" && summary.display_base;
	}

	function row_money_in(row, summary) {
		return flt(use_base(row, summary) ? row.money_in_base : row.money_in);
	}

	function row_money_out(row, summary) {
		return flt(use_base(row, summary) ? row.money_out_base : row.money_out);
	}

	function row_external_money_in(row, summary) {
		return flt(use_base(row, summary) ? row.external_money_in_base : row.external_money_in);
	}

	function row_external_money_out(row, summary) {
		return flt(use_base(row, summary) ? row.external_money_out_base : row.external_money_out);
	}

	function row_balance(row, summary) {
		if (summary.is_all) {
			return flt(row.group_id === "cit" ? row.group_balance_base : row.balance_base);
		}
		if (row.group_id === "cit" && summary.display_base) return flt(row.group_balance_base);
		return flt(row.group_id === "cit" ? row.group_balance : row.balance);
	}

	function row_currency(row, summary) {
		return use_base(row, summary) ? payload.currency : summary.currency;
	}

	function amount(value, currency) {
		return format_currency(flt(value || 0), currency || payload.currency);
	}

	function amount_in(value, currency) {
		return `+ ${amount(value, currency)}`;
	}

	function amount_out(value, currency) {
		return `− ${amount(value, currency)}`;
	}

	function signed_amount(value, currency) {
		const number = flt(value || 0);
		return number < 0 ? `− ${amount(Math.abs(number), currency)}` : amount(number, currency);
	}

	function day_label(date) {
		return new Date(`${date}T00:00:00`).toLocaleDateString("en-GB", {
			weekday: "long",
			day: "2-digit",
			month: "short",
			year: "numeric",
		});
	}

	function split_view_enabled() {
		if (frappe.ui && frappe.ui.split_view_enabled) {
			return frappe.ui.split_view_enabled();
		}
		if (frappe.is_mobile && frappe.is_mobile()) return false;
		const enabled = frappe.boot.desk_settings && frappe.boot.desk_settings.report_split_view;
		return enabled === undefined || cint(enabled) === 1;
	}

	function attach_preview_handler($table) {
		$table.on("click", "a[data-doctype][data-name]", function (event) {
			if (
				event.which !== 1 ||
				event.ctrlKey ||
				event.metaKey ||
				event.shiftKey ||
				event.altKey
			) {
				return;
			}
			if (!split_view_enabled()) return;

			event.preventDefault();
			event.stopPropagation();
			const doctype = this.dataset.doctype;
			const name = this.dataset.name;
			frappe.require("side_panel.bundle.js").then(() => {
				frappe.ui.get_side_panel().open(doctype, name);
			});
		});
	}

	function sync_balance_active() {
		$(".daily-ie-balances-table tbody tr[data-account-id]").each(function () {
			const active = $(this).attr("data-account-id") === state.account;
			$(this).toggleClass("is-active", active);
			$(this).attr("aria-pressed", active ? "true" : "false");
			$(this).find(".diem-viewing-badge").toggleClass("diem-hidden", !active);
		});
	}

	return { render, reset, select_account, get_state };
})();
