// Copyright (c) 2026, Charles Byakutaga/NBS and contributors
// For license information, please see license.txt

frappe.query_reports["Opened Item Summary"] = {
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
			fieldname: "sealed_item",
			label: __("Sealed Item"),
			fieldtype: "Link",
			options: "Item",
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
			options: "\nWith Balance\nFully Consumed\nExpired With Balance\nNo Activity",
		},
		{
			fieldname: "include_zero",
			label: __("Include Configured With Zero Activity"),
			fieldtype: "Check",
			default: 0,
		},
	],
};
