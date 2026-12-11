# -*- coding: utf-8 -*-
"""ZaloChatbotService — service layer cho Zalo Chatbot Management.

Cycle 24-25: TDD Refactor.

Pattern:
- Service class thuần Python, wrap env + chatbot
- Model methods trở thành thin wrapper gọi service
- Tests vẫn pass vì behavior không đổi
- Lợi ích: dễ test in isolation, dễ swap implementation

Spec: FRS §3.1 — ZaloChatbotService class
"""

import ipaddress
import logging
import mimetypes
import socket
from typing import Optional, List
from urllib.parse import urljoin, urlparse

from markupsafe import Markup

from odoo import api, fields, models, _

_logger = logging.getLogger(__name__)


class ZaloChatbotService:
    """Service layer cho Zalo Chatbot.

    Methods tách ra từ zalo.chatbot model:
    - get_user_role(user) ← was _get_user_role
    - process_incoming(payload) ← was process_incoming
    - get_eligible_agents() ← was _get_eligible_agents
    - pick_round_robin(agents) ← was _pick_round_robin
    - pick_load_balance(agents) ← was _pick_load_balance
    - auto_assign_conversation(conv) ← was auto_assign_conversation
    """

    # Role hierarchy for load_balance
    _ROLE_PRIORITY = {
        'admin': 4,
        'supervisor': 3,
        'agent': 2,
        'readonly': 1,
    }

    def __init__(self, env, chatbot):
        """Service constructor.

        Args:
            env: Odoo environment
            chatbot: zalo.chatbot record (browsed singleton)
        """
        self.env = env
        self.chatbot = chatbot

    # ===== Permission =====

    def get_user_role(self, user):
        """Resolve role của user trên chatbot này.

        Resolution order (priority cao → thấp):
        1. Member record (per-user) — direct grant
        2. Group access (per-group) — resolve qua group membership
        3. None — no access

        Returns:
            str: 'admin' / 'supervisor' / 'agent' / 'readonly' / None
        """
        if not user or not user.exists():
            return None

        # 0. The global Zalo admin group is admin of every bot (its record
        #    rules already show them everything).
        if user.sudo().has_group('zalo_chatbot.group_admin'):
            return 'admin'

        # 1. Check Member path (per-user) — wins
        member = self.env['zalo.chatbot.member'].sudo().search([
            ('chatbot_id', '=', self.chatbot.id),
            ('user_id', '=', user.id),
            ('active', '=', True),
        ], limit=1)
        if member:
            return member.role

        # 2. Check Group path (per-group) — fallback
        # A team granted through an implied group counts too: on Odoo 18
        # groups_id already holds the implied groups (all_group_ids on 19).
        user_group_ids = user.groups_id.ids
        if not user_group_ids:
            return None

        group_access = self.env['zalo.chatbot.group.access'].sudo().search([
            ('chatbot_id', '=', self.chatbot.id),
            ('group_id', 'in', user_group_ids),
            ('active', '=', True),
        ])

        if not group_access:
            return None

        # Nếu user thuộc nhiều groups, lấy role cao nhất
        best_role = max(
            group_access.mapped('role'),
            key=lambda r: self._ROLE_PRIORITY.get(r, 0),
        )
        return best_role

    # ===== Auto-assign =====

    def get_eligible_agents(self):
        """Lấy danh sách user có quyền agent/supervisor/admin trên chatbot này.

        Returns:
            res.users recordset (active=True, có role agent/supervisor/admin)
        """
        members = self.env['zalo.chatbot.member'].sudo().search([
            ('chatbot_id', '=', self.chatbot.id),
            ('active', '=', True),
        ]).mapped('user_id')
        groups = self.env['zalo.chatbot.group.access'].sudo().search([
            ('chatbot_id', '=', self.chatbot.id),
            ('active', '=', True),
        ]).mapped('group_id')
        # A role given to a group counts for the groups implying it: on Odoo 18
        # res.groups.users already holds those members (all_user_ids on 19).
        candidates = (members | groups.sudo().users).filtered('active')
        # The role decides, as everywhere else: a member record wins over the
        # groups (a read-only member is no agent whatever their team).
        return candidates.filtered(lambda u: self.get_user_role(u) in ('admin', 'supervisor', 'agent'))

    def pick_round_robin(self, agents):
        """Round-robin: pick agent theo index, cycle khi hết.

        Returns:
            res.users record hoặc None nếu agents rỗng
        """
        if not agents:
            return None

        sorted_agents = agents.sorted('id')
        idx = self.chatbot.round_robin_index % len(sorted_agents)
        picked = sorted_agents[idx]

        self.chatbot.sudo().write({
            'round_robin_index': (self.chatbot.round_robin_index + 1) % (10 ** 9),
        })
        return picked

    def pick_load_balance(self, agents):
        """Load-balance: pick agent có ít open conv nhất.

        Returns:
            res.users record hoặc None nếu agents rỗng
        """
        if not agents:
            return None

        Conversation = self.env['zalo.conversation']
        conv_counts = {}
        for agent in agents:
            count = Conversation.sudo().search_count([
                ('chatbot_id', '=', self.chatbot.id),
                ('assigned_agent_id', '=', agent.id),
                ('state', 'in', ['assigned', 'waiting']),
            ])
            conv_counts[agent.id] = count

        min_count = min(conv_counts.values())
        candidates = agents.filtered(lambda a: conv_counts[a.id] == min_count)
        return candidates.sorted('id')[0] if candidates else None

    def pick_first_available(self, agents):
        """First-available: pick agent theo Odoo ``im_status``.

        Cycle 19b: TDD - fix bug first_available đang gọi nhầm pick_round_robin.

        Spec: FRS §3.1 + W4 workaround.
        Zalo Bot Platform không cung cấp user presence API → workaround dùng
        Odoo ``res.users.im_status`` (compute từ bus.presence).

        Resolution priority:
        1. Agent có ``im_status='online'`` (ưu tiên cao nhất)
        2. Agent connected (``away`` / ``busy``) — miễn không offline
        3. First agent (last resort, khi tất cả đều offline)

        Args:
            agents: res.users recordset (eligible agents)

        Returns:
            res.users record hoặc None nếu agents rỗng
        """
        if not agents:
            return None

        # Test injection: cho phép test set im_status qua context
        # (res.users.im_status là compute field phụ thuộc bus.presence
        # → không set trực tiếp được từ test).
        im_status_map = self.env.context.get('_test_im_status_map', {})

        def get_status(agent):
            if im_status_map and agent.id in im_status_map:
                return im_status_map[agent.id]
            return agent.im_status or 'offline'

        sorted_agents = agents.sorted('id')

        # Priority 1: online
        online = sorted_agents.filtered(lambda a: get_status(a) == 'online')
        if online:
            return online[0]

        # Priority 2: connected (away/busy)
        connected = sorted_agents.filtered(
            lambda a: get_status(a) in ('online', 'away', 'busy')
        )
        if connected:
            return connected[0]

        # Priority 3: first agent (last resort khi tất cả offline)
        return sorted_agents[0]

    def auto_assign_conversation(self, conversation):
        """Auto-assign conversation theo chatbot.auto_assign_mode.

        Returns:
            bool: True nếu assigned thành công, False nếu skip
        """
        if self.chatbot.auto_assign_mode == 'none':
            return False
        if conversation.assigned_agent_id:
            return False

        agents = self.get_eligible_agents()
        if not agents:
            _logger.info(
                "auto_assign_conversation: no eligible agents for bot %s",
                self.chatbot.name,
            )
            return False

        if self.chatbot.auto_assign_mode == 'round_robin':
            agent = self.pick_round_robin(agents)
        elif self.chatbot.auto_assign_mode == 'load_balance':
            agent = self.pick_load_balance(agents)
        elif self.chatbot.auto_assign_mode == 'first_available':
            # Cycle 19b fix: was pick_round_robin - BUG
            agent = self.pick_first_available(agents)
        else:
            return False

        if not agent:
            return False

        conversation.sudo().write({
            'assigned_agent_id': agent.id,
            'assigned_at': fields.Datetime.now(),
            'state': 'assigned',
        })
        # Like a manual assignment: the agent joins the customer's Discuss channel.
        if conversation._mail_channel_id and agent.partner_id:
            conversation._mail_channel_id.sudo().add_members(
                partner_ids=[agent.partner_id.id], post_joined_message=False)

        self.env['zalo.chatbot.audit'].sudo().create({
            'chatbot_id': self.chatbot.id,
            'conversation_id': conversation.id,
            'action': 'conversation_assigned',
            'actor_id': False,
            'actor_type': 'system',
            'details': f'{{"to_agent_id": {agent.id}, "mode": "{self.chatbot.auto_assign_mode}"}}',
        })

        return True

    # ===== Incoming webhook =====

    def process_incoming(self, payload):
        """Process webhook payload từ Zalo Bot Platform.

        Zalo's actual webhook format (verified 2026-06-07 from real webhooks):
        {event_name, message} — INNER format, NO outer wrapper

        But the API documentation shows wrapper format:
        {ok: true, result: {event_name, message}}

        → Defensive parsing: detect which format, normalize to inner.

        Returns:
            zalo.conversation record (or None if invalid)
        """
        # Defensive parsing — handle BOTH formats
        # Format 1 (per Zalo docs): {ok, result: {event_name, message, ...}}
        # Format 2 (real Zalo): {event_name, message, ...}
        if isinstance(payload, dict) and 'result' in payload and isinstance(payload.get('result'), dict):
            inner = payload.get('result') or {}
        elif isinstance(payload, dict) and 'event_name' in payload:
            inner = payload
        else:
            _logger.warning(
                "process_incoming: unknown payload format. Keys: %s",
                list(payload.keys()) if isinstance(payload, dict) else type(payload).__name__,
            )
            return None

        event_name = inner.get('event_name')
        message_data = inner.get('message', {}) or {}

        # Sent by Zalo when a webhook is registered; it only needs the HTTP 200.
        if event_name == 'webhook.test':
            _logger.info("Zalo webhook test received for bot %s", self.chatbot.id)
            return None

        from_data = message_data.get('from', {}) or {}
        external_user_id = from_data.get('id')
        display_name = from_data.get('display_name', '')

        if not external_user_id:
            _logger.warning(
                "process_incoming: missing from.id. event=%s, payload_keys=%s",
                event_name, list(inner.keys()),
            )
            return None

        # 1. Find or create conversation
        Conversation = self.env['zalo.conversation']
        # Archived conversations count: the cron archives closed ones after a
        # week, and a returning customer must land back in theirs (a second
        # one would break the unique constraint and lose every message).
        conv = Conversation.sudo().with_context(active_test=False).search([
            ('chatbot_id', '=', self.chatbot.id),
            ('external_user_id', '=', external_user_id),
        ], limit=1)
        if conv and (not conv.active or conv.state in ('closed', 'archived')):
            conv.write({
                'active': True,
                'state': 'assigned' if conv.assigned_agent_id else 'open',
                'closed_at': False,
                'closed_by': False,
                'close_reason': False,
                'stale_alert_sent_at': False,
            })

        if not conv:
            conv = Conversation.sudo().create({
                'chatbot_id': self.chatbot.id,
                'external_user_id': external_user_id,
                'external_user_name': display_name,
            })

        # The bot's assignment mode (round robin, load, first available) picks
        # an agent for a conversation nobody handles yet.
        if not conv.assigned_agent_id:
            self.auto_assign_conversation(conv)

        # 2. Handle theo event_name (bảng trường: https://bot.zapps.me/docs/webhook/)
        Message = self.env['zalo.message']
        base_vals = {
            'conversation_id': conv.id,
            'direction': 'incoming',
            'event_name': event_name,
            'message_id': message_data.get('message_id'),
            'author_type': 'external',
            'external_user_id': external_user_id,
            'zalo_date': message_data.get('date'),
        }
        content_vals = None

        if event_name == 'message.text.received':
            content_vals = {'message_type': 'text', 'text_content': message_data.get('text', '')}
        elif event_name == 'message.image.received':
            content_vals = {
                'message_type': 'photo',
                # Zalo sends ``photo_url``; older docs/examples use ``photo``.
                'photo_url': message_data.get('photo_url') or message_data.get('photo'),
                'photo_caption': message_data.get('caption', ''),
            }
        elif event_name == 'message.sticker.received':
            content_vals = {
                'message_type': 'sticker',
                'sticker_id': message_data.get('sticker'),
                # Zalo sends ``sticker_url``; ``url`` is what older payloads used.
                'sticker_url': message_data.get('sticker_url') or message_data.get('url'),
            }
        elif event_name == 'message.voice.received':
            content_vals = {'message_type': 'voice', 'media_url': message_data.get('voice_url')}
        elif event_name == 'message.file.received':
            size = message_data.get('file_size')
            content_vals = {
                'message_type': 'file',
                'media_url': message_data.get('file_url'),
                'file_name': message_data.get('file_name'),
                'file_size': int(size) if str(size or '').isdigit() else 0,
            }
        elif event_name == 'message.link.received':
            content_vals = {
                'message_type': 'link',
                'text_content': message_data.get('caption', ''),
                'link_url': message_data.get('link_url'),
                'link_title': message_data.get('title'),
                'link_description': message_data.get('description'),
            }
        elif event_name == 'message.unsupported.received':
            conv.sudo().write({'is_protected_user': True})
            Message.sudo().create(dict(
                base_vals,
                message_type='unsupported',
                state='skipped',
                is_protected_content=True,
            ))
        else:
            _logger.warning(
                "process_incoming: event %s is not handled (bot %s, message %s)",
                event_name, self.chatbot.id, message_data.get('message_id'),
            )

        if content_vals:
            zalo_msg = Message.sudo().create(dict(base_vals, **content_vals))
            # Zalo does not keep media URLs valid for long: store the file now.
            self._download_zalo_media_to_attachment(zalo_msg)
            # Mirror sang Discuss để agent thấy + nhận thông báo.
            self._mirror_inbound_to_mail_message(conv, zalo_msg, message_data)

        # Bus push
        self._push_incoming_message_bus(conv, message_data, event_name)
        return conv

    def _notification_partners(self, conversation):
        """Partners allowed to see this conversation in real time.

        Bus notifications go to each person's own partner channel: a string
        channel such as ``zalo_chatbot_<id>`` can be subscribed to by any
        session and would leak message snippets.
        """
        agents = self.get_eligible_agents()
        assignee = conversation.sudo().assigned_agent_id
        if assignee:
            # Handled: its agent and those who oversee the bot, not every agent.
            users = assignee | agents.filtered(lambda u: self.get_user_role(u) in ('admin', 'supervisor'))
        else:
            users = agents  # in the queue: anyone may claim it
        return users.filtered('active').partner_id

    def _push_incoming_message_bus(self, conversation, message_data, event_name):
        """Push notification lên bus.bus cho OWL UI realtime."""
        try:
            payload = {
                'event': 'incoming_message',
                'chatbot_id': self.chatbot.id,
                'conversation_id': conversation.id,
                'message_id': message_data.get('message_id'),
                'event_name': event_name,
                'snippet': (message_data.get('text') or '')[:100],
            }
            Bus = self.env['bus.bus'].sudo()
            for partner in self._notification_partners(conversation):
                Bus._sendone(partner, 'zalo_chatbot/notification', payload)
        except Exception as e:
            _logger.warning(
                "Failed to push bus notification for bot %s: %s", self.chatbot.id, e
            )

    # ===== Mail mirror (Cycle 45d - Task 2) =====

    def _resolve_inbound_author(self, conversation, message_data):
        """Xác định author cho inbound message mirror.

        Trả về ``(author_id, email_from)`` truyền thẳng cho ``message_post``:

        - Nếu conversation có ``linked_user_id`` (khách đã SSO Zalo, là 1
          res.users) → dùng partner của user đó làm author. Message hiển thị
          đúng tên khách và author≠agent nên agent (member) vẫn nhận unread.
        - Ngược lại → ``author_id=False`` + ``email_from=display_name``. Discuss
          hiển thị tên khách như external author, và vì không có author partner
          trùng với agent nên message sinh unread/notification cho member.

        KHÔNG dùng ``base.partner_admin`` làm author — đó là bug cũ khiến inbound
        hiển thị như admin gửi và (khi admin là member duy nhất) không sinh
        thông báo.
        """
        linked = conversation.linked_user_id
        if linked and linked.partner_id:
            return linked.partner_id.id, None
        from_data = message_data.get('from', {}) or {}
        display_name = (
            from_data.get('display_name')
            or conversation.external_user_name
            or f"Zalo {conversation.external_user_id}"
        )
        return False, display_name

    def _build_mirror_body(self, zalo_msg):
        """Dựng HTML body cho mail.message mirror theo loại tin.

        Hỗ trợ text / photo / sticker (và fallback unsupported). Mọi nội dung
        do khách cung cấp đều được escape để tránh XSS qua payload Zalo.

        Bug G (2026-06-09): Zalo client gửi text smiley shortcuts (":d",
        ":)", "<3"...) thay vì Unicode emoji → Discuss hiển thị raw ":d"
        khó đọc. Convert shortcut phổ biến → Unicode emoji tại đây để admin
        scan message nhanh hơn. DB vẫn lưu raw text để audit/debug.
        """
        from markupsafe import escape
        mt = zalo_msg.message_type
        if mt == 'text':
            text = zalo_msg.text_content or ''
            text = self._smiley_to_unicode(text)
            return f"<p>{escape(text)}</p>"
        if mt == 'photo':
            caption = escape(zalo_msg.photo_caption or '')
            url = zalo_msg.photo_url or ''
            # Stored: the attachment shows the picture. Otherwise fall back to
            # Zalo's copy, which lasts only a while.
            img = (
                f'<img src="{escape(url)}" alt="photo" '
                f'style="max-width:300px;border-radius:8px"/>'
                if url and not zalo_msg.attachment_ids else ''
            )
            head = f"<p>📷 {caption}</p>" if caption else "<p>📷</p>"
            return f"{head}{img}"
        if mt == 'sticker':
            sticker_url = escape(zalo_msg.sticker_url or '')
            sticker_id = escape(zalo_msg.sticker_id or '')
            if zalo_msg.attachment_ids:
                return "<p>😊 Sticker</p>"
            if sticker_url:
                # Not stored: show Zalo's copy while it lasts
                return (
                    f'<p><img src="{sticker_url}" alt="sticker {sticker_id}" '
                    f'style="max-width:130px;max-height:130px"/></p>'
                )
            return f"<p><em>😊 Sticker ({sticker_id})</em></p>"
        if mt in ('voice', 'file'):
            label = "🎤 Tin nhắn thoại" if mt == 'voice' else f"📎 {escape(zalo_msg.file_name or 'Tệp')}"
            if zalo_msg.attachment_ids or not self._is_web_url(zalo_msg.media_url):
                return f"<p>{label}</p>"
            # Not stored (too big, or refused): link to Zalo's copy while it lasts.
            return f'<p>{label} &mdash; <a href="{escape(zalo_msg.media_url)}" target="_blank">tải từ Zalo</a></p>'
        if mt == 'link':
            parts = []
            if zalo_msg.text_content:
                parts.append(f"<p>{escape(self._smiley_to_unicode(zalo_msg.text_content))}</p>")
            url = zalo_msg.link_url or ''
            title = escape(zalo_msg.link_title or url)
            if self._is_web_url(url):
                parts.append(f'<p>🔗 <a href="{escape(url)}" target="_blank">{title}</a></p>')
            else:
                parts.append(f"<p>🔗 {title} ({escape(url)})</p>")
            if zalo_msg.link_description:
                parts.append(f"<p><em>{escape(zalo_msg.link_description)}</em></p>")
            return ''.join(parts)
        return f"<p><em>[{escape(mt or 'unsupported')}]</em></p>"

    @staticmethod
    def _is_web_url(url):
        """Only http(s) URLs from a payload become links (no ``javascript:``)."""
        try:
            return urlparse(url or '').scheme in ('http', 'https')
        except ValueError:
            return False

    # ----- Bug G: text smiley → Unicode emoji -----

    # Bảng shortcut phổ biến. Chỉ match WHOLE-WORD (sau khi strip) để tránh
    # false-positive trong câu dài (vd "buy :d later" → KHÔNG convert).
    _SHORTCUT_EMOJI_MAP = {
        # 😄
        ':d': '😄', ':-d': '😄', ':D': '😄', ':-D': '😄',
        '=d': '😄', '=-d': '😄', '=D': '😄', '=-D': '😄',
        # 😆 (cười lớn)
        'xd': '😆', 'XD': '😆', 'xD': '😆', 'Xd': '😆',
        # 🙂
        ':)': '🙂', ':-)': '🙂',
        # 🙁
        ':(': '🙁', ':-(': '🙁',
        # 😛
        ':p': '😛', ':-p': '😛', ':P': '😛', ':-P': '😛',
        '=p': '😛', '=P': '😛',
        # 😉
        ';)': '😉', ';-)': '😉',
        # 😢
        ":'-(": '😢', ":'(" : '😢',
        # 😐
        ':|': '😐', ':-|': '😐',
        # 😕
        ':/': '😕', ':-/': '😕',
        # 😮
        ':o': '😮', ':-o': '😮', ':O': '😮', ':-O': '😮',
        # ❤️
        '<3': '❤️',
    }

    @classmethod
    def _smiley_to_unicode(cls, text):
        """Map Zalo text shortcut → Unicode emoji, dùng word-boundary rule.

        Bug G v2 (2026-06-09): match mở rộng cho shortcut standalone giữa các
        token (vd "xin chào :)" → "xin chào 🙂"). Tránh false-positive cho:
          - URL có chứa ký tự đặc biệt ("http://x:)" không bị convert)
          - Punctuation dính (":)," vẫn match ":)" → giữ "," ở cuối)

        Args:
            text: raw text từ zalo.message.text_content

        Returns:
            text đã convert từng token; token không match giữ nguyên
        """
        import re
        if not text:
            return text

        def _looks_like_url(tok: str) -> bool:
            return ('://' in tok) or tok.lower().startswith(('www.', 'http', 'ftp'))

        def _match_token(tok: str) -> str:
            # Try up to 3 trailing punctuation chars (".!?,;:")
            for trail in range(0, 4):
                core = tok if trail == 0 else tok[:-trail]
                # Stop nếu core rỗng hoặc chỉ còn punctuation
                if not core or core in cls._SHORTCUT_EMOJI_MAP:
                    if core in cls._SHORTCUT_EMOJI_MAP:
                        return cls._SHORTCUT_EMOJI_MAP[core] + tok[len(core):]
                    break
            return tok

        parts = re.split(r'(\s+)', text)
        out = []
        for p in parts:
            if not p or p.isspace():
                out.append(p)
                continue
            if _looks_like_url(p):
                # Skip URL entirely — protect ":)" in "http://x:)" etc.
                out.append(p)
                continue
            out.append(_match_token(p))
        return ''.join(out)

    DEFAULT_MEDIA_MAX_BYTES = 25 * 1024 * 1024

    def _media_max_bytes(self):
        """Largest voice/file/picture stored (system parameter ``zalo_chatbot.media_max_bytes``)."""
        value = self.env['ir.config_parameter'].sudo().get_param('zalo_chatbot.media_max_bytes')
        return int(value) if str(value or '').isdigit() else self.DEFAULT_MEDIA_MAX_BYTES

    @staticmethod
    def _read_capped(resp, cap):
        """Body of a streamed response, or None when it is larger than ``cap`` bytes."""
        length = resp.headers.get('Content-Length')
        if str(length or '').isdigit() and int(length) > cap:
            return None
        chunks, total = [], 0
        for chunk in resp.iter_content(64 * 1024):
            total += len(chunk)
            if total > cap:
                return None
            chunks.append(chunk)
        return b''.join(chunks)

    def _download_zalo_media_to_attachment(self, zalo_msg):
        """Store the picture, sticker, voice or file of an incoming message.

        The file becomes a private attachment of the conversation, linked to
        ``zalo_msg.attachment_ids``: whoever may read the conversation may open
        it (``public`` would let anyone fetch it). Zalo's URLs do not stay
        valid for long, hence the download at reception.

        Only https URLs on Zalo's media domains are fetched, redirects
        included (see ``_is_safe_media_url``), up to ``_media_max_bytes``.

        Returns:
            list[int] attachment IDs (one when stored, [] otherwise)
        """
        kind = zalo_msg.message_type
        url = {
            'photo': zalo_msg.photo_url,
            'sticker': zalo_msg.sticker_url,
            'voice': zalo_msg.media_url,
            'file': zalo_msg.media_url,
        }.get(kind)
        if not url:
            return []
        if not self._is_safe_media_url(url):
            _logger.warning("Zalo media URL refused (not a Zalo https URL): %s", url)
            return []

        try:
            import requests as _req
        except ImportError:
            _logger.warning("`requests` is not installed: cannot download Zalo media %s", url)
            return []

        cap = self._media_max_bytes()
        try:
            # Follow CDN redirects by hand so every hop passes the same check.
            for _hop in range(4):
                resp = _req.get(url, timeout=10, allow_redirects=False, stream=True)
                location = resp.headers.get('Location') if resp.status_code in (301, 302, 303, 307, 308) else None
                if not location:
                    break
                url = urljoin(url, location)
                if not self._is_safe_media_url(url):
                    _logger.warning("Zalo media redirect refused: %s", url)
                    return []
            if resp.status_code != 200:
                _logger.warning("Zalo media download failed: HTTP %s | url=%s", resp.status_code, url)
                return []
            content = self._read_capped(resp, cap)
        except Exception as e:
            _logger.warning("Zalo media download failed: %s | url=%s", e, url)
            return []

        if content is None:
            _logger.warning("Zalo media larger than %d bytes, not stored | url=%s", cap, url)
            return []
        # Pictures under 100 bytes are error pages, not images.
        if not content or (kind in ('photo', 'sticker') and len(content) < 100):
            _logger.warning("Zalo media download invalid: %d bytes | url=%s", len(content or b''), url)
            return []

        content_type = (resp.headers.get('Content-Type') or '').split(';')[0].strip().lower()
        content_type = self._MIMETYPE_ALIASES.get(content_type, content_type)
        if kind in ('photo', 'sticker'):
            content_type = content_type or 'image/jpeg'
            ext = next((e for e in ('png', 'gif', 'webp') if e in content_type), 'jpg')
            name = f"zalo_{kind}_{zalo_msg.message_id or zalo_msg.id}.{ext}"
        elif kind == 'file' and zalo_msg.file_name:
            name = zalo_msg.file_name.replace('\\', '/').rsplit('/', 1)[-1] or f"zalo_file_{zalo_msg.id}"
        else:
            ext = mimetypes.guess_extension(content_type) or ''
            name = f"zalo_{kind}_{zalo_msg.message_id or zalo_msg.id}{ext}"
        vals = {
            'name': name,
            'raw': content,
            'res_model': 'zalo.conversation',
            'res_id': zalo_msg.conversation_id.id,
        }
        if content_type and content_type != 'application/octet-stream':
            vals['mimetype'] = content_type

        try:
            # The customer chose the file: HTML/SVG/XML is stored as text/plain
            # so that opening it cannot run script in Odoo's origin.
            att = self.env['ir.attachment'].sudo().with_context(
                attachments_mime_plainxml=True,
            ).create(vals)
            zalo_msg.sudo().attachment_ids = [(4, att.id)]
            _logger.info("Stored Zalo %s, %d bytes, as attachment %s", kind, len(content), att.id)
            return [att.id]
        except Exception as e:
            _logger.exception("Failed to store Zalo %s as attachment: %s", kind, e)
            return []

    # Zalo's CDN says image/jpg; Odoo's file viewer only shows image/jpeg as a picture.
    _MIMETYPE_ALIASES = {'image/jpg': 'image/jpeg', 'image/pjpeg': 'image/jpeg', 'image/x-png': 'image/png'}

    # dlfl.vn: where Zalo serves the files customers send (file-stal-*.dlfl.vn).
    DEFAULT_MEDIA_DOMAINS = 'zdn.vn,zadn.vn,dlfl.vn,zalo.me,zaloapp.com,zalo.vn,zaloplatforms.com'

    def _is_safe_media_url(self, url):
        """Only fetch https URLs on Zalo's media domains that resolve to
        public addresses.

        The URL comes from the webhook payload; without this check the server
        could be made to fetch internal addresses (SSRF). The domain list
        (system parameter ``zalo_chatbot.media_domains``) also rules out DNS
        tricks on attacker-owned names.
        """
        try:
            parsed = urlparse(url)
        except ValueError:
            return False
        if parsed.scheme != 'https' or not parsed.hostname:
            return False
        domains = self.env['ir.config_parameter'].sudo().get_param(
            'zalo_chatbot.media_domains', self.DEFAULT_MEDIA_DOMAINS)
        host = parsed.hostname.lower().rstrip('.')
        allowed = [d.strip().lower() for d in domains.split(',') if d.strip()]
        if not any(host == d or host.endswith('.' + d) for d in allowed):
            return False
        try:
            infos = socket.getaddrinfo(parsed.hostname, parsed.port or 443, proto=socket.IPPROTO_TCP)
        except (socket.gaierror, UnicodeError, ValueError):
            return False
        addresses = {info[4][0] for info in infos}
        return bool(addresses) and all(ipaddress.ip_address(a).is_global for a in addresses)

    def _mirror_inbound_to_mail_message(self, conversation, zalo_msg, message_data):
        """Mirror zalo.message sang mail.message thông qua discuss.channel.

        Mỗi inbound message (text/photo/sticker) tạo thêm 1 ``mail.message`` trên
        channel — link qua ``zalo.message.mail_message_id`` — để hiện trong
        Discuss UI và sinh thông báo cho agent là member.

        Author = khách Zalo (xem ``_resolve_inbound_author``), subtype
        ``mail.mt_comment`` (message thật, sinh notification) thay vì mt_note.

        KHÔNG re-target ``res_id``/``model`` về zalo.conversation: Discuss chỉ
        hiển thị messages với ``model='discuss.channel'``. Query từ phía
        conversation đi qua ``zalo.message.mail_message_id`` hoặc
        ``discuss.channel.message_ids``.

        Args:
            conversation: zalo.conversation record
            zalo_msg: zalo.message vừa tạo (text/photo/sticker)
            message_data: dict payload từ Zalo webhook
        """
        if not conversation._mail_channel_id:
            _logger.debug(
                "Skipping mail mirror: conv %s has no _mail_channel_id",
                conversation.id,
            )
            return

        body_html = self._build_mirror_body(zalo_msg)
        author_id, email_from = self._resolve_inbound_author(
            conversation, message_data,
        )
        # Bug H fix (2026-06-09): ảnh/sticker/thoại/tệp đã được tải về
        # ir.attachment (process_incoming) → attach vào mail.message để Discuss
        # render qua OWL attachment component. Discuss sanitizer thường strip
        # <img src="external"> trong body.
        attachment_ids = zalo_msg.attachment_ids.ids

        # NOTE: Không bọc try/except. Nếu mirror fail, exception sẽ
        # propagate lên queue_job → retry (max_retries=5). Nếu nuốt lỗi
        # tại đây, zalo.message đã tạo nhưng mail.message không có → data
        # inconsistency, agent không thấy message trong Discuss.
        #
        # Bug D fix (2026-06-08): Odoo 19 ``mail.thread.message_post`` không
        # còn nhận kwarg ``body_is_html``; cần truyền ``body`` là
        # ``markupsafe.Markup`` để Odoo coi là HTML đã safe. Nếu để str
        # raw thì sanitize sẽ escape mọi tag (Discuss hiện literal "<p>...").
        # ``_build_mirror_body`` đã ``escape()`` content khách → wrap Markup
        # tại đây an toàn (XSS-safe).
        #
        # Bug E (2026-06-08): ``_zalo_skip_forward=True`` để inbound mirror
        # KHÔNG bị handler ``discuss_channel.message_post`` forward NGƯỢC sang
        # Zalo (sẽ tạo loop user gửi → ta gửi lại chính họ).
        #
        # Bug H (2026-06-09): truyền ``attachment_ids`` để Discuss render
        # ảnh/sticker inline qua OWL attachment component (robust hơn
        # <img src="external"> trong HTML body, dễ bị sanitizer strip).
        post_kwargs = {
            'body': Markup(body_html),
            'message_type': 'comment',
            'author_id': author_id,
            'email_from': email_from,
            'subtype_xmlid': 'mail.mt_comment',
        }
        if attachment_ids:
            post_kwargs['attachment_ids'] = attachment_ids
        mail_msg = conversation._mail_channel_id.sudo().with_context(
            mail_create_nosubscribe=True,
            _zalo_skip_forward=True,
        ).message_post(**post_kwargs)

        # Odoo 19: truyền attachment_ids vào message_post đôi khi KHÔNG tự
        # link attachment vào message.attachment_ids M2M (link silently fails
        # nếu attachment không match `_name` filter của message_post). Force
        # link bằng M2M command + set res_model/res_id cho Discuss filter.
        if attachment_ids and not mail_msg.attachment_ids:
            mail_msg.sudo().write({
                'attachment_ids': [(4, aid) for aid in attachment_ids],
            })
        # Link zalo.message → mail.message for cross-referencing
        zalo_msg.sudo().mail_message_id = mail_msg.id
