from unittest.mock import patch

import frappe
from frappe.boot import get_module_sidebars
from frappe.desk.doctype.sidebar.sidebar import ShellIndex, get_navigable_modules
from frappe.tests import IntegrationTestCase

from nbs_customization.setup import (
	NBS_RETIRED_LABELS,
	NBS_SIDEBAR_PLACEMENTS,
	_build_target_arrangement,
	_rebuild_site_layer,
	_site_layer_name,
)

LEGACY_SIDEBAR = "NBS Customization"
EXPECTED_HEIRS = ["Selling", "Buying", "Stock", "Assets", "Accounts", "Setup"]
LEGACY_DOCTYPES = {"Test Panel Group"}


class TestNBSNavigation(IntegrationTestCase):
	def test_legacy_sidebar_removed(self):
		if frappe.db.exists("DocType", "Workspace Sidebar"):
			self.assertFalse(frappe.db.exists("Workspace Sidebar", LEGACY_SIDEBAR))

		self.assertFalse(frappe.db.exists("Sidebar", LEGACY_SIDEBAR))
		self.assertTrue(frappe.db.exists("Module Def", LEGACY_SIDEBAR))

	def test_nbs_module_is_code_only(self):
		hooks = frappe.get_hooks("code_only_modules")
		self.assertEqual(hooks.get(LEGACY_SIDEBAR), EXPECTED_HEIRS)
		self.assertNotIn(LEGACY_SIDEBAR, get_navigable_modules())
		self.assertNotIn(LEGACY_SIDEBAR, get_module_sidebars())

	def test_module_sidebars_keep_nbs_links(self):
		for module, spec in NBS_SIDEBAR_PLACEMENTS.items():
			layer = _site_layer_name(module)
			self.assertTrue(layer, f"Missing site sidebar layer for {module}")

			rows = frappe.get_all(
				"Sidebar Item",
				filters={"parenttype": "Custom Sidebar", "parent": layer},
				fields=["label", "link_type", "link_to"],
			)
			present = {(row.label, row.link_type, row.link_to) for row in rows}
			missing = [row[0] for row in spec if (row[0], row[2], row[1]) not in present]
			self.assertFalse(missing, f"{module} is missing NBS links: {missing}")

	def test_rebuild_site_layer_sends_plain_rows(self):
		items = _build_target_arrangement("Stock", NBS_SIDEBAR_PLACEMENTS["Stock"])
		reference = next(item for item in items if not item.get("added"))
		layer = frappe.new_doc("Custom Sidebar")
		layer.append("sidebar_items", {**reference, "added": 0})

		merged_rows = []

		def capture(_module, items, user=None):
			merged_rows.extend(items)
			return {}

		save_path = "frappe.desk.doctype.custom_sidebar.custom_sidebar._save_customization"
		with (
			patch("nbs_customization.setup._site_layer_name", return_value="TEST-LAYER"),
			patch("nbs_customization.setup.frappe.get_doc", return_value=layer),
			patch(save_path, side_effect=capture),
		):
			_rebuild_site_layer("Stock", items)

		self.assertTrue(merged_rows)
		self.assertTrue(all(isinstance(row, dict) for row in merged_rows))

	def test_stock_sidebar_drops_retired_placement_items(self):
		layer = _site_layer_name("Stock")
		rows = frappe.get_all(
			"Sidebar Item",
			filters={"parenttype": "Custom Sidebar", "parent": layer},
			fields=["label", "child"],
		)
		labels = {row.label for row in rows}
		stale = sorted(labels & NBS_RETIRED_LABELS)
		self.assertFalse(stale, f"Stock sidebar still has retired rows: {stale}")

		analyzer_type = next(row for row in rows if row.label == "Analyzer Type")
		profile = next(row for row in rows if row.label == "Analyzer Profile")
		self.assertEqual(analyzer_type.child, 1)
		self.assertEqual(profile.child, 1)

	def test_stock_sidebar_places_consumption_reason_and_reports(self):
		layer = _site_layer_name("Stock")
		rows = frappe.get_all(
			"Sidebar Item",
			filters={"parenttype": "Custom Sidebar", "parent": layer},
			fields=["idx", "label", "link_type", "link_to", "child", "indent"],
			order_by="idx asc",
		)

		def by_label(label):
			return next(row for row in rows if row.label == label)

		delivery_note = next(
			row
			for row in rows
			if row.link_type == "DocType" and row.link_to == "Delivery Note" and not row.label
		)
		stock_analytics = next(
			row
			for row in rows
			if row.link_type == "Report" and row.link_to == "Stock Analytics" and not row.label
		)
		tools_anchor = next(
			row for row in rows if row.link_type == "DocType" and row.link_to == "Pick List" and not row.label
		)
		stock_consumption = by_label("Stock Consumption")
		item_pricing = by_label("Item Pricing Settings")
		reason = by_label("Stock Consumption Reason")

		self.assertEqual(stock_consumption.child, 0)
		self.assertEqual(stock_consumption.indent, 0)
		self.assertLess(delivery_note.idx, stock_consumption.idx)
		self.assertLess(stock_consumption.idx, item_pricing.idx)
		self.assertEqual(reason.child, 1)
		self.assertLess(item_pricing.idx, reason.idx)

		for label in (
			"Opened Pack Balance",
			"Opened Item Summary",
			"Free Issue Register",
			"Stock Consumption Summary",
		):
			row = by_label(label)
			self.assertEqual(row.child, 1)
			self.assertGreater(row.idx, stock_analytics.idx)
			self.assertLess(row.idx, tools_anchor.idx)

	def test_nbs_entities_resolve_to_expected_sidebars(self):
		index = ShellIndex(get_module_sidebars())
		expected = {
			("DocType", "Loan Waybill"): "Selling",
			("DocType", "Promissory Note"): "Selling",
			("DocType", "Instrument Placement Contract"): "Assets",
			("DocType", "Desk Theme"): "Setup",
			("DocType", "Stock Consumption"): "Stock",
			("Report", "Cheques in Transit"): "Accounts",
			("Report", "Free Issue Register"): "Stock",
			("Report", "Item Pricing Tier Lookup"): "Selling",
			("Page", "daily_income_expense"): "Accounts",
		}

		for (kind, entity), shell in expected.items():
			self.assertEqual(index.resolve(kind, entity, LEGACY_SIDEBAR), shell, f"{kind} {entity}")

		for kind, entity in self._nbs_entities():
			self.assertIsNotNone(index.resolve(kind, entity, LEGACY_SIDEBAR), f"{kind} {entity}")

	def test_every_nbs_entity_has_sidebar_placement(self):
		placed = {(row[2], row[1]) for rows in NBS_SIDEBAR_PLACEMENTS.values() for row in rows}
		missing = sorted(self._nbs_entities() - placed)
		self.assertFalse(missing, f"NBS entities missing sidebar placement: {missing}")

	def _nbs_entities(self):
		doctypes = frappe.get_all(
			"DocType",
			filters={"module": LEGACY_SIDEBAR, "istable": 0},
			pluck="name",
		)
		doctypes = [name for name in doctypes if name not in LEGACY_DOCTYPES]
		reports = frappe.get_all("Report", filters={"module": LEGACY_SIDEBAR}, pluck="name")
		pages = frappe.get_all("Page", filters={"module": LEGACY_SIDEBAR}, pluck="name")

		return (
			{("DocType", name) for name in doctypes}
			| {("Report", name) for name in reports}
			| {("Page", name) for name in pages}
		)
