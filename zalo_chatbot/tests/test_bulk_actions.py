# -*- coding: utf-8 -*-
"""Tests cho bulk actions.

TDD Cycle 31: Assign/close nhiều conversations cùng lúc.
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
class TestBulkActions(TransactionCase):
    """Cycle 31: Test bulk assign + bulk close."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot = cls.env['zalo.chatbot'].create({
            'name': 'Bulk Bot',
            'type': 'personal',
            'bot_token': 'token_bulk',
        })
        cls.supervisor = _create_test_user(
            cls.env, 'bulk_sup', 'Bulk Supervisor'
        )
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.bot.id,
            'user_id': cls.supervisor.id,
            'role': 'supervisor',
        })
        cls.agent = _create_test_user(cls.env, 'bulk_agent', 'Bulk Agent')
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.bot.id,
            'user_id': cls.agent.id,
            'role': 'agent',
        })
        # Add admin (test user) as admin member
        admin_user = cls.env.user
        if not cls.env['zalo.chatbot.member'].search([
            ('chatbot_id', '=', cls.bot.id),
            ('user_id', '=', admin_user.id),
        ]):
            cls.env['zalo.chatbot.member'].create({
                'chatbot_id': cls.bot.id,
                'user_id': admin_user.id,
                'role': 'admin',
            })
        # 3 open convs
        cls.convs = []
        for i in range(3):
            cls.convs.append(cls.env['zalo.conversation'].create({
                'chatbot_id': cls.bot.id,
                'external_user_id': f'bulk_{i}',
                'state': 'open',
            }))

    def test_bulk_assign_changes_all_conversations(self):
        """action_bulk_assign → tất cả conv được assign cho agent."""
        # self.convs is a list of records - collect IDs
        conv_ids = [c.id for c in self.convs]
        result = self.env['zalo.conversation'].with_user(
            self.supervisor
        ).action_bulk_assign(conv_ids, self.agent.id)

        self.assertEqual(result['assigned_count'], 3)
        for conv in self.convs:
            conv.invalidate_recordset()
            self.assertEqual(conv.assigned_agent_id, self.agent)
            self.assertEqual(conv.state, 'assigned')

    def test_bulk_close_changes_all_conversations(self):
        """action_bulk_close → tất cả conv được close với reason."""
        # self.convs is a list - collect IDs
        conv_ids = [c.id for c in self.convs]
        # Assign trước
        self.env['zalo.conversation'].with_user(
            self.supervisor
        ).action_bulk_assign(conv_ids, self.agent.id)

        # Close
        result = self.env['zalo.conversation'].with_user(
            self.supervisor
        ).action_bulk_close(conv_ids, reason='spam')

        self.assertEqual(result['closed_count'], 3)
        for conv in self.convs:
            conv.invalidate_recordset()
            self.assertEqual(conv.state, 'closed')
            self.assertEqual(conv.close_reason, 'spam')

    def test_bulk_assign_requires_supervisor(self):
        """Agent KHÔNG thể bulk_assign → raise."""
        with self.assertRaises(Exception):
            self.env['zalo.conversation'].with_user(
                self.agent
            ).action_bulk_assign(self.convs.ids, self.agent.id)
