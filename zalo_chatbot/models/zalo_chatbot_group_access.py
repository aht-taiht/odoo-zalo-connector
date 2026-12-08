# -*- coding: utf-8 -*-
"""Model zalo.chatbot.group.access — phân quyền group vào bot.

TDD Cycle 9: Implement minimum để pass tests.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.3
"""

from odoo import models, fields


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

    # ===== SQL Constraints (Odoo 19: dùng models.Constraint) =====
    _zalo_chatbot_group_access_unique = models.Constraint(
        'UNIQUE(chatbot_id, group_id)',
        'Mỗi group chỉ có 1 access record trong 1 chatbot. '
        'Dùng record cũ hoặc xóa trước khi tạo mới.',
    )
