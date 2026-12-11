# -*- coding: utf-8 -*-
"""Two holes found by the review of 2.3.1.

- ``process_incoming`` runs as superuser and could be called over RPC by any
  logged-in user: a fake "customer" message without the webhook's secret.
- The daily cron archives conversations closed for a week; when that customer
  wrote again, the conversation was not found, creating a new one broke the
  unique constraint and every message from them was lost.
"""
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.service.model import get_public_method
from odoo.tests import tagged

from .test_security_hardening import _ZaloCase


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestReviewCriticals(_ZaloCase):

    def _webhook(self, message_id, text='Em quay lại'):
        return {'event_name': 'message.text.received', 'message': {
            'message_id': message_id, 'text': text, 'date': 1796906541892,
            'chat': {'chat_type': 'PRIVATE', 'id': 'back_cust'},
            'from': {'id': 'back_cust', 'display_name': 'Khách cũ'}}}

    def test_webhook_processing_cannot_be_called_remotely(self):
        with self.assertRaises(AccessError):
            get_public_method(self.env['zalo.chatbot'], 'process_incoming')

    def test_returning_customer_reopens_their_archived_conversation(self):
        self.bot_a.process_incoming(self._webhook('back_0001', 'Lần đầu'))
        Conv = self.env['zalo.conversation'].with_context(active_test=False)
        conv = Conv.search([('chatbot_id', '=', self.bot_a.id), ('external_user_id', '=', 'back_cust')])
        conv.sudo().write({'state': 'closed', 'closed_at': fields.Datetime.now() - timedelta(days=30)})
        self.env['zalo.conversation']._cron_archive_old()
        self.assertFalse(conv.active)

        self.bot_a.process_incoming(self._webhook('back_0002'))

        self.assertEqual(Conv.search_count([('chatbot_id', '=', self.bot_a.id), ('external_user_id', '=', 'back_cust')]), 1)
        self.assertTrue(conv.active)
        self.assertEqual(conv.state, 'open')
        texts = self.env['zalo.message'].search([('conversation_id', '=', conv.id)]).mapped('text_content')
        self.assertIn('Em quay lại', texts)
