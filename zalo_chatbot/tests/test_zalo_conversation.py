# -*- coding: utf-8 -*-
"""Tests cho zalo.conversation model.

TDD Cycles 5-6:
- Cycle 5: Basic create (auto-set fields)
- Cycle 6: Unique constraint (chatbot_id, external_user_id)

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.4
"""

from odoo.tests import TransactionCase, tagged
from odoo.exceptions import ValidationError
from psycopg2 import IntegrityError


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationBasicCreate(TransactionCase):
    """Cycle 5: Test basic create của zalo.conversation."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Setup: cần 1 chatbot để conversation reference
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Test Bot for Conversations',
            'type': 'personal',
            'bot_token': '123:abc',
        })
        cls.Conversation = cls.env['zalo.conversation']

    def test_create_conversation_minimum_fields(self):
        """Tạo conversation với chatbot_id + external_user_id phải thành công."""
        conv = self.Conversation.create({
            'chatbot_id': self.chatbot.id,
            'external_user_id': '6ede9afa66b88fe6d6a9',
        })

        self.assertEqual(conv.chatbot_id, self.chatbot)
        self.assertEqual(conv.external_user_id, '6ede9afa66b88fe6d6a9')
        # Default state = 'open'
        self.assertEqual(conv.state, 'open')
        # Default unread_count = 0
        self.assertEqual(conv.unread_count, 0)
        # Default active = True
        self.assertTrue(conv.active)

    def test_create_conversation_with_optional_fields(self):
        """Tạo conversation với name, phone, partner_id cũng OK."""
        partner = self.env['res.partner'].create({'name': 'Test Partner'})

        conv = self.Conversation.create({
            'chatbot_id': self.chatbot.id,
            'external_user_id': 'user_abc_123',
            'name': 'Cuộc hội thoại với Nguyễn Văn A',
            'external_user_name': 'Nguyễn Văn A',
            'external_user_phone': '0912345678',
            'partner_id': partner.id,
            'customer_priority': 'high',
        })

        self.assertEqual(conv.partner_id, partner)
        self.assertEqual(conv.customer_priority, 'high')
        self.assertEqual(conv.external_user_name, 'Nguyễn Văn A')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationUniqueConstraint(TransactionCase):
    """Cycle 6: Test unique constraint (chatbot_id, external_user_id)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Unique Test',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.Conversation = cls.env['zalo.conversation']

    def test_duplicate_external_user_same_chatbot_raises(self):
        """2 conversation cùng (chatbot_id, external_user_id) phải raise IntegrityError."""
        self.Conversation.create({
            'chatbot_id': self.chatbot.id,
            'external_user_id': 'duplicate_user',
        })

        with self.assertRaises(IntegrityError):
            self.Conversation.create({
                'chatbot_id': self.chatbot.id,
                'external_user_id': 'duplicate_user',  # trùng
            })
            # Flush để trigger constraint ngay
            self.env.cr.flush()

    def test_same_external_user_different_chatbot_ok(self):
        """Cùng external_user_id nhưng KHÁC chatbot_id phải OK (multi-bot)."""
        chatbot2 = self.env['zalo.chatbot'].create({
            'name': 'Bot #2',
            'type': 'personal',
            'bot_token': 'token2',
        })

        conv1 = self.Conversation.create({
            'chatbot_id': self.chatbot.id,
            'external_user_id': 'same_user_diff_bot',
        })
        conv2 = self.Conversation.create({
            'chatbot_id': chatbot2.id,
            'external_user_id': 'same_user_diff_bot',
        })

        self.assertNotEqual(conv1.chatbot_id, conv2.chatbot_id)
        self.assertEqual(conv1.external_user_id, conv2.external_user_id)
