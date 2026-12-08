# -*- coding: utf-8 -*-
"""Tests cho centralized error handling (FRS §8).

TDD Cycle 32: Helper methods classify Zalo API errors + đưa ra action phù hợp.

Spec: FRS §8.1 — Zalo API error → User Action
- 400: Bad request → "Lỗi cú pháp, báo admin"
- 401: Token invalid → Auto refresh (OA) hoặc notify admin (Personal)
- 403: Internal error → Retry 1 lần
- 404: Chat not found → mark conv 'unreachable'
- 408: Timeout → Retry
- 429: Rate limit → "Vui lòng đợi", auto retry sau
"""

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloErrorClassifier(TransactionCase):
    """Cycle 32a: Test classify Zalo API errors."""

    def test_classify_400_bad_request(self):
        """400 → 'bad_request'."""
        from odoo.addons.zalo_chatbot.services.error_handler import (
            classify_zalo_error,
        )
        result = classify_zalo_error({'error_code': 400, 'description': 'Bad'})
        self.assertEqual(result['category'], 'bad_request')
        self.assertFalse(result['retryable'])
        self.assertIn('admin', result['user_message'].lower())

    def test_classify_401_unauthorized(self):
        """401 → 'unauthorized', retryable=False (cần refresh token)."""
        from odoo.addons.zalo_chatbot.services.error_handler import (
            classify_zalo_error,
        )
        result = classify_zalo_error({'error_code': 401, 'description': 'Unauthorized'})
        self.assertEqual(result['category'], 'unauthorized')
        self.assertFalse(result['retryable'])
        self.assertIn('token', result['user_message'].lower())

    def test_classify_403_internal_error(self):
        """403 → 'internal_error', retryable=True (retry 1 lần)."""
        from odoo.addons.zalo_chatbot.services.error_handler import (
            classify_zalo_error,
        )
        result = classify_zalo_error({'error_code': 403, 'description': 'Internal'})
        self.assertEqual(result['category'], 'internal_error')
        self.assertTrue(result['retryable'])

    def test_classify_404_chat_not_found(self):
        """404 → 'chat_not_found', retryable=False, action='mark_unreachable'."""
        from odoo.addons.zalo_chatbot.services.error_handler import (
            classify_zalo_error,
        )
        result = classify_zalo_error({'error_code': 404, 'description': 'Not found'})
        self.assertEqual(result['category'], 'chat_not_found')
        self.assertFalse(result['retryable'])
        self.assertEqual(result['action'], 'mark_unreachable')

    def test_classify_408_timeout(self):
        """408 → 'timeout', retryable=True."""
        from odoo.addons.zalo_chatbot.services.error_handler import (
            classify_zalo_error,
        )
        result = classify_zalo_error({'error_code': 408, 'description': 'Timeout'})
        self.assertEqual(result['category'], 'timeout')
        self.assertTrue(result['retryable'])

    def test_classify_429_rate_limit(self):
        """429 → 'rate_limit', retryable=True với backoff."""
        from odoo.addons.zalo_chatbot.services.error_handler import (
            classify_zalo_error,
        )
        result = classify_zalo_error({'error_code': 429, 'description': 'Rate limit'})
        self.assertEqual(result['category'], 'rate_limit')
        self.assertTrue(result['retryable'])
        self.assertEqual(result['backoff_seconds'], 60)

    def test_classify_unknown_error(self):
        """Error code không xác định → 'unknown'."""
        from odoo.addons.zalo_chatbot.services.error_handler import (
            classify_zalo_error,
        )
        result = classify_zalo_error({'error_code': 999, 'description': '??? '})
        self.assertEqual(result['category'], 'unknown')
        # Unknown thì KHÔNG retry (cần admin investigate)
        self.assertFalse(result['retryable'])


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloErrorApplyToMessage(TransactionCase):
    """Cycle 32b: Test apply error handling cho zalo.message."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot = cls.env['zalo.chatbot'].create({
            'name': 'Error Bot',
            'type': 'personal',
            'bot_token': 'token_err',
        })
        # Add admin (test user) as admin member
        admin_user = cls.env.user
        if not cls.env['zalo.chatbot.member'].search([
            ('chatbot_id', '=', cls.bot.id),
            ('user_id', '=', admin_user.id),
        ]):
            cls.env['zalo.chatbot.member'].create({
                'chatbot_id': cls.bot.id,
                'user_id': admin_user.id,
                'role': 'admin',
            })
        cls.conv = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot.id,
            'external_user_id': 'u_err_001',
            'state': 'assigned',
        })
        cls.msg = cls.env['zalo.message'].create({
            'conversation_id': cls.conv.id,
            'direction': 'outgoing',
            'message_type': 'text',
            'text_content': 'test',
            'state': 'pending',
        })

    def test_handle_error_404_marks_conv_unreachable(self):
        """404 → conversation.state = 'unreachable' (close_reason)."""
        from odoo.addons.zalo_chatbot.services.error_handler import (
            handle_zalo_api_error,
        )
        handle_zalo_api_error(
            self.msg, {'error_code': 404, 'description': 'Chat not found'}
        )
        self.msg.invalidate_recordset()
        self.conv.invalidate_recordset()
        self.assertEqual(self.msg.state, 'failed')
        self.assertEqual(self.conv.state, 'closed')
        self.assertEqual(self.conv.close_reason, 'unreachable')

    def test_handle_error_400_sets_failed_with_user_message(self):
        """400 → message failed, error_message chứa user-friendly text."""
        from odoo.addons.zalo_chatbot.services.error_handler import (
            handle_zalo_api_error,
        )
        handle_zalo_api_error(
            self.msg, {'error_code': 400, 'description': 'Invalid text'}
        )
        self.msg.invalidate_recordset()
        self.assertEqual(self.msg.state, 'failed')
        self.assertIn('admin', self.msg.error_message.lower())
