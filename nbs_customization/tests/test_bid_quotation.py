from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import today

from nbs_customization.bid_quotation import (
	apply_naming_series,
	create_item_description_template,
	snapshot_bid_images,
)
from nbs_customization.tests.sales_doubles import (
	COMPANY,
	ensure_test_customer,
	ensure_test_item,
)


def _naming_series(doctype):
	return next(
		line
		for line in frappe.get_meta(doctype).get_field("naming_series").options.splitlines()
		if line.strip()
	)


def _warehouse():
	return frappe.db.get_value("Warehouse", {"company": COMPANY, "is_group": 0}, "name")


def _make_quotation(item_code, **extra):
	uom = frappe.db.get_value("Item", item_code, "stock_uom") or "Nos"
	doc = frappe.get_doc(
		{
			"doctype": "Quotation",
			"company": COMPANY,
			"quotation_to": "Customer",
			"party_name": ensure_test_customer(),
			"transaction_date": today(),
			"naming_series": _naming_series("Quotation"),
			"custom_request_for_quotation_number": "TEST-RFQ-0001",
			"currency": frappe.db.get_value("Company", COMPANY, "default_currency") or "USD",
			"conversion_rate": 1,
			"items": [
				{
					"item_code": item_code,
					"qty": 1,
					"rate": 100,
					"uom": uom,
					"stock_uom": uom,
					"conversion_factor": 1,
					"warehouse": _warehouse(),
					"schedule_date": today(),
				}
			],
			**extra,
		}
	)
	return doc


class TestBidQuotation(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.item_code = ensure_test_item()

	def _make_template(self, item_code=None, **extra):
		doc = frappe.get_doc(
			{
				"doctype": "Item Description Template",
				"title": extra.pop("title", f"Bid template {frappe.generate_hash(length=6)}"),
				"item_code": item_code or self.item_code,
				"company": COMPANY,
				"description": "<p>Bid wording</p>",
				**extra,
			}
		)
		doc.insert()
		return doc

	def test_template_uses_company_series_and_rejects_wrong_prefix(self):
		template = self._make_template()
		abbr = frappe.db.get_value("Company", COMPANY, "abbr")
		self.assertEqual(template.naming_series, f"{abbr}IDT-.#####")
		self.assertTrue(template.name.startswith(f"{abbr}IDT-"))

		bad = frappe.get_doc(
			{
				"doctype": "Item Description Template",
				"title": "Bad series template",
				"item_code": self.item_code,
				"company": COMPANY,
				"description": "<p>Bad</p>",
				"naming_series": "BADIDT-.#####",
			}
		)
		self.assertRaises(frappe.ValidationError, bad.insert)

	def test_whitelisted_template_creation(self):
		name = create_item_description_template(
			title="Saved from row",
			item_code=self.item_code,
			company=COMPANY,
			description="<p>Saved wording</p>",
			image="/files/public-image.png",
		)
		doc = frappe.get_doc("Item Description Template", name)
		self.assertEqual(doc.description, "<p>Saved wording</p>")
		self.assertEqual(doc.image, "/files/public-image.png")

	def test_bid_data_requires_company_contact(self):
		quotation = _make_quotation(self.item_code, custom_nb="<p>Note</p>")
		self.assertRaises(frappe.MandatoryError, quotation.insert)

		normal = _make_quotation(self.item_code)
		normal.insert()
		self.assertFalse(normal.custom_company_contact)

	def test_description_template_item_must_match_row(self):
		other_item = frappe.get_all("Item", filters={"name": ["!=", self.item_code]}, limit=1, pluck="name")[
			0
		]
		template = self._make_template(item_code=self.item_code)
		quotation = _make_quotation(
			other_item,
			custom_company_contact="Administrator",
			items=[
				{
					"item_code": other_item,
					"qty": 1,
					"rate": 100,
					"uom": frappe.db.get_value("Item", other_item, "stock_uom") or "Nos",
					"stock_uom": frappe.db.get_value("Item", other_item, "stock_uom") or "Nos",
					"conversion_factor": 1,
					"warehouse": _warehouse(),
					"schedule_date": today(),
					"custom_description_template": template.name,
				}
			],
		)
		with self.assertRaises(frappe.ValidationError) as error:
			quotation.insert()
		self.assertIn("Row 1", str(error.exception))

	def test_submit_snapshot_uses_row_or_item_image(self):
		quotation = _make_quotation(self.item_code, custom_company_contact="Administrator")
		quotation.items[0].custom_bid_description = "<p>Bid wording</p>"
		quotation.items[0].image = "/files/row-image.png"
		snapshot_bid_images(quotation)
		self.assertEqual(quotation.items[0].custom_bid_image, "/files/row-image.png")

	def test_snapshot_skips_ordinary_quotation(self):
		quotation = _make_quotation(self.item_code, custom_company_contact="Administrator")
		quotation.items[0].image = "/files/row-image.png"
		snapshot_bid_images(quotation)
		self.assertFalse(quotation.items[0].custom_bid_image)

	def test_hyphenated_company_prefix_is_accepted(self):
		doc = SimpleNamespace(
			company="A-B Company",
			naming_series="A-BIDT-.#####",
			is_new=lambda: False,
		)
		with patch("nbs_customization.bid_quotation.frappe.db.get_value", return_value="A-B"):
			apply_naming_series(doc)
		self.assertEqual(doc.naming_series, "A-BIDT-.#####")

	def test_blank_company_note_is_available_to_company_filter(self):
		note = frappe.get_doc(
			{
				"doctype": "Quotation Note Template",
				"title": f"Shared note {frappe.generate_hash(length=6)}",
				"company": "",
				"content": "<p>Shared note</p>",
			}
		).insert()
		rows = frappe.get_list(
			"Quotation Note Template",
			filters=[
				["disabled", "=", 0],
				["company", "in", [COMPANY, ""]],
			],
			pluck="name",
		)
		self.assertIn(note.name, rows)
