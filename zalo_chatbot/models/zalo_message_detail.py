# -*- coding: utf-8 -*-
"""Zalo-specific message metadata (Cycle 45d).

Stores fields that don't fit on zalo.message or mail.message directly:
- zalo_message_id (unique per chatbot)
- event_name (e.g., "message.text.received")
- is_protected_content (NĐ13/2023)
- zalo_date (ms timestamp from Zalo)
"""
from odoo import models, fields


class ZaloMessageDetail(models.Model):
    _name = 'zalo.message.detail'
    _description = 'Zalo Message Detail (Zalo-specific fields)'
    _log_access = False

    mail_message_id = fields.Many2one(
        'mail.message',
        string='Mail Message',
        required=True,
        ondelete='cascade',
        index=True,
    )
    chatbot_id = fields.Many2one(
        'zalo.chatbot',
        string='Chatbot',
        required=True,
        ondelete='cascade',
    )
    zalo_message_id = fields.Char(
        string='Zalo Message ID',
        help='Unique ID từ Zalo (idempotency key)',
    )
    event_name = fields.Selection([
        ('message.text.received', 'Text Received'),
        ('message.image.received', 'Image Received'),
        ('message.sticker.received', 'Sticker Received'),
        ('message.unsupported.received', 'Unsupported (Protected)'),
    ], string='Event Name')
    is_protected_content = fields.Boolean(
        string='Protected Content',
        help='User thuộc nhóm bảo vệ theo NĐ13/2023',
    )
    zalo_date = fields.Char(
        string='Zalo Date (ms)',
        help='Timestamp từ Zalo (milliseconds since epoch). Dùng Char vì '
             'Unix epoch ms > 2^31 (PG Integer max).',
    )
    external_user_id = fields.Char(
        string='External User ID',
        help='Zalo user ID gửi message',
    )

    # Odoo 18 has no models.Constraint; same database name as on 19.0.
    _sql_constraints = [(
        'zalo_message_id_unique',
        'UNIQUE(chatbot_id, zalo_message_id)',
        'Zalo message ID phải unique trong 1 chatbot (idempotency).',
    )]
