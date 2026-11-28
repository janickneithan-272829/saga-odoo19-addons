from odoo import api, models
from odoo.tools import float_round


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def _saga_uom(self):
        self.ensure_one()
        # The UoM field was renamed across versions (product_uom / product_uom_id)
        return self.product_uom_id if 'product_uom_id' in self._fields else self.product_uom

    def _saga_kit_quantity(self, done_only):
        """Kit units (in the kit's UoM) covered by the component moves of this line."""
        self.ensure_one()
        moves = self.move_ids.filtered(lambda m: m.state != 'cancel' and m.saga_kit_line_id)
        # Only the components present in this line's moves count, so a later change
        # in the kit definition does not alter orders already processed.
        kit_lines = moves.saga_kit_line_id.sudo()
        if not kit_lines:
            return 0.0
        ratios = []
        for kit_line in kit_lines:
            component_uom = kit_line.component_id.uom_id
            net_qty = 0.0
            line_moves = moves.filtered(lambda m, kl=kit_line: m.saga_kit_line_id == kl)
            for move in line_moves:
                if done_only and move.state != 'done':
                    continue
                qty = move.quantity if done_only else move.product_uom_qty
                qty = move._saga_uom()._compute_quantity(qty, component_uom, round=False)
                if move._saga_is_customer_delivery():
                    net_qty += qty
                elif move._saga_is_customer_return():
                    net_qty -= qty
            ratios.append(net_qty / kit_line.quantity)
        return min(ratios)

    @api.depends('move_ids.saga_kit_line_id')
    def _compute_qty_delivered(self):
        super()._compute_qty_delivered()
        for line in self:
            if (line.qty_delivered_method != 'stock_move'
                    or not line.product_id.product_tmpl_id.saga_is_kit):
                continue
            kits = float_round(
                line._saga_kit_quantity(done_only=True),
                precision_rounding=1.0, rounding_method='DOWN')
            line.qty_delivered = line.product_id.uom_id._compute_quantity(kits, line._saga_uom())

    def _get_qty_procurement(self, previous_product_uom_qty=False):
        self.ensure_one()
        if not self.product_id.product_tmpl_id.saga_is_kit:
            return super()._get_qty_procurement(previous_product_uom_qty=previous_product_uom_qty)
        kits = self._saga_kit_quantity(done_only=False)
        qty = self.product_id.uom_id._compute_quantity(kits, self._saga_uom(), round=False)
        digits = self.env['decimal.precision'].precision_get('Product Unit')
        return float_round(qty, precision_digits=digits)
