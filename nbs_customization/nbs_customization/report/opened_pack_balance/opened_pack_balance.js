// Copyright (c) 2026, Charles Byakutaga/NBS and contributors
// For license information, please see license.txt

frappe.query_reports["Opened Pack Balance"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			reqd: 1,
			default: frappe.defaults.get_user_default("Company"),
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
		},
		{
			fieldname: "warehouse",
			label: __("Opened Warehouse"),
			fieldtype: "Link",
			options: "Warehouse",
			get_query() {
				return {
					filters: {
						company: frappe.query_report.get_filter_value("company"),
						custom_is_opened_packs_warehouse: 1,
					},
				};
			},
		},
		{
			fieldname: "opened_item",
			label: __("Opened Item"),
			fieldtype: "Link",
			options: "Item",
		},
		{
			fieldname: "status",
			label: __("Status"),
			fieldtype: "Select",
			options: "\nOpen\nFinished\nExpired With Balance",
		},
	],
};
