# -*- coding: utf-8 -*-
"""Auto-assignment runs when a customer writes (review of 2.3.1).

Before, the bot form offered an assignment mode and the store page advertised
it, but nothing called it: every conversation stayed in the queue. Eligible
agents also ignored roles given through an implied group, and counted
someone whose own member record is read-only.
"""
from odoo.tests import tagged

from .test_security_hardening import _ZaloCase, _user


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestAutoAssignOnMessage(_ZaloCase):

    def _webhook(self, customer, message_id):
        self.bot_a.process_incoming({'event_name': 'message.text.received', 'message': {
            'message_id': message_id, 'text': 'Chào shop', 'date': 1796906541892,
            'chat': {'chat_type': 'PRIVATE', 'id': customer},
            'from': {'id': customer, 'display_name': 'Khách mới'}}})
        return self.env['zalo.conversation'].search(
            [('chatbot_id', '=', self.bot_a.id), ('external_user_id', '=', customer)])

    def test_new_customer_is_assigned_to_an_agent(self):
        self.bot_a.auto_assign_mode = 'round_robin'
        conv = self._webhook('auto_new', 'auto_0001')
        self.assertIn(conv.assigned_agent_id, self.agent | self.supervisor)
        self.assertEqual(conv.state, 'assigned')
        self.assertIn(conv.assigned_agent_id.partner_id, conv._mail_channel_id.channel_member_ids.partner_id)
        self.assertTrue(self.env['zalo.chatbot.audit'].search([
            ('conversation_id', '=', conv.id), ('action', '=', 'conversation_assigned'),
            ('actor_type', '=', 'system')]))

    def test_manual_mode_leaves_the_conversation_in_the_queue(self):
        self.bot_a.auto_assign_mode = 'none'
        conv = self._webhook('auto_manual', 'auto_0002')
        self.assertFalse(conv.assigned_agent_id)
        self.assertEqual(conv.state, 'open')

    def test_an_assigned_conversation_keeps_its_agent(self):
        self.bot_a.auto_assign_mode = 'round_robin'
        self.conv_a.sudo().write({'assigned_agent_id': self.supervisor.id})
        self._webhook('hard_cust_a', 'auto_0003')
        self.assertEqual(self.conv_a.assigned_agent_id, self.supervisor)

    def test_role_through_an_implied_group_counts(self):
        team = self.env['res.groups'].create({'name': 'Auto team'})
        lead = self.env['res.groups'].create({'name': 'Auto lead', 'implied_ids': [(4, team.id)]})
        self.env['zalo.chatbot.group.access'].create({'chatbot_id': self.bot_b.id, 'group_id': team.id, 'role': 'agent'})
        user = _user(self.env, 'auto_lead_user', ['zalo_chatbot.group_agent'])
        user.group_ids = [(4, lead.id)]
        self.assertIn(user, self.bot_b._get_eligible_agents())

    def test_read_only_member_is_not_eligible_through_a_group(self):
        team = self.env['res.groups'].create({'name': 'Auto team RO'})
        self.env['zalo.chatbot.group.access'].create({'chatbot_id': self.bot_b.id, 'group_id': team.id, 'role': 'agent'})
        user = _user(self.env, 'auto_ro_user', ['zalo_chatbot.group_readonly'])
        user.group_ids = [(4, team.id)]
        self.env['zalo.chatbot.member'].create({'chatbot_id': self.bot_b.id, 'user_id': user.id, 'role': 'readonly'})
        self.assertNotIn(user, self.bot_b._get_eligible_agents())

    def test_auto_assignment_cannot_be_called_remotely(self):
        from odoo.exceptions import AccessError
        from odoo.service.model import get_public_method
        with self.assertRaises(AccessError):
            get_public_method(self.env['zalo.chatbot'], 'auto_assign_conversation')
