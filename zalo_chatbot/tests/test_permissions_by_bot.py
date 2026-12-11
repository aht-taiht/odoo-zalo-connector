# -*- coding: utf-8 -*-
"""Access follows the user's role on each bot (review of 2.3.1).

Before:
- the record rules only asked "is the user a member of the bot", and the
  Zalo groups are global: a supervisor of bot A who is an agent on bot B read
  and wrote every conversation of bot B;
- an archived member (the normal way to revoke) kept reading conversations;
- an inactive access group still opened a bot that had any active one;
- a read-only member could read every conversation of the bot;
- agents wrote conversations and messages straight through the ORM: assign
  anyone, close by dragging a card, rewrite a customer's message.
"""
from odoo.exceptions import AccessError
from odoo.tests import tagged

from .test_security_hardening import _ZaloCase, _user


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestPermissionsByBot(_ZaloCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Member = cls.env['zalo.chatbot.member']
        Conv = cls.env['zalo.conversation']
        # Supervisor on bot B, only an agent on bot A.
        cls.mixed = _user(cls.env, 'perm_mixed', ['zalo_chatbot.group_agent'])
        Member.create({'chatbot_id': cls.bot_b.id, 'user_id': cls.mixed.id, 'role': 'supervisor'})
        Member.create({'chatbot_id': cls.bot_a.id, 'user_id': cls.mixed.id, 'role': 'agent'})
        cls.agent2 = _user(cls.env, 'perm_agent2', ['zalo_chatbot.group_agent'])
        Member.create({'chatbot_id': cls.bot_a.id, 'user_id': cls.agent2.id, 'role': 'agent'})
        cls.reader = _user(cls.env, 'perm_reader', ['zalo_chatbot.group_readonly'])
        Member.create({'chatbot_id': cls.bot_a.id, 'user_id': cls.reader.id, 'role': 'readonly'})
        cls.conv_free = Conv.create({'chatbot_id': cls.bot_a.id, 'external_user_id': 'perm_free'})
        cls.conv_reader = Conv.create({'chatbot_id': cls.bot_a.id, 'external_user_id': 'perm_reader_cust',
                                       'assigned_agent_id': cls.reader.id, 'state': 'assigned'})

    def _sees(self, user, record):
        return bool(record.with_user(user).search([('id', '=', record.id)]))

    # --- reading follows the role on that bot ---

    def test_supervisor_elsewhere_is_only_an_agent_here(self):
        self.assertFalse(self._sees(self.mixed, self.conv_a))  # assigned to another agent
        self.assertFalse(self._sees(self.mixed, self.msg_a))
        self.assertTrue(self._sees(self.mixed, self.conv_free))
        self.assertTrue(self._sees(self.mixed, self.conv_b))  # supervisor there

    def test_archived_member_loses_access(self):
        self.assertTrue(self._sees(self.supervisor, self.conv_a))
        self.env['zalo.chatbot.member'].search([('user_id', '=', self.supervisor.id)]).active = False
        self.assertFalse(self._sees(self.supervisor, self.conv_a))
        self.assertFalse(self._sees(self.supervisor, self.msg_a))

    def test_inactive_access_group_opens_nothing(self):
        team = self.env['res.groups'].create({'name': 'Perm team'})
        other = self.env['res.groups'].create({'name': 'Perm other team'})
        Access = self.env['zalo.chatbot.group.access']
        Access.create({'chatbot_id': self.bot_b.id, 'group_id': team.id, 'role': 'supervisor', 'active': False})
        Access.create({'chatbot_id': self.bot_b.id, 'group_id': other.id, 'role': 'supervisor'})
        user = _user(self.env, 'perm_team', ['zalo_chatbot.group_supervisor'])
        user.group_ids = [(4, team.id)]
        self.assertFalse(self._sees(user, self.conv_b))

    def test_active_access_group_opens_its_bot(self):
        team = self.env['res.groups'].create({'name': 'Perm team B'})
        self.env['zalo.chatbot.group.access'].create(
            {'chatbot_id': self.bot_b.id, 'group_id': team.id, 'role': 'supervisor'})
        user = _user(self.env, 'perm_team_b', ['zalo_chatbot.group_supervisor'])
        user.group_ids = [(4, team.id)]
        self.assertTrue(self._sees(user, self.conv_b))
        self.assertFalse(self._sees(user, self.conv_a))

    def test_readonly_reads_only_what_is_assigned_to_them(self):
        self.assertTrue(self._sees(self.reader, self.conv_reader))
        self.assertFalse(self._sees(self.reader, self.conv_free))
        with self.assertRaises(AccessError):
            self.conv_free.with_user(self.reader).get_thread_messages()

    # --- writing goes through the actions ---

    def test_agent_cannot_rewrite_a_customer_message(self):
        with self.assertRaises(AccessError):
            self.msg_a.with_user(self.agent).write({'text_content': 'đã sửa'})
        with self.assertRaises(AccessError):
            self.env['zalo.message'].with_user(self.agent).create({
                'conversation_id': self.conv_a.id, 'direction': 'incoming', 'message_type': 'text',
                'text_content': 'tin giả', 'author_type': 'external'})

    def test_agent_cannot_close_by_writing_the_state(self):
        with self.assertRaises(AccessError):
            self.conv_a.with_user(self.agent).write({'state': 'closed'})
        self.assertEqual(self.conv_a.state, 'assigned')

    def test_agent_cannot_assign_by_writing(self):
        with self.assertRaises(AccessError):
            self.conv_a.with_user(self.agent).write({'assigned_agent_id': self.agent2.id})
        self.assertEqual(self.conv_a.assigned_agent_id, self.agent)

    def test_agent_edits_the_customer_profile(self):
        self.conv_a.with_user(self.agent).write({'customer_priority': 'high', 'external_user_phone': '0901234567'})
        self.assertEqual(self.conv_a.external_user_phone, '0901234567')

    def test_supervisor_assigns_from_the_form_through_the_action(self):
        self.conv_free.with_user(self.supervisor).write({'assigned_agent_id': self.agent2.id})
        self.assertEqual(self.conv_free.assigned_agent_id, self.agent2)
        self.assertEqual(self.conv_free.state, 'assigned')
        self.assertIn(self.agent2.partner_id, self.conv_free._mail_channel_id.channel_member_ids.partner_id)
        self.assertTrue(self.env['zalo.chatbot.audit'].search([
            ('conversation_id', '=', self.conv_free.id), ('action', '=', 'conversation_assigned')]))

    # --- a former assignee stops receiving the customer's messages ---

    def _channel_partners(self, conv):
        return conv._mail_channel_id.sudo().channel_member_ids.partner_id

    def test_reassigning_removes_the_former_agent_from_the_channel(self):
        self.conv_free.with_user(self.supervisor).action_assign(self.agent)
        self.assertIn(self.agent.partner_id, self._channel_partners(self.conv_free))
        self.conv_free.with_user(self.supervisor).write({'assigned_agent_id': self.agent2.id})
        self.assertNotIn(self.agent.partner_id, self._channel_partners(self.conv_free))
        self.assertIn(self.agent2.partner_id, self._channel_partners(self.conv_free))

    def test_unassigning_removes_the_former_agent_from_the_channel(self):
        self.conv_free.with_user(self.supervisor).action_assign(self.agent)
        self.conv_free.with_user(self.supervisor).write({'assigned_agent_id': False})
        self.assertNotIn(self.agent.partner_id, self._channel_partners(self.conv_free))
        self.assertEqual(self.conv_free.state, 'open')

    def test_a_former_assignee_who_sees_the_whole_bot_stays(self):
        self.conv_free.with_user(self.supervisor).action_assign(self.supervisor)
        self.conv_free.with_user(self.supervisor).write({'assigned_agent_id': self.agent2.id})
        self.assertIn(self.supervisor.partner_id, self._channel_partners(self.conv_free))
