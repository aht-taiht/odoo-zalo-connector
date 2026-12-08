# -*- coding: utf-8 -*-
"""Tests cho auto-assign algorithms.

TDD Cycles 16-17:
- Cycle 16: _get_eligible_agents + _pick_round_robin
- Cycle 17: _pick_load_balance + auto_assign_conversation

Spec: FRS §2.1 (auto_assign_mode field) + §3.1 (service methods)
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
class TestZaloChatbotGetEligibleAgents(TransactionCase):
    """Cycle 16a: Test _get_eligible_agents() resolve user từ member + group."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Eligible',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.admin = _create_test_user(cls.env, 'elig_admin', 'Admin')
        cls.supervisor = _create_test_user(cls.env, 'elig_super', 'Supervisor')
        cls.agent_a = _create_test_user(cls.env, 'elig_agent_a', 'Agent A')
        cls.agent_b = _create_test_user(cls.env, 'elig_agent_b', 'Agent B')
        cls.readonly = _create_test_user(cls.env, 'elig_readonly', 'Readonly')
        cls.outsider = _create_test_user(cls.env, 'elig_outsider', 'Outsider')

    def test_get_eligible_agents_returns_all_non_readonly(self):
        """_get_eligible_agents phải trả về admin + supervisor + agents (không readonly)."""
        for u, role in [
            (self.admin, 'admin'),
            (self.supervisor, 'supervisor'),
            (self.agent_a, 'agent'),
            (self.agent_b, 'agent'),
        ]:
            self.env['zalo.chatbot.member'].create({
                'chatbot_id': self.chatbot.id,
                'user_id': u.id,
                'role': role,
            })

        eligible = self.chatbot._get_eligible_agents()
        # So sánh qua .ids (set of integers)
        eligible_ids = set(eligible.ids)
        self.assertIn(self.admin.id, eligible_ids)
        self.assertIn(self.supervisor.id, eligible_ids)
        self.assertIn(self.agent_a.id, eligible_ids)
        self.assertIn(self.agent_b.id, eligible_ids)
        # Readonly KHÔNG nên được eligible
        self.assertNotIn(self.readonly.id, eligible_ids)
        # Outsider KHÔNG có access
        self.assertNotIn(self.outsider.id, eligible_ids)

    def test_get_eligible_agents_includes_group_users(self):
        """User thuộc group có access cũng phải được eligible."""
        group = self.env['res.groups'].create({'name': 'CSKH Agents Group'})
        self.agent_a.write({'group_ids': [(4, group.id)]})
        self.env['zalo.chatbot.group.access'].create({
            'chatbot_id': self.chatbot.id,
            'group_id': group.id,
            'role': 'agent',
        })

        eligible = self.chatbot._get_eligible_agents()
        self.assertIn(self.agent_a.id, eligible.ids)

    def test_get_eligible_agents_excludes_inactive_records(self):
        """Member record active=False phải bị loại khỏi eligible."""
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.chatbot.id,
            'user_id': self.agent_a.id,
            'role': 'agent',
            'active': False,
        })

        eligible = self.chatbot._get_eligible_agents()
        self.assertNotIn(self.agent_a.id, eligible.ids)

    def test_get_eligible_agents_excludes_inactive_users(self):
        """User active=False trong res.users phải bị loại."""
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.chatbot.id,
            'user_id': self.agent_a.id,
            'role': 'agent',
        })
        self.agent_a.write({'active': False})

        eligible = self.chatbot._get_eligible_agents()
        self.assertNotIn(self.agent_a.id, eligible.ids)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotPickRoundRobin(TransactionCase):
    """Cycle 16b: Test _pick_round_robin algorithm."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Round Robin',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.agent_a = _create_test_user(cls.env, 'rr_agent_a', 'Agent A')
        cls.agent_b = _create_test_user(cls.env, 'rr_agent_b', 'Agent B')
        cls.agent_c = _create_test_user(cls.env, 'rr_agent_c', 'Agent C')
        for u in (cls.agent_a, cls.agent_b, cls.agent_c):
            cls.env['zalo.chatbot.member'].create({
                'chatbot_id': cls.chatbot.id,
                'user_id': u.id,
                'role': 'agent',
            })

    def test_pick_round_robin_returns_first_agent_initially(self):
        """Lần đầu pick → agent đầu tiên (index=0)."""
        agents = self.chatbot._get_eligible_agents()
        picked = self.chatbot._pick_round_robin(agents)
        self.assertEqual(picked, self.agent_a)

    def test_pick_round_robin_increments_index(self):
        """Mỗi lần pick, index tăng 1."""
        agents = self.chatbot._get_eligible_agents()
        # Pick 3 lần
        pick1 = self.chatbot._pick_round_robin(agents)
        pick2 = self.chatbot._pick_round_robin(agents)
        pick3 = self.chatbot._pick_round_robin(agents)
        self.assertEqual(pick1, self.agent_a)
        self.assertEqual(pick2, self.agent_b)
        self.assertEqual(pick3, self.agent_c)
        # Index đã tăng 3
        self.assertEqual(self.chatbot.round_robin_index, 3)

    def test_pick_round_robin_cycles_back(self):
        """Sau khi hết agents, pick quay lại đầu (index % len)."""
        agents = self.chatbot._get_eligible_agents()
        # Pick 4 lần (3 agents + 1 cycle)
        pick1 = self.chatbot._pick_round_robin(agents)
        pick2 = self.chatbot._pick_round_robin(agents)
        pick3 = self.chatbot._pick_round_robin(agents)
        pick4 = self.chatbot._pick_round_robin(agents)
        # 4 = quay lại agent_a
        self.assertEqual(pick4, self.agent_a)

    def test_pick_round_robin_empty_agents_returns_none(self):
        """Không có agent nào → return None."""
        empty = self.env['res.users']
        picked = self.chatbot._pick_round_robin(empty)
        self.assertIsNone(picked)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotPickLoadBalance(TransactionCase):
    """Cycle 17a: Test _pick_load_balance algorithm."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Load Balance',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.agent_a = _create_test_user(cls.env, 'lb_agent_a', 'Agent A')
        cls.agent_b = _create_test_user(cls.env, 'lb_agent_b', 'Agent B')
        cls.agent_c = _create_test_user(cls.env, 'lb_agent_c', 'Agent C')
        for u in (cls.agent_a, cls.agent_b, cls.agent_c):
            cls.env['zalo.chatbot.member'].create({
                'chatbot_id': cls.chatbot.id,
                'user_id': u.id,
                'role': 'agent',
            })

    def test_pick_load_balance_returns_least_loaded(self):
        """Pick agent có ít open conv nhất."""
        # Setup: agent_a có 3 conv, agent_b có 1, agent_c có 2
        for _ in range(3):
            self._create_open_conv(self.agent_a)
        for _ in range(1):
            self._create_open_conv(self.agent_b)
        for _ in range(2):
            self._create_open_conv(self.agent_c)

        agents = self.chatbot._get_eligible_agents()
        picked = self.chatbot._pick_load_balance(agents)
        # agent_b có ít nhất (1 conv)
        self.assertEqual(picked, self.agent_b)

    def test_pick_load_balance_no_loads_returns_first(self):
        """Khi tất cả agents có 0 conv → pick first."""
        agents = self.chatbot._get_eligible_agents()
        picked = self.chatbot._pick_load_balance(agents)
        # Tất cả có 0 → pick first agent
        self.assertEqual(picked, self.agent_a)

    def test_pick_load_balance_empty_agents_returns_none(self):
        """Không có agent nào → return None."""
        empty = self.env['res.users']
        picked = self.chatbot._pick_load_balance(empty)
        self.assertIsNone(picked)

    def _create_open_conv(self, agent):
        """Helper: tạo conversation assigned cho agent, state=assigned."""
        return self.env['zalo.conversation'].create({
            'chatbot_id': self.chatbot.id,
            'external_user_id': f'user_{agent.id}_{self.env["zalo.conversation"].search_count([]) + 1}',
            'assigned_agent_id': agent.id,
            'state': 'assigned',
        })


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotPickFirstAvailable(TransactionCase):
    """Cycle 19b: Test _pick_first_available dựa trên Odoo im_status.

    Spec: FRS §3.1 + W4 workaround (first_available dùng res.users.im_status).
    Bug trước: code gọi nhầm pick_round_robin → sai logic.
    Fix: pick agent có im_status='online' trước, fallback connected, cuối cùng first.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for First Available',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.agent_a = _create_test_user(cls.env, 'fa_agent_a', 'Agent A')
        cls.agent_b = _create_test_user(cls.env, 'fa_agent_b', 'Agent B')
        cls.agent_c = _create_test_user(cls.env, 'fa_agent_c', 'Agent C')
        for u in (cls.agent_a, cls.agent_b, cls.agent_c):
            cls.env['zalo.chatbot.member'].create({
                'chatbot_id': cls.chatbot.id,
                'user_id': u.id,
                'role': 'agent',
            })

    def _im_status_overrides(self):
        """Đọc test-only im_status injection từ context.

        Pattern: test set context trước khi gọi method, method đọc qua env.context.
        Tránh phải touch res.users.im_status (compute field phụ thuộc bus.presence).
        """
        return self.env.context.get('_test_im_status_map', {})

    def test_pick_first_available_prefers_online(self):
        """Agent A online → phải pick A (bất chấp round_robin order)."""
        agents = self.chatbot._get_eligible_agents()
        # Inject im_status: chỉ agent_a online
        picked = self.chatbot.with_context(
            _test_im_status_map={
                self.agent_a.id: 'online',
                self.agent_b.id: 'away',
                self.agent_c.id: 'offline',
            }
        )._pick_first_available(agents)

        self.assertEqual(picked, self.agent_a)

    def test_pick_first_available_skips_offline_picks_away(self):
        """Không có agent online nhưng có 'away' → pick 'away' đầu tiên."""
        agents = self.chatbot._get_eligible_agents()
        picked = self.chatbot.with_context(
            _test_im_status_map={
                self.agent_a.id: 'offline',
                self.agent_b.id: 'away',
                self.agent_c.id: 'busy',
            }
        )._pick_first_available(agents)

        # agent_b là 'away' đầu tiên (sort theo id)
        self.assertEqual(picked, self.agent_b)

    def test_pick_first_available_all_offline_picks_first(self):
        """Tất cả offline → fallback về first agent."""
        agents = self.chatbot._get_eligible_agents()
        picked = self.chatbot.with_context(
            _test_im_status_map={
                self.agent_a.id: 'offline',
                self.agent_b.id: 'offline',
                self.agent_c.id: 'offline',
            }
        )._pick_first_available(agents)

        # First agent sorted by id
        self.assertEqual(picked, self.agent_a)

    def test_pick_first_available_empty_agents_returns_none(self):
        """Empty agents → None."""
        empty = self.env['res.users']
        picked = self.chatbot._pick_first_available(empty)
        self.assertIsNone(picked)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotAutoAssignConversation(TransactionCase):
    """Cycle 17b: Test integration auto_assign_conversation() method."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Auto Assign',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.agent_a = _create_test_user(cls.env, 'aa_agent_a', 'Agent A')
        cls.agent_b = _create_test_user(cls.env, 'aa_agent_b', 'Agent B')
        for u in (cls.agent_a, cls.agent_b):
            cls.env['zalo.chatbot.member'].create({
                'chatbot_id': cls.chatbot.id,
                'user_id': u.id,
                'role': 'agent',
            })

    def test_auto_assign_mode_none_does_nothing(self):
        """Mode='none' → không assign, conv giữ nguyên state='open'."""
        self.chatbot.auto_assign_mode = 'none'
        conv = self.env['zalo.conversation'].create({
            'chatbot_id': self.chatbot.id,
            'external_user_id': 'user_aa_001',
        })
        result = self.chatbot.auto_assign_conversation(conv)
        self.assertFalse(result)
        # Conv KHÔNG có assigned_agent_id
        conv.invalidate_recordset()
        self.assertFalse(conv.assigned_agent_id)
        self.assertEqual(conv.state, 'open')

    def test_auto_assign_mode_round_robin_assigns(self):
        """Mode='round_robin' → assign agent + audit log."""
        self.chatbot.auto_assign_mode = 'round_robin'
        conv = self.env['zalo.conversation'].create({
            'chatbot_id': self.chatbot.id,
            'external_user_id': 'user_aa_002',
        })

        result = self.chatbot.auto_assign_conversation(conv)

        self.assertTrue(result)
        conv.invalidate_recordset()
        self.assertIn(conv.assigned_agent_id, [self.agent_a, self.agent_b])
        self.assertEqual(conv.state, 'assigned')
        # Audit log
        audit = self.env['zalo.chatbot.audit'].search([
            ('conversation_id', '=', conv.id),
            ('action', '=', 'conversation_assigned'),
        ])
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit.actor_type, 'system')

    def test_auto_assign_mode_load_balance_assigns_least_loaded(self):
        """Mode='load_balance' → pick agent ít conv nhất."""
        # Pre-load agent_a với 2 conv
        for _ in range(2):
            self.env['zalo.conversation'].create({
                'chatbot_id': self.chatbot.id,
                'external_user_id': f'user_load_{self.env["zalo.conversation"].search_count([]) + 1}',
                'assigned_agent_id': self.agent_a.id,
                'state': 'assigned',
            })

        self.chatbot.auto_assign_mode = 'load_balance'
        new_conv = self.env['zalo.conversation'].create({
            'chatbot_id': self.chatbot.id,
            'external_user_id': 'user_aa_003',
        })

        self.chatbot.auto_assign_conversation(new_conv)

        new_conv.invalidate_recordset()
        # Phải pick agent_b (ít conv hơn)
        self.assertEqual(new_conv.assigned_agent_id, self.agent_b)

    def test_auto_assign_skips_already_assigned(self):
        """Conv đã assigned → không reassign."""
        self.chatbot.auto_assign_mode = 'round_robin'
        conv = self.env['zalo.conversation'].create({
            'chatbot_id': self.chatbot.id,
            'external_user_id': 'user_aa_004',
            'assigned_agent_id': self.agent_a.id,
            'state': 'assigned',
        })

        result = self.chatbot.auto_assign_conversation(conv)
        self.assertFalse(result)
        # Vẫn giữ agent_a (không đổi)
        conv.invalidate_recordset()
        self.assertEqual(conv.assigned_agent_id, self.agent_a)

    def test_auto_assign_no_eligible_agents_returns_false(self):
        """Không có agent nào → return False, không tạo audit."""
        self.chatbot.auto_assign_mode = 'round_robin'
        # Xóa hết members
        members = self.env['zalo.chatbot.member'].search([
            ('chatbot_id', '=', self.chatbot.id),
        ])
        members.unlink()

        conv = self.env['zalo.conversation'].create({
            'chatbot_id': self.chatbot.id,
            'external_user_id': 'user_aa_005',
        })

        result = self.chatbot.auto_assign_conversation(conv)
        self.assertFalse(result)
        conv.invalidate_recordset()
        self.assertFalse(conv.assigned_agent_id)
