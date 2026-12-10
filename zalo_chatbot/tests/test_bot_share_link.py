# -*- coding: utf-8 -*-
"""A bot's chat link and its QR code, for customers to start chatting.

Zalo's Bot API returns no link or QR for a bot: the owner copies the share
link from the Zalo app and Odoo draws the QR code from it.
"""
import base64

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestBotShareLink(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot = cls.env['zalo.chatbot'].create({'name': 'Share bot', 'type': 'personal', 'bot_token': '444:SHARE'})

    def test_no_link_no_qr_code(self):
        self.assertFalse(self.bot.qr_code)

    def test_qr_code_is_drawn_from_the_link(self):
        self.bot.chat_url = 'https://zalo.me/s/botcreator/abc'
        first = base64.b64decode(self.bot.qr_code)
        self.assertTrue(first.startswith(b'\x89PNG'))
        self.bot.chat_url = 'https://zalo.me/s/botcreator/xyz'
        self.assertNotEqual(base64.b64decode(self.bot.qr_code), first)

    def test_chat_link_must_be_a_web_address(self):
        for bad in ('javascript:alert(1)', 'zalo.me/abc'):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                self.bot.chat_url = bad
                self.bot.flush_recordset()
