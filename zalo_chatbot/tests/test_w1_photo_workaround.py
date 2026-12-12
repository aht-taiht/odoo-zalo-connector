# -*- coding: utf-8 -*-
"""Tests cho W1 Photo Upload Workaround (FRS §8.5).

TDD Cycle 25: Host ảnh qua Odoo ir.attachment → public URL → Zalo sendPhoto.

Vấn đề: Zalo sendPhoto chỉ nhận URL (string), KHÔNG có multipart upload.
Workaround: Lưu ảnh vào ir.attachment, generate URL /web/image/<id>, gọi Zalo.

Spec: FRS §8.5 W1
"""

from unittest.mock import patch, MagicMock

from odoo.tests import TransactionCase, tagged


def _create_test_user(env, login, name):
    group_user = env.ref('base.group_user')
    return env['res.users'].create({
        'name': name,
        'login': login,
        'group_ids': [(4, group_user.id)],
    })


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestW1PhotoWorkaround(TransactionCase):
    """Cycle 25: W1 workaround - host photo qua Odoo public URL."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot = cls.env['zalo.chatbot'].create({
            'name': 'W1 Bot',
            'type': 'personal',
            'bot_token': 'token_w1',
        })
        cls.agent = _create_test_user(cls.env, 'w1_agent', 'W1 Agent')
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.bot.id,
            'user_id': cls.agent.id,
            'role': 'agent',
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
            'external_user_id': 'u_w1_001',
            'state': 'assigned',
            'assigned_agent_id': cls.agent.id,
        })

    def test_send_photo_from_attachment_uploads_the_picture(self):
        """The attachment's bytes go to Zalo sendPhoto: no public URL is made."""
        # Tạo attachment với binary
        # Odoo 20: no 'datas' field; 'raw' takes the bytes.
        fake_image = b'\x89PNG\r\n\x1a\n fake image data'
        attachment = self.env['ir.attachment'].create({
            'name': 'test_photo.png',
            'raw': fake_image,
            'res_model': 'zalo.conversation',
            'res_id': self.conv.id,
            'type': 'binary',
        })

        with patch.object(
            self.bot.__class__, '_get_zalo_api_service'
        ) as mock_factory:
            mock_api = MagicMock()
            mock_api.send_photo_file.return_value = {
                'ok': True,
                'result': {'message_id': 'w1_msg_123'},
            }
            mock_factory.return_value = mock_api

            msg = self.conv.action_send_photo_from_attachment(
                attachment.id, caption='From W1'
            )

        mock_api.send_photo_file.assert_called_once()
        call_args = mock_api.send_photo_file.call_args
        self.assertEqual(call_args.kwargs.get('chat_id'), self.conv.external_user_id)
        self.assertEqual(call_args.kwargs.get('content'), attachment.raw.content)
        self.assertFalse(attachment.sudo().access_token)

        # Verify message created
        self.assertEqual(msg.message_type, 'photo')
        self.assertEqual(msg.state, 'sent')
        self.assertEqual(msg.photo_caption, 'From W1')

    def test_send_photo_from_invalid_attachment_raises(self):
        """Attachment không tồn tại → ValidationError."""
        with self.assertRaises(Exception):
            self.conv.action_send_photo_from_attachment(
                attachment_id=999999,  # ID không tồn tại
                caption='Invalid',
            )

    def test_send_photo_from_attachment_failure_audit(self):
        """W1 fail → audit log message_failed."""
        attachment = self.env['ir.attachment'].create({
            'name': 'fail_test.png',
            'raw': b'data',
            'res_model': 'zalo.conversation',
            'res_id': self.conv.id,
            'type': 'binary',
        })

        with patch.object(
            self.bot.__class__, '_get_zalo_api_service'
        ) as mock_factory:
            mock_api = MagicMock()
            failure = {'ok': False, 'error_code': 500, 'description': 'Server error'}
            mock_api.send_photo_file.return_value = failure
            mock_api.send_file.return_value = failure
            mock_factory.return_value = mock_api

            self.conv.action_send_photo_from_attachment(attachment.id)

        audit = self.env['zalo.chatbot.audit'].search([
            ('conversation_id', '=', self.conv.id),
            ('action', '=', 'message_failed'),
        ])
        self.assertEqual(len(audit), 1)
