# -*- coding: utf-8 -*-
"""Model zalo.chatbot.member — phân quyền user trực tiếp vào bot.

TDD Cycle 8: Implement minimum để pass tests.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.2
"""

from odoo import models, fields, api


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
    _zalo_chatbot_member_unique = models.Constraint(
        'UNIQUE(chatbot_id, user_id)',
        'Mỗi user chỉ có 1 member record trong 1 chatbot. '
        'Dùng record cũ hoặc xóa trước khi tạo mới.',
    )
