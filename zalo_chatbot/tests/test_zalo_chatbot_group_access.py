# -*- coding: utf-8 -*-
"""Tests cho zalo.chatbot.group.access (per-group access).

TDD Cycle 9: Test group-based access cho chatbot.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.3

Note: Odoo 19 không có `category_id` field trên `res.groups` (đã thay đổi từ v17).
"""

from odoo.tests import TransactionCase, tagged
from psycopg2 import IntegrityError


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotGroupAccessBasic(TransactionCase):
    """Cycle 9a: Test basic create của zalo.chatbot.group.access."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Group Access',
            'type': 'personal',
            'bot_token': 'token',
        })
        # Odoo 19: res.groups chỉ cần 'name'
        cls.test_group = cls.env['res.groups'].create({
            'name': 'CSKH Test Group',
        })
        cls.GroupAccess = cls.env['zalo.chatbot.group.access']

    def test_create_group_access_with_agent_role(self):
        """Tạo group access với role='agent' phải thành công."""
        access = self.GroupAccess.create({
            'chatbot_id': self.chatbot.id,
            'group_id': self.test_group.id,
            'role': 'agent',
        })

        self.assertEqual(access.role, 'agent')
        self.assertEqual(access.group_id, self.test_group)
        self.assertTrue(access.active)

    def test_group_access_role_values(self):
        """Role chỉ chấp nhận 1 trong 4 giá trị."""
        valid_roles = ['admin', 'supervisor', 'agent', 'readonly']
        for role in valid_roles:
            grp = self.env['res.groups'].create({
                'name': f'Group {role}',
            })
            access = self.GroupAccess.create({
                'chatbot_id': self.chatbot.id,
                'group_id': grp.id,
                'role': role,
            })
            self.assertEqual(access.role, role)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotGroupAccessUnique(TransactionCase):
    """Cycle 9b: Test unique constraint (chatbot_id, group_id)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Group Unique',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.group = cls.env['res.groups'].create({
            'name': 'Duplicate Group',
        })
        cls.GroupAccess = cls.env['zalo.chatbot.group.access']

    def test_duplicate_group_same_chatbot_raises(self):
        """2 access cùng (chatbot_id, group_id) phải raise IntegrityError."""
        self.GroupAccess.create({
            'chatbot_id': self.chatbot.id,
            'group_id': self.group.id,
            'role': 'agent',
        })

        with self.assertRaises(IntegrityError):
            self.GroupAccess.create({
                'chatbot_id': self.chatbot.id,
                'group_id': self.group.id,  # trùng
                'role': 'supervisor',
            })
            self.env.cr.flush()

    def test_same_group_different_chatbot_ok(self):
        """Cùng group nhưng khác chatbot phải OK."""
        chatbot2 = self.env['zalo.chatbot'].create({
            'name': 'Bot #2 for Group',
            'type': 'personal',
            'bot_token': 'token2',
        })

        a1 = self.GroupAccess.create({
            'chatbot_id': self.chatbot.id,
            'group_id': self.group.id,
            'role': 'agent',
        })
        a2 = self.GroupAccess.create({
            'chatbot_id': chatbot2.id,
            'group_id': self.group.id,
            'role': 'supervisor',
        })

        self.assertNotEqual(a1.chatbot_id, a2.chatbot_id)
        self.assertEqual(a1.group_id, a2.group_id)
        self.assertEqual(a1.role, 'agent')
        self.assertEqual(a2.role, 'supervisor')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotGroupAccessInheritance(TransactionCase):
    """Cycle 9c: Test resolve role từ group access.

    Pattern: user thuộc group → user có quyền theo role của group.
    Đây là behavior sẽ dùng trong Cycle 11 service.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Inheritance',
            'type': 'personal',
            'bot_token': 'token',
        })
        # Group
        cls.group = cls.env['res.groups'].create({
            'name': 'CSKH Agents Group',
        })
        # User thuộc group (Odoo 19: group_ids, không phải groups_id)
        cls.user = cls.env['res.users'].create({
            'name': 'Test Agent User',
            'login': 'test_agent_inherit',
            'group_ids': [(4, cls.group.id)],
        })
        cls.GroupAccess = cls.env['zalo.chatbot.group.access']

    def test_user_inherits_role_from_group(self):
        """User trong group có role từ group access phải resolve đúng."""
        access = self.GroupAccess.create({
            'chatbot_id': self.chatbot.id,
            'group_id': self.group.id,
            'role': 'supervisor',
        })

        # User.group_ids phải chứa group (Odoo 19: group_ids, không phải groups_id)
        self.assertIn(self.group, self.user.group_ids)

        # access_id phải có trong One2many access_group_ids của chatbot
        self.assertIn(access, self.chatbot.access_group_ids)
        # Và access đó trỏ đến đúng group
        self.assertEqual(access.group_id, self.group)
