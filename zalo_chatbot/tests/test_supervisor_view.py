# -*- coding: utf-8 -*-
"""Tests cho supervisor view all conversations.

TDD Cycle 26: Action window cho supervisor xem tất cả conversations
của các bot mà họ có quyền supervisor/admin.

Spec: FRS §5.1 menu structure (Conversations (all))
"""

from odoo.tests import TransactionCase, tagged


def _create_test_user(env, login, name, groups=None):
    group_user = env.ref('base.group_user')
    vals = {
        'name': name,
        'login': login,
        'group_ids': [(4, group_user.id)],
    }
    if groups:
        for g in groups:
            vals['group_ids'].append((4, env.ref(g).id))
    return env['res.users'].create(vals)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestSupervisorViewAllConversations(TransactionCase):
    """Cycle 26: Test action 'all' cho supervisor."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # 2 bots
        cls.bot1 = cls.env['zalo.chatbot'].create({
            'name': 'Sup Bot 1',
            'type': 'personal',
            'bot_token': 'token_sup_1',
        })
        cls.bot2 = cls.env['zalo.chatbot'].create({
            'name': 'Sup Bot 2',
            'type': 'personal',
            'bot_token': 'token_sup_2',
        })
        # Supervisor có access cả 2 bots
        cls.supervisor = _create_test_user(
            cls.env, 'sup_view', 'Supervisor View',
            groups=['zalo_chatbot.group_supervisor'],
        )
        for bot in (cls.bot1, cls.bot2):
            cls.env['zalo.chatbot.member'].create({
                'chatbot_id': bot.id,
                'user_id': cls.supervisor.id,
                'role': 'supervisor',
            })
        # Tạo conv
        cls.conv1 = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot1.id,
            'external_user_id': 'sup_c1',
        })
        cls.conv2 = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot2.id,
            'external_user_id': 'sup_c2',
        })
        cls.conv3 = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot1.id,
            'external_user_id': 'sup_c3',
        })

    def test_supervisor_sees_all_conversations_via_record_rule(self):
        """Supervisor phải thấy tất cả 3 conv qua record rule (cycle 23)."""
        Conv = self.env['zalo.conversation'].with_user(self.supervisor)
        visible = Conv.search([])
        visible_ids = set(visible.ids)
        self.assertEqual(len(visible_ids), 3)
        self.assertIn(self.conv1.id, visible_ids)
        self.assertIn(self.conv2.id, visible_ids)
        self.assertIn(self.conv3.id, visible_ids)

    def test_action_all_conversations_returns_dict(self):
        """action_supervisor_view_all() trả về window action dict."""
        action = self.env['zalo.conversation'].action_supervisor_view_all()
        self.assertIsInstance(action, dict)
        self.assertEqual(action['type'], 'ir.actions.act_window')
        self.assertEqual(action['res_model'], 'zalo.conversation')
        self.assertIn('view_mode', action)
        # Domain filter theo bot accessible
        self.assertIn('domain', action)
