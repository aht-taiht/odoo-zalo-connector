# -*- coding: utf-8 -*-
"""Webhook events added or renamed by Zalo (docs of 2026-12-07).

Before: stickers lost their picture (Zalo sends ``sticker_url``, the code read
``url``), and voice, file and link messages were dropped: the conversation was
created but the customer's message never reached the inbox.
"""
from unittest.mock import MagicMock, patch

from odoo.tests import tagged

from .test_security_hardening import _ZaloCase

PUBLIC_DNS = [(2, 1, 6, '', ('203.162.4.190', 443))]


def _fake_get(content, content_type):
    resp = MagicMock(status_code=200, headers={'Content-Type': content_type})
    resp.iter_content.return_value = [content]
    resp.content = content
    return MagicMock(return_value=resp)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestInboundMediaTypes(_ZaloCase):

    def _receive(self, event, message, fake=None):
        message = dict(message, **{'from': {'id': 'media_cust', 'display_name': 'Khách media'}})
        fake = fake or _fake_get(b'', 'application/octet-stream')
        with patch('requests.get', fake), patch('socket.getaddrinfo', return_value=PUBLIC_DNS):
            self.bot_a.process_incoming({'event_name': event, 'message': message})
        return self.env['zalo.message'].search([('message_id', '=', message['message_id'])])

    def test_sticker_keeps_sticker_url(self):
        msg = self._receive('message.sticker.received', {
            'message_id': 'mt_stk', 'sticker': 'abc123', 'sticker_url': 'https://zdn.vn/stk.png'})
        self.assertEqual(msg.sticker_url, 'https://zdn.vn/stk.png')

    def test_voice_message_is_recorded_with_its_audio(self):
        fake = _fake_get(b'\x00' * 500, 'audio/aac')
        msg = self._receive('message.voice.received', {
            'message_id': 'mt_voice', 'voice_url': 'https://zdn.vn/v.aac'}, fake)
        self.assertEqual(msg.message_type, 'voice')
        self.assertEqual(msg.media_url, 'https://zdn.vn/v.aac')
        self.assertEqual(msg.attachment_ids.mimetype, 'audio/aac')
        self.assertFalse(msg.attachment_ids.public)
        self.assertEqual(msg.mail_message_id.attachment_ids, msg.attachment_ids)

    def test_file_message_keeps_name_and_size(self):
        fake = _fake_get(b'%PDF' + b'1' * 400, 'application/pdf')
        msg = self._receive('message.file.received', {
            'message_id': 'mt_file', 'file_url': 'https://zdn.vn/f/abc',
            'file_name': 'bao-gia.pdf', 'file_size': 404}, fake)
        self.assertEqual(msg.message_type, 'file')
        self.assertEqual((msg.file_name, msg.file_size), ('bao-gia.pdf', 404))
        self.assertEqual(msg.attachment_ids.name, 'bao-gia.pdf')
        self.assertEqual(msg.attachment_ids.res_model, 'zalo.conversation')
        self.assertIn('bao-gia.pdf', str(msg.mail_message_id.body))

    def test_file_over_size_limit_is_not_stored(self):
        self.env['ir.config_parameter'].sudo().set_param('zalo_chatbot.media_max_bytes', '1000')
        fake = _fake_get(b'1' * 2000, 'application/zip')
        msg = self._receive('message.file.received', {
            'message_id': 'mt_big', 'file_url': 'https://zdn.vn/f/big',
            'file_name': 'lon.zip', 'file_size': 2000}, fake)
        self.assertEqual(msg.message_type, 'file')
        self.assertFalse(msg.attachment_ids)
        self.assertIn('lon.zip', str(msg.mail_message_id.body))

    def test_html_file_is_stored_as_plain_text(self):
        fake = _fake_get(b'<script>alert(1)</script>' * 10, 'text/html')
        msg = self._receive('message.file.received', {
            'message_id': 'mt_html', 'file_url': 'https://zdn.vn/f/x',
            'file_name': 'x.html', 'file_size': 250}, fake)
        self.assertEqual(msg.attachment_ids.mimetype, 'text/plain')

    def test_file_from_other_domain_is_not_fetched(self):
        fake = _fake_get(b'1' * 400, 'application/pdf')
        msg = self._receive('message.file.received', {
            'message_id': 'mt_evil', 'file_url': 'https://attacker.example/f.pdf',
            'file_name': 'f.pdf', 'file_size': 400}, fake)
        fake.assert_not_called()
        self.assertEqual(msg.message_type, 'file')

    def test_link_message_keeps_url_title_and_caption(self):
        msg = self._receive('message.link.received', {
            'message_id': 'mt_link', 'link_url': 'https://shop.example/p/42',
            'title': 'Áo thun', 'description': 'Cotton 100%', 'caption': 'Còn size L không?'})
        self.assertEqual(msg.message_type, 'link')
        self.assertEqual(msg.text_content, 'Còn size L không?')
        self.assertEqual((msg.link_url, msg.link_title, msg.link_description),
                         ('https://shop.example/p/42', 'Áo thun', 'Cotton 100%'))
        self.assertIn('href="https://shop.example/p/42"', str(msg.mail_message_id.body))

    def test_link_with_script_url_is_not_clickable(self):
        msg = self._receive('message.link.received', {
            'message_id': 'mt_js', 'link_url': 'javascript:alert(1)', 'title': 'x', 'caption': ''})
        self.assertNotIn('href="javascript', str(msg.mail_message_id.body))

    def test_thread_shows_new_types(self):
        fake = _fake_get(b'\x00' * 500, 'audio/aac')
        voice = self._receive('message.voice.received', {
            'message_id': 'mt_thread_v', 'voice_url': 'https://zdn.vn/v2.aac'}, fake)
        self._receive('message.link.received', {
            'message_id': 'mt_thread_l', 'link_url': 'https://shop.example/q', 'title': 'Q', 'caption': ''})
        conv = voice.conversation_id.with_user(self.supervisor)
        rows = {r['id']: r for r in conv.get_thread_messages()}
        link = self.env['zalo.message'].search([('message_id', '=', 'mt_thread_l')])
        self.assertEqual(rows[link.id]['link_url'], 'https://shop.example/q')
        audio = rows[voice.id]['attachment_ids'][0]
        self.assertEqual(audio['url'], f"/web/content/{voice.attachment_ids.id}")
