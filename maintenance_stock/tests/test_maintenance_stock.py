# © 2020 Solvos Consultoría Informática (<http://www.solvos.es>)
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html
from odoo import Command
from odoo.tests import common


class TestMaintenanceStock(common.TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.maintenance_warehouse = cls.env["stock.warehouse"].create(
            {
                "name": "Test warehouse",
                "code": "TEST",
            }
        )
        cls.product1 = cls.env["product.product"].create(
            {
                "default_code": "TESTOPROD",
                "name": "Test prod",
                "type": "consu",
                "uom_id": cls.env.ref("uom.product_uom_unit").id,
                "is_storable": True,
            }
        )
        cls.equipment_1 = cls.env["maintenance.equipment"].create(
            {
                "name": "Test equipment",
                "allow_consumptions": True,
                "default_consumption_warehouse_id": cls.maintenance_warehouse.id,
            }
        )
        cls.request_1 = cls.env["maintenance.request"].create(
            {
                "name": "Test request",
                "user_id": cls.env.user.id,
                "owner_user_id": cls.env.user.id,
                "equipment_id": cls.equipment_1.id,
                "stage_id": cls.env.ref("maintenance.stage_1").id,
                "maintenance_team_id": cls.env.ref(
                    "maintenance.equipment_team_maintenance"
                ).id,
            }
        )

    def test_warehouse(self):
        warehouse = self.maintenance_warehouse
        self.assertTrue(warehouse.wh_cons_loc_id)
        self.assertTrue(warehouse.cons_type_id)
        self.assertEqual(warehouse.cons_type_id.code, "outgoing")
        self.assertEqual(
            warehouse.cons_type_id.default_location_src_id, warehouse.lot_stock_id
        )
        self.assertEqual(
            warehouse.cons_type_id.default_location_dest_id, warehouse.wh_cons_loc_id
        )
        self.assertEqual(
            warehouse.cons_type_id.barcode,
            warehouse.code.replace(" ", "").upper() + "-CONS",
        )
        self.assertEqual(
            warehouse.cons_type_id.sequence_id.prefix, warehouse.code + "/CONS/"
        )
        self.assertEqual(
            warehouse.cons_type_id.return_picking_type_id, warehouse.in_type_id
        )

    def test_equipment(self):
        self.assertTrue(self.equipment_1.default_consumption_warehouse_id)
        self.equipment_1.allow_consumptions = False
        self.equipment_1._onchange_allow_consumptions()
        self.assertFalse(self.equipment_1.default_consumption_warehouse_id)

        action1 = self.equipment_1.action_view_stock_picking_ids()
        self.assertEqual(action1["domain"][0][2], self.equipment_1.id)
        self.assertTrue(action1["context"]["show_maintenance_request_id"])

        action2 = self.equipment_1.action_view_stock_move_ids()
        self.assertEqual(action2["domain"][0][2], self.equipment_1.id)

        action3 = self.equipment_1.action_view_stock_move_line_ids()
        self.assertEqual(action3["domain"][0][2], self.equipment_1.id)
        self.assertFalse(action3["context"]["search_default_groupby_location_dest_id"])

    def test_request(self):
        action1 = self.request_1.action_view_stock_picking_ids()
        self.assertEqual(action1["domain"][0][2], self.request_1.id)
        self.assertEqual(
            action1["context"]["default_picking_type_id"],
            self.request_1.default_consumption_warehouse_id.cons_type_id.id,
        )
        self.assertEqual(
            action1["context"]["default_maintenance_request_id"], self.request_1.id
        )

        action2 = self.request_1.action_view_stock_move_ids()
        self.assertEqual(action2["domain"][0][2], self.request_1.id)

        action3 = self.request_1.action_view_stock_move_line_ids()
        self.assertEqual(action3["domain"][0][2], self.request_1.id)
        self.assertFalse(action3["context"]["search_default_groupby_location_dest_id"])

    def test_picking(self):
        warehouse = self.maintenance_warehouse
        location = warehouse.lot_stock_id
        cons_location = warehouse.wh_cons_loc_id
        Quant = self.env["stock.quant"]
        self.assertFalse(self.request_1.stock_picking_ids)
        Quant._update_available_quantity(self.product1, location, 5.0)

        move_vals = {
            "product_id": self.product1.id,
            "product_uom_qty": 5.0,
            "location_id": location.id,
            "location_dest_id": cons_location.id,
        }
        if "name" in self.env["stock.move"]._fields:
            move_vals["name"] = self.product1.name
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": warehouse.cons_type_id.id,
                "location_id": location.id,
                "location_dest_id": cons_location.id,
                "maintenance_request_id": self.request_1.id,
                "move_ids": [Command.create(move_vals)],
            }
        )
        self.assertEqual(self.request_1.stock_picking_ids, picking)
        self.assertEqual(picking.maintenance_equipment_id, self.equipment_1)
        self.assertEqual(picking.move_ids.maintenance_request_id, self.request_1)
        self.assertEqual(Quant._get_available_quantity(self.product1, location), 5.0)

        picking.action_confirm()
        picking.action_assign()
        picking.move_line_ids.write({"quantity": 5.0, "picked": True})
        picking.button_validate()

        self.assertEqual(picking.state, "done")
        self.assertEqual(Quant._get_available_quantity(self.product1, location), 0.0)
        cons_quants = Quant.search(
            [
                ("product_id", "=", self.product1.id),
                ("location_id", "=", cons_location.id),
            ]
        )
        self.assertEqual(sum(cons_quants.mapped("quantity")), 5.0)
        self.assertEqual(picking.move_line_ids.maintenance_request_id, self.request_1)

    def test_update_name_and_code(self):
        """Calling the method after a code change updates the consumption prefix."""
        new_code = "UPDT"
        self.maintenance_warehouse.code = new_code
        self.maintenance_warehouse._update_name_and_code()
        self.assertEqual(
            self.maintenance_warehouse.cons_type_id.sequence_id.prefix,
            new_code + "/CONS/",
        )

    def test_update_code_on_write(self):
        """Changing the code from the UI keeps the native behaviour (super call)."""
        warehouse = self.maintenance_warehouse
        warehouse.write({"code": "WRT"})
        self.assertEqual(warehouse.cons_type_id.sequence_id.prefix, "WRT/CONS/")
        self.assertEqual(warehouse.in_type_id.sequence_id.prefix, "WRT/IN/")