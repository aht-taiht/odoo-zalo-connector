# -*- coding: utf-8 -*-
"""Tests cho inbox kanban view (ir.ui.view).

TDD Cycle 27: Thay thế OWL-only inbox bằng ir.ui.view kanban thực sự,
default_group_by='state', quick_create=False.

Spec: FRS §5.3
"""

from odoo.tests import TransactionCase, tagged


def _create_test_user(env, login, name):
    group_user = env.ref('base.group_user')
    return env['res.users'].create({
        'name': name,
        'login': login,
        'group_ids': [(4, group_user.id)],
    })


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestInboxKanbanView(TransactionCase):
    """Cycle 27: Test ir.ui.view kanban cho inbox."""

    def setUp(self):
        super().setUp()
        # Verify view inbox_kanban tồn tại
        self.view = self.env['ir.ui.view'].search([
            ('model', '=', 'zalo.conversation'),
            ('name', '=', 'zalo.conversation.kanban.inbox'),
        ], limit=1)
        self.assertTrue(
            self.view.exists(),
            "view_zalo_conversation_kanban_inbox phải tồn tại"
        )

    def test_inbox_kanban_view_type_is_kanban(self):
        """View phải có type='kanban'."""
        # Parse arch XML
        arch = self.view.arch
        self.assertIn('kanban', arch)

    def test_inbox_kanban_default_group_by_state(self):
        """FRS §5.3 yêu cầu default_group_by='state'."""
        arch = self.view.arch
        self.assertIn('default_group_by="state"', arch)

    def test_inbox_kanban_quick_create_false(self):
        """FRS §5.3 yêu cầu quick_create=False."""
        arch = self.view.arch
        self.assertIn('quick_create="false"', arch)

    def test_inbox_kanban_group_create_false(self):
        """FRS §5.3 yêu cầu group_create=False (không cho user tạo state mới)."""
        arch = self.view.arch
        self.assertIn('group_create="false"', arch)
