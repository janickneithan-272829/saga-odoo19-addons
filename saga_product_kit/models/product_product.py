from odoo import models
from odoo.tools import float_round

KIT_QTY_FIELDS = ('qty_available', 'free_qty', 'incoming_qty', 'outgoing_qty', 'virtual_available')


class ProductProduct(models.Model):
    _inherit = 'product.product'

    def _compute_quantities(self):
        # Standard computation first, so every field is always assigned;
        # kits are then overwritten with the quantities of their components.
        super()._compute_quantities()
        for kit in self.filtered(lambda p: p.product_tmpl_id.saga_is_kit):
            kit.update(kit._saga_kit_quantities())

    def _saga_kit_quantities(self):
        """Number of complete kits that can be built from the components' stock."""
        self.ensure_one()
        # sudo: the kit definition is not sensitive and must be readable by any user
        kit_lines = self.product_tmpl_id.sudo().saga_kit_line_ids
        if not kit_lines:
            return dict.fromkeys(KIT_QTY_FIELDS, 0.0)
        result = {}
        for field_name in KIT_QTY_FIELDS:
            ratios = []
            for kit_line in kit_lines:
                # Back to the user's environment: quantities respect his companies and warehouse
                component = kit_line.component_id.with_env(self.env)
                ratios.append(component[field_name] / kit_line.quantity)
            result[field_name] = float_round(
                min(ratios), precision_rounding=1.0, rounding_method='DOWN')
        return result
