from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSagaProductKit(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.env.company.id)], limit=1)
        cls.stock_location = cls.warehouse.lot_stock_id
        cls.partner = cls.env['res.partner'].create({'name': 'Kit Customer'})
        product_model = cls.env['product.product']
        cls.fridge = product_model.create({
            'name': 'Fridge', 'type': 'consu', 'is_storable': True, 'standard_price': 500.0,
        })
        cls.stove = product_model.create({
            'name': 'Stove', 'type': 'consu', 'is_storable': True, 'standard_price': 300.0,
        })
        cls.kit = product_model.create(
            cls._kit_vals('Christmas Bundle', [(cls.fridge, 1.0), (cls.stove, 2.0)]))
        quant_model = cls.env['stock.quant']
        quant_model._update_available_quantity(cls.fridge, cls.stock_location, 10.0)
        quant_model._update_available_quantity(cls.stove, cls.stock_location, 6.0)

    @classmethod
    def _kit_vals(cls, name, components, **extra):
        vals = {
            'name': name,
            'type': 'consu',
            'is_storable': False,
            'purchase_ok': False,
            'list_price': 1200.0,
            'saga_is_kit': True,
            'saga_kit_line_ids': [
                Command.create({'component_id': product.id, 'quantity': qty})
                for product, qty in components
            ],
        }
        vals.update(extra)
        return vals

    def _confirm_sale(self, qty):
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [Command.create({'product_id': self.kit.id, 'product_uom_qty': qty})],
        })
        order.action_confirm()
        return order

    def _component_qty(self, moves, product):
        return sum(moves.filtered(
            lambda m: m.product_id == product and m.state != 'cancel').mapped('product_uom_qty'))

    def _validate(self, picking, quantities=None):
        picking.action_assign()
        for move in picking.move_ids:
            move.quantity = (quantities or {}).get(move.product_id, move.product_uom_qty)
            move.picked = True
        picking.with_context(skip_backorder=True).button_validate()

    def test_01_kit_availability(self):
        self.assertEqual(self.kit.qty_available, 3.0)
        self.assertEqual(self.kit.free_qty, 3.0)
        self.assertEqual(self.kit.product_tmpl_id.saga_kit_qty_available, 3.0)

    def test_02_confirm_sale_explodes_kit(self):
        order = self._confirm_sale(2)
        moves = order.picking_ids.move_ids
        self.assertNotIn(self.kit, moves.product_id)
        self.assertEqual(self._component_qty(moves, self.fridge), 2.0)
        self.assertEqual(self._component_qty(moves, self.stove), 4.0)
        self.assertEqual(moves.sale_line_id, order.order_line)
        self.assertEqual(order.order_line.qty_delivered, 0.0)

    def test_03_full_delivery(self):
        order = self._confirm_sale(2)
        self._validate(order.picking_ids)
        self.assertEqual(order.order_line.qty_delivered, 2.0)
        self.env.invalidate_all()
        self.assertEqual(self.kit.qty_available, 1.0)

    def test_04_partial_delivery_counts_complete_kits(self):
        order = self._confirm_sale(2)
        self._validate(order.picking_ids, {self.fridge: 2.0, self.stove: 2.0})
        self.assertEqual(order.order_line.qty_delivered, 1.0)
        backorder = order.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel'))
        self.assertEqual(self._component_qty(backorder.move_ids, self.stove), 2.0)

    def test_05_return_reduces_delivered_quantity(self):
        order = self._confirm_sale(2)
        picking = order.picking_ids
        self._validate(picking)
        wizard = Form(self.env['stock.return.picking'].with_context(
            active_id=picking.id, active_model='stock.picking')).save()
        for line in wizard.product_return_moves:
            line.quantity = line.move_id.product_uom_qty / 2.0
            if 'to_refund' in line._fields:
                line.to_refund = True
        if hasattr(wizard, 'action_create_returns'):
            action = wizard.action_create_returns()
        else:
            action = wizard.create_returns()
        return_picking = self.env['stock.picking'].browse(action['res_id'])
        self._validate(return_picking)
        self.assertEqual(order.order_line.qty_delivered, 1.0)

    def test_06_increase_quantity_does_not_duplicate(self):
        order = self._confirm_sale(2)
        order.order_line.product_uom_qty = 3.0
        moves = order.picking_ids.move_ids
        self.assertEqual(self._component_qty(moves, self.fridge), 3.0)
        self.assertEqual(self._component_qty(moves, self.stove), 6.0)

    def test_07_invalid_kits(self):
        product_model = self.env['product.product']
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            product_model.create(self._kit_vals('Nested', [(self.kit, 1.0)]))
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            product_model.create(
                self._kit_vals('Storable', [(self.fridge, 1.0)], is_storable=True))
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            product_model.create(
                self._kit_vals('Purchasable', [(self.fridge, 1.0)], purchase_ok=True))

    def test_08_used_component_cannot_change(self):
        self._confirm_sale(1)
        with self.assertRaises(UserError):
            self.kit.product_tmpl_id.saga_kit_line_ids[0].quantity = 5.0

    def test_09_kit_allowed_in_point_of_sale(self):
        if 'available_in_pos' not in self.env['product.template']._fields:
            self.skipTest('Point of Sale is not installed.')
        kit = self.env['product.product'].create(
            self._kit_vals('POS Bundle', [(self.fridge, 1.0)], available_in_pos=True))
        self.assertTrue(kit.available_in_pos)

    def test_10_moves_identify_their_kit(self):
        order = self._confirm_sale(2)
        picking = order.picking_ids
        self.assertEqual(picking.move_ids.saga_kit_tmpl_id, self.kit.product_tmpl_id)
        summary = picking._saga_kit_summary()
        self.assertEqual(len(summary), 1)
        self.assertEqual(summary[0]['kit_qty'], 2.0)
        quantities = {c['product']: c['qty'] for c in summary[0]['components']}
        self.assertEqual(quantities[self.fridge], 2.0)
        self.assertEqual(quantities[self.stove], 4.0)

    def test_11_reports_show_kit_content(self):
        order = self._confirm_sale(1)
        picking = order.picking_ids
        report_model = self.env['ir.actions.report']
        checks = (
            ('stock.action_report_delivery', picking, 'Christmas Bundle'),
            ('stock.action_report_picking', picking, 'Christmas Bundle'),
            ('sale.action_report_saleorder', order, 'Stove'),
        )
        for report_ref, record, expected in checks:
            content = report_model._render_qweb_html(report_ref, record.ids)[0]
            if isinstance(content, bytes):
                content = content.decode()
            self.assertIn(expected, content, report_ref)
