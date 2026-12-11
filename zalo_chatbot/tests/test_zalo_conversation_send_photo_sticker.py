# -*- coding: utf-8 -*-
"""Tests cho action_send_photo + action_send_sticker.

TDD Cycle 24: 2 methods trên zalo.conversation model, mirror của action_send_text.

Unblock controller C21 (controllers/api.py) — hiện raise NotImplementedError.

Spec: FRS §3.1 (service methods) + §2.5 (zalo.message fields)
"""

from unittest.mock import patch, MagicMock

from odoo.tests import TransactionCase, tagged


def _create_test_user(env, login, name):
    group_user = env.ref('base.group_user')
    return env['res.users'].create({
        'name': name,
        'login': login,
        'groups_id': [(4, group_user.id)],
    })


def _ok_send_photo(data=None):
    return {
        'ok': True,
        'result': data or {'message_id': 'mock_photo_123', 'date': 1717700000000},
    }


def _ok_send_sticker(data=None):
    return {
        'ok': True,
        'result': data or {'message_id': 'mock_sticker_456', 'date': 1717700000000},
    }


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationActionSendPhoto(TransactionCase):
    """Cycle 24a: action_send_photo happy path + error."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Send Photo',
            'type': 'personal',
            'bot_token': 'token_photo',
        })
        cls.agent = _create_test_user(cls.env, 'photo_agent', 'Photo Agent')
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.bot.id,
            'user_id': cls.agent.id,
            'role': 'agent',
        })
        # Add admin (current test user) as admin member so _check_user_access passes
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
            'external_user_id': 'u_photo_001',
            'state': 'assigned',
            'assigned_agent_id': cls.agent.id,
        })

    def test_send_photo_creates_outgoing_message(self):
        """Send photo URL → zalo.message với state=sent."""
        photo_url = 'https://example.com/img.jpg'
        with patch.object(
            self.bot.__class__, '_get_zalo_api_service'
        ) as mock_factory:
            mock_api = MagicMock()
            mock_api.send_photo.return_value = _ok_send_photo()
            mock_factory.return_value = mock_api

            msg = self.conv.action_send_photo(photo_url, caption='Nice pic')

        self.assertEqual(msg.message_type, 'photo')
        self.assertEqual(msg.direction, 'outgoing')
        self.assertEqual(msg.photo_url, photo_url)
        self.assertEqual(msg.photo_caption, 'Nice pic')
        self.assertEqual(msg.state, 'sent')
        self.assertEqual(msg.message_id, 'mock_photo_123')

    def test_send_photo_audit_log_message_sent(self):
        """Send photo thành công → audit log action='message_sent'."""
        photo_url = 'https://example.com/img2.jpg'
        with patch.object(
            self.bot.__class__, '_get_zalo_api_service'
        ) as mock_factory:
            mock_api = MagicMock()
            mock_api.send_photo.return_value = _ok_send_photo()
            mock_factory.return_value = mock_api

            self.conv.action_send_photo(photo_url, caption='Audit test')

        audit = self.env['zalo.chatbot.audit'].search([
            ('conversation_id', '=', self.conv.id),
            ('action', '=', 'message_sent'),
        ])
        self.assertEqual(len(audit), 1)

    def test_send_photo_failure_sets_state_failed(self):
        """API fail → message state=failed, error_code + error_message set."""
        photo_url = 'https://example.com/img3.jpg'
        with patch.object(
            self.bot.__class__, '_get_zalo_api_service'
        ) as mock_factory:
            mock_api = MagicMock()
            mock_api.send_photo.return_value = {
                'ok': False,
                'error_code': 400,
                'description': 'Bad photo URL',
            }
            mock_factory.return_value = mock_api

            msg = self.conv.action_send_photo(photo_url, caption='Will fail')

        self.assertEqual(msg.state, 'failed')
        self.assertEqual(msg.error_code, 400)
        self.assertIn('Bad photo URL', msg.error_message)

    def test_send_photo_audit_log_message_failed(self):
        """Send photo fail → audit log action='message_failed'."""
        photo_url = 'https://example.com/img4.jpg'
        with patch.object(
            self.bot.__class__, '_get_zalo_api_service'
        ) as mock_factory:
            mock_api = MagicMock()
            mock_api.send_photo.return_value = {
                'ok': False,
                'error_code': 429,
                'description': 'Rate limit',
            }
            mock_factory.return_value = mock_api

            self.conv.action_send_photo(photo_url)

        audit = self.env['zalo.chatbot.audit'].search([
            ('conversation_id', '=', self.conv.id),
            ('action', '=', 'message_failed'),
        ])
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit.details, '{"error_code": 429}')

    def test_send_photo_requires_write_permission(self):
        """User không có write perm → AccessError."""
        # Tạo user khác không có access
        outsider = _create_test_user(self.env, 'photo_outsider', 'Outsider')

        with self.assertRaises(Exception):
            with self.env.cr.savepoint():
                self.conv.with_user(outsider).action_send_photo('https://x.com/a.jpg')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationActionSendSticker(TransactionCase):
    """Cycle 24b: action_send_sticker happy path + error."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Send Sticker',
            'type': 'personal',
            'bot_token': 'token_sticker',
        })
        cls.agent = _create_test_user(cls.env, 'sticker_agent', 'Sticker Agent')
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.bot.id,
            'user_id': cls.agent.id,
            'role': 'agent',
        })
        # Add admin (current test user) as admin member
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
            'external_user_id': 'u_sticker_001',
            'state': 'assigned',
            'assigned_agent_id': cls.agent.id,
        })

    def test_send_sticker_creates_outgoing_message(self):
        """Send sticker → zalo.message với state=sent."""
        sticker_id = 'sticker_abc_001'
        with patch.object(
            self.bot.__class__, '_get_zalo_api_service'
        ) as mock_factory:
            mock_api = MagicMock()
            mock_api.send_sticker.return_value = _ok_send_sticker()
            mock_factory.return_value = mock_api

            msg = self.conv.action_send_sticker(sticker_id)

        self.assertEqual(msg.message_type, 'sticker')
        self.assertEqual(msg.direction, 'outgoing')
        self.assertEqual(msg.sticker_id, sticker_id)
        self.assertEqual(msg.state, 'sent')
        self.assertEqual(msg.message_id, 'mock_sticker_456')

    def test_send_sticker_failure_sets_state_failed(self):
        """API fail → state=failed."""
        sticker_id = 'sticker_invalid'
        with patch.object(
            self.bot.__class__, '_get_zalo_api_service'
        ) as mock_factory:
            mock_api = MagicMock()
            mock_api.send_sticker.return_value = {
                'ok': False,
                'error_code': 400,
                'description': 'Invalid sticker ID',
            }
            mock_factory.return_value = mock_api

            msg = self.conv.action_send_sticker(sticker_id)

        self.assertEqual(msg.state, 'failed')
        self.assertEqual(msg.error_code, 400)
        self.assertIn('Invalid sticker', msg.error_message)

    def test_send_sticker_audit_logs(self):
        """Sticker success → audit log action='message_sent'."""
        sticker_id = 'sticker_audit_001'
        with patch.object(
            self.bot.__class__, '_get_zalo_api_service'
        ) as mock_factory:
            mock_api = MagicMock()
            mock_api.send_sticker.return_value = _ok_send_sticker()
            mock_factory.return_value = mock_api

            self.conv.action_send_sticker(sticker_id)

        audit = self.env['zalo.chatbot.audit'].search([
            ('conversation_id', '=', self.conv.id),
            ('action', '=', 'message_sent'),
        ])
        self.assertEqual(len(audit), 1)
