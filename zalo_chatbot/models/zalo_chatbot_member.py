# -*- coding: utf-8 -*-
"""Model zalo.chatbot.member — phân quyền user trực tiếp vào bot.

TDD Cycle 8: Implement minimum để pass tests.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.2
"""

from odoo import models, fields, api

# Odoo group whose record rules match a per-bot role. Every one of these
# rules is limited to the bots the user belongs to, so the sync never widens
# access beyond what the role grants. The global "Admin" group (all bots of the
# company, bot configuration) is deliberately not synced: a bot admin gets the
# Supervisor tier; global administrators are chosen in the user settings.
ROLE_GROUPS = {
    'admin': 'zalo_chatbot.group_supervisor',
    'supervisor': 'zalo_chatbot.group_supervisor',
    'agent': 'zalo_chatbot.group_agent',
    'readonly': 'zalo_chatbot.group_readonly',
}


class ZaloChatbotMember(models.Model):
    _name = 'zalo.chatbot.member'
    _description = 'Zalo Chatbot Member (per-user access)'

    chatbot_id = fields.Many2one(
        'zalo.chatbot',
        string='Chatbot',
        required=True,
        ondelete='cascade',
        index=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='User',
        required=True,
        domain=[('share', '=', False)],
        ondelete='cascade',
        index=True,
    )
    role = fields.Selection([
        ('admin', 'Admin'),
        ('supervisor', 'Supervisor'),
        ('agent', 'Agent'),
        ('readonly', 'Read-Only'),
    ], string='Role', required=True, default='agent')

    active = fields.Boolean(string='Active', default=True)
    added_at = fields.Datetime(
        string='Added At',
        default=fields.Datetime.now,
        required=True,
    )
    added_by = fields.Many2one(
        'res.users',
        string='Added By',
        default=lambda self: self.env.user,
    )

    company_id = fields.Many2one(
        'res.company',
        string='Công ty',
        related='chatbot_id.company_id',
        store=True,
    )

    # ===== SQL Constraints =====
    # Odoo 18 has no models.Constraint. Same database name as the 19.0 branch:
    # zalo_chatbot_member_zalo_chatbot_member_unique.
    _sql_constraints = [(
        'zalo_chatbot_member_unique',
        'UNIQUE(chatbot_id, user_id)',
        'Mỗi user chỉ có 1 member record trong 1 chatbot. '
        'Dùng record cũ hoặc xóa trước khi tạo mới.',
    )]

    @api.model_create_multi
    def create(self, vals_list):
        members = super().create(vals_list)
        members._sync_role_groups()
        return members

    def write(self, vals):
        res = super().write(vals)
        if {'role', 'user_id', 'active'} & set(vals):
            self._sync_role_groups()
        return res

    def _sync_role_groups(self):
        """Give each member the Zalo group of their role.

        Record rules are attached to these groups; a role without its group
        would show the user nothing. Groups are only added, never removed:
        the user may hold them through another bot.
        """
        for member in self.filtered('active'):
            group = self.env.ref(ROLE_GROUPS[member.role])
            # Odoo 18: groups_id already holds the implied groups.
            if group not in member.user_id.groups_id:
                member.user_id.sudo().write({'groups_id': [(4, group.id)]})
