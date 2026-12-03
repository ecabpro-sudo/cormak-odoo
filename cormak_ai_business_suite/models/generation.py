import os
import uuid
import base64
import binascii
import io
from urllib.parse import urlparse

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError
from PIL import Image, UnidentifiedImageError
from ..services.client import CormakClient, CormakError

class CormakImageGeneration(models.Model):
    _name = 'cormak.image.generation'
    _description = 'Cormak image generation'
    _order = 'id desc'

    product_id = fields.Many2one('product.template', required=True, ondelete='restrict')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, readonly=True)
    prompt = fields.Text(required=True, help='This description is sent to Cormak. Do not include confidential information.')
    state = fields.Selection([('draft', 'Draft'), ('quoted', 'Quoted'), ('queued', 'Queued'),
                              ('running', 'Running'), ('complete', 'Complete'), ('failed', 'Needs attention')], default='draft', required=True, readonly=True)
    quoted_credits = fields.Integer(readonly=True)
    actual_credits = fields.Integer(readonly=True)
    request_id = fields.Char(readonly=True, copy=False)
    remote_id = fields.Char(readonly=True, copy=False)
    message = fields.Char(readonly=True)
    image_file = fields.Binary(string='Downloaded image', attachment=True)

    @api.model_create_multi
    def create(self, vals_list):
        protected = {'state', 'quoted_credits', 'actual_credits', 'request_id', 'remote_id', 'message'}
        if any(protected.intersection(vals) for vals in vals_list):
            raise AccessError(_('Generation state is managed by Cormak.'))
        records = super().create([{**vals, 'request_id': str(uuid.uuid4())} for vals in vals_list])
        records._check_admin()
        return records

    def write(self, vals):
        if {'state', 'quoted_credits', 'actual_credits', 'request_id', 'remote_id', 'message'} & vals.keys():
            raise AccessError(_('Generation state is managed by Cormak.'))
        if {'product_id', 'company_id', 'prompt', 'request_id'} & vals.keys() and any(rec.state != 'draft' for rec in self):
            raise UserError(_('A quoted or submitted request cannot be changed. Create a new request.'))
        return super().write(vals)

    def _update_state(self, vals):
        return super(CormakImageGeneration, self).write(vals)

    def _client(self):
        # Explicit per-company environment variable; secrets never sent to the web client.
        key = os.environ.get('CORMAK_API_KEY_COMPANY_%s' % self.company_id.id, '')
        try:
            return CormakClient(key)
        except ValueError:
            raise UserError(_('The administrator must configure a Cormak API key for this company on the Odoo server.')) from None

    def _payload(self):
        return {'prompt': self.prompt, 'model': 'nano-banana-2', 'quality': 'standard', 'aspect_ratio': '1:1', 'style': 'realistic'}

    def _check_admin(self):
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Only administrators can use Cormak image generation.'))
        for rec in self:
            if rec.company_id not in self.env.companies:
                raise AccessError(_('This company is not active.'))
            rec.product_id.check_access('write')

    def action_quote(self):
        self.ensure_one(); self._check_admin()
        if self.state != 'draft':
            raise UserError(_('Only draft requests can be quoted.'))
        try:
            result = self._client().quote('image', self._payload())
            account = self._client().account()
        except CormakError as exc:
            raise UserError(_('Cormak is unavailable (HTTP %s).') % (exc.status or 'network')) from None
        credits = result.get('credits')
        if type(credits) is not int or credits < 0 or result.get('currency') != 'ai_credits':
            raise UserError(_('Cormak returned an invalid quote.'))
        if type(account.get('ai_credits')) not in (int, float) or account['ai_credits'] < credits:
            raise UserError(_('Not enough AI credits. Add credits in Cormak before continuing.'))
        if account.get('ai_consent_required'):
            raise UserError(_('Accept AI processing in your Cormak account settings first.'))
        self._update_state({'quoted_credits': credits, 'state': 'quoted', 'message': _('Review the price and confirm. The prompt is sent to Cormak.')})
        return True

    def action_confirm(self):
        self.ensure_one(); self._check_admin()
        if self.state != 'quoted':
            raise UserError(_('Request a quote first.'))
        self._update_state({'state': 'queued', 'message': _('Queued for generation.')})
        return True

    def action_apply_image(self):
        self.ensure_one(); self._check_admin()
        if self.state != 'complete' or not self.image_file:
            raise UserError(_('Download the completed image and upload it here first.'))
        try:
            raw = base64.b64decode(self.image_file, validate=True)
            if not raw or len(raw) > 10 * 1024 * 1024:
                raise ValueError('invalid size')
            with Image.open(io.BytesIO(raw)) as image:
                if image.format not in ('PNG', 'JPEG', 'WEBP') or image.width * image.height > 25_000_000:
                    raise ValueError('invalid image')
                image.verify()
        except (ValueError, binascii.Error, UnidentifiedImageError, OSError, Image.DecompressionBombError):
            raise UserError(_('Use a valid PNG, JPEG, or WebP image up to 10 MB.')) from None
        self.product_id.write({'image_1920': base64.b64encode(raw)})
        return True

    def action_open_result(self):
        self.ensure_one(); self._check_admin()
        if self.state != 'complete' or not self.remote_id:
            raise UserError(_('No completed image is available.'))
        try:
            result = self._client().job(self.remote_id)
        except CormakError:
            raise UserError(_('Could not retrieve the image. Please try again.')) from None
        url = result.get('output', {}).get('url', '')
        parsed = urlparse(url)
        # A public link opens in the administrator's browser; Odoo never fetches it.
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
            raise UserError(_('Cormak returned an invalid image link.'))
        return {'type': 'ir.actions.act_url', 'url': url, 'target': 'new'}

    @api.model
    def _cron_process(self):
        # Cron is deliberately limited to one persisted request per invocation.
        job = self.search([('state', 'in', ('queued', 'running'))], order='write_date, id', limit=1)
        if not job:
            return
        self.env.cr.execute('SELECT id FROM cormak_image_generation WHERE id = %s FOR UPDATE SKIP LOCKED', [job.id])
        if not self.env.cr.fetchone():
            return
        try:
            client = job._client()
            if job.state == 'queued':
                quote = client.quote('image', job._payload())
                if quote.get('currency') != 'ai_credits' or quote.get('credits') != job.quoted_credits:
                    job._update_state({'state': 'failed', 'message': 'Price changed; create a new request.'})
                    return
                # UUID and payload were committed with the queue record before this cron.
                result = client.start('image', job._payload(), job.request_id)
                remote = str(uuid.UUID(str(result.get('id'))))
                job._update_state({'remote_id': remote, 'state': 'running', 'message': 'Submitted to Cormak.'})
            else:
                result = client.job(job.remote_id)
                if result.get('status') == 'complete':
                    job._update_state({'state': 'complete', 'actual_credits': result.get('credits', 0), 'message': 'Ready to view and download.'})
                elif result.get('status') in ('failed', 'unknown'):
                    job._update_state({'state': 'failed', 'message': 'Cormak could not complete the request. Check your Cormak account.'})
                else:
                    job._update_state({'message': 'Generation is running.'})
        except CormakError as exc:
            if exc.status and 400 <= exc.status < 500 and exc.status not in (408, 429):
                job._update_state({'state': 'failed', 'message': 'Cormak rejected the request (HTTP %s). Check your account and credits.' % exc.status})
                return
            # Keep the same UUID on the next cron run; never log secrets or prompts.
            job._update_state({'message': 'Temporary error; retry will use the same request ID.'})
        except (ValueError, UserError):
            job._update_state({'state': 'failed', 'message': 'Configuration or response error. Check server configuration.'})
