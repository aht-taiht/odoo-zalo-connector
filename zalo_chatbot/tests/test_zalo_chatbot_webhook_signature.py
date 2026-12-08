# -*- coding: utf-8 -*-
"""Tests cho webhook HMAC signature verification (Cycle 41).

FRS §4.1: Webhook security gồm 2 layers:
1. X-Bot-Api-Secret-Token header (đã có từ cycle 12)
2. X-Bot-Signature: sha256=<hex> cho body HMAC verification (mới)
"""

import hashlib
import hmac
import json

from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestWebhookSignature(HttpCase):
    """Cycle 41: Test HMAC signature verification."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot = cls.env['zalo.chatbot'].create({
            'name': 'Webhook Sig Test Bot',
            'type': 'personal',
            'bot_token': 'fake_token',
            'webhook_secret': 'my-secure-secret-12345',
        })

    def _post_webhook(self, headers=None, body=None):
        """Helper: POST webhook với headers + body tùy chỉnh."""
        url = f'/zalo/chatbot/webhook/{self.bot.id}'
        return self.url_open(
            url,
            data=body or json.dumps({
                'event_name': 'message.text.received',
                'message': {
                    'message_id': 'test_msg_001',
                    'from': {'id': 'user_001', 'display_name': 'Test User'},
                    'text': 'Hello',
                },
            }),
            headers={
                'Content-Type': 'application/json',
                **(headers or {}),
            },
        )

    def test_webhook_without_signature_header_still_works(self):
        """Backward compat: nếu không có X-Bot-Signature → skip verify."""
        response = self._post_webhook(headers={
            'X-Bot-Api-Secret-Token': 'my-secure-secret-12345',
        })
        self.assertEqual(response.status_code, 200)

    def test_webhook_with_valid_signature_accepted(self):
        """HMAC signature hợp lệ → 200."""
        body = json.dumps({
            'event_name': 'message.text.received',
            'message': {'from': {'id': 'u1'}, 'text': 'hi'},
        })
        sig = hmac.new(
            b'my-secure-secret-12345',
            body.encode('utf-8'),
            hashlib.sha256,
        ).hexdigest()

        response = self._post_webhook(headers={
            'X-Bot-Api-Secret-Token': 'my-secure-secret-12345',
            'X-Bot-Signature': f'sha256={sig}',
        }, body=body)
        self.assertEqual(response.status_code, 200)

    def test_webhook_with_invalid_signature_rejected(self):
        """HMAC signature sai → 403."""
        body = json.dumps({'test': 'data'})
        # sig tính với secret sai
        bad_sig = hmac.new(
            b'wrong-secret',
            body.encode('utf-8'),
            hashlib.sha256,
        ).hexdigest()

        response = self._post_webhook(headers={
            'X-Bot-Api-Secret-Token': 'my-secure-secret-12345',
            'X-Bot-Signature': f'sha256={bad_sig}',
        }, body=body)
        self.assertEqual(response.status_code, 403)

    def test_webhook_with_modified_body_rejected(self):
        """Body bị modify sau ký → signature không match → 403."""
        original_body = json.dumps({
            'event_name': 'message.text.received',
            'message': {'from': {'id': 'u1'}},
        })
        # Ký với body gốc
        sig = hmac.new(
            b'my-secure-secret-12345',
            original_body.encode('utf-8'),
            hashlib.sha256,
        ).hexdigest()

        # Gửi body KHÁC với body đã ký
        modified_body = json.dumps({
            'event_name': 'message.text.received',
            'message': {'from': {'id': 'EVIL_HACKER'}},  # Modified!
        })

        response = self._post_webhook(headers={
            'X-Bot-Api-Secret-Token': 'my-secure-secret-12345',
            'X-Bot-Signature': f'sha256={sig}',
        }, body=modified_body)
        self.assertEqual(response.status_code, 403)
