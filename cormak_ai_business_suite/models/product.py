from odoo import models, _
from odoo.exceptions import AccessError

class ProductTemplate(models.Model):
    _inherit = 'product.template'

    def action_cormak_image(self):
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Only administrators can use Cormak image generation.'))
        self.check_access('write')
        return {'type': 'ir.actions.act_window', 'name': _('Create image with Cormak'),
                'res_model': 'cormak.image.generation', 'view_mode': 'form', 'target': 'current',
                'context': {'default_product_id': self.id}}
