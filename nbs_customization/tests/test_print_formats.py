from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

TEMPLATE = (
	'{% from "nbs_customization/templates/print_formats/macros.html" import sales_invoice_numbers %}'
	'{{ sales_invoice_numbers("SO-TEST", dn) }}'
)
REAL_SQL = frappe.db.sql


def invoice_sql(*responses):
	queue = list(responses)

	def fake_sql(query, *args, **kwargs):
		if "tabSales Invoice" in query or "tabDelivery Note Item" in query:
			return queue.pop(0) if queue else []
		return REAL_SQL(query, *args, **kwargs)

	return fake_sql


class TestPrintSalesInvoiceNumbers(IntegrationTestCase):
	def test_order_wide_renders_each_invoice_on_its_own_line(self):
		with patch.object(frappe.db, "sql", side_effect=invoice_sql(["INV-A", "INV-B"])):
			output = frappe.render_template(TEMPLATE, {"dn": None})

		self.assertEqual(output, "INV-A<br />INV-B")

	def test_delivery_note_uses_direct_invoice_link(self):
		with patch.object(frappe.db, "sql", side_effect=invoice_sql(["INV-A"])):
			output = frappe.render_template(TEMPLATE, {"dn": "DN-TEST"})

		self.assertEqual(output, "INV-A")

	def test_delivery_note_falls_back_to_sales_order_invoices(self):
		with patch.object(frappe.db, "sql", side_effect=invoice_sql([], ["INV-B"])):
			output = frappe.render_template(TEMPLATE, {"dn": "DN-TEST"})

		self.assertEqual(output, "INV-B")

	def test_missing_invoices_render_na(self):
		with patch.object(frappe.db, "sql", side_effect=invoice_sql([])):
			output = frappe.render_template(TEMPLATE, {"dn": None})

		self.assertEqual(output, "N/A")


class TestNBSPrintRendering(IntegrationTestCase):
	def _sales_invoice(self):
		from nbs_customization.tests.sales_doubles import make_test_sales_invoice

		return make_test_sales_invoice(posting_date=frappe.utils.today(), rate=1000, qty=2)

	def test_nbs_sales_invoice_renders(self):
		si = self._sales_invoice()
		html = frappe.get_print("Sales Invoice", si.name, "NBS Sales Invoice")
		self.assertIn("nbs-watermark", html)
		self.assertIn("INVOICE", html)
		self.assertIn(si.name, html)

	def test_nbs_purchase_order_renders(self):
		from nbs_customization.tests.sales_doubles import make_test_purchase_order

		po = make_test_purchase_order()
		html = frappe.get_print("Purchase Order", po.name, "NBS Purchase Order")
		self.assertIn("nbs-watermark", html)
		self.assertIn(po.name, html)

	def test_print_format_roles_are_enforced(self):
		from frappe.printing.doctype.print_format.print_format import can_print_with

		role = f"NBS Print Test {frappe.generate_hash(length=6)}"
		frappe.get_doc({"doctype": "Role", "role_name": role}).insert(ignore_permissions=True)
		source = frappe.get_doc("Print Format", "NBS Sales Invoice")
		name = f"NBS Restricted {frappe.generate_hash(length=6)}"
		restricted = frappe.copy_doc(source)
		restricted.name = name
		restricted.standard = "No"
		restricted.module = None
		restricted.append("roles", {"role": role})
		restricted.insert(ignore_permissions=True)

		self.assertTrue(restricted.roles)
		previous_user = frappe.session.user
		frappe.set_user("Guest")
		try:
			self.assertFalse(can_print_with(restricted))
			frappe.flags.ignore_print_format_roles = True
			self.assertTrue(can_print_with(restricted))
		finally:
			frappe.flags.ignore_print_format_roles = False
			frappe.set_user(previous_user)

	def test_print_format_validate_hook_is_safe_without_print_designer(self):
		from nbs_customization.print_designer.fix_layout_sort import validate_print_format

		pf = frappe.get_doc("Print Format", "NBS Sales Invoice")
		validate_print_format(pf)
