# -*- coding: utf-8 -*-
"""JSON-RPC API Controllers cho zalo_chatbot.

TDD Cycle 21: 5 endpoints cho OWL client + future SPA.

Spec: FRS §4.2
- GET /zalo/chatbot/api/inbox
- GET /zalo/chatbot/api/conversation/<id>/messages
- POST /zalo/chatbot/api/conversation/<id>/reply
- POST /zalo/chatbot/api/conversation/<id>/assign
- POST /zalo/chatbot/api/conversation/<id>/close

Pattern:
- type='jsonrpc' → tự wrap/unwrap JSON-RPC
- auth='user' → bắt buộc login (raises AccessDenied nếu không)
- Method raise exception → Odoo wrap thành JSON-RPC error
"""

import logging

from odoo import http, _
from odoo.http import request
from odoo.exceptions import AccessDenied, ValidationError

_logger = logging.getLogger(__name__)


class ZaloChatbotAPIController(http.Controller):
    """JSON-RPC API cho OWL client và future SPA."""

    # ===== GET /zalo/chatbot/api/inbox =====

    @http.route(
        '/zalo/chatbot/api/inbox',
        type='jsonrpc',
        auth='user',
    )
    def get_inbox(self, chatbot_id=None, domain=None, limit=50, offset=0):
        """Lấy conversations cho inbox view.

        Args:
            chatbot_id: Optional filter theo chatbot
            domain: Optional extra domain để filter
            limit: Số records tối đa (default 50)
            offset: Pagination offset (default 0)

        Returns:
            dict: {'conversations': [...], 'total': int}
        """
        user = request.env.user

        # 1. Lấy accessible chatbots
        if chatbot_id:
            # Verify user có quyền với chatbot này
            if chatbot_id not in user.zalo_chatbot_ids.ids:
                raise AccessDenied(
                    _("Bạn không có quyền truy cập chatbot này.")
                )
            chatbot_ids = [chatbot_id]
        else:
            chatbot_ids = user.zalo_chatbot_ids.ids
            if not chatbot_ids:
                return {'conversations': [], 'total': 0}

        # 2. Build base domain
        base_domain = [('chatbot_id', 'in', chatbot_ids)]
        if domain:
            base_domain.extend(domain)

        # 3. Search
        conversations = request.env['zalo.conversation'].search(
            base_domain, limit=limit, offset=offset,
            order='last_message_at DESC',
        )

        # 4. Count total (no limit/offset)
        total = request.env['zalo.conversation'].search_count(base_domain)

        return {
            'conversations': conversations.read([
                'id', 'name', 'state', 'external_user_name',
                'last_message_preview', 'last_message_at',
                'unread_count', 'assigned_agent_id',
                'chatbot_id', 'is_protected_user',
                'customer_priority',
            ]),
            'total': total,
        }

    # ===== GET /zalo/chatbot/api/conversation/<id>/messages =====

    @http.route(
        '/zalo/chatbot/api/conversation/<int:conv_id>/messages',
        type='jsonrpc',
        auth='user',
    )
    def get_messages(self, conv_id, before_id=None, limit=50):
        """Lấy messages trong conversation (infinite scroll).

        Args:
            conv_id: conversation ID
            before_id: Optional, chỉ lấy messages có id < before_id
            limit: Số messages tối đa (default 50)

        Returns:
            dict: {'messages': [...]}
        """
        conversation = request.env['zalo.conversation'].browse(conv_id)
        if not conversation.exists():
            raise ValidationError(_("Conversation không tồn tại."))
        conversation._check_user_access('read')

        domain = [('conversation_id', '=', conv_id)]
        if before_id:
            domain.append(('id', '<', before_id))

        messages = request.env['zalo.message'].search(
            domain, limit=limit, order='sent_at DESC',
        )

        return {
            'messages': messages.read([
                'id', 'direction', 'message_type', 'text_content',
                'photo_url', 'photo_caption', 'sticker_id',
                'state', 'agent_id', 'sent_at', 'is_protected_content',
            ]),
        }

    # ===== POST /zalo/chatbot/api/conversation/<id>/reply =====

    @http.route(
        '/zalo/chatbot/api/conversation/<int:conv_id>/reply',
        type='jsonrpc',
        auth='user',
    )
    def reply(self, conv_id, text=None, photo_url=None, caption=None,
              sticker_id=None):
        """Agent reply vào conversation.

        Args:
            conv_id: conversation ID
            text: text message (1-2000 ký tự)
            photo_url: URL ảnh (W1 workaround — host qua Odoo)
            caption: caption cho ảnh
            sticker_id: sticker ID

        Returns:
            dict: {id, state, message_id, sent_at, error_message}
        """
        if not (text or photo_url or sticker_id):
            raise ValidationError(
                _("Cần text hoặc photo_url hoặc sticker_id.")
            )

        conversation = request.env['zalo.conversation'].browse(conv_id)
        if not conversation.exists():
            raise ValidationError(_("Conversation không tồn tại."))
        conversation._check_user_access('write')

        # Delegate to existing methods
        if text:
            message = conversation.action_send_text(text)
        elif photo_url:
            # Cycle 24: photo method đã có, sẵn sàng cho W1 (cycle 25)
            message = conversation.action_send_photo(photo_url, caption=caption)
        elif sticker_id:
            # Cycle 24: sticker method đã có
            message = conversation.action_send_sticker(sticker_id)
        else:
            raise ValidationError(_("Cần text hoặc photo_url hoặc sticker_id."))

        return message.read([
            'id', 'state', 'message_id', 'sent_at', 'error_message',
        ])[0]

    # ===== POST /zalo/chatbot/api/conversation/<id>/assign =====

    @http.route(
        '/zalo/chatbot/api/conversation/<int:conv_id>/assign',
        type='jsonrpc',
        auth='user',
    )
    def assign(self, conv_id, agent_id):
        """Assign conversation cho agent.

        Args:
            conv_id: conversation ID
            agent_id: target agent user ID

        Returns:
            dict: {'success': True}
        """
        conversation = request.env['zalo.conversation'].browse(conv_id)
        if not conversation.exists():
            raise ValidationError(_("Conversation không tồn tại."))
        # _check_user_access('assign') raises AccessDenied nếu không phải supervisor
        conversation._check_user_access('assign')

        agent = request.env['res.users'].browse(agent_id)
        if not agent.exists():
            raise ValidationError(_("Agent không tồn tại."))

        conversation.action_assign(agent)
        return {'success': True}

    # ===== POST /zalo/chatbot/api/conversation/<id>/close =====

    @http.route(
        '/zalo/chatbot/api/conversation/<int:conv_id>/close',
        type='jsonrpc',
        auth='user',
    )
    def close(self, conv_id, reason='resolved'):
        """Đóng conversation.

        Args:
            conv_id: conversation ID
            reason: lý do đóng (resolved/waiting_customer/spam/unreachable/other)

        Returns:
            dict: {'success': True}
        """
        conversation = request.env['zalo.conversation'].browse(conv_id)
        if not conversation.exists():
            raise ValidationError(_("Conversation không tồn tại."))
        conversation._check_user_access('write')

        conversation.action_close(reason)
        return {'success': True}
