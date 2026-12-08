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

from odoo import models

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
            # Phân loại attachment: chỉ image/* gửi được qua Zalo Bot sendPhoto.
            # File khác (pdf, docx…) Zalo Bot Platform CHƯA hỗ trợ → skip + warn.
            image_atts = msg.attachment_ids.filtered(
                lambda a: (a.mimetype or '').startswith('image/')
            )
            other_atts = msg.attachment_ids - image_atts
            if other_atts:
                _logger.warning(
                    "Conv %s: %d non-image attachment(s) bỏ qua khi forward "
                    "(Zalo Bot không hỗ trợ gửi file): %s",
                    conv.id, len(other_atts), other_atts.mapped('name'),
                )

            # Không có gì để gửi (text rỗng + không ảnh) → skip.
            if not text and not image_atts:
                continue
            if len(text) > 2000:
                # Zalo Bot Platform giới hạn 2000 ký tự (cả text lẫn caption).
                _logger.warning(
                    "Discuss reply truncated 2000 chars for conv %s (was %d)",
                    conv.id, len(text),
                )
                text = text[:2000]

            try:
                # ``_zalo_skip_forward`` cho action_send_* → khi nó mirror
                # ngược lại channel.message_post (mt_note), handler này skip.
                # ``sudo()`` vì user có thể không phải member của chatbot
                # (nhưng đã có quyền post vào discuss.channel).
                conv_fwd = conv.sudo().with_context(_zalo_skip_forward=True)
                if image_atts:
                    # Mỗi ảnh → 1 lệnh sendPhoto. Caption=text chỉ gắn vào ẢNH
                    # ĐẦU TIÊN (Zalo gắn caption per-photo); các ảnh còn lại
                    # gửi không caption để khỏi lặp lại text.
                    for idx, att in enumerate(image_atts):
                        conv_fwd.action_send_photo_from_attachment(
                            att.id, caption=(text if idx == 0 else None),
                        )
                    _logger.info(
                        "Forwarded %d image(s) (+%d caption chars) Discuss → "
                        "Zalo (conv %s, author %s)",
                        len(image_atts), len(text), conv.id, msg.author_id.name,
                    )
                else:
                    conv_fwd.action_send_text(text)
                    _logger.info(
                        "Forwarded Discuss reply → Zalo (conv %s, author %s, "
                        "%d chars)",
                        conv.id, msg.author_id.name, len(text),
                    )
            except Exception:
                _logger.exception(
                    "Failed to forward Discuss reply → Zalo (conv %s, msg %s)",
                    conv.id, msg.id,
                )
                # Nuốt exception: agent đã post được trong Discuss, lỗi gửi
                # Zalo đã có audit log. KHÔNG raise để khỏi rollback mail.message.

        return msg

    @staticmethod
    def _zalo_extract_plain_text(body_html):
        """Strip HTML tags để lấy plain text cho Zalo send_message.

        Dùng lxml (đã có trong Odoo deps) thay vì regex để xử lý đúng
        entities (&amp; → &, &lt; → <) + nested tags.
        """
        if not body_html:
            return ''
        try:
            from lxml import html as lxml_html
            tree = lxml_html.fromstring(str(body_html))
            return (tree.text_content() or '').strip()
        except Exception:
            # Fallback: thô bằng regex (đủ dùng cho tin text-only)
            import re
            return re.sub(r'<[^>]+>', '', str(body_html)).strip()
