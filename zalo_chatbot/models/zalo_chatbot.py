# -*- coding: utf-8 -*-
"""Model zalo.chatbot -- cấu hình chatbot Zalo.

TDD Cycle 1-4: Implement minimum để pass tests.
Cycle 24-25: Refactor -- methods delegate to ZaloChatbotService.
Tests vẫn pass vì behavior không đổi (model methods là thin wrapper).

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §2.1
"""

import base64
import io
import logging
from urllib.parse import urlparse

import qrcode

from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)


class ZaloChatbot(models.Model):
    _name = 'zalo.chatbot'
    _description = 'Zalo Chatbot Configuration'
    _order = 'name, id'

    name = fields.Char(
        string='Tên chatbot',
        required=True,
        index=True,
    )
    type = fields.Selection(
        selection=[
            ('personal', 'Bot Cá Nhân (Personal Bot)'),
            ('oa', 'Zalo OA Bot (chưa hỗ trợ gửi/nhận)'),
        ],
        string='Loại bot',
        required=True,
    )
    active = fields.Boolean(
        string='Active',
        default=True,
    )

    # ===== Personal Bot fields =====
    bot_token = fields.Char(
        string='Bot Token',
        groups='zalo_chatbot.group_admin',
        help='Lấy từ Zalo Bot Creator. Format: 123456789:abc-xyz',
    )
    bot_info = fields.Json(
        string='Bot Info',
        help='Cache từ getMe API call (id, account_name, ...). '
             'Update mỗi lần health check (FRS §7.1).',
    )
    bot_info_updated_at = fields.Datetime(
        string='Bot Info Updated At',
        help='Lần getMe cuối cùng thành công.',
    )

    # ===== Zalo OA Bot fields =====
    app_id = fields.Char(string='App ID')
    secret_key = fields.Char(string='Secret Key', groups='zalo_chatbot.group_admin')
    oa_id = fields.Char(string='OA ID')
    access_token = fields.Char(string='OA Access Token', groups='zalo_chatbot.group_admin')
    refresh_token = fields.Char(string='OA Refresh Token', groups='zalo_chatbot.group_admin')
    token_expire_at = fields.Datetime(string='Token Expire At')

    # ===== Sharing the bot with customers =====
    # Zalo's Bot API returns no link or QR code for a bot: the owner copies the
    # share link from the Zalo app and Odoo draws the QR code from it.
    chat_url = fields.Char(
        string='Chat Link',
        help="The bot's share link, copied from the Zalo app. Customers open it, "
             "or scan the QR code, to start chatting with the bot.",
    )
    qr_code = fields.Binary(
        string='QR Code',
        compute='_compute_qr_code',
        help='QR code of the chat link, to print or post where customers will see it.',
    )

    @api.depends('chat_url')
    def _compute_qr_code(self):
        # Drawn with qrcode + Pillow (both Odoo requirements, as in pos_self_order):
        # reportlab's PNG renderer is an optional package on some installs.
        for bot in self:
            if not bot.chat_url:
                bot.qr_code = False
                continue
            qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=4)
            qr.add_data(bot.chat_url.strip())
            qr.make(fit=True)
            png = io.BytesIO()
            qr.make_image(fill_color='black', back_color='white').save(png, format='PNG')
            bot.qr_code = base64.b64encode(png.getvalue())

    @api.constrains('chat_url')
    def _check_chat_url(self):
        for bot in self:
            if not bot.chat_url:
                continue
            url = urlparse(bot.chat_url.strip())
            if url.scheme not in ('http', 'https') or not url.netloc:
                raise ValidationError(_("The chat link must be a web address starting with https://"))

    # ===== Webhook =====
    webhook_url = fields.Char(string='Webhook URL')
    webhook_secret = fields.Char(
        string='Webhook Secret Token',
        groups='zalo_chatbot.group_admin',
        help='Secret dùng verify X-Bot-Api-Secret-Token header. 8-256 ký tự.',
    )
    webhook_registered_at = fields.Datetime(string='Webhook Registered At')

    # ===== Access Control (Cycle 9) =====
    member_ids = fields.One2many(
        'zalo.chatbot.member',
        'chatbot_id',
        string='Members (per-user)',
    )
    access_group_ids = fields.One2many(
        'zalo.chatbot.group.access',
        'chatbot_id',
        string='Group Access (per-group)',
    )

    # ===== Auto-assign (Cycles 16-17) =====
    auto_assign_mode = fields.Selection([
        ('none', 'None (manual)'),
        ('round_robin', 'Round Robin'),
        ('load_balance', 'Load Balance'),
        ('first_available', 'First Available'),
    ], string='Auto Assign Mode', default='none', required=True)
    round_robin_index = fields.Integer(
        string='Round Robin Index',
        default=0,
        help='Pointer cho round-robin. Tăng sau mỗi lần assign.',
    )

    # ===== Welcome / Offline messages (FRS §2.1) =====
    welcome_message = fields.Text(
        string='Welcome Message',
        help='Tin nhắn auto-reply khi user chat lần đầu.',
    )
    offline_message = fields.Text(
        string='Offline Message',
        help='Tin nhắn reply khi không có agent online.',
    )
    working_hours_start = fields.Float(
        string='Working Hours Start',
        help='Giờ bắt đầu làm việc (vd: 8.0 = 8:00).',
    )
    working_hours_end = fields.Float(
        string='Working Hours End',
        help='Giờ kết thúc làm việc (vd: 17.5 = 17:30).',
    )
    working_days = fields.Selection([
        ('mon_fri', 'Mon-Fri'),
        ('mon_sat', 'Mon-Sat'),
        ('all_week', 'All Week'),
    ], string='Working Days', default='mon_fri')

    # ===== State =====
    state = fields.Selection(
        selection=[
            ('draft', 'Draft'),
            ('active', 'Active'),
            ('expired', 'Token Expired'),
            ('error', 'Error'),
        ],
        string='Trạng thái',
        default='draft',
    )

    # ===== Multi-company =====
    company_id = fields.Many2one(
        'res.company',
        string='Công ty',
        required=True,
        default=lambda self: self.env.company,
    )

    # ===== Constraints =====

    @api.constrains('type', 'bot_token')
    def _check_personal_token(self):
        """Cycle 2: Personal Bot phải có bot_token."""
        for r in self:
            if r.type == 'personal' and not r.bot_token:
                raise ValidationError(
                    "Bot Cá Nhân cần có Bot Token. "
                    "Lấy từ Zalo Bot Creator (https://bot.zapps.me)."
                )

    @api.constrains('type', 'app_id', 'secret_key', 'oa_id')
    def _check_oa_credentials(self):
        """Cycle 3: Zalo OA phải có đủ 3 credentials (app_id, secret_key, oa_id)."""
        for r in self:
            if r.type == 'oa':
                missing = []
                if not r.app_id:
                    missing.append('App ID')
                if not r.secret_key:
                    missing.append('Secret Key')
                if not r.oa_id:
                    missing.append('OA ID')
                if missing:
                    raise ValidationError(
                        f"Zalo OA Bot cần có: {', '.join(missing)}. "
                        f"Lấy từ https://developers.zalo.me."
                    )

    @api.constrains('webhook_secret')
    def _check_webhook_secret(self):
        """Cycle 4: webhook_secret phải 8-256 ký tự (theo Zalo spec).

        Cho phép rỗng (chưa set) -- sẽ validate khi register webhook.
        """
        for r in self:
            if r.webhook_secret and not (8 <= len(r.webhook_secret) <= 256):
                raise ValidationError(
                    f"Webhook Secret phải có 8-256 ký tự "
                    f"(hiện tại: {len(r.webhook_secret)} ký tự)."
                )

    # ===== Service methods (Cycle 11, refactored in Cycle 24) =====

    def _get_user_role(self, user):
        """Resolve role của user trên chatbot này.

        Cycle 11: Original implementation.
        Cycle 24: Refactor -- delegate to ZaloChatbotService.

        Returns:
            str: 'admin' / 'supervisor' / 'agent' / 'readonly' / None
        """
        self.ensure_one()
        return self._get_service().get_user_role(user)

    def _get_service(self):
        """Helper: trả về ZaloChatbotService cho chatbot này.

        Pattern: thin wrapper để test có thể swap service qua DI.
        """
        from odoo.addons.zalo_chatbot.services.zalo_chatbot_service import (
            ZaloChatbotService,
        )
        return ZaloChatbotService(self.env, self)

    # ===== Service method: process_incoming (Cycle 14, refactored in Cycle 25) =====

    @api.private  # runs as superuser: only the webhook's queue job may call it, not RPC
    def process_incoming(self, payload):
        """Process webhook payload từ Zalo Bot Platform.

        Cycle 14: TDD - implement minimum để pass tests.

        Spec: FRS §3.1, §5.2
        - message.text.received    → incoming text message
        - message.image.received   → incoming photo message
        - message.sticker.received → incoming sticker message
        - message.unsupported.received → protected user (NĐ13/2023)

        Flow (delegated to ZaloChatbotService.process_incoming):
        1. Parse event_name + message
        2. Find or create conversation
        3. Create message (với state=skipped nếu unsupported)
        4. Update conversation (last_message, unread_count)
        5. Push bus notification cho OWL
        6. Return conversation record

        Returns:
            zalo.conversation record
        """
        self.ensure_one()
        return self._get_service().process_incoming(payload)

    def _push_incoming_message_bus(self, conversation, message_data, event_name):
        """Push notification lên bus.bus cho OWL UI realtime.

        Cycle 20: TDD. Cycle 25: Refactor -- delegate to service.
        """
        return self._get_service()._push_incoming_message_bus(
            conversation, message_data, event_name
        )

    # ===== Dependency injection (Cycle 15) =====

    def _get_zalo_api_service(self):
        """Factory: tạo ZaloBotPlatformService cho chatbot này.

        Cycle 15: TDD - method này được mock trong tests.

        Production: dùng ZaloBotPlatformService thật với bot_token.
        Test: mock trả về FakeZaloApi.

        Returns:
            ZaloBotPlatformService instance
        """
        from odoo.addons.zalo_chatbot.services.zalo_bot_api import (
            ZaloBotPlatformService,
        )
        if self.type == 'personal':
            # Tokens are admin-only fields; agents still send through the bot.
            return ZaloBotPlatformService(bot_token=self.sudo().bot_token)
        # Future: OA type
        raise NotImplementedError(
            f"Zalo API service chưa implement cho type={self.type}"
        )

    # ===== Auto-assign service (Cycles 16-17) =====

    def _get_eligible_agents(self):
        """Lấy danh sách user có quyền agent/supervisor/admin trên chatbot này.

        Cycle 16: TDD. Cycle 24: Refactor -- delegate to service.

        Returns:
            res.users recordset
        """
        self.ensure_one()
        return self._get_service().get_eligible_agents()

    def _pick_round_robin(self, agents):
        """Round-robin: pick agent theo index, cycle khi hết.

        Cycle 16: TDD. Cycle 24: Refactor.

        Returns:
            res.users record hoặc None
        """
        return self._get_service().pick_round_robin(agents)

    def _pick_load_balance(self, agents):
        """Load-balance: pick agent có ít open conv nhất.

        Cycle 17: TDD. Cycle 24: Refactor.

        Returns:
            res.users record hoặc None
        """
        return self._get_service().pick_load_balance(agents)

    def _pick_first_available(self, agents):
        """First-available: pick agent theo Odoo im_status.

        Cycle 19b: TDD - fix bug first_available đang gọi nhầm pick_round_robin.
        Spec: FRS §3.1 + W4 workaround.
        """
        return self._get_service().pick_first_available(agents)

    @api.private  # writes as superuser: internal, not for RPC
    def auto_assign_conversation(self, conversation):
        """Auto-assign conversation theo chatbot.auto_assign_mode.

        Cycle 17: TDD. Cycle 24: Refactor.

        Returns:
            bool: True nếu assigned, False nếu skip
        """
        self.ensure_one()
        return self._get_service().auto_assign_conversation(conversation)

    # ===== Button action methods (Cycle 23) =====

    def action_register_webhook(self):
        """Register webhook URL với Zalo. Stub -- implement đầy đủ ở cycle sau.

        Returns:
            dict: notification action
        """
        self.ensure_one()
        # buttons are hidden by groups, RPC is not
        self.check_access_rights('write')
        self.check_access_rule('write')
        webhook_secret = self.sudo().webhook_secret
        if not webhook_secret:
            raise ValidationError(_("Vui lòng set webhook_secret trước."))

        api_service = self._get_oa_safe_api_service()
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url')
        webhook_url = f"{base_url}/zalo/chatbot/webhook/{self.id}"

        result = api_service.set_webhook(webhook_url, webhook_secret)
        if result.get('ok'):
            self.write({
                'webhook_url': webhook_url,
                'webhook_registered_at': fields.Datetime.now(),
            })
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Webhook Registered'),
                    'message': _('Webhook URL: %s') % webhook_url,
                    'type': 'success',
                },
            }
        raise ValidationError(_("Zalo API error: %s") % result.get('description'))

    def _get_oa_safe_api_service(self):
        """API service for UI buttons: explain instead of crashing on OA bots."""
        try:
            return self._get_zalo_api_service()
        except NotImplementedError:
            raise UserError(_(
                "Zalo OA bots are not supported yet. Use a Zalo Bot Platform "
                "personal bot (bot.zapps.me)."
            ))

    def action_test_connection(self):
        """Test connection tới Zalo API."""
        self.ensure_one()
        # buttons are hidden by groups, RPC is not
        self.check_access_rights('write')
        self.check_access_rule('write')
        api_service = self._get_oa_safe_api_service()
        result = api_service.get_me()
        if result.get('ok'):
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Connection OK'),
                    'message': self._describe_bot_info(result.get('result') or {}),
                    'type': 'success',
                },
            }
        raise ValidationError(_("Connection failed: %s") % result.get('description'))

    @staticmethod
    def _describe_bot_info(info):
        """``Bot Innovasol (bot.RdpKnyHD)`` from what ``getMe`` returns."""
        name = info.get('display_name') or info.get('account_name') or str(info.get('id') or '')
        account = info.get('account_name')
        return f"{name} ({account})" if account and account != name else name

    # ===== Cron methods (Cycle 22) =====

    @api.model
    def _cron_health_check(self):
        """Cycle 22a: Cron health check (every 5 minutes).

        Spec: FRS §7.1.
        Verify tất cả chatbot còn active + token valid.
        Update state field dựa trên API response.

        Failure modes:
        - API error → state='error'
        - Exception (network/timeout) → state='error' (KHÔNG crash cron)
        - Inactive bot → skip
        """
        for chatbot in self.search([('active', '=', True)]):
            try:
                api_service = chatbot._get_zalo_api_service()
                info = api_service.get_me()
                if info.get('ok'):
                    chatbot.write({
                        'bot_info': info.get('result', {}),
                        'bot_info_updated_at': fields.Datetime.now(),
                        'state': 'active',
                    })
                else:
                    chatbot.write({'state': 'error'})
            except Exception as e:
                _logger.warning(
                    "Health check failed for bot %s: %s",
                    chatbot.name, e,
                )
                chatbot.write({'state': 'error'})

    @api.model
    def _cron_refresh_oa_token(self):
        """Cycle 22b: Cron refresh OA token (every hour).

        Spec: FRS §7.2.
        Refresh OA access token trước khi expire (< 24h).
        Skip personal bots (chỉ OA cần refresh).
        """
        threshold = fields.Datetime.add(
            fields.Datetime.now(), hours=24
        )
        for chatbot in self.search([
            ('type', '=', 'oa'),
            ('active', '=', True),
            ('token_expire_at', '!=', False),
            ('token_expire_at', '<', threshold),
        ]):
            try:
                chatbot._refresh_oa_token()
            except Exception as e:
                _logger.warning(
                    "OA token refresh failed for bot %s: %s",
                    chatbot.name, e,
                )

    def _refresh_oa_token(self):
        """Refresh OA access token qua Zalo API.

        Cycle 22b helper: được gọi từ _cron_refresh_oa_token.
        Update access_token, refresh_token, token_expire_at.

        Note: chỉ work cho type='oa'. Personal bot không cần.
        """
        self.ensure_one()
        if self.type != 'oa':
            return

        # OA service dùng refresh_token API
        # Tạm thời dùng _get_zalo_api_service (sẽ raise cho OA hiện tại
        # vì chỉ implement cho personal — nhưng cron có try/except)
        try:
            api_service = self._get_zalo_api_service()
        except NotImplementedError:
            # OA service chưa implement trong cycle này
            _logger.debug("OA service not implemented yet for bot %s", self.name)
            return

        result = api_service.refresh_access_token(
            app_id=self.app_id,
            refresh_token=self.refresh_token,
        )
        if result.get('ok'):
            expires_in = result.get('expires_in', 25 * 3600)
            self.write({
                'access_token': result.get('access_token'),
                'refresh_token': result.get('refresh_token', self.refresh_token),
                'token_expire_at': fields.Datetime.add(
                    fields.Datetime.now(), seconds=expires_in,
                ),
            })

    def _get_supervisors(self):
        """Lấy danh sách supervisors của chatbot này.

        Cycle 22d helper: dùng cho _cron_notify_stale_unassigned.

        Returns:
            res.users recordset
        """
        self.ensure_one()
        members = self.env['zalo.chatbot.member'].search([
            ('chatbot_id', '=', self.id),
            ('role', 'in', ['supervisor', 'admin']),
            ('active', '=', True),
        ]).mapped('user_id')

        group_users = self.env['res.users']
        group_accesses = self.env['zalo.chatbot.group.access'].search([
            ('chatbot_id', '=', self.id),
            ('role', 'in', ['supervisor', 'admin']),
            ('active', '=', True),
        ])
        for ga in group_accesses:
            # Odoo 17: res.groups.users includes the users given it through implied groups.
            group_users |= ga.group_id.users

        return (members | group_users).filtered('active')
