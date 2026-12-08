# -*- coding: utf-8 -*-
"""Tests cho zalo.chatbot model.

Theo TDD: viết test trước, watch it fail, sau đó implement minimum để pass.

Test pattern Odoo 19:
- TransactionCase: mỗi test wrap trong transaction, rollback kết thúc
- @tagged('post_install', '-at_install'): chỉ chạy sau khi cài module
- 'zalo_chatbot': tag riêng để filter khi cần
"""

from odoo.tests import TransactionCase, tagged
from odoo.exceptions import ValidationError


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotBasicCreate(TransactionCase):
    """Cycle 1: Test basic create của zalo.chatbot."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Chatbot = cls.env['zalo.chatbot']

    def test_create_personal_bot_minimum_fields(self):
        """Tạo Personal Bot với name + type + bot_token phải thành công."""
        bot = self.Chatbot.create({
            'name': 'Test Personal Bot',
            'type': 'personal',
            'bot_token': '123456789:abc-xyz-test',
        })

        self.assertEqual(bot.name, 'Test Personal Bot')
        self.assertEqual(bot.type, 'personal')
        self.assertTrue(bot.active, 'Bot mới tạo phải active=True')

    def test_create_oa_bot_minimum_fields(self):
        """Tạo Zalo OA Bot với name + type + app_id + secret_key + oa_id phải thành công."""
        bot = self.Chatbot.create({
            'name': 'Test OA Bot',
            'type': 'oa',
            'app_id': '1234567890',
            'secret_key': 'test-secret-key',
            'oa_id': '9876543210',
        })

        self.assertEqual(bot.name, 'Test OA Bot')
        self.assertEqual(bot.type, 'oa')
        self.assertTrue(bot.active)

    def test_default_state_is_draft(self):
        """Bot mới tạo phải ở state='draft' (chưa register webhook)."""
        bot = self.Chatbot.create({
            'name': 'Default State Test',
            'type': 'personal',
            'bot_token': 'token',
        })

        self.assertEqual(bot.state, 'draft')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotPersonalValidation(TransactionCase):
    """Cycle 2: Validation cho Personal Bot phải có bot_token."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Chatbot = cls.env['zalo.chatbot']

    def test_personal_bot_without_token_raises(self):
        """Personal Bot thiếu bot_token phải raise ValidationError."""
        with self.assertRaises(ValidationError) as ctx:
            self.Chatbot.create({
                'name': 'Invalid Bot',
                'type': 'personal',
                # thiếu 'bot_token'
            })
        self.assertIn('Bot Token', str(ctx.exception))


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotOAValidation(TransactionCase):
    """Cycle 3: Validation cho Zalo OA phải có đủ 3 credentials."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Chatbot = cls.env['zalo.chatbot']

    def test_oa_without_app_id_raises(self):
        """OA thiếu app_id phải raise ValidationError."""
        with self.assertRaises(ValidationError):
            self.Chatbot.create({
                'name': 'OA Missing App ID',
                'type': 'oa',
                # thiếu 'app_id'
                'secret_key': 'key',
                'oa_id': '123',
            })

    def test_oa_without_secret_key_raises(self):
        """OA thiếu secret_key phải raise ValidationError."""
        with self.assertRaises(ValidationError):
            self.Chatbot.create({
                'name': 'OA Missing Secret',
                'type': 'oa',
                'app_id': '123',
                # thiếu 'secret_key'
                'oa_id': '123',
            })

    def test_oa_without_oa_id_raises(self):
        """OA thiếu oa_id phải raise ValidationError."""
        with self.assertRaises(ValidationError):
            self.Chatbot.create({
                'name': 'OA Missing OA ID',
                'type': 'oa',
                'app_id': '123',
                'secret_key': 'key',
                # thiếu 'oa_id'
            })

    def test_oa_with_full_credentials_succeeds(self):
        """OA với đủ 3 credentials phải tạo thành công."""
        bot = self.Chatbot.create({
            'name': 'OA Valid',
            'type': 'oa',
            'app_id': '123',
            'secret_key': 'key',
            'oa_id': '456',
        })
        self.assertEqual(bot.app_id, '123')
        self.assertEqual(bot.secret_key, 'key')
        self.assertEqual(bot.oa_id, '456')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotWebhookSecret(TransactionCase):
    """Cycle 4: Validation cho webhook_secret (8-256 ký tự theo Zalo spec)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Chatbot = cls.env['zalo.chatbot']

    def _valid_bot_values(self):
        return {
            'name': 'Webhook Test',
            'type': 'personal',
            'bot_token': 'token',
        }

    def test_webhook_secret_too_short_raises(self):
        """webhook_secret < 8 ký tự phải raise ValidationError."""
        with self.assertRaises(ValidationError) as ctx:
            self.Chatbot.create({
                **self._valid_bot_values(),
                'webhook_secret': 'short',  # 5 ký tự
            })
        self.assertIn('8-256', str(ctx.exception))

    def test_webhook_secret_too_long_raises(self):
        """webhook_secret > 256 ký tự phải raise ValidationError."""
        with self.assertRaises(ValidationError):
            self.Chatbot.create({
                **self._valid_bot_values(),
                'webhook_secret': 'a' * 257,  # 257 ký tự
            })

    def test_webhook_secret_min_length_accepted(self):
        """webhook_secret = 8 ký tự (min) phải OK."""
        bot = self.Chatbot.create({
            **self._valid_bot_values(),
            'webhook_secret': 'a' * 8,
        })
        self.assertEqual(len(bot.webhook_secret), 8)

    def test_webhook_secret_max_length_accepted(self):
        """webhook_secret = 256 ký tự (max) phải OK."""
        bot = self.Chatbot.create({
            **self._valid_bot_values(),
            'webhook_secret': 'a' * 256,
        })
        self.assertEqual(len(bot.webhook_secret), 256)

    def test_webhook_secret_empty_allowed(self):
        """webhook_secret rỗng phải OK (cho phép chưa set lúc đầu)."""
        bot = self.Chatbot.create({
            **self._valid_bot_values(),
            'webhook_secret': False,
        })
        self.assertFalse(bot.webhook_secret)
