{
    'name': 'SAGA - Product Kits without Manufacturing',
    'version': '19.0.1.1.0',
    'category': 'Inventory/Inventory',
    'summary': 'Sell product kits (bundles) delivered as their components, '
               'without installing Manufacturing',
    'author': 'SAGA LATAM GROUP SOLUTIONS SA',
    'website': 'https://www.saga-latam.com',
    'license': 'OPL-1',
    'depends': ['sale_stock'],
    'data': [
        'security/ir.model.access.csv',
        'security/saga_product_kit_security.xml',
        'views/product_template_views.xml',
        'views/stock_picking_views.xml',
        'report/saga_product_kit_reports.xml',
    ],
    'installable': True,
    'application': False,
}
