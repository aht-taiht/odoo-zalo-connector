# -*- coding: utf-8 -*-
"""Sending, when things go wrong (review of 2.3.1).

- A send Zalo refused still moved the conversation to "waiting for the
  customer" with no unread message: in the inbox it looked answered.
- Odoo replays a request that hits a concurrent update (an incoming message
  committed meanwhile): when that happened after Zalo had the reply, the
  customer got it several times. The rows are now locked before calling Zalo.
- Discuss replies on several lines reached the customer glued on one line.
- A Discuss reply over 2000 characters was cut without a word.
- Pictures sent before 2.4.0 kept a public access token on their attachment.
"""
import importlib.util
import os
from unittest.mock import MagicMock, patch

from markupsafe import Markup

from odoo.tests import tagged

from .test_security_hardening import _ZaloCase

OK = {'ok': True, 'result': {'message_id': 'zmsg', 'date': 1}}


def _load_migration(version):
    path = os.path.join(os.path.dirname(__file__), '..', 'migrations', version, 'post-migrate.py')
    spec = importlib.util.spec_from_file_location(f'zalo_migrate_{version}', os.path.normpath(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.migrate


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestOutboundRobustness(_ZaloCase):

    def _send_as_agent(self, api, text='Dạ em gửi giá'):
        with patch.object(type(self.bot_a), '_get_zalo_api_service', return_value=api):
            return self.conv_a.with_user(self.agent).action_send_text(text)

    def _post_in_discuss(self, api, body):
        channel = self.conv_a._mail_channel_id
        channel.sudo()._add_members(partners=self.agent.partner_id)  # Odoo 20: add_members(partner_ids=) is gone
        with patch.object(type(self.bot_a), '_get_zalo_api_service', return_value=api):
            channel.with_user(self.agent).message_post(body=body, message_type='comment')
        return channel

    def test_refused_reply_leaves_the_conversation_waiting_for_the_agent(self):
        self.conv_a.sudo().write({'state': 'assigned', 'unread_count': 2})
        api = MagicMock(**{'send_message.return_value': {'ok': False, 'error_code': 500, 'description': 'x'}})
        self._send_as_agent(api)
        self.assertEqual(self.conv_a.state, 'assigned')
        self.assertEqual(self.conv_a.unread_count, 2)

    def test_sent_reply_waits_for_the_customer(self):
        self.conv_a.sudo().write({'state': 'assigned', 'unread_count': 2})
        self._send_as_agent(MagicMock(**{'send_message.return_value': OK}))
        self.assertEqual(self.conv_a.state, 'waiting')
        self.assertEqual(self.conv_a.unread_count, 0)

    def test_rows_are_locked_before_zalo_is_called(self):
        executed = []
        cursor = self.env.cr
        real_execute = cursor.execute

        def spy(query, params=None, log_exceptions=True):
            executed.append(str(query))
            return real_execute(query, params, log_exceptions)

        def send_message(**kwargs):
            locks = [q for q in executed if 'FOR NO KEY UPDATE' in q]
            self.assertTrue(any('zalo_conversation' in q for q in locks), "conversation not locked before sending")
            self.assertTrue(any('discuss_channel' in q for q in locks), "channel not locked before sending")
            return OK

        api = MagicMock()
        api.send_message.side_effect = send_message
        with patch.object(type(cursor), 'execute', side_effect=spy, autospec=False):
            self._send_as_agent(api)
        api.send_message.assert_called_once()

    def test_discuss_reply_keeps_its_lines(self):
        api = MagicMock(**{'send_message.return_value': OK})
        self._post_in_discuss(api, Markup('<p>Giá 500.000<br>2 cái</p>'))
        self.assertEqual(api.send_message.call_args.kwargs['text'], 'Giá 500.000\n2 cái')

    def test_discuss_reply_over_2000_characters_is_not_cut(self):
        api = MagicMock(**{'send_message.return_value': OK})
        channel = self._post_in_discuss(api, 'a' * 2100)
        api.send_message.assert_not_called()
        self.assertIn('2000', str(channel.message_ids.sorted('id')[-1].body))

    def test_old_public_tokens_are_withdrawn(self):
        att = self.env['ir.attachment'].create({
            'name': 'cu.jpg', 'raw': b'\xff\xd8\xff' + b'1' * 50, 'mimetype': 'image/jpeg',
            'res_model': 'zalo.conversation', 'res_id': self.conv_a.id})
        token = att.generate_access_token()[0]
        msg = self.env['zalo.message'].create({
            'conversation_id': self.conv_a.id, 'direction': 'outgoing', 'message_type': 'photo',
            'author_type': 'agent', 'state': 'sent',
            'photo_url': f'https://erp.example.com/web/image/{att.id}?access_token={token}'})
        other = self.env['ir.attachment'].create({'name': 'khac.pdf', 'raw': b'%PDF', 'res_model': 'res.partner'})
        other_token = other.generate_access_token()[0]

        self.env.flush_all()  # a migration runs on what the database holds
        _load_migration('2.4.0')(self.env.cr, '19.0.2.3.1')
        self.env.invalidate_all()

        self.assertFalse(att.access_token)
        self.assertEqual(msg.photo_url, f'https://erp.example.com/web/image/{att.id}')
        self.assertEqual(other.access_token, other_token)
