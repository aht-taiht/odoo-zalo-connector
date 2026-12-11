# -*- coding: utf-8 -*-
"""Model zalo.chatbot.group.access — phân quyền group vào bot.

TDD Cycle 9: Implement minimum để pass tests.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.3
"""

from odoo import api, models, fields

from .zalo_chatbot_member import ROLE_GROUPS


class ZaloChatbotGroupAccess(models.Model):
    _name = 'zalo.chatbot.group.access'
    _description = 'Zalo Chatbot Group Access (per-group role)'

    chatbot_id = fields.Many2one(
        'zalo.chatbot',
        string='Chatbot',
        required=True,
        ondelete='cascade',
        index=True,
    )
    group_id = fields.Many2one(
        'res.groups',
        domain=[('share', '=', False)],
        string='Group',
        required=True,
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
    # Odoo 18 has no models.Constraint; same database name as on 19.0.
    _sql_constraints = [(
        'zalo_chatbot_group_access_unique',
        'UNIQUE(chatbot_id, group_id)',
        'Mỗi group chỉ có 1 access record trong 1 chatbot. '
        'Dùng record cũ hoặc xóa trước khi tạo mới.',
    )]

    @api.model_create_multi
    def create(self, vals_list):
        accesses = super().create(vals_list)
        accesses._sync_role_groups()
        return accesses

    def write(self, vals):
        res = super().write(vals)
        if {'role', 'group_id', 'active'} & set(vals):
            self._sync_role_groups()
        return res

    def _sync_role_groups(self):
        """Make the granted group imply the Zalo group of its role, so its
        members get the matching record rules."""
        for access in self.filtered('active'):
            if access.group_id.share:
                # Portal/public groups cannot hold internal groups.
                continue
            group = self.env.ref(ROLE_GROUPS[access.role])
            # Odoo 18 calls the transitive closure trans_implied_ids (all_implied_ids on 19).
            if access.group_id != group and group not in access.group_id.trans_implied_ids:
                access.group_id.sudo().write({'implied_ids': [(4, group.id)]})
