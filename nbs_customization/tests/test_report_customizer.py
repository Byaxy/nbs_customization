# Copyright (c) 2026, Charles Byakutaga/NBS and contributors
# For license information, please see license.txt

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from nbs_customization import report_customizer


class TestReportCustomizer(IntegrationTestCase):
	def test_column_config_removes_and_reorders(self):
		result = {
			"columns": [
				{"fieldname": "item_code", "label": "Item"},
				{"fieldname": "item_name", "label": "Item Name"},
				{"fieldname": "qty", "label": "Qty"},
			],
			"result": [{"item_code": "A", "item_name": "Alpha", "qty": 1}],
		}
		out = report_customizer._apply_column_customizations(
			"Stock Balance",
			result,
			{"remove_columns": ["item_name"]},
		)
		self.assertEqual([c["fieldname"] for c in out["columns"]], ["item_code", "qty"])

	def test_general_ledger_moves_party_name_and_reverses_rows(self):
		result = {
			"columns": [
				{"fieldname": "posting_date", "label": "Date"},
				{"fieldname": "party_name", "label": "Party"},
				{"fieldname": "account", "label": "Account"},
			],
			"result": [
				{"posting_date": "2026-01-01", "party_name": "P1", "account": "A"},
				{"posting_date": "2026-02-01", "party_name": "P2", "account": "B"},
			],
		}
		out = report_customizer._apply_column_customizations(
			"General Ledger",
			result,
			report_customizer.REPORT_CONFIG["General Ledger"],
		)
		self.assertEqual(
			[c["fieldname"] for c in out["columns"]],
			["posting_date", "account", "party_name"],
		)
		self.assertEqual([r["posting_date"] for r in out["result"]], ["2026-02-01", "2026-01-01"])

	def test_export_query_restores_module_run_even_on_error(self):
		original = report_customizer._qr_module.run

		def fail():
			self.assertIs(report_customizer._qr_module.run, report_customizer.run)
			raise RuntimeError("boom")

		with patch.object(report_customizer, "_ORIGINAL_EXPORT_QUERY", side_effect=fail):
			with self.assertRaises(RuntimeError):
				report_customizer.export_query()
		self.assertIs(report_customizer._qr_module.run, original)

	def test_export_query_wraps_original_export(self):
		original = report_customizer._qr_module.run

		def fake_export():
			self.assertIs(report_customizer._qr_module.run, report_customizer.run)
			return {"ok": True}

		with patch.object(report_customizer, "_ORIGINAL_EXPORT_QUERY", side_effect=fake_export):
			self.assertEqual(report_customizer.export_query(), {"ok": True})
		self.assertIs(report_customizer._qr_module.run, original)
