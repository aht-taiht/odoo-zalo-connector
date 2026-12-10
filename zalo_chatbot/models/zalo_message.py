# -*- coding: utf-8 -*-
"""Model zalo.message — từng tin nhắn trong conversation.

TDD Cycle 7: Implement minimum để pass tests.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.5

v1.1: state chỉ có 4 giá trị (pending/sent/failed/skipped) — bỏ delivered/read
vì Zalo Bot Platform không có webhook delivery report.
"""

from odoo import models, fields, api


class ZaloMessage(models.Model):
    _name = 'zalo.message'
    _description = 'Zalo Chatbot Message'
    _order = 'sent_at desc, id desc'

    conversation_id = fields.Many2one(
        'zalo.conversation',
        string='Conversation',
        required=True,
        ondelete='cascade',
        index=True,
    )

    # ===== Direction =====
    direction = fields.Selection([
        ('incoming', 'Incoming (từ khách)'),
        ('outgoing', 'Outgoing (từ agent)'),
    ], string='Direction', required=True, index=True)

    event_name = fields.Char(
        string='Zalo Event',
        help='message.text.received / message.image.received / ...',
    )
    message_id = fields.Char(
        string='Zalo Message ID',
        index=True,
        help='ID từ Zalo — dùng cho idempotency webhook',
    )

    # ===== Author =====
    author_type = fields.Selection([
        ('external', 'External User'),
        ('agent', 'Agent'),
        ('system', 'System'),
        ('bot', 'Bot'),
    ], string='Author Type', required=True, default='external')
    external_user_id = fields.Char(
        string='External User ID',
        help='Zalo user ID (cho incoming)',
    )
    agent_id = fields.Many2one(
        'res.users',
        string='Agent',
        help='Người gửi (cho outgoing)',
    )

    # ===== Content =====
    message_type = fields.Selection([
        ('text', 'Text'),
        ('photo', 'Photo'),
        ('sticker', 'Sticker'),
        ('voice', 'Voice'),
        ('file', 'File'),
        ('link', 'Link'),
        ('unsupported', 'Unsupported'),
        ('system', 'System'),
    ], string='Message Type', required=True, default='text')
    text_content = fields.Text(string='Text Content')
    photo_url = fields.Char(string='Photo URL')
    photo_caption = fields.Text(string='Photo Caption')
    sticker_id = fields.Char(string='Sticker ID')
    sticker_url = fields.Char(string='Sticker Image URL')
    media_url = fields.Char(
        string='Media URL',
        help='Voice or file URL sent by Zalo. Zalo does not keep it valid for long: '
        'the file itself is stored in the attachments when it could be downloaded.',
    )
    file_name = fields.Char(string='File Name')
    file_size = fields.Integer(string='File Size (bytes)')
    link_url = fields.Char(string='Link URL')
    link_title = fields.Char(string='Link Title')
    link_description = fields.Text(string='Link Description')

    # ===== State =====
    state = fields.Selection([
        ('pending', 'Pending'),
        ('sent', 'Sent'),
        ('failed', 'Failed'),
        ('skipped', 'Skipped (Protected User)'),
    ], string='State', required=True, default='pending', index=True)
    error_code = fields.Integer(string='Error Code')
    error_message = fields.Text(string='Error Message')
    retry_count = fields.Integer(string='Retry Count', default=0)

    # ===== Timing =====
    sent_at = fields.Datetime(string='Sent At', default=fields.Datetime.now)

    # ===== Metadata =====
    zalo_date = fields.Char(
        string='Zalo Timestamp (ms)',
        help='Timestamp gốc từ Zalo (milliseconds) ở dạng string. '
        'Dùng Char thay vì Integer vì Unix epoch ms > 2^31 (PG Integer max).',
    )
    is_protected_content = fields.Boolean(
        string='Protected Content',
        help='True nếu content bị mask (user bảo vệ)',
    )
    processing_time_ms = fields.Integer(string='Processing Time (ms)')

    company_id = fields.Many2one(
        'res.company',
        string='Công ty',
        related='conversation_id.company_id',
        store=True,
    )

    attachment_ids = fields.Many2many(
        'ir.attachment', 'zalo_message_attachment_rel', 'message_id', 'attachment_id',
        string='Attachments',
        help='Files of this message, attached to the conversation (same access).',
    )

    # ===== Mail mirror (Cycle 45d - Task 2) =====
    mail_message_id = fields.Many2one(
        'mail.message',
        string='Mail Message',
        ondelete='set null',
        help='Mirror link to canonical mail.message record.',
    )

    # ===== SQL Constraints (Odoo 19: dùng models.Constraint) =====
    _zalo_message_unique_zalo_id = models.Constraint(
        'UNIQUE(conversation_id, message_id)',
        'Mỗi message_id chỉ tồn tại 1 lần trong conversation (idempotency).',
    )

    # ===== Overrides =====
    @api.model_create_multi
    def create(self, vals_list):
        """Update conversation.unread_count khi tạo incoming message.

        Logic:
        - Incoming → tăng unread_count
        - Outgoing → reset unread_count = 0 (agent reply xem như đã đọc)
        """
        records = super().create(vals_list)

        for msg in records:
            conv = msg.conversation_id
            if msg.direction == 'incoming':
                # Unread increment
                vals = {
                    'unread_count': conv.unread_count + 1,
                    'last_message_at': msg.sent_at,
                    'last_message_preview': (msg.text_content or '')[:100],
                    'last_message_direction': 'incoming',
                    'message_count': conv.message_count + 1,
                }
                # "waiting" = waiting for the customer: their reply hands the
                # conversation back to the agent (or the queue).
                if conv.state == 'waiting':
                    vals['state'] = 'assigned' if conv.assigned_agent_id else 'open'
                conv.sudo().write(vals)
            elif msg.direction == 'outgoing':
                conv.sudo().write({
                    'unread_count': 0,  # Agent đã reply → reset unread
                    'last_message_at': msg.sent_at,
                    'last_message_preview': (msg.text_content or '')[:100],
                    'last_message_direction': 'outgoing',
                    'message_count': conv.message_count + 1,
                    'state': 'waiting',  # Sau khi agent reply → chờ customer
                })

        return records
