# -*- coding: utf-8 -*-
"""Tests cho zalo.chatbot.audit (audit log).

TDD Cycle 10: Test audit log mọi action trong chatbot.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.6
"""

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotAuditBasic(TransactionCase):
    """Cycle 10a: Test basic create của zalo.chatbot.audit."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Audit',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.conversation = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_for_audit',
        })
        cls.actor = cls.env['res.users'].create({
            'name': 'Audit Actor',
            'login': 'audit_actor_1',
        })
        cls.Audit = cls.env['zalo.chatbot.audit']

    def test_create_audit_minimum_fields(self):
        """Tạo audit log với chatbot_id + action + actor phải thành công."""
        log = self.Audit.create({
            'chatbot_id': self.chatbot.id,
            'action': 'message_sent',
            'actor_id': self.actor.id,
            'actor_type': 'user',
        })

        self.assertEqual(log.action, 'message_sent')
        self.assertEqual(log.actor_id, self.actor)
        self.assertEqual(log.chatbot_id, self.chatbot)
        # created_at phải auto-fill
        self.assertTrue(log.created_at)

    def test_audit_with_conversation(self):
        """Audit log có thể liên kết conversation."""
        log = self.Audit.create({
            'chatbot_id': self.chatbot.id,
            'conversation_id': self.conversation.id,
            'action': 'conversation_closed',
            'actor_id': self.actor.id,
            'actor_type': 'user',
            'details': '{"reason": "resolved"}',
        })

        self.assertEqual(log.conversation_id, self.conversation)
        self.assertEqual(log.action, 'conversation_closed')
        self.assertIn('resolved', log.details)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotAuditActionValues(TransactionCase):
    """Cycle 10b: Test các action values hợp lệ."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Action Values',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.actor = cls.env['res.users'].create({
            'name': 'Action Test User',
            'login': 'action_test_user',
        })
        cls.Audit = cls.env['zalo.chatbot.audit']

    def test_all_action_values_accepted(self):
        """Tất cả action values trong spec phải được accept."""
        valid_actions = [
            'config_created',
            'config_updated',
            'webhook_registered',
            'message_received',
            'message_sent',
            'message_failed',
            'conversation_assigned',
            'conversation_claimed',
            'conversation_closed',
            'conversation_reopened',
            'permission_changed',
            'login_success',
            'login_failed',
        ]
        for action in valid_actions:
            log = self.Audit.create({
                'chatbot_id': self.chatbot.id,
                'action': action,
                'actor_id': self.actor.id,
                'actor_type': 'user',
            })
            self.assertEqual(log.action, action)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotAuditSystemActor(TransactionCase):
    """Cycle 10c: Audit log cho system actions (auto-assign, cron)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for System Audit',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.Audit = cls.env['zalo.chatbot.audit']

    def test_audit_with_system_actor(self):
        """Audit log cho system action (auto-assign, cron) phải work."""
        log = self.Audit.create({
            'chatbot_id': self.chatbot.id,
            'action': 'conversation_assigned',
            'actor_id': False,  # system không có user
            'actor_type': 'system',
            'details': '{"mode": "round_robin", "agent_id": 42}',
        })

        self.assertEqual(log.actor_type, 'system')
        self.assertFalse(log.actor_id)
        self.assertIn('round_robin', log.details)

    def test_audit_with_webhook_actor(self):
        """Audit log cho webhook action phải work."""
        log = self.Audit.create({
            'chatbot_id': self.chatbot.id,
            'action': 'message_received',
            'actor_id': False,
            'actor_type': 'webhook',
            'ip_address': '1.2.3.4',
        })

        self.assertEqual(log.actor_type, 'webhook')
        self.assertEqual(log.ip_address, '1.2.3.4')
