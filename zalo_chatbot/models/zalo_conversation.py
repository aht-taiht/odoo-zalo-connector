# -*- coding: utf-8 -*-
"""Model zalo.conversation — mỗi thread chat với 1 external user.

TDD Cycles 5-6: Implement minimum để pass tests.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.4
"""

import json
import logging
import mimetypes

from markupsafe import Markup, escape

from odoo import models, fields, api, _
from odoo.exceptions import AccessDenied, AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)


class ZaloConversation(models.Model):
    _name = 'zalo.conversation'
    _description = 'Zalo Chatbot Conversation'
    _order = 'last_message_at desc, id desc'
    _rec_name = 'name'

    name = fields.Char(
        string='Tên cuộc hội thoại',
        compute='_compute_name',
        store=True,
        readonly=False,
    )

    chatbot_id = fields.Many2one(
        'zalo.chatbot',
        string='Chatbot',
        required=True,
        ondelete='cascade',
        index=True,
    )

    # ===== External user info =====
    external_user_id = fields.Char(
        string='Zalo User ID',
        required=False,
        index=True,
        help='Zalo user ID từ webhook (from.id). Optional để cho phép tạo '
             'conv placeholder trước khi nhận webhook; create() sẽ skip '
             'auto-create discuss.channel nếu thiếu external_user_id.',
    )
    external_user_name = fields.Char(
        string='Tên hiển thị',
        help='Tên hiển thị từ Zalo',
    )
    external_user_avatar = fields.Char(string='Avatar URL')
    external_user_phone = fields.Char(string='Số điện thoại')
    partner_id = fields.Many2one(
        'res.partner',
        string='Liên hệ Odoo',
        help='res.partner mapping với user Zalo (nếu có)',
    )

    # ===== State =====
    state = fields.Selection(
        selection=[
            ('open', 'Open'),
            ('assigned', 'Assigned'),
            ('waiting', 'Waiting Customer'),
            ('closed', 'Closed'),
            ('archived', 'Archived'),
        ],
        string='Trạng thái',
        default='open',
        required=True,
        index=True,
        group_expand='_group_expand_states',
    )
    close_reason = fields.Selection([
        ('resolved', 'Resolved'),
        ('waiting_customer', 'Waiting Customer'),
        ('spam', 'Spam'),
        ('unreachable', 'Customer Unreachable'),
        ('other', 'Other'),
    ], string='Lý do đóng')
    closed_at = fields.Datetime(string='Closed At')
    closed_by = fields.Many2one('res.users', string='Closed By')

    # ===== Assignment =====
    assigned_agent_id = fields.Many2one(
        'res.users',
        string='Agent phụ trách',
        index=True,
    )
    assigned_at = fields.Datetime(string='Assigned At')
    assigned_by = fields.Many2one('res.users', string='Assigned By')

    # ===== Activity =====
    last_message_at = fields.Datetime(
        string='Last Message',
        default=fields.Datetime.now,
        index=True,
    )
    last_message_preview = fields.Char(string='Last Message Preview')
    last_message_direction = fields.Selection([
        ('incoming', 'Incoming'),
        ('outgoing', 'Outgoing'),
    ], string='Last Direction')
    unread_count = fields.Integer(
        string='Unread',
        default=0,
    )

    # ===== Customer info =====
    is_protected_user = fields.Boolean(
        string='Protected User',
        help='User thuộc nhóm bảo vệ (NĐ13/2023/NĐ-CP)',
    )
    stale_alert_sent_at = fields.Datetime(
        string='Unassigned Alert Sent', readonly=True, copy=False,
        help='When supervisors were told nobody had taken this conversation; cleared when it goes back to the queue.',
    )
    customer_priority = fields.Selection([
        ('low', 'Low'),
        ('normal', 'Normal'),
        ('high', 'High'),
        ('vip', 'VIP'),
    ], string='Priority', default='normal')
    customer_tags = fields.Many2many(
        'res.partner.category',
        string='Customer Tags',
    )

    # ===== Stats =====
    message_count = fields.Integer(string='Message Count', default=0)
    first_response_at = fields.Datetime(string='First Response At')
    first_response_time_seconds = fields.Integer(
        string='First Response Time (s)',
    )
    total_response_time_seconds = fields.Integer(
        string='Total Response Time (s)',
    )

    # ===== Misc =====
    active = fields.Boolean(string='Active', default=True)
    company_id = fields.Many2one(
        'res.company',
        string='Công ty',
        related='chatbot_id.company_id',
        store=True,
    )

    # ===== Discuss channel mirror (Cycle 45 - Task 1) =====
    # Odoo 19 đã đổi tên ``mail.channel`` thành ``discuss.channel``
    # (xem ``odoo/addons/mail/models/discuss/discuss_channel.py``).
    # Field này dùng để integrate zalo.conversation với Discuss UI
    # và mirror zalo.message ↔ mail.message trong các task sau.
    _mail_channel_id = fields.Many2one(
        'discuss.channel',
        string='Discuss Channel',
        ondelete='set null',
        index='btree_not_null',  # searched on every post in every Discuss channel
        help='Discuss channel tự động tạo cho conversation này. '
             'Dùng để integrate với mail.message + Discuss UI.',
    )

    # ===== Linked Odoo user (Cycle 45d - Task 5) =====
    linked_user_id = fields.Many2one(
        'res.users',
        string='Linked Odoo User',
        compute='_compute_linked_user_id',
        help='User Odoo đã đăng ký qua Zalo SSO với cùng Zalo ID. '
             'Trống nếu chưa có Odoo account.',
    )

    def _group_expand_states(self, states, domain):
        """Inbox columns in workflow order, empty ones included (archived
        conversations stay out of the board)."""
        return ['open', 'assigned', 'waiting', 'closed']

    # ===== CRUD (Cycle 45 - Task 1) =====

    @api.model_create_multi
    def create(self, vals_list):
        """Override create để auto-create discuss.channel cho mỗi conv.

        Task 1 (Cycle 45d):
        - Tạo discuss.channel với channel_type='group' cho mỗi conv mới.
          Dùng 'group' (KHÔNG phải 'chat') vì:
            1. 'chat' bị Odoo giới hạn CỨNG 2 member → không thể thêm agent
               được assign vào (xem action_assign / B2).
            2. 'chat' kích hoạt OdooBot tự động trả lời ("Sorry I'm sleepy...")
               làm bẩn thread. 'group' không bị OdooBot can thiệp.
        - Channel có admin partner làm member khởi tạo; agent được thêm khi
          action_assign (conv do agent tự claim/được assign sau).
        - Bypass subscribe follow vì ta không muốn Odoo tự subscribe current user.
        """
        from .zalo_message import check_internal_links
        check_internal_links(self.env, ('_mail_channel_id',), vals_list)
        convs = super().create(vals_list)
        Channel = self.env['discuss.channel']
        for conv in convs:
            if conv._mail_channel_id or not conv.external_user_id:
                continue
            channel = Channel.sudo().create({
                'name': conv.external_user_name or f"Zalo {conv.external_user_id}",
                'channel_type': 'group',
                'description': f"Chat với Zalo user {conv.external_user_id}",
                'channel_member_ids': [
                    (0, 0, {
                        'partner_id': self.env.ref('base.partner_admin').id,
                    }),
                ],
            })
            # sudo() cả write — khớp với sudo() ở channel.create() phía trên
            # để tránh access error khi caller không phải admin (vd: portal user,
            # test runner dùng env['base.user_demo']).
            conv.sudo()._mail_channel_id = channel.id
        return convs

    # ===== Computed =====
    @api.depends('external_user_name')
    def _compute_name(self):
        """Auto-generate name nếu chưa set."""
        for r in self:
            if not r.name:
                r.name = r.external_user_name or f"User {r.external_user_id}"

    @api.depends('external_user_id')
    def _compute_linked_user_id(self):
        """Tìm res.users đã SSO với cùng Zalo ID."""
        for r in self:
            r.linked_user_id = r._find_linked_odoo_user()

    def _find_linked_odoo_user(self):
        """Tìm res.users đã SSO với cùng Zalo ID. Trả về False nếu không có."""
        self.ensure_one()
        # oauth_uid comes from auth_oauth, which is not a dependency: without
        # it there is simply no linked Odoo account.
        if not self.external_user_id or 'oauth_uid' not in self.env['res.users']._fields:
            return False
        user = self.env['res.users'].sudo().search([
            ('oauth_uid', '=', self.external_user_id),
        ], limit=1)
        return user or False

    # ===== Service methods (Cycle 12) =====

    def _check_user_access(self, operation='read'):
        """Check permission cho operation trên conversation.

        Cycle 12: TDD - implement minimum để pass tests.

        Note: Tên method là `_check_user_access` (KHÔNG phải `_check_access`)
        vì Odoo 19 ORM đã có internal `_check_access` ở base class.
        Đặt tên giống sẽ SHADOW method gốc → gây TypeError.

        Spec: FRS §6.1, §6.3
        - admin/supervisor: full access
        - agent: read+write conv của mình, read unassigned
        - readonly: chỉ read conv của mình
        - no access: từ chối tất cả

        Args:
            operation: 'read' / 'write' / 'assign' / 'delete'

        Raises:
            AccessDenied: nếu user không có quyền

        Returns:
            True nếu OK
        """
        user = self.env.user
        # Read the facts as superuser: this method is the access decision, it
        # must answer with AccessDenied rather than trip over record rules.
        for conv in self.sudo():
            role = conv.chatbot_id._get_user_role(user)

            # No access at all
            if not role:
                raise AccessDenied(
                    _("Bạn không có quyền truy cập chatbot '%s'.") % conv.chatbot_id.name
                )

            # Admin / Supervisor: full access
            if role in ('admin', 'supervisor'):
                continue  # OK for all operations

            # Readonly: reads what is assigned to them, nothing else
            if role == 'readonly':
                if operation == 'read' and conv.assigned_agent_id == user:
                    continue
                if operation == 'read':
                    raise AccessDenied(_("Bạn chỉ xem được conversation được giao cho mình."))
                raise AccessDenied(
                    _("Role Read-Only chỉ được xem, không thể %s.") % operation
                )

            # Agent: read+write conv của mình, read unassigned
            if role == 'agent':
                if operation == 'delete':
                    raise AccessDenied(
                        _("Chỉ Supervisor/Admin mới xoá được tin nhắn.")
                    )
                if operation == 'assign':
                    raise AccessDenied(
                        _("Chỉ Supervisor/Admin mới có quyền assign conversation.")
                    )
                if operation == 'read':
                    # OK nếu assigned to mình hoặc unassigned
                    if not conv.assigned_agent_id or conv.assigned_agent_id == user:
                        continue
                    raise AccessDenied(
                        _("Bạn không phụ trách conversation này.")
                    )
                if operation == 'write':
                    # OK chỉ khi assigned to mình
                    if conv.assigned_agent_id == user:
                        continue
                    raise AccessDenied(
                        _("Bạn chỉ có thể sửa conversation được assign cho mình.")
                    )

        return True

    # ===== Action methods (Cycle 13) =====

    def action_assign(self, agent):
        """Assign conversation cho agent.

        Cycle 13: TDD - implement minimum để pass tests.

        Args:
            agent: res.users record

        Side effects:
        - Set assigned_agent_id, assigned_at, assigned_by, state='assigned'
        - Write audit log 'conversation_assigned'
        """
        # Permission check (dùng access model riêng, không phụ thuộc Odoo ACL)
        self._check_user_access('assign')

        for conv in self:
            # The assignee joins the customer's Discuss channel: it must be
            # someone who works on this bot, not any user of the database.
            if agent not in conv.chatbot_id._get_eligible_agents():
                raise UserError(_(
                    "%(user)s is not an agent of chatbot %(bot)s.",
                    user=agent.display_name, bot=conv.chatbot_id.name,
                ))
            previous = conv.assigned_agent_id
            if previous and previous != agent:
                conv._zalo_leave_channel(previous)
            # Dùng sudo() cho write — đã authorize qua _check_user_access
            # Odoo ACL chỉ là layer 1, layer 2 là chatbot access
            conv.sudo().write({
                'assigned_agent_id': agent.id,
                'assigned_at': fields.Datetime.now(),
                'assigned_by': self.env.user.id,
                'state': 'assigned',
            })

            # Thêm agent vào discuss.channel để họ thấy DM trong Discuss và
            # nhận thông báo (unread) cho các tin inbound tiếp theo. add_members
            # idempotent — không thêm trùng nếu agent đã là member.
            if conv._mail_channel_id and agent.partner_id:
                conv._mail_channel_id.sudo().add_members(
                    partner_ids=[agent.partner_id.id],
                    post_joined_message=False,
                )

            # Audit log — cũng sudo vì user thường không có create quyền
            self.env['zalo.chatbot.audit'].sudo().create({
                'chatbot_id': conv.chatbot_id.id,
                'conversation_id': conv.id,
                'action': 'conversation_assigned',
                'actor_id': self.env.user.id,
                'actor_type': 'user',
                'details': f'{{"to_agent_id": {agent.id}}}',
            })

        return True

    def action_close(self, reason='resolved'):
        """Close conversation.

        Args:
            reason: 'resolved' / 'waiting_customer' / 'spam' / 'unreachable' / 'other'

        Side effects:
        - Set state='closed', close_reason, closed_at, closed_by
        - Write audit log
        """
        # Permission check: agent của conv, supervisor, admin
        self._check_user_access('write')

        for conv in self:
            conv.sudo().write({
                'state': 'closed',
                'close_reason': reason,
                'closed_at': fields.Datetime.now(),
                'closed_by': self.env.user.id,
            })

            self.env['zalo.chatbot.audit'].sudo().create({
                'chatbot_id': conv.chatbot_id.id,
                'conversation_id': conv.id,
                'action': 'conversation_closed',
                'actor_id': self.env.user.id,
                'actor_type': 'user',
                'details': f'{{"reason": "{reason}"}}',
            })

        return True

    def action_reopen(self):
        """Reopen closed conversation.

        Side effects:
        - Set state='open', clear closed_at/closed_by/close_reason
        - Write audit log
        """
        # Permission check: chỉ supervisor/admin
        self._check_user_access('assign')

        for conv in self:
            conv.sudo().write({
                'state': 'open',
                'close_reason': False,
                'closed_at': False,
                'closed_by': False,
            })

            self.env['zalo.chatbot.audit'].sudo().create({
                'chatbot_id': conv.chatbot_id.id,
                'conversation_id': conv.id,
                'action': 'conversation_reopened',
                'actor_id': self.env.user.id,
                'actor_type': 'user',
            })

        return True

    # Odoo 18 has no models.Constraint; same database name as on 19.0.
    _sql_constraints = [(
        'zalo_conv_unique_external',
        'UNIQUE(chatbot_id, external_user_id)',
        'Mỗi external_user_id chỉ có 1 conversation trong 1 chatbot. '
        'Dùng conversation cũ hoặc chọn chatbot khác.'
    )]

    # ===== Outbound service (Cycle 15) =====

    def action_send_text(self, text, attachment_ids=None):
        """Send a reply to the customer: text, pictures and documents.

        - Text only: sendMessage (1-2000 characters).
        - Each picture (JPEG, PNG, WebP up to 10 MB) is uploaded with
          sendPhoto; any other file on Zalo's list (documents, archives,
          GIFs, pictures over 10 MB; up to 50 MB) with sendFile. Each file is
          a message of its own; the text is the caption of the first one.
        - A file Zalo cannot take is refused before anything leaves.
        - Each message records Zalo's answer: sent with its message id, or
          failed with the reason, and an audit line. Sent ones are shown in
          the conversation's Discuss channel (or linked to the agent's post
          when they come from Discuss).

        Args:
            text: 0-2000 characters (0 only with attachments)
            attachment_ids: list[int] | None — ir.attachment IDs

        Returns:
            zalo.message records, one per Zalo message
        """
        text = text or ''
        self._check_user_access('write')

        attachments = self.env['ir.attachment']
        if attachment_ids:
            attachments = self.env['ir.attachment'].browse(attachment_ids).exists()
            # Only files the sender may read are sent; checked as the sender
            # even when called as superuser (the Discuss forward does).
            # Odoo 18: check_access() on ir.attachment only applies the model's
            # access rights; the access of the record a file is attached to is
            # checked by check() (Odoo 19 folds both into check_access).
            as_sender = attachments.with_env(self.env(su=False))
            as_sender.check_access('read')
            as_sender.check('read')
        if len(text) > 2000 or (not text and not attachments):
            raise ValidationError(
                _("Text phải có 1-2000 ký tự (Zalo spec). Hiện tại: %d") % len(text)
            )
        # Refuse what Zalo cannot take before anything leaves.
        plan = self._zalo_outbound_plan(attachments.sudo())

        api_service = self.chatbot_id._get_zalo_api_service()
        self._zalo_lock_for_send()
        Message = self.env['zalo.message'].sudo()
        base_vals = {
            'conversation_id': self.id,
            'direction': 'outgoing',
            'author_type': 'agent',
            'agent_id': self.env.user.id,
            'state': 'pending',
        }
        messages = Message
        if not plan:
            msg = Message.create(dict(base_vals, message_type='text', text_content=text))
            self._zalo_record_result(msg, api_service.send_message(chat_id=self.external_user_id, text=text))
            messages |= msg
        # One Zalo message per file; the text is the caption of the first one.
        for index, (attachment, kind, name) in enumerate(plan):
            caption = text if index == 0 else ''
            msg = Message.create(dict(
                base_vals,
                message_type=kind,
                text_content=caption,
                photo_caption=caption if kind == 'photo' else False,
                file_name=name if kind == 'file' else False,
                file_size=attachment.file_size,
                attachment_ids=[(6, 0, attachment.ids)],
            ))
            send = api_service.send_photo_file if kind == 'photo' else api_service.send_file
            result = send(
                chat_id=self.external_user_id,
                content=attachment.raw,
                filename=name,
                mimetype=attachment.mimetype or 'application/octet-stream',
                caption=caption or None,
            )
            self._zalo_record_result(msg, result)
            messages |= msg

        sent = messages.filtered(lambda m: m.state == 'sent')
        if sent:
            self._zalo_mirror_outgoing(sent, text)
            self.chatbot_id._push_incoming_message_bus(
                self,
                {
                    'message_id': sent[0].message_id,
                    'text': text,
                    'event_name': 'message.text.sent',
                },
                'message.text.sent',
            )
        return messages

    def _zalo_lock_for_send(self):
        """Take the rows a send writes before Zalo is called.

        Odoo replays a request that hits a concurrent update. An incoming
        message committed meanwhile updates the same conversation and channel:
        if that conflict surfaced after Zalo had the reply, the customer got
        it again on each replay. Locked first, the conflict (if any) comes
        before anything leaves, and the incoming job waits instead.
        """
        self.env.flush_all()
        self.env.cr.execute(
            "SELECT id FROM zalo_conversation WHERE id = %s FOR NO KEY UPDATE", [self.id])
        if self._mail_channel_id:
            self.env.cr.execute(
                "SELECT id FROM discuss_channel WHERE id = %s FOR NO KEY UPDATE", [self._mail_channel_id.id])

    # Zalo Bot API (sendPhoto, sendFile docs of 2026-10-14).
    _ZALO_PHOTO_TYPES = ('image/jpeg', 'image/png', 'image/webp')
    _ZALO_PHOTO_MAX_BYTES = 10 * 1024 * 1024
    _ZALO_FILE_MAX_BYTES = 50 * 1024 * 1024
    _ZALO_FILE_EXTENSIONS = frozenset((
        'pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'odt', 'ods', 'odp', 'rtf', 'txt', 'csv',
        'zip', 'rar', '7z', 'gz',
        'png', 'jpg', 'jpeg', 'gif', 'webp',
        'mp3', 'm4a', 'aac', 'wav', 'mp4', 'mov',
    ))

    def _zalo_outbound_plan(self, attachments):
        """``[(attachment, 'photo' | 'file', file name)]`` for what Zalo takes.

        Pictures Zalo shows inline go with sendPhoto; anything else on Zalo's
        list (GIFs and big pictures included) with sendFile. Raise when a file
        cannot be sent, so that nothing leaves half sent.
        """
        plan, refused = [], []
        for attachment in attachments:
            name = self._zalo_file_name(attachment)
            extension = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
            size = attachment.file_size or 0
            if attachment.mimetype in self._ZALO_PHOTO_TYPES and size <= self._ZALO_PHOTO_MAX_BYTES:
                plan.append((attachment, 'photo', name))
            elif extension in self._ZALO_FILE_EXTENSIONS and size <= self._ZALO_FILE_MAX_BYTES:
                plan.append((attachment, 'file', name))
            else:
                refused.append(name)
        if refused:
            raise ValidationError(_(
                "Zalo không nhận được: %(files)s. Zalo nhận ảnh và tài liệu (PDF, Word, Excel, "
                "PowerPoint, TXT, CSV, ZIP, RAR, 7z, MP3, MP4…), tối đa 50 MB mỗi tệp.",
                files=", ".join(refused),
            ))
        return plan

    @staticmethod
    def _zalo_file_name(attachment):
        """The attachment's name, with an extension Zalo can check against its list."""
        name = (attachment.name or 'tep').replace('\\', '/').rsplit('/', 1)[-1]
        if '.' not in name:
            extension = mimetypes.guess_extension(attachment.mimetype or '') or ''
            name += {'.jpe': '.jpg'}.get(extension, extension)
        return name

    def _zalo_record_result(self, msg, result):
        """State, Zalo message id or error of one sent message, and its audit line."""
        if result.get('ok'):
            res = result.get('result') or {}
            msg.write({
                'state': 'sent',
                'message_id': res.get('message_id'),
                'sent_at': fields.Datetime.now(),
            })
            action, details = 'message_sent', {'message_id': res.get('message_id')}
        else:
            error_code = result.get('error_code', 0)
            error_msg = result.get('description', 'Unknown error')
            msg.write({'state': 'failed', 'error_code': error_code, 'error_message': error_msg})
            action, details = 'message_failed', {'error_code': error_code, 'error': error_msg}
        self.env['zalo.chatbot.audit'].sudo().create({
            'chatbot_id': self.chatbot_id.id,
            'conversation_id': self.id,
            'action': action,
            'actor_id': self.env.user.id,
            'actor_type': 'user',
            'details': json.dumps(details),
        })

    def _zalo_mirror_outgoing(self, sent, text):
        """Show what was sent in the conversation's Discuss channel.

        Sent from Discuss (``_zalo_skip_forward``), the agent's post is already
        there: link to it instead of posting it twice.
        """
        if not self._mail_channel_id:
            return
        from_discuss = self.env.context.get('_zalo_skip_forward')
        if from_discuss:
            # The context can come from an RPC call: link only the sender's own
            # post in this conversation's channel.
            post = self.env['mail.message'].sudo().browse(
                self.env.context.get('_zalo_discuss_message_id') or []).exists()
            if (post and post.model == 'discuss.channel' and post.res_id == self._mail_channel_id.id
                    and post.author_id == self.env.user.partner_id):
                sent[0].mail_message_id = post.id
            return
        # Odoo 19 message_post takes HTML as Markup; the text is escaped first.
        post_kwargs = {
            'body': Markup("<p>%s</p>") % text if text else Markup(''),
            'message_type': 'comment',
            'author_id': self.env.user.partner_id.id,
            'subtype_xmlid': 'mail.mt_note',
        }
        if sent.attachment_ids:
            post_kwargs['attachment_ids'] = sent.attachment_ids.ids
        mail_msg = self._mail_channel_id.sudo().with_context(
            mail_create_nosubscribe=True,
            _zalo_skip_forward=True,
        ).message_post(**post_kwargs)
        sent[0].mail_message_id = mail_msg.id

    # ===== Button action (Cycle 23) =====

    def action_claim(self):
        """Agent tự claim conv unassigned cho mình.

        Cycle 23: TDD - implement minimum cho button.

        Side effects:
        - Set assigned_agent_id = current user
        - state = 'assigned'
        - Audit log
        """
        for conv in self:
            # Permission: only people who answer for this bot may claim
            if conv.chatbot_id._get_user_role(self.env.user) not in ('agent', 'supervisor', 'admin'):
                raise AccessError(_("Bạn không có quyền nhận conversation này."))
            if conv.state != 'open':
                continue
            if conv.assigned_agent_id:
                continue

            conv.sudo().write({
                'assigned_agent_id': self.env.user.id,
                'assigned_at': fields.Datetime.now(),
                'assigned_by': self.env.user.id,
                'state': 'assigned',
            })
            # Like an assignment: the agent joins the customer's Discuss channel.
            if conv._mail_channel_id and self.env.user.partner_id:
                conv._mail_channel_id.sudo().add_members(
                    partner_ids=self.env.user.partner_id.ids, post_joined_message=False)

            self.env['zalo.chatbot.audit'].sudo().create({
                'chatbot_id': conv.chatbot_id.id,
                'conversation_id': conv.id,
                'action': 'conversation_claimed',
                'actor_id': self.env.user.id,
                'actor_type': 'user',
            })

        return True

    # ===== Send Photo (Cycle 24a) =====

    def action_send_photo(self, photo_url, caption=None):
        """Send photo message tới user qua Zalo API.

        Cycle 24: TDD - mirror của action_send_text.
        Spec: FRS §3.1 (send_photo), §2.5 (zalo.message fields)

        Args:
            photo_url: URL ảnh (HTTPS, accessible từ Zalo server)
            caption: Optional caption (1-2000 ký tự)

        Returns:
            zalo.message record
        """
        # 1. Permission check
        self._check_user_access('write')

        # 2. Get API service
        api_service = self.chatbot_id._get_zalo_api_service()

        # 3. Create message record (state=pending)
        Message = self.env['zalo.message']
        msg = Message.sudo().create({
            'conversation_id': self.id,
            'direction': 'outgoing',
            'message_type': 'photo',
            'photo_url': photo_url,
            'photo_caption': caption or '',
            'author_type': 'agent',
            'agent_id': self.env.user.id,
            'state': 'pending',
        })

        # 4. Call Zalo API
        result = api_service.send_photo(
            chat_id=self.external_user_id,
            photo=photo_url,
            caption=caption or '',
        )

        # 5. Update state based on result
        if result.get('ok'):
            res = result.get('result', {})
            msg.write({
                'state': 'sent',
                'message_id': res.get('message_id'),
                'sent_at': fields.Datetime.now(),
            })
            # Audit: message_sent
            self.env['zalo.chatbot.audit'].sudo().create({
                'chatbot_id': self.chatbot_id.id,
                'conversation_id': self.id,
                'action': 'message_sent',
                'actor_id': self.env.user.id,
                'actor_type': 'user',
                'details': f'{{"message_id": "{res.get("message_id")}", "type": "photo"}}',
            })
        else:
            error_code = result.get('error_code', 0)
            error_msg = result.get('description', 'Unknown error')
            msg.write({
                'state': 'failed',
                'error_code': error_code,
                'error_message': error_msg,
            })
            self.env['zalo.chatbot.audit'].sudo().create({
                'chatbot_id': self.chatbot_id.id,
                'conversation_id': self.id,
                'action': 'message_failed',
                'actor_id': self.env.user.id,
                'actor_type': 'user',
                'details': f'{{"error_code": {error_code}}}',
            })

        return msg

    # ===== Send Sticker (Cycle 24b) =====

    def action_send_sticker(self, sticker_id):
        """Send sticker message tới user.

        Cycle 24: TDD.

        Args:
            sticker_id: Zalo sticker ID (từ stickers.zaloapp.com)

        Returns:
            zalo.message record
        """
        # 1. Permission check
        self._check_user_access('write')

        # 2. Get API service
        api_service = self.chatbot_id._get_zalo_api_service()

        # 3. Create message record
        Message = self.env['zalo.message']
        msg = Message.sudo().create({
            'conversation_id': self.id,
            'direction': 'outgoing',
            'message_type': 'sticker',
            'sticker_id': sticker_id,
            'author_type': 'agent',
            'agent_id': self.env.user.id,
            'state': 'pending',
        })

        # 4. Call Zalo API
        result = api_service.send_sticker(
            chat_id=self.external_user_id,
            sticker=sticker_id,
        )

        # 5. Update state
        if result.get('ok'):
            res = result.get('result', {})
            msg.write({
                'state': 'sent',
                'message_id': res.get('message_id'),
                'sent_at': fields.Datetime.now(),
            })
            self.env['zalo.chatbot.audit'].sudo().create({
                'chatbot_id': self.chatbot_id.id,
                'conversation_id': self.id,
                'action': 'message_sent',
                'actor_id': self.env.user.id,
                'actor_type': 'user',
                'details': f'{{"message_id": "{res.get("message_id")}", "type": "sticker"}}',
            })
        else:
            error_code = result.get('error_code', 0)
            error_msg = result.get('description', 'Unknown error')
            msg.write({
                'state': 'failed',
                'error_code': error_code,
                'error_message': error_msg,
            })
            self.env['zalo.chatbot.audit'].sudo().create({
                'chatbot_id': self.chatbot_id.id,
                'conversation_id': self.id,
                'action': 'message_failed',
                'actor_id': self.env.user.id,
                'actor_type': 'user',
                'details': f'{{"error_code": {error_code}}}',
            })

        return msg

    # ===== Chat screen data =====

    _THREAD_FIELDS = (
        'id', 'direction', 'message_type', 'text_content', 'photo_url', 'photo_caption',
        'sticker_id', 'sticker_url', 'state', 'error_message', 'external_user_id',
        'sent_at', 'is_protected_content', 'media_url', 'file_name', 'file_size',
        'link_url', 'link_title', 'link_description',
    )

    @staticmethod
    def _thread_attachment_url(att):
        """Images display inline, audio plays inline, anything else downloads."""
        mimetype = att.mimetype or ''
        if mimetype.startswith('image/'):
            return f'/web/image/{att.id}'
        if mimetype.startswith('audio/'):
            return f'/web/content/{att.id}'
        return f'/web/content/{att.id}?download=true'

    def get_thread_messages(self, limit=200):
        """Latest messages of this conversation for the chat screen, oldest
        first, with their attachments as ``{id, name, mimetype, url}``."""
        self.ensure_one()
        try:
            self._check_user_access('read')
        except AccessDenied as e:
            raise AccessError(e.args[0] if e.args else _("Access Denied")) from None
        messages = self.env['zalo.message'].sudo().search(
            [('conversation_id', '=', self.id)], order='sent_at desc, id desc', limit=limit,
        ).sorted(lambda m: (m.sent_at or fields.Datetime.now(), m.id))
        can_delete = self.sudo().chatbot_id._get_user_role(self.env.user) in ('admin', 'supervisor')
        from ..services.zalo_chatbot_service import ZaloChatbotService
        result = []
        for message in messages:
            values = {name: message[name] for name in self._THREAD_FIELDS}
            values['can_delete'] = can_delete
            # Customers' ":d" reads as 😄, as in Discuss; the record keeps what Zalo sent.
            values['text_display'] = (
                ZaloChatbotService._smiley_to_unicode(message.text_content)
                if message.direction == 'incoming' and message.text_content else message.text_content
            )
            values['sent_at'] = fields.Datetime.to_string(message.sent_at) if message.sent_at else False
            values['agent_id'] = [message.agent_id.id, message.agent_id.name] if message.agent_id else False
            values['attachment_ids'] = [{
                'id': att.id,
                'name': att.name,
                'mimetype': att.mimetype,
                'file_size': att.file_size,
                'url': self._thread_attachment_url(att),
            } for att in message.attachment_ids]
            result.append(values)
        return result

    def get_chat_header(self):
        """Who the chat is with, on which bot, in which state, handled by whom."""
        self.ensure_one()
        try:
            self._check_user_access('read')
        except AccessDenied as e:
            raise AccessError(e.args[0] if e.args else _("Access Denied")) from None
        conv = self.sudo()
        return {
            'name': conv.external_user_name or conv.name or conv.external_user_id,
            'bot_name': conv.chatbot_id.name,
            'state': conv.state,
            'state_label': dict(conv._fields['state']._description_selection(self.env)).get(conv.state),
            'agent_name': conv.assigned_agent_id.name or False,
            'is_protected_user': conv.is_protected_user,
        }

    # What people may change on a conversation themselves. State and assignment
    # move through the actions (claim, assign, close, reopen), which check the
    # role on the bot, keep the audit log and the Discuss channel in step.
    _USER_EDITABLE_FIELDS = frozenset({
        'external_user_name', 'external_user_phone', 'partner_id',
        'customer_priority', 'customer_tags', 'is_protected_user',
    })

    def write(self, vals):
        from .zalo_message import check_internal_links
        check_internal_links(self.env, ('_mail_channel_id',), [vals])
        if self.env.su:
            return super().write(vals)
        vals = dict(vals)
        assigning = 'assigned_agent_id' in vals
        agent_id = vals.pop('assigned_agent_id', False)
        archiving = 'active' in vals
        refused = sorted(set(vals) - self._USER_EDITABLE_FIELDS - {'active'})
        if refused:
            raise AccessError(_(
                "Dùng các nút của hội thoại (Nhận, Đóng, Mở lại) để đổi: %s", ", ".join(refused)))
        try:
            if archiving:
                self._check_user_access('assign')
            result = super().write(vals) if vals else True
            if assigning:
                # The assignee field of the form goes through the action.
                if agent_id:
                    self.action_assign(self.env['res.users'].browse(agent_id))
                else:
                    self._unassign()
        except AccessDenied as e:
            raise AccessError(e.args[0] if e.args else _("Access Denied")) from None
        return result

    def _zalo_leave_channel(self, user):
        """A former assignee stops receiving the customer's messages in Discuss,
        unless they may see every conversation of the bot anyway."""
        channel = self._mail_channel_id
        if not channel or not user.partner_id:
            return
        if user.has_group('zalo_chatbot.group_admin') or \
                self.chatbot_id._get_user_role(user) in ('admin', 'supervisor'):
            return
        channel.sudo().channel_member_ids.filtered(lambda m: m.partner_id == user.partner_id).unlink()

    def _unassign(self):
        """Back to the queue (the assignee was cleared on the form)."""
        self._check_user_access('assign')
        for conv in self:
            if conv.assigned_agent_id:
                conv._zalo_leave_channel(conv.assigned_agent_id)
            conv.sudo().write({
                'assigned_agent_id': False,
                'assigned_at': False,
                'stale_alert_sent_at': False,
                'state': 'open' if conv.state in ('assigned', 'waiting') else conv.state,
            })
            self.env['zalo.chatbot.audit'].sudo().create({
                'chatbot_id': conv.chatbot_id.id,
                'conversation_id': conv.id,
                'action': 'conversation_assigned',
                'actor_id': self.env.user.id,
                'actor_type': 'user',
                'details': json.dumps({'to_agent_id': None}),
            })

    def unlink(self):
        """Delete the messages through the ORM first, so that their copies in
        Discuss and the webhook payloads of their jobs go too (the database
        cascade would skip that), then the conversation's own Discuss channel:
        a group channel that no other conversation uses."""
        self.check_access('unlink')
        channels = self.sudo()._mail_channel_id.filtered(lambda c: c.channel_type == 'group')
        sharing = self.sudo().with_context(active_test=False).search([
            ('_mail_channel_id', 'in', channels.ids), ('id', 'not in', self.ids)])
        channels -= sharing._mail_channel_id
        self.env['zalo.message'].sudo().search([('conversation_id', 'in', self.ids)]).unlink()
        result = super().unlink()
        channels.exists().sudo().unlink()
        return result

    def _refresh_last_message(self):
        """After messages are deleted: preview, time and count from what is left."""
        Message = self.env['zalo.message'].sudo()
        for conv in self.sudo():
            last = Message.search([('conversation_id', '=', conv.id)], order='sent_at desc, id desc', limit=1)
            conv.write({
                'last_message_preview': (last.text_content or '')[:100] if last else False,
                'last_message_at': last.sent_at if last else False,
                'last_message_direction': last.direction if last else False,
                'message_count': Message.search_count([('conversation_id', '=', conv.id)]),
            })

    # ===== OWL ClientAction (Cycle 39) =====

    def action_open_chat_thread(self):
        """Open OWL chat thread full-page via ClientAction.

        Cycle 39: Tách riêng OWL component thành 1 ClientAction thay vì
        integrate vào form view (cycle 38 fail do FormView lifecycle conflict).

        Returns:
            dict: ir.actions.client action reference
        """
        self.ensure_one()
        return {
            'type': 'ir.actions.client',
            'tag': 'zalo_chatbot_chat_thread',
            'name': f'Chat #{self.id}',
            'target': 'fullscreen',
            'context': {
                'conversation_id': self.id,
            },
            'params': {
                'conversation_id': self.id,
            },
        }

    # ===== Bulk Actions (Cycle 31) =====

    def action_bulk_assign(self, conversation_ids, agent_id):
        """Assign nhiều conversations cho 1 agent.

        Cycle 31: TDD.
        Spec: FRS §5.1 "Bulk action (assign, close)"

        Args:
            conversation_ids: list of conversation IDs
            agent_id: target agent user ID

        Returns:
            dict: {'assigned_count': int, 'failed_count': int}
        """
        conversations = self.browse(conversation_ids)
        # Permission check (raises nếu không phải supervisor)
        conversations._check_user_access('assign')

        agent = self.env['res.users'].browse(agent_id)
        assigned_count = 0
        failed_count = 0
        for conv in conversations:
            try:
                conv.action_assign(agent)
                assigned_count += 1
            except Exception:
                failed_count += 1
                _logger.warning(
                    "Bulk assign failed for conv %s: skip", conv.id
                )

        return {
            'assigned_count': assigned_count,
            'failed_count': failed_count,
        }

    def action_bulk_close(self, conversation_ids, reason='resolved'):
        """Close nhiều conversations với cùng reason.

        Cycle 31: TDD.

        Args:
            conversation_ids: list of conversation IDs
            reason: lý do đóng

        Returns:
            dict: {'closed_count': int, 'failed_count': int}
        """
        conversations = self.browse(conversation_ids)
        # Permission check
        conversations._check_user_access('write')

        closed_count = 0
        failed_count = 0
        for conv in conversations:
            try:
                conv.action_close(reason=reason)
                closed_count += 1
            except Exception:
                failed_count += 1
                _logger.warning(
                    "Bulk close failed for conv %s: skip", conv.id
                )

        return {
            'closed_count': closed_count,
            'failed_count': failed_count,
        }

    # ===== Dashboard (Cycle 29) =====

    @api.model
    def _check_dashboard_bot(self, chatbot_id):
        """Dashboard figures are only for bots the user works on."""
        if self.env.su or chatbot_id in self.env.user.zalo_chatbot_ids.ids:
            return
        raise AccessError(_("Bạn không có quyền xem thống kê chatbot này."))

    @api.model
    def get_dashboard_count_by_state(self, chatbot_id):
        """Count conversations theo state cho 1 chatbot.

        Cycle 29: TDD.
        Spec: FRS §5.1 Dashboard

        Args:
            chatbot_id: zalo.chatbot ID

        Returns:
            dict: {state: count, total: int}
        """
        self._check_dashboard_bot(chatbot_id)
        Conversation = self.sudo()
        result = {
            'open': 0,
            'assigned': 0,
            'waiting': 0,
            'closed': 0,
            'archived': 0,
            'total': 0,
        }
        for state in result.keys():
            if state == 'total':
                continue
            result[state] = Conversation.search_count([
                ('chatbot_id', '=', chatbot_id),
                ('state', '=', state),
            ])
        result['total'] = sum(v for k, v in result.items() if k != 'total')
        return result

    @api.model
    def get_dashboard_count_by_chatbot(self):
        """Count conversations theo chatbot (user accessible)."""
        user = self.env.user
        accessible_bot_ids = user.zalo_chatbot_ids.ids

        result = []
        for bot in self.env['zalo.chatbot'].browse(accessible_bot_ids):
            count = self.sudo().search_count([
                ('chatbot_id', '=', bot.id),
            ])
            result.append({
                'chatbot_id': bot.id,
                'name': bot.name,
                'count': count,
            })
        return result

    @api.model
    def get_dashboard_top_agents(self, chatbot_id, limit=10):
        """Top agents theo số conv assigned/waiting."""
        self._check_dashboard_bot(chatbot_id)
        self.env.cr.execute("""
            SELECT assigned_agent_id, COUNT(*) as cnt
            FROM zalo_conversation
            WHERE chatbot_id = %s
              AND assigned_agent_id IS NOT NULL
              AND state IN ('assigned', 'waiting')
            GROUP BY assigned_agent_id
            ORDER BY cnt DESC
            LIMIT %s
        """, (chatbot_id, limit))
        rows = self.env.cr.fetchall()

        return [
            {'user_id': row[0], 'count': row[1]}
            for row in rows
        ]

    @api.model
    def get_dashboard_avg_response_time(self, chatbot_id):
        """Avg first response time (seconds) cho 1 chatbot."""
        self._check_dashboard_bot(chatbot_id)
        self.env.cr.execute("""
            SELECT
                COALESCE(AVG(first_response_time_seconds), 0) as avg_sec,
                COUNT(*) FILTER (WHERE first_response_time_seconds > 0) as total
            FROM zalo_conversation
            WHERE chatbot_id = %s
        """, (chatbot_id,))
        row = self.env.cr.fetchone()

        return {
            'avg_seconds': int(row[0]) if row[0] else 0,
            'total_responses': row[1] or 0,
        }

    # ===== Supervisor Actions (Cycle 26) =====

    def action_supervisor_view_all(self):
        """Window action cho supervisor xem tất cả conv của bot accessible.

        Cycle 26: TDD.
        Spec: FRS §5.1 "Conversations (all)" menu
        """
        user = self.env.user
        accessible_bot_ids = user.zalo_chatbot_ids.ids

        return {
            'type': 'ir.actions.act_window',
            'name': _('All Conversations'),
            'res_model': 'zalo.conversation',
            'view_mode': 'list,form,kanban',
            'domain': [('chatbot_id', 'in', accessible_bot_ids)],
            'context': {'search_default_group_by_state': 1},
            'help': _(
                '<p class="o_view_nocontent_smiling_face">'
                'Chưa có conversation nào.</p>'
            ),
        }

    # ===== W1 Photo Workaround (Cycle 25) =====

    def action_send_photo_from_attachment(self, attachment_id, caption=None):
        """Gửi ảnh từ ir.attachment qua Zalo (W1 workaround).

        Cycle 25: TDD.
        Spec: FRS §8.5 W1

        Workflow:
        1. Verify attachment tồn tại
        2. Generate public URL qua _get_photo_url_from_attachment
        3. Gọi action_send_photo() với URL đó

        Args:
            attachment_id: ir.attachment ID
            caption: Optional caption

        Returns:
            zalo.message record
        """
        attachment = self.env['ir.attachment'].browse(attachment_id)
        if not attachment.exists():
            raise ValidationError(
                _("Attachment ID %s không tồn tại.") % attachment_id
            )
        # Uploaded to Zalo: no public URL to the file, and up to 10 MB.
        return self.action_send_text(caption or '', attachment_ids=attachment.ids)

    # ===== Cron methods (Cycle 22) =====

    @api.model
    def _cron_archive_old(self):
        """Cycle 22c: Archive conv đã đóng > retention_days (daily 2AM).

        Spec: FRS §7.3.
        Retention period configurable qua ir.config_parameter
        `zalo_chatbot.closed_retention_days` (default 7 days).

        Archive action:
        - state = 'archived'
        - active = False
        """
        # Get retention days from config (default 7)
        retention_days = int(
            self.env['ir.config_parameter'].sudo().get_param(
                'zalo_chatbot.closed_retention_days', 7
            )
        )
        cutoff = fields.Datetime.subtract(
            fields.Datetime.now(), days=retention_days
        )

        old_convs = self.search([
            ('state', '=', 'closed'),
            ('closed_at', '<', cutoff),
        ])
        if old_convs:
            old_convs.write({
                'state': 'archived',
                'active': False,
            })
            _logger.info(
                "Archived %d old conversations (retention=%d days)",
                len(old_convs), retention_days,
            )

    @api.model
    def _cron_notify_stale_unassigned(self):
        """Cycle 22d: Alert supervisor khi conv unassigned > 30 min (every 10 min).

        Spec: FRS §7.4.
        Threshold: 30 phút (configurable qua parameter nếu cần).
        Action: notify tất cả supervisor/admin của chatbot.
        """
        threshold = fields.Datetime.subtract(
            fields.Datetime.now(), minutes=30
        )
        stale = self.search([
            ('state', '=', 'open'),
            ('assigned_agent_id', '=', False),
            ('create_date', '<', threshold),
            ('stale_alert_sent_at', '=', False),  # once per wait, not every 10 minutes
        ])

        for conv in stale:
            supervisors = conv.chatbot_id._get_supervisors()
            for sup in supervisors:
                sup._notify_channel(
                    f"⚠️ Conv #{conv.id} chưa được assign > 30 phút",
                    conv.partner_id.name or conv.external_user_name,
                )
            conv.sudo().write({'stale_alert_sent_at': fields.Datetime.now()})
