# -*- coding: utf-8 -*-
"""Tests cho dashboard view (charts).

TDD Cycle 29: Dashboard data: count by state, by chatbot, top agents, response time.

Spec: FRS §5.1 menu "Dashboard" + §3.1 (real-time stats)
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
class TestDashboardData(TransactionCase):
    """Cycle 29: Test data cho dashboard."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot = cls.env['zalo.chatbot'].create({
            'name': 'Dash Bot',
            'type': 'personal',
            'bot_token': 'token_dash',
        })
        cls.agent = _create_test_user(cls.env, 'dash_agent', 'Dash Agent')
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.bot.id,
            'user_id': cls.agent.id,
            'role': 'agent',
        })
        # Add admin (test user) as admin member for dashboard count_by_chatbot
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
        # Tạo 5 convs: 2 open, 2 assigned, 1 closed
        for i in range(2):
            cls.env['zalo.conversation'].create({
                'chatbot_id': cls.bot.id,
                'external_user_id': f'dash_open_{i}',
                'state': 'open',
            })
        for i in range(2):
            cls.env['zalo.conversation'].create({
                'chatbot_id': cls.bot.id,
                'external_user_id': f'dash_assigned_{i}',
                'state': 'assigned',
                'assigned_agent_id': cls.agent.id,
            })
        cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot.id,
            'external_user_id': 'dash_closed_0',
            'state': 'closed',
        })

    def test_dashboard_count_by_state(self):
        """Dashboard trả về count breakdown theo state."""
        Conversation = self.env['zalo.conversation']
        result = Conversation.get_dashboard_count_by_state(self.bot.id)

        self.assertEqual(result['open'], 2)
        self.assertEqual(result['assigned'], 2)
        self.assertEqual(result['closed'], 1)
        self.assertEqual(result['total'], 5)

    def test_dashboard_count_by_chatbot(self):
        """Dashboard count tất cả bot user có access."""
        bot2 = self.env['zalo.chatbot'].create({
            'name': 'Dash Bot 2',
            'type': 'personal',
            'bot_token': 'token_dash_2',
        })
        # Add admin to bot2 too
        if not self.env['zalo.chatbot.member'].search([
            ('chatbot_id', '=', bot2.id),
            ('user_id', '=', self.env.user.id),
        ]):
            self.env['zalo.chatbot.member'].create({
                'chatbot_id': bot2.id,
                'user_id': self.env.user.id,
                'role': 'admin',
            })
        self.env['zalo.conversation'].create({
            'chatbot_id': bot2.id,
            'external_user_id': 'dash_bot2_0',
        })

        Conversation = self.env['zalo.conversation']
        result = Conversation.get_dashboard_count_by_chatbot()

        # Phải thấy cả 2 bots
        bot_names = [r['name'] for r in result]
        self.assertIn('Dash Bot', bot_names)
        self.assertIn('Dash Bot 2', bot_names)

    def test_dashboard_top_agents(self):
        """Dashboard list top agents theo số conv assigned."""
        Conversation = self.env['zalo.conversation']
        result = Conversation.get_dashboard_top_agents(self.bot.id, limit=5)

        # Agent của chúng ta có 2 conv → top 1
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['user_id'], self.agent.id)
        self.assertEqual(result[0]['count'], 2)

    def test_dashboard_avg_response_time(self):
        """Dashboard tính avg first response time (seconds)."""
        Conversation = self.env['zalo.conversation']
        result = Conversation.get_dashboard_avg_response_time(self.bot.id)

        self.assertIn('avg_seconds', result)
        self.assertIn('total_responses', result)
