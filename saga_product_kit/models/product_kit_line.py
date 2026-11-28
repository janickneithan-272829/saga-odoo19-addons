from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class SagaProductKitLine(models.Model):
    _name = 'saga.product.kit.line'
    _description = 'Product Kit Component'
    _order = 'sequence, id'
    _check_company_auto = True

    sequence = fields.Integer(default=10)
    kit_tmpl_id = fields.Many2one(
        'product.template',
        string='Kit',
        required=True,
        index=True,
        ondelete='cascade',
    )
    company_id = fields.Many2one(
        related='kit_tmpl_id.company_id',
        store=True,
        index=True,
    )
    component_id = fields.Many2one(
        'product.product',
        string='Component',
        required=True,
        check_company=True,
        domain="[('type', '=', 'consu'), ('saga_is_kit', '=', False)]",
    )
    quantity = fields.Float(
        string='Quantity per Kit',
        required=True,
        default=1.0,
        digits='Product Unit',
        help="Quantity of this component, in the component's unit of measure, "
             "needed for one unit of the kit.",
    )
    component_uom_id = fields.Many2one(
        related='component_id.uom_id',
        string='Unit',
    )
    component_cost = fields.Float(
        related='component_id.standard_price',
        string='Unit Cost',
    )

    @api.constrains('quantity', 'component_id', 'kit_tmpl_id')
    def _check_kit_line(self):
        for line in self:
            component = line.component_id
            if line.quantity <= 0:
                raise ValidationError(self.env._(
                    "The quantity of component %s must be greater than zero.",
                    component.display_name,
                ))
            if component.product_tmpl_id == line.kit_tmpl_id:
                raise ValidationError(self.env._("A kit cannot contain itself."))
            if component.product_tmpl_id.saga_is_kit:
                raise ValidationError(self.env._(
                    "Component %s is a kit. Nested kits are not supported.",
                    component.display_name,
                ))
            if component.type != 'consu':
                raise ValidationError(self.env._(
                    "Component %s must be a goods product.",
                    component.display_name,
                ))
        for kit in self.kit_tmpl_id:
            kit_lines = kit.saga_kit_line_ids
            if len(kit_lines.component_id) != len(kit_lines):
                raise ValidationError(self.env._(
                    "Kit %s has the same component on more than one line.",
                    kit.display_name,
                ))

    def _saga_is_used(self):
        """Return True if any of these components already generated stock moves."""
        if not self:
            return False
        # sudo: integrity check over every stock move, whatever the user's access rights
        return bool(self.env['stock.move'].sudo().search(
            [('saga_kit_line_id', 'in', self.ids)], limit=1))

    def write(self, vals):
        if {'component_id', 'quantity', 'kit_tmpl_id'} & vals.keys() and self._saga_is_used():
            raise UserError(self.env._(
                "This kit component was already used in stock moves and cannot be "
                "modified. Create a new kit instead."
            ))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_used_in_moves(self):
        if self._saga_is_used():
            raise UserError(self.env._(
                "This kit component was already used in stock moves and cannot be "
                "deleted. Create a new kit instead."
            ))
