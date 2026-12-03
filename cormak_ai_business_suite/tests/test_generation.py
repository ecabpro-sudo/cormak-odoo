from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCormakGeneration(TransactionCase):
    def setUp(self):
        super().setUp()
        self.product = self.env['product.template'].create({'name': 'Test mug'})
        self.job = self.env['cormak.image.generation'].create({
            'product_id': self.product.id, 'prompt': 'A white ceramic mug',
        })

    @patch('odoo.addons.cormak_ai_business_suite.models.generation.CormakClient')
    @patch.dict('os.environ', {'CORMAK_API_KEY_COMPANY_1': 'ck_live_' + 'a' * 64})
    def test_quote_queue_and_process(self, client):
        # _client is patched as company IDs are installation-specific.
        service = client.return_value
        service.quote.return_value = {'credits': 2, 'currency': 'ai_credits'}
        service.account.return_value = {'ai_credits': 10, 'ai_consent_required': False}
        service.start.return_value = {'id': '9e413c9b-5e4e-42e9-96be-1ea741ee4f7a'}
        service.job.return_value = {'status': 'complete', 'credits': 2}
        with patch.object(type(self.job), '_client', return_value=service):
            self.job.action_quote()
            self.assertEqual(self.job.quoted_credits, 2)
            self.job.action_confirm()
            request_id = self.job.request_id
            self.env['cormak.image.generation']._cron_process()
            self.assertEqual(self.job.state, 'running')
            self.assertEqual(service.start.call_args.args[2], request_id)
            self.env['cormak.image.generation']._cron_process()
            self.assertEqual(self.job.state, 'complete')
            self.assertEqual(self.job.actual_credits, 2)

    def test_state_and_request_cannot_be_forged(self):
        with self.assertRaises(AccessError):
            self.job.write({'state': 'queued'})
        with self.assertRaises(AccessError):
            self.env['cormak.image.generation'].create({'product_id': self.product.id, 'prompt': 'test', 'state': 'queued'})

    def test_prompt_locked_after_quote(self):
        self.job._update_state({'state': 'quoted', 'quoted_credits': 2})
        with self.assertRaises(UserError):
            self.job.write({'prompt': 'changed'})

    @patch('odoo.addons.cormak_ai_business_suite.models.generation.CormakClient')
    def test_insufficient_balance_does_not_queue(self, client):
        service = client.return_value
        service.quote.return_value = {'credits': 2, 'currency': 'ai_credits'}
        service.account.return_value = {'ai_credits': 1}
        with patch.object(type(self.job), '_client', return_value=service):
            with self.assertRaises(UserError):
                self.job.action_quote()
        self.assertEqual(self.job.state, 'draft')
        service.start.assert_not_called()

    def test_apply_image_requires_confirmation_and_valid_image(self):
        import base64
        import io
        from PIL import Image
        self.job._update_state({'state': 'complete'})
        self.job.image_file = base64.b64encode(b'not an image')
        with self.assertRaises(UserError):
            self.job.action_apply_image()
        data = io.BytesIO()
        Image.new('RGB', (8, 8), 'red').save(data, format='PNG')
        self.job.image_file = base64.b64encode(data.getvalue())
        self.job.action_apply_image()
        self.assertTrue(self.product.image_1920)

    def test_company_rule_blocks_other_company(self):
        company = self.env['res.company'].create({'name': 'Cormak other company'})
        other = self.env['cormak.image.generation'].with_context(allowed_company_ids=[company.id]).create({
            'product_id': self.product.id, 'prompt': 'Other company prompt', 'company_id': company.id,
        })
        admin = self.env.ref('base.user_admin')
        visible = self.env['cormak.image.generation'].with_user(admin).with_context(allowed_company_ids=[self.env.company.id]).search([('id', '=', other.id)])
        self.assertFalse(visible)

    def test_timed_out_submit_reuses_request_id(self):
        from odoo.addons.cormak_ai_business_suite.services.client import CormakError
        service = __import__('unittest.mock', fromlist=['Mock']).Mock()
        service.quote.return_value = {'credits': 2, 'currency': 'ai_credits'}
        service.account.return_value = {'ai_credits': 10}
        service.start.side_effect = [CormakError('transport_error'), {'id': '9e413c9b-5e4e-42e9-96be-1ea741ee4f7a'}]
        with patch.object(type(self.job), '_client', return_value=service):
            self.job.action_quote()
            self.job.action_confirm()
            self.env['cormak.image.generation']._cron_process()
            self.assertEqual(self.job.state, 'queued')
            self.env['cormak.image.generation']._cron_process()
        self.assertEqual(self.job.state, 'running')
        self.assertEqual(service.start.call_args_list[0].args, service.start.call_args_list[1].args)

    def test_form_creates_request(self):
        from odoo.tests import Form
        form = Form(self.env['cormak.image.generation'])
        form.product_id = self.product
        form.prompt = 'Ceramic mug against a white background'
        record = form.save()
        self.assertTrue(record.request_id)
        self.assertEqual(record.state, 'draft')

    def test_non_admin_cannot_create_or_read_generations(self):
        user = self.env['res.users'].create({
            'name': 'Limited User', 'login': 'cormak-limited-user',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        model = self.env['cormak.image.generation'].with_user(user)
        with self.assertRaises(AccessError):
            model.search([])
        with self.assertRaises(AccessError):
            model.create({'product_id': self.product.id, 'prompt': 'test'})

    def test_changed_price_prevents_start(self):
        from unittest.mock import Mock
        service = Mock()
        service.quote.side_effect = [
            {'credits': 2, 'currency': 'ai_credits'},
            {'credits': 3, 'currency': 'ai_credits'},
        ]
        service.account.return_value = {'ai_credits': 20}
        with patch.object(type(self.job), '_client', return_value=service):
            self.job.action_quote()
            self.job.action_confirm()
            self.env['cormak.image.generation']._cron_process()
        self.assertEqual(self.job.state, 'failed')
        service.start.assert_not_called()

    def test_api_rejection_stops_automatic_retries(self):
        from unittest.mock import Mock
        from odoo.addons.cormak_ai_business_suite.services.client import CormakError
        service = Mock()
        service.quote.return_value = {'credits': 2, 'currency': 'ai_credits'}
        service.account.return_value = {'ai_credits': 20}
        service.start.side_effect = CormakError('http_error', 402)
        with patch.object(type(self.job), '_client', return_value=service):
            self.job.action_quote()
            self.job.action_confirm()
            self.env['cormak.image.generation']._cron_process()
            self.env['cormak.image.generation']._cron_process()
        self.assertEqual(self.job.state, 'failed')
        self.assertEqual(service.start.call_count, 1)
