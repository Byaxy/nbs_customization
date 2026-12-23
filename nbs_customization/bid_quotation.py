import frappe
from frappe import _
from frappe.utils import strip_html_tags


def apply_naming_series(doc):
	if not doc.company:
		return

	abbr = frappe.db.get_value("Company", doc.company, "abbr")
	if not abbr:
		return

	expected_series = f"{abbr}IDT-.#####"
	if not doc.naming_series or (
		doc.is_new()
		and doc.naming_series == _default_template_series()
		and doc.naming_series != expected_series
	):
		doc.naming_series = expected_series
		return

	prefix = (doc.naming_series or "").rsplit("-", 1)[0]
	if prefix != f"{abbr}IDT":
		frappe.throw(
			_("Series prefix {0} does not match company abbreviation {1}.").format(
				frappe.bold(prefix), frappe.bold(abbr)
			)
		)


def validate_quotation_bid(doc, method=None):
	for row in doc.items:
		if row.custom_description_template:
			_validate_description_template(row)

	if _has_bid_data(doc) and not doc.custom_company_contact:
		frappe.throw(
			_("Set Company Contact Person before saving a bid quotation."),
			frappe.MandatoryError,
			title=_("Company Contact Person Required"),
		)


def snapshot_bid_images(doc, method=None):
	if not _has_bid_data(doc):
		return

	for row in doc.items:
		if row.custom_bid_image:
			continue

		image = row.image or frappe.db.get_value("Item", row.item_code, "image")
		if image:
			row.custom_bid_image = image


@frappe.whitelist()
def create_item_description_template(title, item_code, company, description, image=None):
	if not frappe.has_permission("Item Description Template", "create"):
		frappe.throw(
			_("You do not have permission to create Item Description Templates."),
			frappe.PermissionError,
		)

	for label, value in (
		(_("Title"), title),
		(_("Item Code"), item_code),
		(_("Company"), company),
		(_("Description"), description),
	):
		if not value or (isinstance(value, str) and not value.strip()):
			frappe.throw(_("{0} is required.").format(label))

	if not _has_text(description):
		frappe.throw(_("Description is required."))

	doc = frappe.new_doc("Item Description Template")
	doc.update(
		{
			"title": title.strip(),
			"item_code": item_code,
			"company": company,
			"description": description,
			"image": image,
		}
	)
	doc.insert()
	return doc.name


def refresh_description_template_naming_series(doc=None, method=None):
	setup_description_template_naming_series()


def setup_description_template_naming_series():
	if not frappe.db.exists("DocType", "Item Description Template"):
		return

	companies = frappe.get_all("Company", fields=["name", "abbr"], order_by="name")
	if not companies:
		return

	options = "\n".join(f"{company.abbr}IDT-.#####" for company in companies)
	_upsert_property_setter("Item Description Template", "naming_series", "options", options, "Text")

	default_company = frappe.db.get_single_value("Global Defaults", "default_company")
	abbr = next((company.abbr for company in companies if company.name == default_company), None)
	if abbr:
		_upsert_property_setter(
			"Item Description Template", "naming_series", "default", f"{abbr}IDT-.#####", "Data"
		)

	_upsert_property_setter("Quotation Item", "custom_bid_image", "make_attachment_public", 1, "Check")

	frappe.clear_cache(doctype="Item Description Template")
	frappe.clear_cache(doctype="Quotation Item")


def _has_bid_data(doc):
	if _has_text(doc.custom_nb) or doc.custom_nb_template:
		return True

	return any(
		row.custom_description_template or _has_text(row.custom_bid_description) or row.custom_bid_image
		for row in doc.items
	)


def _default_template_series():
	default_company = frappe.db.get_single_value("Global Defaults", "default_company")
	abbr = frappe.db.get_value("Company", default_company, "abbr") if default_company else None
	return f"{abbr}IDT-.#####" if abbr else None


def _validate_description_template(row):
	template_item = frappe.db.get_value(
		"Item Description Template", row.custom_description_template, "item_code"
	)
	if template_item != row.item_code:
		frappe.throw(
			_("Row {0}: Description Template {1} belongs to item {2}, not {3}.").format(
				row.idx,
				frappe.bold(row.custom_description_template),
				frappe.bold(template_item or _("None")),
				frappe.bold(row.item_code),
			)
		)


def _has_text(value):
	return bool(strip_html_tags(value or "").strip())


def _upsert_property_setter(doctype, fieldname, property_name, value, property_type):
	rows = frappe.get_all(
		"Property Setter",
		filters={
			"doc_type": doctype,
			"doctype_or_field": "DocField",
			"field_name": fieldname,
			"property": property_name,
		},
		fields=["name", "value"],
		limit=1,
	)
	if rows:
		if rows[0].value != value:
			frappe.db.set_value("Property Setter", rows[0].name, "value", value, update_modified=False)
		return

	frappe.make_property_setter(
		{
			"doctype": doctype,
			"doctype_or_field": "DocField",
			"fieldname": fieldname,
			"property": property_name,
			"value": value,
			"property_type": property_type,
		},
		module="NBS Customization",
	)
