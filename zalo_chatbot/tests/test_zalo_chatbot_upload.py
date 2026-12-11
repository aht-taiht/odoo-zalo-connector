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
        """File over the limit (50 MB, Zalo's sendFile; lowered here) → 413 error."""
        from unittest.mock import patch
        big_data = b'x' * 2001
        with patch('odoo.addons.zalo_chatbot.controllers.upload.MAX_FILE_SIZE', 2000):
            response = self.url_open(
                '/zalo/chatbot/upload',
                data={'conversation_id': str(self.conv.id), 'csrf_token': self._csrf()},
                files=[('file', ('big.pdf', big_data, 'application/pdf'))],
            )
        self.assertEqual(response.status_code, 413)
        data = json.loads(response.content)
        self.assertEqual(data['error'], 'file_too_large')

    def _upload(self, name, data, mimetype):
        return self.url_open(
            '/zalo/chatbot/upload',
            data={'conversation_id': str(self.conv.id), 'csrf_token': self._csrf()},
            files=[('file', (name, data, mimetype))],
        )

    def test_upload_takes_what_zalo_takes(self):
        """A PowerPoint, as browsers often send it (octet-stream): Zalo's sendFile takes it."""
        response = self._upload('thuyet-minh.pptx', b'PK\x03\x04 slides', 'application/octet-stream')
        self.assertEqual(response.status_code, 200)
        att = self.env['ir.attachment'].browse(json.loads(response.content)['id'])
        self.assertEqual(att.mimetype, 'application/vnd.openxmlformats-officedocument.presentationml.presentation')

    def test_upload_refuses_what_zalo_refuses(self):
        response = self._upload('trang.html', b'<script>alert(1)</script>', 'text/html')
        self.assertEqual(response.status_code, 415)

    def test_upload_does_not_trust_the_browser_mimetype(self):
        response = self._upload('bao-gia.pdf', b'<script>alert(1)</script>', 'text/html')
        self.assertEqual(response.status_code, 200)
        att = self.env['ir.attachment'].browse(json.loads(response.content)['id'])
        self.assertNotIn('html', att.mimetype)

