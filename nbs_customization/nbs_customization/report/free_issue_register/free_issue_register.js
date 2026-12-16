// Copyright (c) 2026, Charles Byakutaga/NBS and contributors
// For license information, please see license.txt

frappe.query_reports["Free Issue Register"] = {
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
			fieldname: "stock_entry_type",
			label: __("Stock Entry Type"),
			fieldtype: "Select",
			options: "\nInternal Consumption\nFree Trial Issue\nOpened Pack Write-off",
		},
		{
			fieldname: "reason",
			label: __("Reason"),
			fieldtype: "Link",
			options: "Stock Consumption Reason",
		},
		{
			fieldname: "customer",
			label: __("Customer"),
			fieldtype: "Link",
			options: "Customer",
		},
		{
			fieldname: "analyzer_type",
			label: __("Analyzer Type"),
			fieldtype: "Select",
			options: "\nSerial No\nAsset\nAnalyzer Deployment",
		},
		{
			fieldname: "analyzer",
			label: __("Analyzer"),
			fieldtype: "Data",
		},
		{
			fieldname: "item",
			label: __("Item"),
			fieldtype: "Link",
			options: "Item",
		},
		{
			fieldname: "trial_outcome",
			label: __("Trial Outcome"),
			fieldtype: "Select",
			options: "\nPending\nConverted\nDeclined",
		},
	],
};
