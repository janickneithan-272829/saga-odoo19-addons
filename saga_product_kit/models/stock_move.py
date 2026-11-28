from odoo import api, fields, models


class StockMove(models.Model):
    _inherit = 'stock.move'

    saga_kit_line_id = fields.Many2one(
        'saga.product.kit.line',
        string='Kit Component',
        index='btree_not_null',
        readonly=True,
        ondelete='restrict',
    )
    saga_kit_tmpl_id = fields.Many2one(
        'product.template',
        string='Kit',
        related='saga_kit_line_id.kit_tmpl_id',
        store=True,
        index='btree_not_null',
    )

    @api.model
    def _saga_uom_field_name(self):
        # The UoM field was renamed across versions (product_uom / product_uom_id)
        return 'product_uom' if 'product_uom' in self._fields else 'product_uom_id'

    def _saga_uom(self):
        self.ensure_one()
        return self[self._saga_uom_field_name()]

    def _saga_is_customer_delivery(self):
        self.ensure_one()
        return (self.location_dest_id.usage == 'customer'
                and self.location_id.usage != 'customer')

    def _saga_is_customer_return(self):
        self.ensure_one()
        return (self.location_id.usage == 'customer'
                and self.location_dest_id.usage != 'customer'
                and ('to_refund' not in self._fields or self.to_refund))

    def _prepare_merge_moves_distinct_fields(self):
        # Components of different kits (or a component sold alone) must never be merged,
        # so every move keeps the kit it belongs to.
        return list(super()._prepare_merge_moves_distinct_fields()) + ['saga_kit_line_id']

    def _saga_prepare_kit_component_vals(self, kit_line, kit_qty, kit_qty_done):
        self.ensure_one()
        component = kit_line.component_id
        vals = self.copy_data(default={
            'product_id': component.id,
            self._saga_uom_field_name(): component.uom_id.id,
            'product_uom_qty': kit_qty * kit_line.quantity,
            'saga_kit_line_id': kit_line.id,
            'picking_id': self.picking_id.id,
            'state': 'draft',
        })[0]
        # Values that belong to the kit and must not be inherited by its components
        for field_name in ('price_unit', 'product_qty', 'quantity',
                           'description_picking', 'product_packaging_id'):
            vals.pop(field_name, None)
        if kit_qty_done:
            vals['quantity'] = kit_qty_done * kit_line.quantity
        if 'name' in self._fields:
            vals['name'] = component.display_name
        if 'sale_line_id' in self._fields:
            vals['sale_line_id'] = self.sale_line_id.id
        return vals

    def _saga_explode_kits(self):
        """Replace the draft moves of kit products by one move per kit component."""
        kit_moves = self.filtered(
            lambda m: m.state == 'draft'
            and m.product_id.product_tmpl_id.saga_is_kit
            and (m.picking_type_id or m.picking_id)
        )
        if not kit_moves:
            return self
        vals_list = []
        for move in kit_moves:
            kit_uom = move.product_id.uom_id
            move_uom = move._saga_uom()
            kit_qty = move_uom._compute_quantity(move.product_uom_qty, kit_uom, round=False)
            kit_qty_done = (
                move_uom._compute_quantity(move.quantity, kit_uom, round=False)
                if move.quantity else 0.0
            )
            # sudo: the kit definition must be readable by any user allowed to confirm the move
            for kit_line in move.product_id.product_tmpl_id.sudo().saga_kit_line_ids:
                vals_list.append(
                    move._saga_prepare_kit_component_vals(kit_line, kit_qty, kit_qty_done))
        component_moves = self.env['stock.move'].create(vals_list)
        if hasattr(component_moves, '_adjust_procure_method'):
            component_moves._adjust_procure_method()
        # sudo: kit moves are technical placeholders created by the procurement; the user
        # confirming the order is not required to have unlink rights on stock moves
        kit_moves.sudo().unlink()
        return (self - kit_moves) | component_moves

    def _action_confirm(self, merge=True, merge_into=False, **kwargs):
        # kwargs: the signature changes across versions (e.g. create_proc in v19)
        moves = self._saga_explode_kits()
        return super(StockMove, moves)._action_confirm(merge=merge, merge_into=merge_into, **kwargs)
