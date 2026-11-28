from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    saga_is_kit = fields.Boolean(
        string='Is a Kit',
        help='A kit is sold as a single product and delivered as its components. '
             'Its availability is computed from the stock of its components.',
    )
    saga_kit_line_ids = fields.One2many(
        'saga.product.kit.line',
        'kit_tmpl_id',
        string='Kit Components',
        copy=True,
    )
    saga_kit_qty_available = fields.Float(
        string='Kits On Hand',
        compute='_compute_saga_kit_quantities',
        digits='Product Unit',
    )
    saga_kit_free_qty = fields.Float(
        string='Kits Available',
        compute='_compute_saga_kit_quantities',
        digits='Product Unit',
    )

    @api.depends('saga_is_kit', 'saga_kit_line_ids')
    def _compute_saga_kit_quantities(self):
        for template in self:
            variant = template.product_variant_id
            if template.saga_is_kit and variant:
                template.saga_kit_qty_available = variant.qty_available
                template.saga_kit_free_qty = variant.free_qty
            else:
                template.saga_kit_qty_available = 0.0
                template.saga_kit_free_qty = 0.0

    @api.onchange('saga_is_kit')
    def _onchange_saga_is_kit(self):
        if self.saga_is_kit:
            self.is_storable = False
            self.purchase_ok = False

    @api.constrains('saga_is_kit', 'saga_kit_line_ids', 'type', 'is_storable', 'purchase_ok')
    def _check_saga_kit(self):
        has_mrp = 'mrp.bom' in self.env
        for template in self.filtered('saga_is_kit'):
            name = template.display_name
            if template.type != 'consu':
                raise ValidationError(self.env._("Kit %s must be a goods product.", name))
            if template.is_storable:
                raise ValidationError(self.env._(
                    "Kit %s cannot track inventory: its availability is computed from its components.",
                    name))
            if template.purchase_ok:
                raise ValidationError(self.env._(
                    "Kit %s cannot be purchased. Purchase its components instead.", name))
            if template.product_variant_count > 1:
                raise ValidationError(self.env._("Kit %s cannot have variants.", name))
            if not template.saga_kit_line_ids:
                raise ValidationError(self.env._("Kit %s must have at least one component.", name))
            # sudo: Manufacturing kits must be detected whatever the user's access rights
            if has_mrp and self.env['mrp.bom'].sudo().search_count(
                    [('product_tmpl_id', '=', template.id), ('type', '=', 'phantom')]):
                raise ValidationError(self.env._(
                    "Product %s already has a Manufacturing kit bill of materials.", name))

    def write(self, vals):
        if ('saga_is_kit' in vals and not vals['saga_is_kit']
                and self.filtered('saga_is_kit')._saga_kit_is_used()):
            raise UserError(self.env._(
                "This kit was already used in stock moves and cannot stop being a kit. "
                "Archive it and create a new product instead."))
        return super().write(vals)

    def _saga_kit_is_used(self):
        if not self:
            return False
        # sudo: integrity check over every stock move, whatever the user's access rights
        return bool(self.env['stock.move'].sudo().search(
            [('saga_kit_line_id.kit_tmpl_id', 'in', self.ids)], limit=1))

    def action_saga_update_kit_cost(self):
        for template in self.filtered('saga_is_kit'):
            cost = sum(
                line.component_id.standard_price * line.quantity
                for line in template.saga_kit_line_ids
            )
            template.product_variant_ids.standard_price = cost
        return True
