# -*- coding: utf-8 -*-
"""HTTP Controllers cho zalo_chatbot.

Cycle 18: Webhook endpoint /zalo/chatbot/webhook/<bot_id>

Spec: FRS §4.1
- Verify X-Bot-Api-Secret-Token header
- Enqueue async job (queue_job)
- Return 200 OK ngay (< 200ms)
"""

import hashlib
import hmac
import json
import logging

from odoo import http, _
from odoo.http import request

_logger = logging.getLogger(__name__)


class ZaloChatbotWebhookController(http.Controller):
    """Webhook controller nhận events từ Zalo Bot Platform."""

    @http.route(
        '/zalo/chatbot/webhook/<int:bot_id>',
        type='http',
        auth='public',
        csrf=False,
        methods=['POST'],
    )
    def webhook(self, bot_id, **kw):
        """Nhận webhook từ Zalo Bot Platform.

        Flow:
        1. Tìm chatbot theo bot_id
        2. Verify secret token (X-Bot-Api-Secret-Token header)
        2b. Verify HMAC signature (X-Bot-Signature) nếu có
        3. Parse JSON payload
        4. Enqueue async job (queue_job) để xử lý
        5. Return 200 OK ngay
        """
        # 0. Read raw body (cần cho HMAC verify trước khi parse)
        raw_body = request.httprequest.get_data() or b''

        # 1. Tìm chatbot
        Chatbot = request.env['zalo.chatbot'].sudo()
        chatbot = Chatbot.browse(bot_id)
        if not chatbot.exists() or not chatbot.active:
            _logger.warning("Webhook for unknown/inactive bot_id=%s", bot_id)
            return self._json_error(404, "bot_not_found")

        # 2. Verify secret token
        provided_secret = request.httprequest.headers.get(
            'X-Bot-Api-Secret-Token', ''
        )
        expected_secret = chatbot.webhook_secret or ''
        # A bot without a configured secret must not accept anything:
        # compare_digest('', '') would otherwise let every request in.
        # Bytes: compare_digest refuses str with non-ASCII characters (a 500 instead of a 403).
        if not expected_secret or not hmac.compare_digest(
                provided_secret.encode('utf-8', 'surrogateescape'), expected_secret.encode('utf-8')):
            _logger.warning(
                "Webhook auth failed. bot_id=%s ip=%s",
                bot_id, request.httprequest.remote_addr,
            )
            return self._json_error(403, "unauthorized")

        # 2b. Verify HMAC-SHA256 signature của body (defense-in-depth)
        # Zalo Bot Platform ký payload với webhook_secret
        # Header: X-Bot-Signature: sha256=<hex_digest>
        # Nếu header có → verify; nếu không → skip (backward compatible)
        provided_signature = request.httprequest.headers.get(
            'X-Bot-Signature', ''
        )
        if provided_signature.startswith('sha256='):
            expected_sig = hmac.new(
                expected_secret.encode('utf-8'),
                raw_body,
                hashlib.sha256,
            ).hexdigest()
            if not hmac.compare_digest(
                provided_signature[7:].encode('utf-8', 'surrogateescape'), expected_sig.encode('utf-8')
            ):
                _logger.warning(
                    "Webhook HMAC signature mismatch. bot_id=%s",
                    bot_id,
                )
                return self._json_error(403, "invalid_signature")

        # 3. Parse JSON
        try:
            payload = json.loads(raw_body)
        except (json.JSONDecodeError, ValueError) as e:
            _logger.warning("Invalid JSON from webhook: %s", e)
            return self._json_error(400, "invalid_json")

        # 4. Enqueue async job
        # queue_job: with_delay() trả về proxy trên recordset,
        # gọi method trên chatbot. Dùng process_incoming (đã test Cycle 14)
        try:
            chatbot.with_delay(
                channel='zalo_chatbot.webhook',
                description=f"Process Zalo webhook bot={chatbot.name}",
            ).process_incoming(payload)
        except Exception as e:
            _logger.exception("Failed to enqueue webhook job")
            return self._json_error(500, "enqueue_failed")

        # 5. Return 200 OK
        return self._json_ok({"status": "accepted"})

    @staticmethod
    def _json_ok(data):
        return request.make_response(
            json.dumps(data),
            status=200,
            headers=[('Content-Type', 'application/json')],
        )

    @staticmethod
    def _json_error(status_code, error_code):
        return request.make_response(
            json.dumps({"error": error_code}),
            status=status_code,
            headers=[('Content-Type', 'application/json')],
        )
