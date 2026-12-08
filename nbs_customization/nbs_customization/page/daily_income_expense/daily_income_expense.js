frappe.pages["daily_income_expense"].on_page_load = function (wrapper) {
	frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Daily Income and Expense"),
		single_column: true,
	});
	const page = wrapper.page;
	const $filters = $('<div class="daily-ie-filters"></div>').appendTo(page.main);
	const $body = $('<div class="daily-ie-body"></div>').appendTo(page.main);

	const controls = {};

	function is_valid_date(value) {
		return /^\d{4}-\d{2}-\d{2}$/.test(value) && !isNaN(new Date(value).getTime());
	}

	const url_from =
		frappe.utils.get_url_arg("from_date") || frappe.utils.get_url_arg("report_date");
	const url_to = frappe.utils.get_url_arg("to_date") || frappe.utils.get_url_arg("report_date");
	const url_company = frappe.utils.get_url_arg("company");
	const default_from = is_valid_date(url_from) ? url_from : frappe.datetime.get_today();
	const default_to = is_valid_date(url_to) ? url_to : default_from;
	const default_company = url_company || frappe.defaults.get_user_default("Company");

	const filter_df = [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: default_company,
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: default_from,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: default_to,
		},
		{
			fieldname: "report_date",
			label: __("Date (Legacy)"),
			fieldtype: "Date",
			hidden: 1,
		},
	];

	let initializing = true;
	let last_movements_key = null;

	filter_df.forEach((df) => {
		const $wrap = $('<div class="daily-ie-filter"></div>').appendTo($filters);
		const control = frappe.ui.form.make_control({
			df: {
				...df,
				reqd: 1,
				onchange: () => {
					if (!initializing) {
						load();
						update_url();
					}
				},
			},
			parent: $wrap,
			render_input: true,
			only_input: df.fieldtype !== "Check",
		});
		control.refresh();
		controls[df.fieldname] = control;
	});

	controls.company.set_value(filter_df[0].default);
	controls.from_date.set_value(filter_df[1].default);
	controls.to_date.set_value(filter_df[2].default);
	// Backward compat: legacy report_date URL
	const legacy = is_valid_date(frappe.utils.get_url_arg("report_date"))
		? frappe.utils.get_url_arg("report_date")
		: null;
	if (legacy && !url_from && !url_to) {
		controls.from_date.set_value(legacy);
		controls.to_date.set_value(legacy);
	}
	initializing = false;

	function update_url() {
		const company = controls.company.get_value();
		const from_date = controls.from_date.get_value();
		const to_date = controls.to_date.get_value();
		const qs = frappe.utils.make_query_string({
			company,
			from_date,
			to_date,
		});
		window.history.replaceState(null, "", location.pathname + (qs === "?" ? "" : qs));
	}

	load();
	update_url();

	async function load() {
		const company = controls.company.get_value();
		const from_date = controls.from_date.get_value();
		const to_date = controls.to_date.get_value();
		if (!company || !from_date || !to_date) {
			return;
		}
		if (from_date > to_date) {
			frappe.msgprint(__("From Date cannot be after To Date"));
			return;
		}

		const [res, movements] = await Promise.all([
			frappe.call({
				method: "nbs_customization.nbs_customization.page.daily_income_expense.daily_income_expense.get_data",
				args: { company, from_date, to_date },
			}),
			frappe
				.call({
					method: "nbs_customization.nbs_customization.page.daily_income_expense.account_movements.get_account_movements",
					args: { company, from_date, to_date },
				})
				.catch(() => null),
		]);
		if (res.message) {
			render(res.message, movements && movements.message);
		}
	}

	function render(data, movements) {
		$body.empty();
		render_cash_bank_table(data, movements);
		const $movements_host = $('<div class="daily-ie-movements-host"></div>').appendTo($body);
		if (movements && frappe.nbs.account_movements) {
			const key = `${data.company}|${data.from_date}|${data.to_date}`;
			if (key !== last_movements_key) {
				frappe.nbs.account_movements.reset();
				last_movements_key = key;
			}
			frappe.nbs.account_movements.render($movements_host, movements);
		}
	}

	function render_cash_bank_table(data, movements) {
		const $section = $(
			'<div class="daily-ie-section daily-ie-balances-section"></div>'
		).appendTo($body);
		$section.append(`<h3>${__("Cash & Bank Balances")}</h3>`);
		$section.append(
			`<p class="daily-ie-hint">${__("Click an account to see its movements below.")}</p>`
		);

		const balance_rows = movements && movements.balance_rows;
		if (!balance_rows || !balance_rows.length) {
			render_cash_bank_table_legacy($section, data);
			return;
		}

		const $wrap = $('<div class="daily-ie-table-wrap daily-ie-table-scroll"></div>').appendTo(
			$section
		);
		const $table = $(
			'<table class="table daily-ie-table daily-ie-balances-table"></table>'
		).appendTo($wrap);
		$("<thead></thead>")
			.appendTo($table)
			.append(
				$("<tr></tr>")
					.append($("<th></th>").text(__("Account")))
					.append($('<th class="text-right"></th>').text(__("Brought Forward")))
					.append($('<th class="text-right"></th>').text(__("Money In")))
					.append($('<th class="text-right"></th>').text(__("Money Out")))
					.append($('<th class="text-right"></th>').text(__("Carried Forward")))
					.append($("<th></th>").text(__("Currency")))
			);

		const $tbody = $("<tbody></tbody>").appendTo($table);
		balance_rows.forEach((row) => {
			if (row.kind === "account") {
				const $tr = $("<tr class='daily-ie-account-row'></tr>")
					.attr("data-account-id", row.id)
					.attr("tabindex", 0)
					.attr("role", "button")
					.attr("aria-pressed", "false");
				const $name = $("<td></td>").append(
					$("<span class='daily-ie-account-name'></span>").text(row.name)
				);
				if (row.is_cit) {
					$name.append(
						$("<span class='daily-ie-badge daily-ie-badge-cit'></span>").text(
							__("Not yet cleared")
						)
					);
				}
				$name.append(
					$(
						"<span class='daily-ie-badge daily-ie-badge-viewing diem-viewing-badge diem-hidden'></span>"
					).text(__("Viewing"))
				);
				$tr.append($name)
					.append(
						$('<td class="text-right"></td>').text(
							amount(row.brought_forward, row.currency)
						)
					)
					.append(
						$('<td class="text-right daily-ie-money-in"></td>').text(
							amount(row.money_in, row.currency)
						)
					)
					.append(
						$('<td class="text-right daily-ie-money-out"></td>').text(
							amount(row.money_out, row.currency)
						)
					)
					.append(
						$('<td class="text-right"></td>').text(
							amount(row.carried_forward, row.currency)
						)
					)
					.append($("<td></td>").text(row.currency))
					.appendTo($tbody);
				return;
			}

			const $tr = $("<tr></tr>").addClass(
				row.kind === "grand" ? "daily-ie-grand" : "daily-ie-total"
			);
			$tr.append($("<td></td>").text(row.name))
				.append(
					$('<td class="text-right"></td>').text(
						amount(row.brought_forward, row.currency)
					)
				)
				.append(
					$('<td class="text-right daily-ie-money-in"></td>').text(
						amount(row.money_in, row.currency)
					)
				)
				.append(
					$('<td class="text-right daily-ie-money-out"></td>').text(
						amount(row.money_out, row.currency)
					)
				)
				.append(
					$('<td class="text-right"></td>').text(
						amount(row.carried_forward, row.currency)
					)
				)
				.append($("<td></td>").text(row.currency))
				.appendTo($tbody);
		});

		$table.on("click", "tr[data-account-id]", function (event) {
			if ($(event.target).closest("a, button").length) return;
			select_movement_account($(this).attr("data-account-id"));
		});
		$table.on("keydown", "tr[data-account-id]", function (event) {
			if (event.key !== "Enter" && event.key !== " ") return;
			event.preventDefault();
			select_movement_account($(this).attr("data-account-id"));
		});
	}

	function select_movement_account(account_id) {
		if (!frappe.nbs.account_movements) return;
		frappe.nbs.account_movements.select_account(account_id, true);
	}

	function render_cash_bank_table_legacy($section, data) {
		const $wrap = $('<div class="daily-ie-table-wrap"></div>').appendTo($section);
		const $table = $('<table class="table daily-ie-table"></table>').appendTo($wrap);
		$("<thead></thead>")
			.appendTo($table)
			.append(
				$("<tr></tr>")
					.append($("<th></th>").text(__("Account")))
					.append($('<th class="text-right"></th>').text(__("Brought Forward")))
					.append($('<th class="text-right"></th>').text(__("Day Movement")))
					.append($('<th class="text-right"></th>').text(__("Carried Forward")))
					.append($("<th></th>").text(__("Currency")))
			);

		const $tbody = $("<tbody></tbody>").appendTo($table);
		(data.accounts || []).forEach((row) => {
			$("<tr></tr>")
				.append($("<td></td>").text(row.account))
				.append(
					$('<td class="text-right"></td>').text(
						amount(row.brought_forward, row.currency)
					)
				)
				.append(
					$('<td class="text-right"></td>').text(amount(row.day_movement, row.currency))
				)
				.append(
					$('<td class="text-right"></td>').text(
						amount(row.carried_forward, row.currency)
					)
				)
				.append($("<td></td>").text(row.currency))
				.appendTo($tbody);
		});

		const total = data.cash_bank_total;
		$("<tr></tr>")
			.addClass("daily-ie-total")
			.append($("<td></td>").text(__("Total Cash & Bank")))
			.append(
				$('<td class="text-right"></td>').text(
					amount(total.brought_forward, data.currency)
				)
			)
			.append(
				$('<td class="text-right"></td>').text(amount(total.day_movement, data.currency))
			)
			.append(
				$('<td class="text-right"></td>').text(
					amount(total.carried_forward, data.currency)
				)
			)
			.append($("<td></td>").text(data.currency))
			.appendTo($tbody);
	}

	function amount(value, currency) {
		return format_currency(value, currency);
	}
};
