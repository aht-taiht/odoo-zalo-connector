# -*- coding: utf-8 -*-
"""Tests for zalo.message.detail model (Cycle 45d)."""
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloMessageDetail(TransactionCase):
    """zalo.message.detail stores Zalo-specific fields."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Detail Test',
            'type': 'personal',
            'bot_token': 'token_dt',
        })

    def test_create_detail_stores_zalo_fields(self):
        """Detail stores zalo_message_id, event_name, is_protected_content."""
        # Get a real mail.message to link
        # First create a conv so we have a partner_id
        partner = self.env['res.partner'].create({'name': 'Detail Test User'})
        channel = self.env['discuss.channel'].sudo().create({
            'name': 'Test Channel',
            'channel_type': 'chat',
        })
        mail_msg = channel.sudo().message_post(
            body='<p>Test</p>',
            message_type='comment',
            author_id=partner.id,
        )

        detail = self.env['zalo.message.detail'].create({
            'mail_message_id': mail_msg.id,
            'chatbot_id': self.chatbot.id,
            'zalo_message_id': 'zalo_msg_001',
            'event_name': 'message.text.received',
            'is_protected_content': False,
            'zalo_date': '1748000000000',
            'external_user_id': 'user_dt_001',
        })
        self.assertEqual(detail.zalo_message_id, 'zalo_msg_001')
        self.assertEqual(detail.event_name, 'message.text.received')
        self.assertFalse(detail.is_protected_content)
        self.assertEqual(detail.zalo_date, '1748000000000')
        self.assertEqual(detail.external_user_id, 'user_dt_001')

    def test_duplicate_zalo_message_id_raises(self):
        """UNIQUE constraint on (chatbot_id, zalo_message_id)."""
        partner = self.env['res.partner'].create({'name': 'Dup Test User'})
        channel = self.env['discuss.channel'].sudo().create({
            'name': 'Dup Channel',
            'channel_type': 'chat',
        })
        mail_msg1 = channel.sudo().message_post(body='<p>1</p>', author_id=partner.id)
        mail_msg2 = channel.sudo().message_post(body='<p>2</p>', author_id=partner.id)

        self.env['zalo.message.detail'].create({
            'mail_message_id': mail_msg1.id,
            'chatbot_id': self.chatbot.id,
            'zalo_message_id': 'zalo_msg_dup',
        })
        with self.assertRaises(Exception):
            self.env['zalo.message.detail'].create({
                'mail_message_id': mail_msg2.id,
                'chatbot_id': self.chatbot.id,
                'zalo_message_id': 'zalo_msg_dup',
            })
