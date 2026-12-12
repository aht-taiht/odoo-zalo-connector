# -*- coding: utf-8 -*-
"""Regression tests for the pre-publication review (2026-12).

Each class pins one defect found during the review; the docstring says what
an attacker or user could do before the fix.
"""
import json
import re
from types import MappingProxyType
from unittest.mock import MagicMock, patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, TransactionCase, tagged

from odoo.addons.zalo_chatbot.services.zalo_bot_api import ZaloBotPlatformService
from odoo.addons.zalo_chatbot.tests.bus_values import bus_values


def _user(env, login, groups=()):
    return env['res.users'].create({
        'name': login,
        'login': login,
        'group_ids': [(4, env.ref('base.group_user').id)]
        + [(4, env.ref(g).id) for g in groups],
    })


class _ZaloCase(TransactionCase):
    """Two bots, an agent of bot A, a supervisor of bot A and a plain employee."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Bot = cls.env['zalo.chatbot']
        cls.bot_a = Bot.create({'name': 'Hardening A', 'type': 'personal', 'bot_token': '111:SECRET_A'})
        cls.bot_b = Bot.create({'name': 'Hardening B', 'type': 'personal', 'bot_token': '222:SECRET_B'})
        cls.agent = _user(cls.env, 'hard_agent', ['zalo_chatbot.group_agent'])
        cls.supervisor = _user(cls.env, 'hard_sup', ['zalo_chatbot.group_supervisor'])
        cls.employee = _user(cls.env, 'hard_employee')
        Member = cls.env['zalo.chatbot.member']
        Member.create({'chatbot_id': cls.bot_a.id, 'user_id': cls.agent.id, 'role': 'agent'})
        Member.create({'chatbot_id': cls.bot_a.id, 'user_id': cls.supervisor.id, 'role': 'supervisor'})
        Conv = cls.env['zalo.conversation']
        cls.conv_a = Conv.create({'chatbot_id': cls.bot_a.id, 'external_user_id': 'hard_cust_a',
                                  'assigned_agent_id': cls.agent.id, 'state': 'assigned'})
        cls.conv_b = Conv.create({'chatbot_id': cls.bot_b.id, 'external_user_id': 'hard_cust_b'})
        Msg = cls.env['zalo.message']
        cls.msg_a = Msg.create({'conversation_id': cls.conv_a.id, 'direction': 'incoming',
                                'message_type': 'text', 'text_content': 'hello A',
                                'author_type': 'external'})
        cls.msg_b = Msg.create({'conversation_id': cls.conv_b.id, 'direction': 'incoming',
                                'message_type': 'text', 'text_content': 'private B',
                                'author_type': 'external'})


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestInstallHookNoDemoBot(TransactionCase):
    """Before: every install created an active bot whose webhook secret is
    published in the source, so anyone could post fake customer messages."""

    def test_post_init_hook_creates_no_chatbot(self):
        from odoo.addons.zalo_chatbot import _post_init_hook
        self.env['zalo.chatbot'].with_context(active_test=False).search([]).unlink()
        with patch.object(self.env.cr, 'commit', lambda: None):
            _post_init_hook(self.env)
        self.assertFalse(self.env['zalo.chatbot'].with_context(active_test=False).search([]))


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestRecordVisibility(_ZaloCase):
    """Before: any employee could read every conversation, every message and
    the bot tokens; agents could read messages of other bots."""

    def test_employee_without_zalo_role_cannot_read_conversations(self):
        with self.assertRaises(AccessError):
            self.conv_a.with_user(self.employee).read(['external_user_name'])

    def test_employee_without_zalo_role_cannot_read_messages(self):
        with self.assertRaises(AccessError):
            self.msg_a.with_user(self.employee).read(['text_content'])

    def test_agent_cannot_read_messages_of_another_bot(self):
        with self.assertRaises(AccessError):
            self.msg_b.with_user(self.agent).read(['text_content'])

    def test_agent_still_reads_own_conversation_messages(self):
        self.assertEqual(self.msg_a.with_user(self.agent).text_content, 'hello A')

    def test_agent_cannot_read_bot_token(self):
        with self.assertRaises(AccessError):
            self.bot_a.with_user(self.agent).read(['bot_token'])

    def test_agent_api_service_still_gets_token(self):
        service = self.bot_a.with_user(self.agent)._get_zalo_api_service()
        self.assertEqual(service.bot_token, '111:SECRET_A')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestAttachmentAccess(_ZaloCase):
    """Before: an agent could pass any attachment id and receive a public
    access-token URL for it (payslips, invoices...)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        param = cls.env['ir.config_parameter'].sudo().search([], limit=1)
        cls.secret_att = cls.env['ir.attachment'].sudo().create({
            'name': 'secret.png', 'raw': b'\x89PNG' + b'0' * 200, 'mimetype': 'image/png',
            'res_model': 'ir.config_parameter', 'res_id': param.id,
        })

    def test_send_photo_from_foreign_attachment_denied(self):
        with self.assertRaises(AccessError):
            self.conv_a.with_user(self.agent).action_send_photo_from_attachment(self.secret_att.id)
        self.assertFalse(self.secret_att.access_token)

    def test_send_text_with_foreign_attachment_denied(self):
        with self.assertRaises(AccessError):
            self.conv_a.with_user(self.agent).action_send_text('hi', attachment_ids=[self.secret_att.id])
        self.assertFalse(self.secret_att.access_token)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestClaimAndAssign(_ZaloCase):
    """Before: action_claim had no permission check, and a supervisor could
    assign a conversation to any user, who then joined the customer chat."""

    def test_employee_cannot_claim(self):
        conv = self.env['zalo.conversation'].create({'chatbot_id': self.bot_a.id,
                                                     'external_user_id': 'hard_claim'})
        with self.assertRaises(AccessError):
            conv.with_user(self.employee).action_claim()
        self.assertFalse(conv.assigned_agent_id)

    def test_assign_to_non_member_rejected(self):
        with self.assertRaises(UserError):
            self.conv_a.with_user(self.supervisor).action_assign(self.employee)
        self.assertEqual(self.conv_a.assigned_agent_id, self.agent)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestDashboardScope(_ZaloCase):
    """Before: dashboard RPCs counted conversations of any bot id."""

    def test_dashboard_counts_denied_for_foreign_bot(self):
        with self.assertRaises(AccessError):
            self.env['zalo.conversation'].with_user(self.agent).get_dashboard_count_by_state(self.bot_b.id)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestBusTargets(_ZaloCase):
    """Before: notifications went to the string channel 'zalo_chatbot_<id>',
    which any logged-in session can subscribe to and read message snippets."""

    def _bus_values(self):
        return bus_values(self.env)

    def test_incoming_notification_not_on_guessable_channel(self):
        self.bot_a.process_incoming({'event_name': 'message.text.received', 'message': {
            'message_id': 'hard_bus_1', 'text': 'secret text', 'from': {'id': 'hard_cust_a'}}})
        leaked = [v for v in self._bus_values() if f'zalo_chatbot_{self.bot_a.id}' in v['channel']]
        self.assertFalse(leaked)

    def test_incoming_notification_reaches_bot_members(self):
        self.bot_a.process_incoming({'event_name': 'message.text.received', 'message': {
            'message_id': 'hard_bus_2', 'text': 'hello', 'from': {'id': 'hard_cust_a'}}})
        # Odoo 20: each person's channel is their user (partner channels are deprecated).
        targets = {tuple(json.loads(v['channel'])[1:3]) for v in self._bus_values()
                   if json.loads(v['message'])['type'] == 'zalo_chatbot/notification'}
        self.assertIn(('res.users', self.agent.id), targets)
        self.assertNotIn(('res.users', self.employee.id), targets)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestInboundImageDownload(_ZaloCase):
    """Before: customer photos were stored as public attachments (anyone could
    fetch /web/image/<id>), and any URL in the payload was fetched (SSRF)."""

    def _fake_get(self):
        resp = MagicMock(status_code=200, content=b'\x89PNG' + b'0' * 300,
                         headers={'Content-Type': 'image/png'})
        resp.iter_content.return_value = [resp.content]
        return MagicMock(return_value=resp)

    def test_downloaded_photo_is_not_public(self):
        fake = self._fake_get()
        public_dns = [(2, 1, 6, '', ('203.162.4.190', 443))]
        with patch('requests.get', fake), patch('socket.getaddrinfo', return_value=public_dns):
            self.bot_a.process_incoming({'event_name': 'message.image.received', 'message': {
                'message_id': 'hard_img_1', 'photo_url': 'https://zdn.vn/p.png',
                'from': {'id': 'hard_cust_a'}}})
        msg = self.env['zalo.message'].search([('message_id', '=', 'hard_img_1')])
        atts = msg.mail_message_id.attachment_ids
        self.assertTrue(atts)
        self.assertFalse(any(atts.mapped('public')))

    def test_non_zalo_domain_not_fetched(self):
        fake = self._fake_get()
        public_dns = [(2, 1, 6, '', ('203.162.4.190', 443))]
        with patch('requests.get', fake), patch('socket.getaddrinfo', return_value=public_dns):
            self.bot_a.process_incoming({'event_name': 'message.image.received', 'message': {
                'message_id': 'hard_img_3', 'photo_url': 'https://attacker.example/rebind.png',
                'from': {'id': 'hard_cust_a'}}})
        fake.assert_not_called()

    def test_private_address_not_fetched(self):
        fake = self._fake_get()
        with patch('requests.get', fake):
            self.bot_a.process_incoming({'event_name': 'message.image.received', 'message': {
                'message_id': 'hard_img_2', 'photo_url': 'http://127.0.0.1:8069/web/database/manager',
                'from': {'id': 'hard_cust_a'}}})
        fake.assert_not_called()


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestApiClient(TransactionCase):
    """Before: network errors put the bot token (it is in the URL) into the
    message error text that agents read; stickers always raised TypeError."""

    def test_network_error_does_not_leak_token(self):
        import requests
        service = ZaloBotPlatformService(bot_token='999:TOPSECRET')
        boom = requests.ConnectionError(
            'HTTPSConnectionPool: Max retries exceeded with url: /bot999:TOPSECRET/sendMessage')
        with patch('requests.post', side_effect=boom):
            result = service.send_message('u1', 'hi')
        self.assertFalse(result['ok'])
        self.assertNotIn('TOPSECRET', result['description'])

    def test_conversation_sends_sticker_through_real_client(self):
        bot = self.env['zalo.chatbot'].create({'name': 'Sticker', 'type': 'personal', 'bot_token': '1:t'})
        admin = self.env.ref('base.user_admin')
        self.env['zalo.chatbot.member'].create({'chatbot_id': bot.id, 'user_id': admin.id, 'role': 'admin'})
        conv = self.env['zalo.conversation'].create({'chatbot_id': bot.id, 'external_user_id': 'stk_user'})
        ok = MagicMock(status_code=200)
        ok.json.return_value = {'ok': True, 'result': {'message_id': 'stk_1'}}
        with patch('requests.post', return_value=ok) as post:
            msg = conv.with_user(admin).action_send_sticker('sticker_abc')
        self.assertEqual(msg.state, 'sent')
        self.assertEqual(post.call_args.kwargs['json']['sticker'], 'sticker_abc')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestSupervisorAlerts(_ZaloCase):
    """Before: _get_supervisors used res.groups.users (gone in Odoo 19) and the
    alert went to a channel nobody listens to."""

    def test_group_supervisors_resolved(self):
        group = self.env['res.groups'].create({'name': 'Hardening CS team'})
        lead = _user(self.env, 'hard_lead', ['zalo_chatbot.group_supervisor'])
        lead.group_ids = [(4, group.id)]
        self.env['zalo.chatbot.group.access'].create({
            'chatbot_id': self.bot_a.id, 'group_id': group.id, 'role': 'supervisor'})
        self.assertIn(lead, self.bot_a._get_supervisors())

    def test_alert_reaches_supervisor_partner(self):
        self.supervisor._notify_channel('Stale', 'Customer X')
        targets = [tuple(json.loads(v['channel'])[1:3]) for v in bus_values(self.env)
                   if json.loads(v['message'])['type'] == 'simple_notification']
        self.assertIn(('res.users', self.supervisor.id), targets)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestWithoutAuthOauth(_ZaloCase):
    """Before: linked_user_id searched res.users.oauth_uid, which only exists
    with auth_oauth (not a dependency): inbound messages crashed without it."""

    def test_linked_user_without_oauth_field(self):
        Users = type(self.env['res.users'])
        without = MappingProxyType({k: v for k, v in Users._fields.items() if k != 'oauth_uid'})
        with patch.object(Users, '_fields', without):
            self.assertFalse(self.conv_a._find_linked_odoo_user())


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestImageOnlySend(_ZaloCase):
    """Before: the composer let agents send an image without text, but the
    server rejected empty text."""

    def test_send_image_without_text(self):
        img = self.env['ir.attachment'].with_user(self.agent).create({
            'name': 'mine.png', 'raw': b'\x89PNG' + b'0' * 200, 'mimetype': 'image/png',
            'res_model': 'zalo.conversation', 'res_id': self.conv_a.id})
        fake = MagicMock()
        fake.send_photo_file.return_value = {'ok': True, 'result': {'message_id': 'img_only'}}
        with patch.object(type(self.bot_a), '_get_zalo_api_service', return_value=fake):
            msg = self.conv_a.with_user(self.agent).action_send_text('', attachment_ids=[img.id])
        self.assertEqual(msg.state, 'sent')
        self.assertEqual(msg.message_type, 'photo')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestWebhookAndUpload(HttpCase):
    """Before: a bot without webhook secret accepted unauthenticated webhooks;
    the upload route skipped CSRF and conversation access checks."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot = cls.env['zalo.chatbot'].create({'name': 'Hardening HTTP', 'type': 'personal',
                                                  'bot_token': '3:t'})
        cls.conv = cls.env['zalo.conversation'].create({'chatbot_id': cls.bot.id,
                                                        'external_user_id': 'hard_http'})
        _user(cls.env, 'hard_http_employee').write({'password': 'hard_http_employee'})

    def _csrf(self):
        html = self.url_open('/odoo').text
        return re.search(r'csrf_token: "([^"]+)"', html).group(1)

    def test_webhook_without_configured_secret_rejected(self):
        response = self.url_open(f'/zalo/chatbot/webhook/{self.bot.id}',
                                 data=json.dumps({'event_name': 'x', 'message': {}}),
                                 headers={'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 403)

    def test_upload_denied_without_conversation_access(self):
        self.authenticate('hard_http_employee', 'hard_http_employee')
        response = self.url_open('/zalo/chatbot/upload',
                                 data={'conversation_id': str(self.conv.id), 'csrf_token': self._csrf()},
                                 files=[('file', ('a.png', b'\x89PNG' + b'0' * 50, 'image/png'))])
        self.assertEqual(response.status_code, 403)

    def test_upload_requires_csrf_token(self):
        self.authenticate('admin', 'admin')
        response = self.url_open('/zalo/chatbot/upload',
                                 data={'conversation_id': str(self.conv.id)},
                                 files=[('file', ('a.png', b'\x89PNG' + b'0' * 50, 'image/png'))])
        self.assertEqual(response.status_code, 400)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestRoleGroupSync(TransactionCase):
    """Access rights follow the per-bot role: giving someone a role on a bot
    must also give them the matching Zalo group, or they see nothing."""

    def test_member_role_grants_group(self):
        bot = self.env['zalo.chatbot'].create({'name': 'Sync', 'type': 'personal', 'bot_token': '1:s'})
        user = _user(self.env, 'sync_agent')
        self.env['zalo.chatbot.member'].create({'chatbot_id': bot.id, 'user_id': user.id, 'role': 'agent'})
        self.assertIn(self.env.ref('zalo_chatbot.group_agent'), user.all_group_ids)

    def test_group_access_role_implies_group(self):
        bot = self.env['zalo.chatbot'].create({'name': 'Sync G', 'type': 'personal', 'bot_token': '1:g'})
        team = self.env['res.groups'].create({'name': 'Sync team'})
        user = _user(self.env, 'sync_team_member')
        user.group_ids = [(4, team.id)]
        self.env['zalo.chatbot.group.access'].create({'chatbot_id': bot.id, 'group_id': team.id, 'role': 'supervisor'})
        self.assertIn(self.env.ref('zalo_chatbot.group_supervisor'), user.all_group_ids)

    def test_bot_admin_role_is_not_global_admin(self):
        bot = self.env['zalo.chatbot'].create({'name': 'Sync A', 'type': 'personal', 'bot_token': '1:a'})
        user = _user(self.env, 'sync_bot_admin')
        self.env['zalo.chatbot.member'].create({'chatbot_id': bot.id, 'user_id': user.id, 'role': 'admin'})
        self.assertNotIn(self.env.ref('zalo_chatbot.group_admin'), user.all_group_ids)
        self.assertIn(self.env.ref('zalo_chatbot.group_supervisor'), user.all_group_ids)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestUpgradeDisarmsOldDemoBot(TransactionCase):
    """Databases installed with 1.x got a demo bot whose webhook secret is in
    the published source. The 2.0 migration must disarm it."""

    def _migrate(self):
        import importlib.util
        from odoo.tools.misc import file_path
        path = file_path('zalo_chatbot/migrations/2.0.0/post-migrate.py')
        spec = importlib.util.spec_from_file_location('zalo_post_migrate_200', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.migrate(self.env.cr, '19.0.1.1.1')

    def test_known_demo_secret_cleared_and_bot_archived(self):
        bot = self.env['zalo.chatbot'].create({
            'name': 'Demo CSKH Bot', 'type': 'personal', 'bot_token': 'DEMO_TOKEN_REPLACE_ME',
            'webhook_secret': 'demo-webhook-secret-12345678'})
        real = self.env['zalo.chatbot'].create({
            'name': 'Real bot', 'type': 'personal', 'bot_token': '42:real',
            'webhook_secret': 'a-real-secret-value'})
        self.env.flush_all()
        self._migrate()
        self.env.invalidate_all()
        self.assertFalse(bot.webhook_secret)
        self.assertFalse(bot.active)
        self.assertEqual(real.webhook_secret, 'a-real-secret-value')
        self.assertTrue(real.active)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestCustomerReplyEndsWaiting(_ZaloCase):
    """'waiting' means waiting for the customer: their reply must put the
    conversation back in front of the agent."""

    def _incoming(self, conv, mid):
        self.env['zalo.message'].create({'conversation_id': conv.id, 'direction': 'incoming',
                                         'message_type': 'text', 'text_content': 'again',
                                         'author_type': 'external', 'message_id': mid})

    def test_reply_to_assigned_conversation_goes_back_to_assigned(self):
        self.conv_a.state = 'waiting'
        self._incoming(self.conv_a, 'wait_1')
        self.assertEqual(self.conv_a.state, 'assigned')

    def test_reply_to_unassigned_conversation_goes_back_to_open(self):
        self.conv_b.state = 'waiting'
        self._incoming(self.conv_b, 'wait_2')
        self.assertEqual(self.conv_b.state, 'open')

    def test_reply_to_closed_conversation_stays_closed(self):
        self.conv_b.state = 'closed'
        self._incoming(self.conv_b, 'wait_3')
        self.assertEqual(self.conv_b.state, 'closed')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestThreadMessages(_ZaloCase):
    """The chat screen asked for zalo.message.attachment_ids, a field that did
    not exist: the screen showed 'Odoo Server Error' for every conversation."""

    def test_thread_lists_messages_with_attachment_links(self):
        img = self.env['ir.attachment'].with_user(self.agent).create({
            'name': 'size.png', 'raw': b'\x89PNG' + b'0' * 200, 'mimetype': 'image/png',
            'res_model': 'zalo.conversation', 'res_id': self.conv_a.id})
        fake = MagicMock()
        fake.send_photo_file.return_value = {'ok': True, 'result': {'message_id': 'thread_img'}}
        with patch.object(type(self.bot_a), '_get_zalo_api_service', return_value=fake):
            sent = self.conv_a.with_user(self.agent).action_send_text('Bảng size', attachment_ids=[img.id])
        self.assertEqual(sent.attachment_ids, img)
        messages = self.conv_a.with_user(self.agent).get_thread_messages()
        last = messages[-1]
        self.assertEqual(last['text_content'], 'Bảng size')
        self.assertEqual(last['attachment_ids'][0]['url'], f'/web/image/{img.id}')
        self.assertEqual(messages[0]['text_content'], 'hello A')

    def test_thread_denied_to_outsider(self):
        with self.assertRaises((AccessError)):
            self.conv_b.with_user(self.agent).get_thread_messages()

    def test_downloaded_photo_belongs_to_conversation(self):
        resp = MagicMock(status_code=200, content=b'\x89PNG' + b'0' * 300, headers={'Content-Type': 'image/png'})
        resp.iter_content.return_value = [resp.content]
        public_dns = [(2, 1, 6, '', ('203.162.4.190', 443))]
        with patch('requests.get', return_value=resp), patch('socket.getaddrinfo', return_value=public_dns):
            self.bot_a.process_incoming({'event_name': 'message.image.received', 'message': {
                'message_id': 'thread_in_img', 'photo_url': 'https://zdn.vn/p.png', 'from': {'id': 'hard_cust_a'}}})
        msg = self.env['zalo.message'].search([('message_id', '=', 'thread_in_img')])
        self.assertTrue(msg.attachment_ids)
        self.assertEqual(set(msg.attachment_ids.mapped('res_model')), {'zalo.conversation'})
