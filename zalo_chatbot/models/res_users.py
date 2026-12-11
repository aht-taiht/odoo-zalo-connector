# -*- coding: utf-8 -*-
"""Extension cho res.users — computed fields cho Zalo Chatbot.

TDD Cycle 20: Implement fields từ FRS §2.7:
- zalo_chatbot_ids: Many2many chatbot user có quyền (member + group)
- zalo_conversation_count: Integer, số conv assigned cho user

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.7
"""

from odoo import models, fields, api


class ResUsers(models.Model):
    _inherit = 'res.users'

    zalo_chatbot_ids = fields.Many2many(
        'zalo.chatbot',
        string='Accessible Zalo Chatbots',
        compute='_compute_zalo_chatbot_ids',
        help='Danh sách chatbot user có quyền truy cập '
             '(resolve từ zalo.chatbot.member + zalo.chatbot.group.access).',
    )

    zalo_conversation_count = fields.Integer(
        string='Zalo Conversation Count',
        compute='_compute_zalo_conv_count',
        help='Số conversation đang assigned cho user này '
             '(state in [assigned, waiting]).',
    )

    @api.depends_context('uid')
    def _compute_zalo_chatbot_ids(self):
        """Resolve chatbots user có quyền.

        Resolution logic:
        1. Member path (per-user): direct grant
        2. Group path (per-group): resolve qua res.groups.users
        3. Merge + dedup (Many2many tự handle)

        Filter:
        - Chỉ lấy member record active=True
        - Group access active=True

        Spec: FRS §2.7
        """
        Member = self.env['zalo.chatbot.member']
        GroupAccess = self.env['zalo.chatbot.group.access']

        for user in self:
            # Path 1: direct member
            member_of = Member.sudo().search([
                ('user_id', '=', user.id),
                ('active', '=', True),
            ]).mapped('chatbot_id')

            # Path 2: qua group membership
            # Odoo 18: user.groups_id đã gồm cả nhóm kéo theo qua implied_ids
            # (Odoo 19 dùng user.all_group_ids)
            group_of = GroupAccess.sudo().search([
                ('group_id', 'in', user.groups_id.ids),
                ('active', '=', True),
            ]).mapped('chatbot_id')

            # Merge (Many2many tự dedup)
            user.zalo_chatbot_ids = member_of | group_of

    @api.model
    def _notify_channel(self, title, body, **kwargs):
        """Push notification tới user qua bus.bus.

        Cycle 22d helper: gọi từ _cron_notify_stale_unassigned.
        Spec: FRS §7.4
        """
        self.ensure_one()
        try:
            # simple_notification on the user's own partner channel is shown
            # as a toast by the web client (bus simple_notification service).
            self.env['bus.bus'].sudo()._sendone(
                self.partner_id, 'simple_notification', {
                    'title': title,
                    'message': body,
                    'type': 'warning',
                    'sticky': False,
                },
            )
        except Exception:
            _logger = __import__('logging').getLogger(__name__)
            _logger.warning(
                "Failed to notify user %s for stale conv", self.login,
                exc_info=True,
            )

    @api.depends_context('uid')
    def _compute_zalo_conv_count(self):
        """Count conversations đang active cho user.

        Spec FRS §2.7: filter `state in ['assigned', 'waiting']` — tức là:
        - assigned: agent đang phụ trách, có thể reply
        - waiting: chờ customer phản hồi (sau khi agent reply)
        - KHÔNG tính: open (unassigned), closed, archived
        """
        Conversation = self.env['zalo.conversation']

        for user in self:
            user.zalo_conversation_count = Conversation.sudo().search_count([
                ('assigned_agent_id', '=', user.id),
                ('state', 'in', ['assigned', 'waiting']),
            ])
