{
    'name': 'Cormak AI Product Images',
    'version': '19.0.0.1.0',
    'category': 'Productivity',
    'summary': 'Create product images with Cormak AI',
    'author': 'Cormak',
    'website': 'https://cormak.app',
    'license': 'LGPL-3',
    'depends': ['product'],
    'data': ['security/ir.model.access.csv', 'security/rules.xml', 'views/generation_views.xml', 'views/product_views.xml', 'data/cron.xml'],
    'installable': True,
    'application': False,
}
