# -*- coding: utf-8 -*-
"""Tests cho res.users extension (FRS §2.7).

TDD Cycle 20: Thêm computed fields:
- zalo_chatbot_ids: Many2many chatbot user có quyền (member + group)
- zalo_conversation_count: Integer, số conv assigned cho user (state in [assigned, waiting])

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.7
"""

from odoo.tests import TransactionCase, tagged


def _create_test_user(env, login, name):
    """Helper: tạo user mới với group_user."""
    group_user = env.ref('base.group_user')
    return env['res.users'].create({
        'name': name,
        'login': login,
        'group_ids': [(4, group_user.id)],
    })


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestResUsersZaloChatbotIds(TransactionCase):
    """Cycle 20a: Test zalo_chatbot_ids resolve từ member + group."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot_a = cls.env['zalo.chatbot'].create({
            'name': 'Bot A for ResUsers',
            'type': 'personal',
            'bot_token': 'token_a',
        })
        cls.bot_b = cls.env['zalo.chatbot'].create({
            'name': 'Bot B for ResUsers',
            'type': 'personal',
            'bot_token': 'token_b',
        })
        cls.bot_c = cls.env['zalo.chatbot'].create({
            'name': 'Bot C for ResUsers',
            'type': 'personal',
            'bot_token': 'token_c',
        })
        cls.user_member = _create_test_user(
            cls.env, 'ru_member', 'User Member'
        )
        cls.user_group = _create_test_user(
            cls.env, 'ru_group', 'User Group'
        )
        cls.user_both = _create_test_user(
            cls.env, 'ru_both', 'User Both'
        )
        cls.user_none = _create_test_user(
            cls.env, 'ru_none', 'User No Access'
        )

    def test_zalo_chatbot_ids_from_member(self):
        """User có member record → zalo_chatbot_ids phải chứa chatbot đó."""
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.bot_a.id,
            'user_id': self.user_member.id,
            'role': 'agent',
        })

        # Trigger compute
        self.user_member.invalidate_recordset()
        chatbot_ids = self.user_member.zalo_chatbot_ids.ids

        self.assertIn(self.bot_a.id, chatbot_ids)
        self.assertNotIn(self.bot_b.id, chatbot_ids)
        self.assertNotIn(self.bot_c.id, chatbot_ids)

    def test_zalo_chatbot_ids_from_group(self):
        """User thuộc group có access → zalo_chatbot_ids phải chứa chatbot đó."""
        group = self.env['res.groups'].create({'name': 'ResUsers Test Group'})
        self.user_group.write({'group_ids': [(4, group.id)]})
        self.env['zalo.chatbot.group.access'].create({
            'chatbot_id': self.bot_b.id,
            'group_id': group.id,
            'role': 'agent',
        })

        self.user_group.invalidate_recordset()
        chatbot_ids = self.user_group.zalo_chatbot_ids.ids

        self.assertIn(self.bot_b.id, chatbot_ids)
        self.assertNotIn(self.bot_a.id, chatbot_ids)

    def test_zalo_chatbot_ids_dedup_member_and_group_same_bot(self):
        """User có cả member + group cho cùng 1 bot → chỉ count 1 (Many2many dedup)."""
        group = self.env['res.groups'].create({'name': 'ResUsers Dedup Group'})
        self.user_both.write({'group_ids': [(4, group.id)]})
        # Member path
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.bot_c.id,
            'user_id': self.user_both.id,
            'role': 'agent',
        })
        # Group path
        self.env['zalo.chatbot.group.access'].create({
            'chatbot_id': self.bot_c.id,
            'group_id': group.id,
            'role': 'supervisor',
        })

        self.user_both.invalidate_recordset()
        chatbot_ids = self.user_both.zalo_chatbot_ids.ids

        # Chỉ 1 lần xuất hiện
        self.assertEqual(chatbot_ids.count(self.bot_c.id), 1)

    def test_zalo_chatbot_ids_combines_member_and_group(self):
        """User có member bot_a + group bot_b → ids chứa cả 2."""
        group = self.env['res.groups'].create({'name': 'ResUsers Combined Group'})
        self.user_both.write({'group_ids': [(4, group.id)]})
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.bot_a.id,
            'user_id': self.user_both.id,
            'role': 'agent',
        })
        self.env['zalo.chatbot.group.access'].create({
            'chatbot_id': self.bot_b.id,
            'group_id': group.id,
            'role': 'agent',
        })

        self.user_both.invalidate_recordset()
        chatbot_ids = set(self.user_both.zalo_chatbot_ids.ids)

        self.assertIn(self.bot_a.id, chatbot_ids)
        self.assertIn(self.bot_b.id, chatbot_ids)

    def test_zalo_chatbot_ids_excludes_inactive_member(self):
        """Member record active=False → KHÔNG include trong kết quả."""
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.bot_a.id,
            'user_id': self.user_member.id,
            'role': 'agent',
            'active': False,
        })

        self.user_member.invalidate_recordset()
        chatbot_ids = self.user_member.zalo_chatbot_ids.ids

        self.assertNotIn(self.bot_a.id, chatbot_ids)

    def test_zalo_chatbot_ids_user_with_no_access_empty(self):
        """User không có member/group access → empty."""
        self.user_none.invalidate_recordset()
        self.assertFalse(self.user_none.zalo_chatbot_ids)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestResUsersZaloConversationCount(TransactionCase):
    """Cycle 20b: Test zalo_conversation_count filter theo state."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Conv Count',
            'type': 'personal',
            'bot_token': 'token_count',
        })
        cls.agent = _create_test_user(cls.env, 'rc_agent', 'Agent Count')
        cls.other = _create_test_user(cls.env, 'rc_other', 'Other User')

    def _create_conv(self, agent=None, state='open'):
        """Helper: tạo conversation."""
        vals = {
            'chatbot_id': self.bot.id,
            'external_user_id': f'u{self.env["zalo.conversation"].search_count([]) + 1}',
            'state': state,
        }
        if agent:
            vals['assigned_agent_id'] = agent.id
        return self.env['zalo.conversation'].create(vals)

    def test_count_counts_assigned_state(self):
        """Conv state='assigned' + assigned to me → count=1."""
        self._create_conv(agent=self.agent, state='assigned')

        self.agent.invalidate_recordset()
        self.assertEqual(self.agent.zalo_conversation_count, 1)

    def test_count_counts_waiting_state(self):
        """Conv state='waiting' + assigned to me → count=1."""
        self._create_conv(agent=self.agent, state='waiting')

        self.agent.invalidate_recordset()
        self.assertEqual(self.agent.zalo_conversation_count, 1)

    def test_count_excludes_open_state(self):
        """Conv state='open' (unassigned) → KHÔNG count (FRS §2.7 spec)."""
        # Open conv KHÔNG có assigned_agent_id
        self._create_conv(agent=None, state='open')

        self.agent.invalidate_recordset()
        # Open conv không assigned cho agent → count=0
        self.assertEqual(self.agent.zalo_conversation_count, 0)

    def test_count_excludes_closed_state(self):
        """Conv state='closed' → KHÔNG count."""
        self._create_conv(agent=self.agent, state='closed')

        self.agent.invalidate_recordset()
        self.assertEqual(self.agent.zalo_conversation_count, 0)

    def test_count_excludes_other_users_conversations(self):
        """Conv assigned cho user khác → KHÔNG count trong count của tôi."""
        self._create_conv(agent=self.other, state='assigned')

        self.agent.invalidate_recordset()
        self.assertEqual(self.agent.zalo_conversation_count, 0)

    def test_count_sums_multiple_states(self):
        """Multiple convs: 2 assigned + 1 waiting → count=3."""
        for _ in range(2):
            self._create_conv(agent=self.agent, state='assigned')
        self._create_conv(agent=self.agent, state='waiting')
        # 1 closed → không count
        self._create_conv(agent=self.agent, state='closed')

        self.agent.invalidate_recordset()
        self.assertEqual(self.agent.zalo_conversation_count, 3)
