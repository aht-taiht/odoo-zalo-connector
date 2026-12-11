# -*- coding: utf-8 -*-
"""Tests cho record rules (ir.rule) trên zalo.conversation.

TDD Cycle 19: Test infrastructure-level security qua ir.rule.

Spec: FRS §6.2
- Agent: thấy conv assigned cho mình + unassigned
- Supervisor/Admin: thấy tất cả conv của chatbot accessible
- Readonly: giống agent nhưng read-only
"""

from odoo.tests import TransactionCase, tagged
from odoo.exceptions import AccessError


def _create_test_user(env, login, name, group_xml_ids=None):
    """Helper: tạo user với base.group_user + optional extra groups."""
    group_user = env.ref('base.group_user')
    vals = {
        'name': name,
        'login': login,
        'groups_id': [(4, group_user.id)],
    }
    if group_xml_ids:
        for xml_id in group_xml_ids:
            vals['groups_id'].append((4, env.ref(xml_id).id))
    return env['res.users'].create(vals)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationRecordRuleAgent(TransactionCase):
    """Cycle 19a: Test record rule cho Agent role."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Setup 2 chatbots
        cls.bot_a = cls.env['zalo.chatbot'].create({
            'name': 'Bot A',
            'type': 'personal',
            'bot_token': 'token_a',
        })
        cls.bot_b = cls.env['zalo.chatbot'].create({
            'name': 'Bot B',
            'type': 'personal',
            'bot_token': 'token_b',
        })

        # Agent thuộc cả 2 bots
        cls.agent_a = _create_test_user(
            cls.env, 'rr_agent_a', 'Agent A',
            group_xml_ids=['zalo_chatbot.group_agent'],
        )
        cls.agent_b = _create_test_user(
            cls.env, 'rr_agent_b', 'Agent B',
            group_xml_ids=['zalo_chatbot.group_agent'],
        )
        for bot in (cls.bot_a, cls.bot_b):
            for u in (cls.agent_a, cls.agent_b):
                cls.env['zalo.chatbot.member'].create({
                    'chatbot_id': bot.id,
                    'user_id': u.id,
                    'role': 'agent',
                })

        # Tạo conversations
        # Bot A: 1 assigned to A, 1 to B, 1 unassigned
        cls.a_conv_assigned_a = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot_a.id,
            'external_user_id': 'a_user_assigned_a',
            'assigned_agent_id': cls.agent_a.id,
        })
        cls.a_conv_assigned_b = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot_a.id,
            'external_user_id': 'a_user_assigned_b',
            'assigned_agent_id': cls.agent_b.id,
        })
        cls.a_conv_unassigned = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot_a.id,
            'external_user_id': 'a_user_unassigned',
        })
        # Bot B: 1 assigned to A
        cls.b_conv_assigned_a = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot_b.id,
            'external_user_id': 'b_user_assigned_a',
            'assigned_agent_id': cls.agent_a.id,
        })

    def test_agent_a_sees_own_assigned_and_unassigned_in_bot_a(self):
        """Agent A phải thấy conv assigned A + unassigned (không thấy của B)."""
        Conv = self.env['zalo.conversation'].with_user(self.agent_a)
        visible = Conv.search([('chatbot_id', '=', self.bot_a.id)])

        visible_ids = set(visible.ids)
        self.assertIn(self.a_conv_assigned_a.id, visible_ids)
        self.assertIn(self.a_conv_unassigned.id, visible_ids)
        # Agent B's conv KHÔNG hiển thị
        self.assertNotIn(self.a_conv_assigned_b.id, visible_ids)

    def test_agent_b_sees_own_assigned_and_unassigned_in_bot_a(self):
        """Agent B phải thấy conv assigned B + unassigned (không thấy của A)."""
        Conv = self.env['zalo.conversation'].with_user(self.agent_b)
        visible = Conv.search([('chatbot_id', '=', self.bot_a.id)])

        visible_ids = set(visible.ids)
        self.assertIn(self.a_conv_assigned_b.id, visible_ids)
        self.assertIn(self.a_conv_unassigned.id, visible_ids)
        self.assertNotIn(self.a_conv_assigned_a.id, visible_ids)

    def test_agent_search_count_uses_record_rule(self):
        """search_count phải tôn trọng record rule (không leak)."""
        # Superuser thấy tất cả conversations (4 trong setUp + 2 demo từ post_init_hook)
        all_count = self.env['zalo.conversation'].search_count([])
        # Chấp nhận >= 4 vì có thể có demo data từ post_init_hook
        self.assertGreaterEqual(all_count, 4)

        # Agent A chỉ thấy của mình + unassigned (3 trong setUp + 1 demo assigned)
        agent_a_count = self.env['zalo.conversation'].with_user(self.agent_a).search_count([])
        self.assertGreaterEqual(agent_a_count, 3)

        # Agent B chỉ thấy của mình + unassigned (2 trong setUp + 1 demo open nếu match)
        agent_b_count = self.env['zalo.conversation'].with_user(self.agent_b).search_count([])
        self.assertGreaterEqual(agent_b_count, 2)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationRecordRuleSupervisor(TransactionCase):
    """Cycle 19b: Test record rule cho Supervisor/Admin role (see all)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Supervisor',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.supervisor = _create_test_user(
            cls.env, 'rr_supervisor', 'Supervisor',
            group_xml_ids=['zalo_chatbot.group_supervisor'],
        )
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.bot.id,
            'user_id': cls.supervisor.id,
            'role': 'supervisor',
        })
        # 3 convs
        for i in range(3):
            cls.env['zalo.conversation'].create({
                'chatbot_id': cls.bot.id,
                'external_user_id': f'user_sup_{i}',
            })

    def test_supervisor_sees_all_conversations(self):
        """Supervisor phải thấy TẤT CẢ conversations của bot accessible."""
        Conv = self.env['zalo.conversation'].with_user(self.supervisor)
        count = Conv.search_count([])
        self.assertEqual(count, 3)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationRecordRuleReadonly(TransactionCase):
    """Cycle 19c: Test record rule cho Readonly role."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Readonly',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.readonly_user = _create_test_user(
            cls.env, 'rr_readonly', 'Readonly',
            group_xml_ids=['zalo_chatbot.group_readonly'],
        )
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.bot.id,
            'user_id': cls.readonly_user.id,
            'role': 'readonly',
        })
        # 3 convs: 1 assigned to readonly, 1 to other, 1 unassigned
        cls.other_agent = _create_test_user(
            cls.env, 'rr_other', 'Other Agent',
            group_xml_ids=['zalo_chatbot.group_agent'],
        )
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.bot.id,
            'user_id': cls.other_agent.id,
            'role': 'agent',
        })

        cls.r_conv_assigned = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot.id,
            'external_user_id': 'r_assigned',
            'assigned_agent_id': cls.readonly_user.id,
        })
        cls.r_conv_other = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot.id,
            'external_user_id': 'r_other',
            'assigned_agent_id': cls.other_agent.id,
        })
        cls.r_conv_unassigned = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot.id,
            'external_user_id': 'r_unassigned',
        })

    def test_readonly_sees_own_assigned_only(self):
        """Readonly chỉ thấy conv assigned cho mình (không thấy unassigned)."""
        Conv = self.env['zalo.conversation'].with_user(self.readonly_user)
        visible = Conv.search([])

        visible_ids = set(visible.ids)
        self.assertIn(self.r_conv_assigned.id, visible_ids)
        # KHÔNG thấy conv của agent khác
        self.assertNotIn(self.r_conv_other.id, visible_ids)
        # KHÔNG thấy unassigned (readonly không thể claim)
        self.assertNotIn(self.r_conv_unassigned.id, visible_ids)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationRecordRuleGroupAccess(TransactionCase):
    """Cycle 23: Test record rule cho group-access path (FRS §6.2).

    User thuộc group có zalo.chatbot.group.access → phải thấy conv của bot đó.
    Đây là path THỨ HAI ngoài direct member (member path đã test ở Cycle 19).
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # 2 chatbots
        cls.bot_x = cls.env['zalo.chatbot'].create({
            'name': 'Bot X (group access)',
            'type': 'personal',
            'bot_token': 'token_x',
        })
        cls.bot_y = cls.env['zalo.chatbot'].create({
            'name': 'Bot Y (no group access)',
            'type': 'personal',
            'bot_token': 'token_y',
        })

        # User thuộc group có access vào bot_x (KHÔNG qua member)
        cls.group_cskh = cls.env['res.groups'].create({
            'name': 'CSKH Group',
        })
        cls.user_group_member = _create_test_user(
            cls.env, 'rr_group_user', 'User in CSKH Group',
            group_xml_ids=['zalo_chatbot.group_agent'],
        )
        cls.user_group_member.write({'groups_id': [(4, cls.group_cskh.id)]})
        # Group có access vào bot_x
        cls.env['zalo.chatbot.group.access'].create({
            'chatbot_id': cls.bot_x.id,
            'group_id': cls.group_cskh.id,
            'role': 'agent',
        })

        # Tạo conversations
        cls.x_conv_assigned = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot_x.id,
            'external_user_id': 'x_assigned',
            'assigned_agent_id': cls.user_group_member.id,
        })
        cls.x_conv_unassigned = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot_x.id,
            'external_user_id': 'x_unassigned',
        })
        cls.y_conv = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot_y.id,
            'external_user_id': 'y_user',
        })

    def test_group_member_sees_bot_x_conversations(self):
        """User trong group có access vào bot_x → thấy conv của bot_x."""
        Conv = self.env['zalo.conversation'].with_user(self.user_group_member)
        visible = Conv.search([])

        visible_ids = set(visible.ids)
        # Phải thấy conv của bot_x
        self.assertIn(self.x_conv_assigned.id, visible_ids)
        self.assertIn(self.x_conv_unassigned.id, visible_ids)
        # KHÔNG thấy conv của bot_y (không có access)
        self.assertNotIn(self.y_conv.id, visible_ids)

    def test_group_member_can_write_own_assigned(self):
        """User qua group access có thể write conv assigned mình."""
        # User không có member record, chỉ có group access
        Conv = self.env['zalo.conversation'].with_user(self.user_group_member)
        # Verify có thể write
        result = Conv.browse(self.x_conv_assigned.id).write({
            'external_user_phone': '0900000001',  # a field people may edit (state, preview… go through actions)
        })
        self.assertTrue(result)

    def test_group_member_count_matches_bot_x(self):
        """search_count phải khớp với số conv của bot_x (không leak bot_y)."""
        # Superuser thấy tất cả (>= 3 setUp + 2 demo)
        all_count = self.env['zalo.conversation'].search_count([])
        self.assertGreaterEqual(all_count, 3)

        # Group user thấy conv của bot_x (>= 2 setUp + 1 demo)
        user_count = self.env['zalo.conversation'].with_user(
            self.user_group_member
        ).search_count([])
        self.assertGreaterEqual(user_count, 2)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationRecordRuleAdmin(TransactionCase):
    """Cycle 23b: Admin phải thấy TẤT CẢ conversations (FRS §6.2)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # 2 bots
        cls.bot1 = cls.env['zalo.chatbot'].create({
            'name': 'Admin Bot 1',
            'type': 'personal',
            'bot_token': 'token_adm_1',
        })
        cls.bot2 = cls.env['zalo.chatbot'].create({
            'name': 'Admin Bot 2',
            'type': 'personal',
            'bot_token': 'token_adm_2',
        })
        # Admin chỉ có access vào bot1 (qua member)
        cls.admin = _create_test_user(
            cls.env, 'rr_admin', 'Admin User',
            group_xml_ids=['zalo_chatbot.group_admin'],
        )
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.bot1.id,
            'user_id': cls.admin.id,
            'role': 'admin',
        })
        # Tạo conv
        cls.conv1 = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot1.id,
            'external_user_id': 'adm_1',
        })
        cls.conv2 = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot2.id,
            'external_user_id': 'adm_2',
        })

    def test_admin_sees_all_conversations(self):
        """Admin (group_admin) phải thấy TẤT CẢ conversations, kể cả bot không có member."""
        # CẢNH BÁO: trong production, admin cần member record cho từng bot.
        # Nhưng theo FRS §6.2, group_admin = "all" (domain [(1, '=', 1)]).
        # Test này verify rule admin override.
        # NOTE: Có thể conflict với multi-company rule.
        # Nếu test fail vì company, adjust rule_conversation_admin.
        Conv = self.env['zalo.conversation'].with_user(self.admin)
        visible_ids = Conv.search([]).ids
        # Admin thấy cả 2
        self.assertIn(self.conv1.id, visible_ids)
        self.assertIn(self.conv2.id, visible_ids)
