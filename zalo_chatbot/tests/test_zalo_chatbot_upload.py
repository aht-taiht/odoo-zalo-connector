# -*- coding: utf-8 -*-
"""Tests for upload controller (Cycle 45d).

Spec: FRS §3.7 composer upload endpoint
- POST /zalo/chatbot/upload
- Validates conversation_id, file size, mimetype
- Creates ir.attachment linked to zalo.conversation
"""
import base64
import json

from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestUploadController(HttpCase):
    """Upload endpoint validation + create attachment."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Upload Test',
            'type': 'personal',
            'bot_token': 't_up',
        })
        cls.conv = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.bot.id,
            'external_user_id': 'user_up_001',
        })
        # Uploading needs write access to the conversation (admin role on the bot).
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.bot.id,
            'user_id': cls.env.ref('base.user_admin').id,
            'role': 'admin',
        })

    def setUp(self):
        super().setUp()
        # Upload endpoint requires auth='user' — must be logged in.
        self.authenticate('admin', 'admin')

    def _csrf(self):
        import re
        return re.search(r'csrf_token: "([^"]+)"', self.url_open('/odoo').text).group(1)

    def test_upload_image_creates_attachment(self):
        """Upload small PNG creates ir.attachment."""
        # Tiny valid PNG (1x1 transparent)
        png_data = base64.b64decode(
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII='
        )
        response = self.url_open(
            '/zalo/chatbot/upload',
            data={'conversation_id': str(self.conv.id), 'csrf_token': self._csrf()},
            files=[('file', ('test.png', png_data, 'image/png'))],
        )
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertIn('id', data)
        att = self.env['ir.attachment'].browse(data['id'])
        self.assertTrue(att.exists())
        self.assertEqual(att.res_model, 'zalo.conversation')
        self.assertEqual(att.res_id, self.conv.id)

    def test_upload_oversize_rejected(self):
        """File > 10MB → 413 error."""
        big_data = b'x' * (10 * 1024 * 1024 + 1)
        response = self.url_open(
            '/zalo/chatbot/upload',
            data={'conversation_id': str(self.conv.id), 'csrf_token': self._csrf()},
            files=[('file', ('big.bin', big_data, 'application/pdf'))],
        )
        self.assertEqual(response.status_code, 413)
        data = json.loads(response.content)
        self.assertEqual(data['error'], 'file_too_large')
