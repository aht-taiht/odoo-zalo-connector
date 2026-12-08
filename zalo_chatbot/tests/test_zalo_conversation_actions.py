# -*- coding: utf-8 -*-
"""Tests cho conversation action methods.

TDD Cycle 13: Test business actions: action_assign, action_close, action_reopen.

Pattern:
- action_X() phải check permission trước
- Sau đó mutate state
- Ghi audit log
"""

from odoo.tests import TransactionCase, tagged
from odoo.exceptions import AccessDenied


def _create_test_user(env, login, name):
    """Helper: tạo user có base.group_user."""
    group_user = env.ref('base.group_user')
    return env['res.users'].create({
        'name': name,
        'login': login,
        'group_ids': [(4, group_user.id)],
    })


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationActionAssign(TransactionCase):
    """Cycle 13a: Test action_assign."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Action Assign',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.supervisor = _create_test_user(cls.env, 'action_super', 'Supervisor')
        cls.agent = _create_test_user(cls.env, 'action_agent', 'Agent')
        cls.agent_other = _create_test_user(cls.env, 'action_agent_other', 'Agent Other')

        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.supervisor.id,
            'role': 'supervisor',
        })
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.agent.id,
            'role': 'agent',
        })
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.agent_other.id,
            'role': 'agent',
        })

        cls.conversation = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_for_action',
        })

    def test_assign_sets_agent_and_state(self):
        """action_assign phải set assigned_agent_id, state='assigned', timestamps."""
        self.conversation.with_user(self.supervisor).action_assign(self.agent)

        self.conversation.invalidate_recordset()
        self.assertEqual(self.conversation.assigned_agent_id, self.agent)
        self.assertEqual(self.conversation.state, 'assigned')
        self.assertTrue(self.conversation.assigned_at)
        self.assertEqual(self.conversation.assigned_by, self.supervisor)

    def test_assign_writes_audit_log(self):
        """action_assign phải tạo audit log entry."""
        self.conversation.with_user(self.supervisor).action_assign(self.agent)

        audit = self.env['zalo.chatbot.audit'].search([
            ('conversation_id', '=', self.conversation.id),
            ('action', '=', 'conversation_assigned'),
        ])
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit.actor_id, self.supervisor)
        self.assertEqual(audit.actor_type, 'user')

    def test_agent_cannot_assign(self):
        """Agent KHÔNG thể assign conversation."""
        with self.assertRaises(AccessDenied):
            self.conversation.with_user(self.agent).action_assign(self.agent_other)

    def test_reassign_updates_state(self):
        """Reassign conversation đã assigned phải cập nhật state và audit."""
        # Assign lần 1
        self.conversation.with_user(self.supervisor).action_assign(self.agent)
        # Assign lần 2 sang agent khác
        self.conversation.with_user(self.supervisor).action_assign(self.agent_other)

        self.conversation.invalidate_recordset()
        self.assertEqual(self.conversation.assigned_agent_id, self.agent_other)
        # Có 2 audit log entries
        audits = self.env['zalo.chatbot.audit'].search([
            ('conversation_id', '=', self.conversation.id),
            ('action', '=', 'conversation_assigned'),
        ])
        self.assertEqual(len(audits), 2)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationActionClose(TransactionCase):
    """Cycle 13b: Test action_close."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Action Close',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.supervisor = _create_test_user(cls.env, 'close_super', 'Supervisor')
        cls.agent = _create_test_user(cls.env, 'close_agent', 'Agent')
        cls.readonly_user = _create_test_user(cls.env, 'close_readonly', 'Readonly User')

        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.supervisor.id,
            'role': 'supervisor',
        })
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.agent.id,
            'role': 'agent',
        })
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.readonly_user.id,
            'role': 'readonly',
        })

        cls.conversation = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_for_close',
            'assigned_agent_id': cls.agent.id,
            'state': 'assigned',
        })

    def test_agent_can_close_own_conv(self):
        """Agent có thể close conv của mình."""
        self.conversation.with_user(self.agent).action_close('resolved')

        self.conversation.invalidate_recordset()
        self.assertEqual(self.conversation.state, 'closed')
        self.assertEqual(self.conversation.close_reason, 'resolved')
        self.assertTrue(self.conversation.closed_at)
        self.assertEqual(self.conversation.closed_by, self.agent)

    def test_supervisor_can_close(self):
        """Supervisor có thể close conv bất kỳ."""
        self.conversation.with_user(self.supervisor).action_close('spam')

        self.conversation.invalidate_recordset()
        self.assertEqual(self.conversation.state, 'closed')
        self.assertEqual(self.conversation.close_reason, 'spam')

    def test_readonly_cannot_close(self):
        """Readonly KHÔNG thể close conv."""
        with self.assertRaises(AccessDenied):
            self.conversation.with_user(self.readonly_user).action_close('resolved')

    def test_close_writes_audit_log(self):
        """action_close phải tạo audit log."""
        self.conversation.with_user(self.agent).action_close('resolved')

        audit = self.env['zalo.chatbot.audit'].search([
            ('conversation_id', '=', self.conversation.id),
            ('action', '=', 'conversation_closed'),
        ])
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit.actor_id, self.agent)
        # details phải chứa reason
        self.assertIn('resolved', audit.details)

    def test_close_reasons(self):
        """action_close phải accept các reason values hợp lệ."""
        valid_reasons = ['resolved', 'waiting_customer', 'spam', 'unreachable', 'other']
        for reason in valid_reasons:
            conv = self.env['zalo.conversation'].create({
                'chatbot_id': self.chatbot.id,
                'external_user_id': f'user_for_{reason}',
                'assigned_agent_id': self.agent.id,
            })
            conv.with_user(self.agent).action_close(reason)
            conv.invalidate_recordset()
            self.assertEqual(conv.close_reason, reason)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationActionReopen(TransactionCase):
    """Cycle 13c: Test action_reopen."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Action Reopen',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.supervisor = _create_test_user(cls.env, 'reopen_super', 'Supervisor')
        cls.agent = _create_test_user(cls.env, 'reopen_agent', 'Agent')

        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.supervisor.id,
            'role': 'supervisor',
        })
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.agent.id,
            'role': 'agent',
        })

        cls.closed_conv = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_for_reopen',
            'assigned_agent_id': cls.agent.id,
            'state': 'closed',
            'closed_at': '2026-01-01 10:00:00',
            'closed_by': cls.supervisor.id,
            'close_reason': 'resolved',
        })

    def test_reopen_sets_state_to_open(self):
        """action_reopen phải set state='open', clear closed_at/closed_by."""
        self.closed_conv.with_user(self.supervisor).action_reopen()

        self.closed_conv.invalidate_recordset()
        self.assertEqual(self.closed_conv.state, 'open')
        self.assertFalse(self.closed_conv.closed_at)
        self.assertFalse(self.closed_conv.closed_by)
        self.assertFalse(self.closed_conv.close_reason)

    def test_reopen_writes_audit_log(self):
        """action_reopen phải tạo audit log."""
        self.closed_conv.with_user(self.supervisor).action_reopen()

        audit = self.env['zalo.chatbot.audit'].search([
            ('conversation_id', '=', self.closed_conv.id),
            ('action', '=', 'conversation_reopened'),
        ])
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit.actor_id, self.supervisor)

    def test_agent_cannot_reopen(self):
        """Agent KHÔNG thể reopen (chỉ supervisor/admin)."""
        with self.assertRaises(AccessDenied):
            self.closed_conv.with_user(self.agent).action_reopen()
