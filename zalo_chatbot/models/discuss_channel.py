# -*- coding: utf-8 -*-
"""Inherit ``discuss.channel`` để auto-forward agent reply → Zalo.

Bug E fix (2026-06-08):
    Discuss UI là mirror cho channels gắn ``zalo.conversation``. Khi agent
    gõ tin trong Discuss composer, ``message_post()`` chỉ tạo ``mail.message``
    LOCAL — không có cơ chế nào gọi Zalo Bot API → user Zalo không nhận tin.

    Override ``message_post`` để intercept tin TỪ AGENT (mt_comment, có
    ``author_id`` là real partner, không có ``email_from``) → forward qua
    ``zalo.conversation.action_send_text`` (đã handle gọi API + audit).

    Tránh loop bằng context flag ``_zalo_skip_forward``: cả inbound mirror
    (``_mirror_inbound_to_mail_message``) và outbound mirror (``action_send_text``
    của zalo.conversation) đều set flag này khi tự gọi ``message_post``.
"""

import logging

from markupsafe import Markup

from odoo import _, models
from odoo.tools.mail import html2plaintext
from odoo.exceptions import AccessDenied, AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)


class DiscussChannel(models.Model):
    _inherit = 'discuss.channel'

    def message_post(self, **kwargs):
        """Auto-forward agent reply sang Zalo nếu channel gắn zalo.conversation.

        Forward chỉ khi TẤT CẢ điều kiện sau đúng:
        - Context không có cờ ``_zalo_skip_forward`` (chống loop từ mirror)
        - ``message_type == 'comment'`` (bỏ qua notification, log, audit)
        - ``author_id`` không rỗng (system message → skip)
        - Author KHÔNG phải OdooBot (``base.partner_root``)
        - Author KHÔNG phải customer (``conv.linked_user_id.partner_id``) — nếu
          customer SSO Zalo cũng có account Odoo và reply trong Discuss, KHÔNG
          được forward (sẽ tự gửi tin của họ ngược về họ)
        - Body có text non-empty sau khi strip HTML

        LƯU Ý: KHÔNG dùng ``msg.email_from`` làm filter vì Odoo auto-fill
        ``email_from = author.email`` cho mọi mail.message; cờ này không
        distinguish được "agent reply" vs "inbound mirror với email_from explicit".
        Dùng context flag ``_zalo_skip_forward`` là primary mechanism (mirror
        bên service.py + zalo_conversation.py đều set).

        Mọi failure khi forward đều LOG nhưng KHÔNG raise — tránh chặn agent
        post tin trong Discuss. Lỗi gửi Zalo đã được ``action_send_text`` audit
        lại trong ``zalo.chatbot.audit`` (state=failed) để supervisor theo dõi.
        """
        msg = super().message_post(**kwargs)

        if self.env.context.get('_zalo_skip_forward'):
            return msg
        if not msg or msg.message_type != 'comment':
            return msg
        if not msg.author_id:
            return msg
        # Skip OdooBot tự động trả lời
        try:
            odoobot = self.env.ref('base.partner_root', raise_if_not_found=False)
            if odoobot and msg.author_id == odoobot:
                return msg
        except Exception:
            pass

        for channel in self:
            conv = self.env['zalo.conversation'].sudo().search(
                [('_mail_channel_id', '=', channel.id)], limit=1,
            )
            if not conv:
                continue

            # Skip nếu author là chính customer SSO Zalo (họ gửi lại cho chính họ)
            linked = conv.linked_user_id
            if linked and linked.partner_id and msg.author_id == linked.partner_id:
                _logger.debug(
                    "Skip forward: author %s is the customer of conv %s",
                    msg.author_id.id, conv.id,
                )
                continue

            text = self._zalo_extract_plain_text(msg.body or '')
            attachments = msg.attachment_ids
            # Nothing to send (empty text, no file) → skip.
            if not text and not attachments:
                continue
            if len(text) > 2000:
                # Zalo takes 2000 characters at most: say so rather than cut the reply.
                channel._zalo_post_failure_note([_(
                    "Tin dài %(length)s ký tự, Zalo chỉ nhận tối đa 2000. Hãy chia thành nhiều tin.",
                    length=len(text),
                )])
                continue

            try:
                # ``_zalo_skip_forward``: what action_send_text posts back is
                # not forwarded again. ``sudo()``: posting in the channel was
                # allowed; action_send_text still checks the author's role.
                sent = conv.sudo().with_context(
                    _zalo_skip_forward=True,
                    _zalo_discuss_message_id=msg.id,
                ).action_send_text(text, attachment_ids=attachments.ids)
                failed = sent.filtered(lambda m: m.state == 'failed')
                if failed:
                    channel._zalo_post_failure_note([
                        f"{m.file_name or (_('Ảnh') if m.message_type == 'photo' else _('Tin nhắn'))}: {m.error_message}"
                        for m in failed
                    ])
                _logger.info(
                    "Forwarded Discuss reply → Zalo (conv %s, author %s, %d sent, %d failed)",
                    conv.id, msg.author_id.name, len(sent) - len(failed), len(failed),
                )
            except (UserError, ValidationError, AccessError, AccessDenied) as e:
                # Refused before sending (file type, size, role): say so in the channel.
                channel._zalo_post_failure_note([e.args[0] if e.args else str(e)])
            except Exception:
                _logger.exception(
                    "Failed to forward Discuss reply → Zalo (conv %s, msg %s)",
                    conv.id, msg.id,
                )
                channel._zalo_post_failure_note([_("Lỗi hệ thống khi gửi, xem log máy chủ.")])

        return msg

    def _zalo_post_failure_note(self, lines):
        """Tell the agents in the channel what did not reach the customer.

        Before, a failed forward was only logged: the post looked sent.
        """
        self.ensure_one()
        body = Markup("<p>⚠️ %s</p><ul>%s</ul>") % (
            _("Chưa gửi được tới Zalo:"),
            Markup('').join(Markup("<li>%s</li>") % line for line in lines),
        )
        self.sudo().with_context(_zalo_skip_forward=True, mail_create_nosubscribe=True).message_post(
            body=body,
            message_type='comment',
            subtype_xmlid='mail.mt_note',
            author_id=self.env.ref('base.partner_root').id,
        )

    @staticmethod
    def _zalo_extract_plain_text(body_html):
        """Strip HTML tags để lấy plain text cho Zalo send_message.

        Dùng lxml (đã có trong Odoo deps) thay vì regex để xử lý đúng
        entities (&amp; → &, &lt; → <) + nested tags.
        """
        if not body_html:
            return ''
        # Keeps line breaks: lxml's text_content() dropped <br>, gluing lines
        # ("Giá 500.000<br>2 cái" reached the customer as "Giá 500.0002 cái").
        return html2plaintext(str(body_html), include_references=False).strip()
