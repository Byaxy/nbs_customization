from frappe.model.document import Document

from nbs_customization.bid_quotation import apply_naming_series


class ItemDescriptionTemplate(Document):
	def before_naming(self):
		apply_naming_series(self)

	def validate(self):
		apply_naming_series(self)
