# -*- coding: utf-8 -*-
"""Tests cho zalo.chatbot.member (per-user access) và zalo.chatbot.group.access.

TDD Cycle 8: Test member creation + role validation + unique constraint.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.2, §2.3
"""

from odoo.tests import TransactionCase, tagged
from odoo.exceptions import ValidationError
from psycopg2 import IntegrityError


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotMemberBasic(TransactionCase):
    """Cycle 8a: Test basic create của zalo.chatbot.member."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Members',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.user_agent = cls.env['res.users'].create({
            'name': 'Agent User',
            'login': 'agent_test_1',
        })
        cls.user_supervisor = cls.env['res.users'].create({
            'name': 'Supervisor User',
            'login': 'super_test_1',
        })
        cls.Member = cls.env['zalo.chatbot.member']

    def test_create_member_with_agent_role(self):
        """Tạo member với role='agent' phải thành công."""
        member = self.Member.create({
            'chatbot_id': self.chatbot.id,
            'user_id': self.user_agent.id,
            'role': 'agent',
        })

        self.assertEqual(member.role, 'agent')
        self.assertEqual(member.user_id, self.user_agent)
        self.assertTrue(member.active)

    def test_member_role_values(self):
        """Role chỉ chấp nhận 1 trong 4 giá trị."""
        valid_roles = ['admin', 'supervisor', 'agent', 'readonly']
        for role in valid_roles:
            user = self.env['res.users'].create({
                'name': f'User {role}',
                'login': f'user_{role}_test',
            })
            member = self.Member.create({
                'chatbot_id': self.chatbot.id,
                'user_id': user.id,
                'role': role,
            })
            self.assertEqual(member.role, role)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotMemberUnique(TransactionCase):
    """Cycle 8b: Test unique constraint (chatbot_id, user_id)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Member Unique',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.user = cls.env['res.users'].create({
            'name': 'Duplicate User',
            'login': 'dup_user_test',
        })
        cls.Member = cls.env['zalo.chatbot.member']

    def test_duplicate_user_same_chatbot_raises(self):
        """2 member cùng (chatbot_id, user_id) phải raise IntegrityError."""
        self.Member.create({
            'chatbot_id': self.chatbot.id,
            'user_id': self.user.id,
            'role': 'agent',
        })

        with self.assertRaises(IntegrityError):
            self.Member.create({
                'chatbot_id': self.chatbot.id,
                'user_id': self.user.id,  # trùng
                'role': 'supervisor',
            })
            self.env.cr.flush()

    def test_same_user_different_chatbot_ok(self):
        """Cùng user nhưng khác chatbot phải OK."""
        chatbot2 = self.env['zalo.chatbot'].create({
            'name': 'Bot #2',
            'type': 'personal',
            'bot_token': 'token2',
        })

        m1 = self.Member.create({
            'chatbot_id': self.chatbot.id,
            'user_id': self.user.id,
            'role': 'agent',
        })
        m2 = self.Member.create({
            'chatbot_id': chatbot2.id,
            'user_id': self.user.id,
            'role': 'supervisor',
        })

        self.assertNotEqual(m1.chatbot_id, m2.chatbot_id)
        # User có thể có role khác nhau ở 2 bot khác nhau
        self.assertEqual(m1.role, 'agent')
        self.assertEqual(m2.role, 'supervisor')
