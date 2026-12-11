# -*- coding: utf-8 -*-
"""Model zalo.message — từng tin nhắn trong conversation.

TDD Cycle 7: Implement minimum để pass tests.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.5

v1.1: state chỉ có 4 giá trị (pending/sent/failed/skipped) — bỏ delivered/read
vì Zalo Bot Platform không có webhook delivery report.
"""

import json

from odoo import _, api, fields, models
from odoo.exceptions import AccessDenied, AccessError


def check_internal_links(env, fields_, vals_list):
    """Links that decide what a delete takes with it (it runs as superuser)
    are set by the module's own code only, which runs as superuser."""
    if env.su:
        return
    forged = sorted({name for vals in vals_list for name in fields_ if name in vals})
    if forged:
        raise AccessError(_("Only Zalo Chatbot itself may set: %s") % ", ".join(forged))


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

    # ===== SQL Constraints =====
    # Odoo 18 has no models.Constraint; same database name as on 19.0.
    _sql_constraints = [(
        'zalo_message_unique_zalo_id',
        'UNIQUE(conversation_id, message_id)',
        'Mỗi message_id chỉ tồn tại 1 lần trong conversation (idempotency).',
    )]

    # ===== Overrides =====
    _INTERNAL_LINKS = ('message_id', 'mail_message_id', 'attachment_ids')

    @api.model_create_multi
    def create(self, vals_list):
        """Update conversation.unread_count khi tạo incoming message.

        Logic:
        - Incoming → tăng unread_count
        - Outgoing → reset unread_count = 0 (agent reply xem như đã đọc)
        """
        check_internal_links(self.env, self._INTERNAL_LINKS, vals_list)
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
            elif msg.direction == 'outgoing' and msg.state == 'sent':
                msg._apply_sent_to_conversation()

        return records

    def _apply_sent_to_conversation(self):
        """A reply Zalo took: the conversation now waits for the customer.

        Not before: a refused reply must leave it with the agent, unread count
        included, or the inbox shows it as answered.
        """
        for msg in self:
            conv = msg.conversation_id
            if not conv.first_response_at and msg.sent_at:
                asked = self.sudo().search([
                    ('conversation_id', '=', conv.id), ('direction', '=', 'incoming'),
                    ('sent_at', '!=', False)], order='sent_at asc, id asc', limit=1)
                if asked and asked.sent_at <= msg.sent_at:
                    conv.sudo().write({
                        'first_response_at': msg.sent_at,
                        'first_response_time_seconds': int((msg.sent_at - asked.sent_at).total_seconds()),
                    })
            conv.sudo().write({
                'unread_count': 0,  # Agent đã reply → reset unread
                'last_message_at': msg.sent_at,
                'last_message_preview': (msg.text_content or '')[:100],
                'last_message_direction': 'outgoing',
                'message_count': conv.message_count + 1,
                'state': 'waiting',  # Sau khi agent reply → chờ customer
            })

    def write(self, vals):
        check_internal_links(self.env, self._INTERNAL_LINKS, [vals])
        newly_sent = self.browse()
        if vals.get('state') == 'sent':
            newly_sent = self.filtered(lambda m: m.direction == 'outgoing' and m.state != 'sent')
        result = super().write(vals)
        newly_sent._apply_sent_to_conversation()
        return result

    def unlink(self):
        """Odoo's copies of a message go with it: its files, the copy posted in
        Discuss and the webhook payload kept by the job that processed it.

        Only what belongs to the conversation goes: files attached to it or to
        its Discuss channel, and the copy posted in that channel.

        Zalo keeps its own copy: the Bot API cannot delete or recall a message.
        """
        messages = self.sudo()
        attachments = self.env['ir.attachment']
        mirrors = self.env['mail.message']
        for msg in messages:
            channel = msg.conversation_id._mail_channel_id
            homes = {('zalo.conversation', msg.conversation_id.id)}
            if channel:
                homes.add(('discuss.channel', channel.id))
            attachments |= msg.attachment_ids.filtered(lambda a: (a.res_model, a.res_id) in homes)
            mirror = msg.mail_message_id
            if channel and mirror.model == 'discuss.channel' and mirror.res_id == channel.id:
                mirrors |= mirror
        zalo_ids = [mid for mid in messages.mapped('message_id') if mid and len(mid) >= 8]
        conversations = messages.conversation_id
        result = super().unlink()
        mirrors.exists().sudo().unlink()
        attachments.exists().sudo().unlink()
        self._forget_webhook_payloads(zalo_ids)
        conversations.exists()._refresh_last_message()
        return result

    def _forget_webhook_payloads(self, zalo_ids):
        """Delete the jobs whose payload carried these Zalo messages.

        queue_job gives no group the right to delete jobs, hence sudo.
        """
        if not zalo_ids:
            return
        Job = self.env['queue.job'].sudo()
        for zalo_id in zalo_ids:
            jobs = Job.search([
                ('model_name', '=', 'zalo.chatbot'),
                ('method_name', '=', 'process_incoming'),
                ('args', 'ilike', zalo_id),
            ])
            # ilike matches substrings: keep the jobs of other messages.
            jobs.filtered(lambda job: self._job_message_id(job) == zalo_id).unlink()
        self.env['zalo.message.detail'].sudo().search([('zalo_message_id', 'in', zalo_ids)]).unlink()

    @staticmethod
    def _job_message_id(job):
        """Zalo message id in the webhook payload a job was given."""
        payload = (job.args or [None])[0]
        if not isinstance(payload, dict):
            return None
        inner = payload['result'] if isinstance(payload.get('result'), dict) else payload
        return (inner.get('message') or {}).get('message_id')

    def action_delete_from_odoo(self):
        """Delete these messages from Odoo; Supervisors and Admins of the bot only.

        The audit log keeps who deleted what kind of message and when, not
        what it said.
        """
        try:
            self.sudo().conversation_id._check_user_access('delete')
        except AccessDenied as e:
            raise AccessError(e.args[0] if e.args else _("Access Denied")) from None
        Audit = self.env['zalo.chatbot.audit'].sudo()
        for msg in self.sudo():
            Audit.create({
                'chatbot_id': msg.conversation_id.chatbot_id.id,
                'conversation_id': msg.conversation_id.id,
                'action': 'message_deleted',
                'actor_id': self.env.user.id,
                'actor_type': 'user',
                'details': json.dumps({
                    'message_type': msg.message_type,
                    'direction': msg.direction,
                    'sent_at': fields.Datetime.to_string(msg.sent_at) if msg.sent_at else None,
                }),
            })
        self.sudo().unlink()
        return True

