# -*- coding: utf-8 -*-
"""Tests cho zalo.chatbot._get_user_role method.

TDD Cycle 11: Test service method resolve role từ member + group.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §6.3
- Member path: per-user direct access
- Group path: resolve qua group membership
- No access: return None
- Member takes precedence over Group
"""

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotGetUserRole(TransactionCase):
    """Cycle 11: Test _get_user_role method trên zalo.chatbot."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Role Test',
            'type': 'personal',
            'bot_token': 'token',
        })
        # Tạo 4 users cho 4 scenarios
        cls.user_admin = cls.env['res.users'].create({
            'name': 'Admin User',
            'login': 'test_role_admin',
        })
        cls.user_agent = cls.env['res.users'].create({
            'name': 'Agent User',
            'login': 'test_role_agent',
        })
        cls.user_no_access = cls.env['res.users'].create({
            'name': 'No Access User',
            'login': 'test_role_no_access',
        })
        cls.user_both = cls.env['res.users'].create({
            'name': 'Both Access User',
            'login': 'test_role_both',
        })
        cls.user_group_only = cls.env['res.users'].create({
            'name': 'Group Only User',
            'login': 'test_role_group_only',
        })

    # ===== Scenario 1: Member path =====

    def test_get_role_from_member_admin(self):
        """User có member record với role='admin' → trả về 'admin'."""
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.chatbot.id,
            'user_id': self.user_admin.id,
            'role': 'admin',
        })
        role = self.chatbot._get_user_role(self.user_admin)
        self.assertEqual(role, 'admin')

    def test_get_role_from_member_agent(self):
        """User có member record với role='agent' → trả về 'agent'."""
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.chatbot.id,
            'user_id': self.user_agent.id,
            'role': 'agent',
        })
        role = self.chatbot._get_user_role(self.user_agent)
        self.assertEqual(role, 'agent')

    # ===== Scenario 2: Group path =====

    def test_get_role_from_group_supervisor(self):
        """User thuộc group có access với role='supervisor' → trả về 'supervisor'."""
        group = self.env['res.groups'].create({
            'name': 'CSKH Supervisors',
        })
        # Thêm user vào group
        self.user_group_only.write({'groups_id': [(4, group.id)]})
        # Tạo group access
        self.env['zalo.chatbot.group.access'].create({
            'chatbot_id': self.chatbot.id,
            'group_id': group.id,
            'role': 'supervisor',
        })

        role = self.chatbot._get_user_role(self.user_group_only)
        self.assertEqual(role, 'supervisor')

    def test_get_role_from_group_readonly(self):
        """User thuộc group có access với role='readonly' → trả về 'readonly'."""
        group = self.env['res.groups'].create({
            'name': 'CSKH Readonly',
        })
        self.user_group_only.write({'groups_id': [(4, group.id)]})
        self.env['zalo.chatbot.group.access'].create({
            'chatbot_id': self.chatbot.id,
            'group_id': group.id,
            'role': 'readonly',
        })

        role = self.chatbot._get_user_role(self.user_group_only)
        self.assertEqual(role, 'readonly')

    # ===== Scenario 3: No access =====

    def test_get_role_no_access_returns_none(self):
        """User không có member/group access → trả về None."""
        role = self.chatbot._get_user_role(self.user_no_access)
        self.assertIsNone(role)

    def test_get_role_for_different_chatbot_returns_none(self):
        """User có access ở chatbot khác → trả về None cho chatbot này."""
        other_chatbot = self.env['zalo.chatbot'].create({
            'name': 'Other Bot',
            'type': 'personal',
            'bot_token': 'token2',
        })
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': other_chatbot.id,
            'user_id': self.user_admin.id,
            'role': 'admin',
        })

        role = self.chatbot._get_user_role(self.user_admin)
        self.assertIsNone(role)

    # ===== Scenario 4: Precedence (member thắng group) =====

    def test_member_takes_precedence_over_group(self):
        """Khi user có cả member và group, member thắng (admin > agent qua group)."""
        # Member: admin
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.chatbot.id,
            'user_id': self.user_both.id,
            'role': 'admin',
        })
        # Group access: agent
        group = self.env['res.groups'].create({
            'name': 'CSKH Agents',
        })
        self.user_both.write({'groups_id': [(4, group.id)]})
        self.env['zalo.chatbot.group.access'].create({
            'chatbot_id': self.chatbot.id,
            'group_id': group.id,
            'role': 'agent',
        })

        # Member wins → 'admin'
        role = self.chatbot._get_user_role(self.user_both)
        self.assertEqual(role, 'admin')

    # ===== Scenario 5: Inactive records =====

    def test_inactive_member_record_ignored(self):
        """Member record active=False phải bị ignore → fallback group path."""
        # Member bị deactivate
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.chatbot.id,
            'user_id': self.user_agent.id,
            'role': 'agent',
            'active': False,
        })
        # Group access vẫn còn
        group = self.env['res.groups'].create({
            'name': 'CSKH Active Group',
        })
        self.user_agent.write({'groups_id': [(4, group.id)]})
        self.env['zalo.chatbot.group.access'].create({
            'chatbot_id': self.chatbot.id,
            'group_id': group.id,
            'role': 'supervisor',
        })

        role = self.chatbot._get_user_role(self.user_agent)
        # Member bị ignore → fallback group → 'supervisor'
        self.assertEqual(role, 'supervisor')
