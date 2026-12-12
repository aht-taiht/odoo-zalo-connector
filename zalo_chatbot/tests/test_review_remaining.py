# -*- coding: utf-8 -*-
"""The rest of the review of 2.3.1."""
from datetime import timedelta
from unittest.mock import MagicMock, patch

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import HttpCase, tagged

from .test_security_hardening import _ZaloCase, _user

OK = {'ok': True, 'result': {'message_id': 'zmsg', 'date': 1}}


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestReviewRemaining(_ZaloCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.agent2 = _user(cls.env, 'rest_agent2', ['zalo_chatbot.group_agent'])
        cls.env['zalo.chatbot.member'].create({'chatbot_id': cls.bot_a.id, 'user_id': cls.agent2.id, 'role': 'agent'})
        cls.boss = _user(cls.env, 'rest_boss', ['zalo_chatbot.group_admin'])  # Zalo admin, member of no bot
        cls.conv_free = cls.env['zalo.conversation'].create({'chatbot_id': cls.bot_a.id, 'external_user_id': 'rest_free'})

    # --- the global Zalo admin is admin of every bot ---

    def test_global_zalo_admin_is_admin_of_every_bot(self):
        self.assertEqual(self.bot_a._get_user_role(self.boss), 'admin')
        self.assertEqual(self.bot_b._get_user_role(self.boss), 'admin')

    def test_global_zalo_admin_replies_from_discuss(self):
        api = MagicMock(**{'send_message.return_value': OK})
        channel = self.conv_a._mail_channel_id
        channel.sudo()._add_members(partners=self.boss.partner_id)  # Odoo 20: add_members(partner_ids=) is gone
        with patch.object(type(self.bot_a), '_get_zalo_api_service', return_value=api):
            channel.with_user(self.boss).message_post(body='Chào anh', message_type='comment')
        api.send_message.assert_called_once()

    # --- real-time snippets go to who handles the conversation ---

    def test_snippet_of_an_assigned_conversation_reaches_its_agent_and_the_leads(self):
        # Odoo 20: notifications go to users (partner channels are deprecated).
        users = self.bot_a._get_service()._notification_users(self.conv_a)
        self.assertIn(self.agent, users)
        self.assertIn(self.supervisor, users)
        self.assertNotIn(self.agent2, users)

    def test_snippet_of_an_unassigned_conversation_reaches_every_agent(self):
        users = self.bot_a._get_service()._notification_users(self.conv_free)
        self.assertIn(self.agent2, users)
        self.assertIn(self.agent, users)

    # --- the unassigned alert is sent once ---

    def test_unassigned_alert_is_sent_once(self):
        self.env.cr.execute("UPDATE zalo_conversation SET create_date = %s WHERE id = %s",
                            (fields.Datetime.now() - timedelta(hours=2), self.conv_free.id))
        self.conv_free.invalidate_recordset(['create_date'])
        Users = type(self.env['res.users'])
        with patch.object(Users, '_notify_channel', autospec=True) as notify:
            self.env['zalo.conversation']._cron_notify_stale_unassigned()
            first = sum(1 for c in notify.call_args_list if f"#{self.conv_free.id} " in str(c.args[1]))
            self.env['zalo.conversation']._cron_notify_stale_unassigned()
            total = sum(1 for c in notify.call_args_list if f"#{self.conv_free.id} " in str(c.args[1]))
        self.assertGreater(first, 0)
        self.assertEqual(total, first)

    # --- the audit log stays with each bot ---

    def test_supervisor_reads_only_their_bots_audit(self):
        Audit = self.env['zalo.chatbot.audit']
        own = Audit.create({'chatbot_id': self.bot_a.id, 'action': 'config_updated', 'actor_type': 'system'})
        other = Audit.create({'chatbot_id': self.bot_b.id, 'action': 'config_updated', 'actor_type': 'system'})
        seen = Audit.with_user(self.supervisor).search([('id', 'in', (own | other).ids)])
        self.assertEqual(seen, own)
        self.assertEqual(Audit.with_user(self.boss).search([('id', 'in', (own | other).ids)]), own | other)

    # --- small ones ---

    def test_channel_lookup_is_indexed(self):
        self.assertTrue(self.env['zalo.conversation']._fields['_mail_channel_id'].index)

    def test_bot_buttons_need_write_access_over_rpc(self):
        api = MagicMock(**{'set_webhook.return_value': OK, 'get_me.return_value': OK})
        self.bot_a.sudo().webhook_secret = 'secret-rest-1234'
        with patch.object(type(self.bot_a), '_get_zalo_api_service', return_value=api):
            with self.assertRaises(AccessError):
                self.bot_a.with_user(self.agent).action_register_webhook()
            with self.assertRaises(AccessError):
                self.bot_a.with_user(self.agent).action_test_connection()
        api.set_webhook.assert_not_called()
        api.get_me.assert_not_called()

    def test_claiming_joins_the_channel(self):
        self.conv_free.with_user(self.agent2).action_claim()
        self.assertEqual(self.conv_free.assigned_by, self.agent2)
        self.assertIn(self.agent2.partner_id, self.conv_free._mail_channel_id.sudo().channel_member_ids.partner_id)

    def test_first_response_time_is_recorded(self):
        Msg = self.env['zalo.message']
        asked = fields.Datetime.now() - timedelta(minutes=5)
        Msg.create({'conversation_id': self.conv_a.id, 'direction': 'incoming', 'message_type': 'text',
                    'text_content': 'Còn hàng không?', 'author_type': 'external', 'sent_at': asked})
        self.env.cr.execute("UPDATE zalo_message SET sent_at = %s WHERE conversation_id = %s AND direction = 'incoming'",
                            (asked, self.conv_a.id))
        self.env['zalo.message'].invalidate_model(['sent_at'])
        api = MagicMock(**{'send_message.return_value': OK})
        with patch.object(type(self.bot_a), '_get_zalo_api_service', return_value=api):
            self.conv_a.with_user(self.agent).action_send_text('Dạ còn ạ')
        self.assertTrue(self.conv_a.first_response_at)
        self.assertGreaterEqual(self.conv_a.first_response_time_seconds, 290)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestWebhookOddHeader(HttpCase):

    def test_non_ascii_secret_header_is_refused_not_crashed(self):
        bot = self.env['zalo.chatbot'].create({
            'name': 'Header bot', 'type': 'personal', 'bot_token': '777:H', 'webhook_secret': 'secret-header-1'})
        response = self.url_open(f'/zalo/chatbot/webhook/{bot.id}', data='{}',
                                 headers={'Content-Type': 'application/json', 'X-Bot-Api-Secret-Token': 'mật-khẩu'.encode('utf-8').decode('latin-1')})
        self.assertEqual(response.status_code, 403)
