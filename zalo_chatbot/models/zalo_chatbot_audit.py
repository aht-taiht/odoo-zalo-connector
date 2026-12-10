# -*- coding: utf-8 -*-
"""Model zalo.chatbot.audit — audit log mọi action.

TDD Cycle 10: Implement minimum để pass tests.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.6

Lưu ý compliance:
- Tuân thủ NĐ13/2023/NĐ-CP — log mọi action trên data user
- IP address + user_agent để audit security incident
- details (JSON) chứa action-specific data
"""

from odoo import models, fields, api


class ZaloChatbotAudit(models.Model):
    _name = 'zalo.chatbot.audit'
    _description = 'Zalo Chatbot Audit Log'
    _order = 'created_at desc, id desc'
    _log_access = False  # Không log thêm action (vì chính model này là audit)

    chatbot_id = fields.Many2one(
        'zalo.chatbot',
        string='Chatbot',
        required=True,
        ondelete='cascade',
        index=True,
    )
    conversation_id = fields.Many2one(
        'zalo.conversation',
        string='Conversation',
        ondelete='set null',  # Giữ audit log kể cả khi xóa conversation
        index=True,
    )

    action = fields.Selection(
        selection='_get_action_selection',
        string='Action',
        required=True,
        index=True,
    )

    # ===== Actor =====
    actor_id = fields.Many2one(
        'res.users',
        string='Actor',
        ondelete='set null',
        help='User thực hiện action (False nếu system/webhook)',
    )
    actor_type = fields.Selection([
        ('user', 'User'),
        ('system', 'System (cron/auto)'),
        ('webhook', 'Webhook'),
    ], string='Actor Type', required=True, default='user')

    # ===== Details =====
    details = fields.Text(
        string='Details (JSON)',
        help='Action-specific data ở dạng JSON string',
    )
    ip_address = fields.Char(string='IP Address')
    user_agent = fields.Char(string='User Agent')

    # ===== Timing =====
    created_at = fields.Datetime(
        string='Created At',
        default=fields.Datetime.now,
        required=True,
        index=True,
    )

    company_id = fields.Many2one(
        'res.company',
        string='Công ty',
        related='chatbot_id.company_id',
        store=True,
    )

    @api.model
    def _get_action_selection(self):
        """Danh sách actions cần log.

        Theo FRS §2.6:
        - config_created, config_updated, webhook_registered
        - message_received, message_sent, message_failed
        - conversation_assigned, conversation_claimed, conversation_closed, conversation_reopened
        - permission_changed
        - login_success, login_failed
        """
        return [
            ('config_created', 'Config Created'),
            ('config_updated', 'Config Updated'),
            ('webhook_registered', 'Webhook Registered'),
            ('message_received', 'Message Received'),
            ('message_sent', 'Message Sent'),
            ('message_failed', 'Message Failed'),
            ('message_deleted', 'Message Deleted'),
            ('conversation_assigned', 'Conversation Assigned'),
            ('conversation_claimed', 'Conversation Claimed'),
            ('conversation_closed', 'Conversation Closed'),
            ('conversation_reopened', 'Conversation Reopened'),
            ('permission_changed', 'Permission Changed'),
            ('login_success', 'Login Success'),
            ('login_failed', 'Login Failed'),
        ]
