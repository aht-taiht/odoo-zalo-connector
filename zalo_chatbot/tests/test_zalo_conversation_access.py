# -*- coding: utf-8 -*-
"""Tests cho zalo.conversation._check_access (permission check).

TDD Cycle 12: Test permission logic cho conversation.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §6.1, §6.3

Permission matrix:
- admin / supervisor: tất cả operations
- agent: read+write conv của mình, read unassigned
- readonly: chỉ read conv của mình
- no access: từ chối tất cả
"""

from odoo.tests import TransactionCase, tagged
from odoo.exceptions import AccessDenied


def _create_test_user(env, login, name):
    """Helper: tạo user có base.group_user (Internal User).

    Odoo 19 không tự động add user mới vào group_user.
    Phải thêm manually để user có thể access models.
    """
    group_user = env.ref('base.group_user')
    return env['res.users'].create({
        'name': name,
        'login': login,
        'group_ids': [(4, group_user.id)],
    })


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationAccessAdmin(TransactionCase):
    """Cycle 12a: Admin có full quyền trên chatbot."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Admin Access',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.admin = _create_test_user(cls.env, 'access_test_admin', 'Admin User')
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.admin.id,
            'role': 'admin',
        })
        cls.conversation = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_for_admin',
        })

    def test_admin_can_read(self):
        """Admin có thể read conversation."""
        self.conversation.with_user(self.admin)._check_user_access('read')

    def test_admin_can_write(self):
        """Admin có thể write conversation."""
        self.conversation.with_user(self.admin)._check_user_access('write')

    def test_admin_can_assign(self):
        """Admin có thể assign conversation."""
        self.conversation.with_user(self.admin)._check_user_access('assign')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationAccessAgent(TransactionCase):
    """Cycle 12b: Agent chỉ thấy conv của mình."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Agent Access',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.agent_a = _create_test_user(cls.env, 'access_test_agent_a', 'Agent A')
        cls.agent_b = _create_test_user(cls.env, 'access_test_agent_b', 'Agent B')
        for u in (cls.agent_a, cls.agent_b):
            cls.env['zalo.chatbot.member'].create({
                'chatbot_id': cls.chatbot.id,
                'user_id': u.id,
                'role': 'agent',
            })

        cls.assigned_conv = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_assigned_a',
            'assigned_agent_id': cls.agent_a.id,
        })
        cls.other_conv = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_assigned_b',
            'assigned_agent_id': cls.agent_b.id,
        })
        cls.unassigned_conv = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_unassigned',
        })

    def test_agent_can_read_own_conv(self):
        """Agent A có thể read conv assigned cho mình."""
        self.assigned_conv.with_user(self.agent_a)._check_user_access('read')

    def test_agent_can_write_own_conv(self):
        """Agent A có thể write conv assigned cho mình."""
        self.assigned_conv.with_user(self.agent_a)._check_user_access('write')

    def test_agent_cannot_read_other_agent_conv(self):
        """Agent A KHÔNG thể read conv assigned cho Agent B."""
        with self.assertRaises(AccessDenied):
            self.other_conv.with_user(self.agent_a)._check_user_access('read')

    def test_agent_cannot_write_other_agent_conv(self):
        """Agent A KHÔNG thể write conv assigned cho Agent B."""
        with self.assertRaises(AccessDenied):
            self.other_conv.with_user(self.agent_a)._check_user_access('write')

    def test_agent_can_read_unassigned_conv(self):
        """Agent có thể read conv chưa assign (để tự claim)."""
        self.unassigned_conv.with_user(self.agent_a)._check_user_access('read')

    def test_agent_cannot_assign(self):
        """Agent KHÔNG có quyền assign conversation (chỉ supervisor/admin)."""
        with self.assertRaises(AccessDenied):
            self.unassigned_conv.with_user(self.agent_a)._check_user_access('assign')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationAccessReadonly(TransactionCase):
    """Cycle 12c: Readonly chỉ được đọc."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Readonly Access',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.readonly_user = _create_test_user(cls.env, 'access_test_readonly', 'Readonly User')
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.readonly_user.id,
            'role': 'readonly',
        })
        cls.own_conv = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_for_readonly',
            'assigned_agent_id': cls.readonly_user.id,
        })

    def test_readonly_can_read_own_conv(self):
        """Readonly có thể read conv assigned cho mình."""
        self.own_conv.with_user(self.readonly_user)._check_user_access('read')

    def test_readonly_cannot_write(self):
        """Readonly KHÔNG thể write."""
        with self.assertRaises(AccessDenied):
            self.own_conv.with_user(self.readonly_user)._check_user_access('write')

    def test_readonly_cannot_assign(self):
        """Readonly KHÔNG thể assign."""
        with self.assertRaises(AccessDenied):
            self.own_conv.with_user(self.readonly_user)._check_user_access('assign')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationAccessNoAccess(TransactionCase):
    """Cycle 12d: User không có role → từ chối tất cả."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for No Access',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.outsider = _create_test_user(cls.env, 'access_test_outsider', 'Outsider User')
        cls.conversation = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_for_outsider',
        })

    def test_outsider_cannot_read(self):
        """User không có role KHÔNG thể read."""
        with self.assertRaises(AccessDenied):
            self.conversation.with_user(self.outsider)._check_user_access('read')

    def test_outsider_cannot_write(self):
        """User không có role KHÔNG thể write."""
        with self.assertRaises(AccessDenied):
            self.conversation.with_user(self.outsider)._check_user_access('write')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationAccessSupervisor(TransactionCase):
    """Cycle 12e: Supervisor giống Admin về quyền."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Supervisor',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.supervisor = _create_test_user(cls.env, 'access_test_supervisor', 'Supervisor')
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.supervisor.id,
            'role': 'supervisor',
        })
        cls.other_agent = _create_test_user(cls.env, 'access_test_other_agent', 'Other Agent')
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.other_agent.id,
            'role': 'agent',
        })
        cls.other_conv = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_for_supervisor',
            'assigned_agent_id': cls.other_agent.id,
        })

    def test_supervisor_can_read_other_agent_conv(self):
        """Supervisor có thể read conv của agent khác (oversee)."""
        self.other_conv.with_user(self.supervisor)._check_user_access('read')

    def test_supervisor_can_write_other_agent_conv(self):
        """Supervisor có thể write conv của agent khác."""
        self.other_conv.with_user(self.supervisor)._check_user_access('write')

    def test_supervisor_can_assign(self):
        """Supervisor có thể assign conv."""
        self.other_conv.with_user(self.supervisor)._check_user_access('assign')
