from odoo import models


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def _saga_kit_summary(self):
        """Kits contained in this transfer, with the quantity of each component."""
        self.ensure_one()
        moves = self.move_ids.filtered(lambda m: m.saga_kit_line_id and m.state != 'cancel')
        summary = []
        for kit_tmpl in moves.saga_kit_tmpl_id:
            kit_moves = moves.filtered(lambda m, kt=kit_tmpl: m.saga_kit_tmpl_id == kt)
            components = []
            ratios = []
            for kit_line in kit_moves.saga_kit_line_id:
                line_moves = kit_moves.filtered(lambda m, kl=kit_line: m.saga_kit_line_id == kl)
                component_uom = kit_line.component_id.uom_id
                qty = sum(
                    move._saga_uom()._compute_quantity(
                        move.quantity if self.state == 'done' else move.product_uom_qty,
                        component_uom, round=False)
                    for move in line_moves
                )
                components.append({
                    'product': kit_line.component_id,
                    'qty': qty,
                    'uom': component_uom,
                })
                ratios.append(qty / kit_line.quantity)
            summary.append({'kit': kit_tmpl, 'kit_qty': min(ratios), 'components': components})
        return summary
