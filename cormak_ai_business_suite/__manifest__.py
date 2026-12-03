{
    'name': 'Cormak AI Product Images (Experimental)',
    'version': '19.0.0.1.0',
    'category': 'Productivity',
    'summary': 'Experimental product image generation with Cormak',
    'author': 'Cormak',
    'website': 'https://cormak.app',
    'license': 'LGPL-3',
    'depends': ['product'],
    'data': ['security/ir.model.access.csv', 'security/rules.xml', 'views/generation_views.xml', 'views/product_views.xml', 'data/cron.xml'],
    'installable': True,
    'application': False,
}
