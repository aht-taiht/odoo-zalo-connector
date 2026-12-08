# -*- coding: utf-8 -*-
"""Tests cho zalo.message model.

TDD Cycle 7: Test basic create, state, direction, idempotency.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.5
"""

from odoo.tests import TransactionCase, tagged
from odoo.exceptions import ValidationError


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloMessageBasicCreate(TransactionCase):
    """Cycle 7: Test basic create của zalo.message."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Messages',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.conversation = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_for_messages',
        })
        cls.Message = cls.env['zalo.message']

    def test_create_incoming_text_message(self):
        """Tạo incoming text message phải thành công."""
        msg = self.Message.create({
            'conversation_id': self.conversation.id,
            'direction': 'incoming',
            'message_type': 'text',
            'text_content': 'Xin chào shop',
            'author_type': 'external',
            'external_user_id': 'user_for_messages',
        })

        self.assertEqual(msg.direction, 'incoming')
        self.assertEqual(msg.message_type, 'text')
        self.assertEqual(msg.text_content, 'Xin chào shop')
        # Default state cho incoming = 'pending' (chưa process handler)
        self.assertEqual(msg.state, 'pending')

    def test_create_outgoing_text_message(self):
        """Tạo outgoing text message với agent_id."""
        agent = self.env['res.users'].create({
            'name': 'Test Agent',
            'login': 'test_agent_1',
        })

        msg = self.Message.create({
            'conversation_id': self.conversation.id,
            'direction': 'outgoing',
            'message_type': 'text',
            'text_content': 'Chào bạn, shop hỗ trợ nhé',
            'author_type': 'agent',
            'agent_id': agent.id,
        })

        self.assertEqual(msg.direction, 'outgoing')
        self.assertEqual(msg.author_type, 'agent')
        self.assertEqual(msg.agent_id, agent)
        self.assertEqual(msg.state, 'pending')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloMessageDirection(TransactionCase):
    """Test direction field constraints (incoming vs outgoing)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Direction',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.conversation = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_direction',
        })
        cls.Message = cls.env['zalo.message']

    def test_incoming_message_increments_unread(self):
        """Incoming message phải tăng conversation.unread_count."""
        initial_unread = self.conversation.unread_count
        self.assertEqual(initial_unread, 0)

        self.Message.create({
            'conversation_id': self.conversation.id,
            'direction': 'incoming',
            'message_type': 'text',
            'text_content': 'Test',
            'author_type': 'external',
            'external_user_id': 'user_direction',
        })

        # Re-read conversation (cached value may be stale)
        self.conversation.invalidate_recordset()
        self.assertEqual(self.conversation.unread_count, 1)

    def test_message_state_values(self):
        """State field chỉ chấp nhận 1 trong 4 giá trị: pending/sent/failed/skipped."""
        valid_states = ['pending', 'sent', 'failed', 'skipped']
        for state in valid_states:
            msg = self.Message.create({
                'conversation_id': self.conversation.id,
                'direction': 'incoming',
                'message_type': 'text',
                'text_content': f'Test state={state}',
                'author_type': 'external',
                'external_user_id': 'user_direction',
                'state': state,
            })
            self.assertEqual(msg.state, state)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloMessageIdempotency(TransactionCase):
    """Test message_id UNIQUE constraint (idempotency webhook)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Idempotency',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.conversation = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_idempotency',
        })
        cls.Message = cls.env['zalo.message']

    def test_duplicate_message_id_raises(self):
        """2 message cùng (conversation_id, message_id) phải raise IntegrityError."""
        from psycopg2 import IntegrityError as PgIntegrityError

        self.Message.create({
            'conversation_id': self.conversation.id,
            'direction': 'incoming',
            'message_type': 'text',
            'text_content': 'First',
            'author_type': 'external',
            'external_user_id': 'user_idempotency',
            'message_id': 'zalo_msg_dup_001',
        })

        with self.assertRaises(PgIntegrityError):
            self.Message.create({
                'conversation_id': self.conversation.id,
                'direction': 'incoming',
                'message_type': 'text',
                'text_content': 'Duplicate',
                'author_type': 'external',
                'external_user_id': 'user_idempotency',
                'message_id': 'zalo_msg_dup_001',  # trùng
            })
            self.env.cr.flush()
