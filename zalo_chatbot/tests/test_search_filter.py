# -*- coding: utf-8 -*-
"""Tests cho search view filter inbox.

TDD Cycle 30: ir.ui.view search cho zalo.conversation.
Filter: state, assigned_agent_id, chatbot_id, text search, customer_priority.
"""

from odoo.tests import TransactionCase, tagged


def _create_test_user(env, login, name):
    group_user = env.ref('base.group_user')
    return env['res.users'].create({
        'name': name,
        'login': login,
        'groups_id': [(4, group_user.id)],
    })


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestConversationSearchView(TransactionCase):
    """Cycle 30: Verify search view filters."""

    def setUp(self):
        super().setUp()
        self.search_view = self.env['ir.ui.view'].search([
            ('model', '=', 'zalo.conversation'),
            ('type', '=', 'search'),
        ], limit=1)
        self.assertTrue(
            self.search_view.exists(),
            "Phải có search view cho zalo.conversation"
        )

    def test_search_view_has_state_filter(self):
        """Search view phải có filter 'state'."""
        arch = self.search_view.arch
        self.assertIn('state', arch)

    def test_search_view_has_chatbot_filter(self):
        """Search view phải có filter 'chatbot_id'."""
        arch = self.search_view.arch
        self.assertIn('chatbot_id', arch)

    def test_search_view_has_agent_filter(self):
        """Search view phải có filter 'assigned_agent_id'."""
        arch = self.search_view.arch
        self.assertIn('assigned_agent_id', arch)

    def test_search_view_has_priority_filter(self):
        """Search view phải có filter 'customer_priority'."""
        arch = self.search_view.arch
        self.assertIn('customer_priority', arch)

    def test_search_returns_correct_records(self):
        """Search domain thực sự filter đúng records."""
        bot = self.env['zalo.chatbot'].create({
            'name': 'Search Bot',
            'type': 'personal',
            'bot_token': 'token_search',
        })
        # 3 convs
        for i in range(2):
            self.env['zalo.conversation'].create({
                'chatbot_id': bot.id,
                'external_user_id': f's_open_{i}',
                'state': 'open',
            })
        self.env['zalo.conversation'].create({
            'chatbot_id': bot.id,
            'external_user_id': 's_closed',
            'state': 'closed',
        })

        # Search state=open
        result = self.env['zalo.conversation'].search([
            ('chatbot_id', '=', bot.id),
            ('state', '=', 'open'),
        ])
        self.assertEqual(len(result), 2)

        # Search state=closed
        result = self.env['zalo.conversation'].search([
            ('chatbot_id', '=', bot.id),
            ('state', '=', 'closed'),
        ])
        self.assertEqual(len(result), 1)
