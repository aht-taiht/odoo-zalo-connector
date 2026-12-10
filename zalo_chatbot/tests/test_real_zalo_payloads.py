# -*- coding: utf-8 -*-
"""What the first end-to-end run against the real Zalo Bot Platform showed
(2026-12-10), payloads copied from what Zalo actually sent.

Before:
- files come from ``*.dlfl.vn``, a domain the download allowlist did not know,
  so they were never stored and only a link to Zalo's short-lived copy remained;
- Zalo serves photos as ``image/jpg``, which Odoo's file viewer does not count as
  an image, so Discuss showed a file card instead of the picture;
- Discuss embedded Zalo's photo URL in the message even when the photo was
  stored, so the picture broke once Zalo's link expired;
- Zalo's ``webhook.test`` call, sent when a webhook is registered, was logged
  as a malformed message;
- Test Connection showed the raw Python dict returned by ``getMe``.
"""
from unittest.mock import MagicMock, patch

from odoo.tests import tagged

from .test_inbound_media_types import PUBLIC_DNS, _fake_get
from .test_security_hardening import _ZaloCase

SERVICE_LOGGER = 'odoo.addons.zalo_chatbot.services.zalo_chatbot_service'


class RealPayloadMixin:
    """Deliver webhooks shaped like the ones Zalo sent to bot A."""

    def _receive(self, event, message, fake=None):
        message = dict(message, **{
            'chat': {'chat_type': 'PRIVATE', 'id': 'real_cust'},
            'from': {'id': 'real_cust', 'is_bot': False, 'display_name': 'Khách thật'},
        })
        fake = fake or _fake_get(b'', 'application/octet-stream')
        with patch('requests.get', fake), patch('socket.getaddrinfo', return_value=PUBLIC_DNS):
            self.bot_a.process_incoming({'event_name': event, 'message': message})
        return self.env['zalo.message'].search([('message_id', '=', message['message_id'])])

    def _photo(self, message_id, content_type='image/jpg', fake=None):
        fake = fake or _fake_get(b'\xff\xd8\xff' + b'1' * 500, content_type)
        return self._receive('message.image.received', {
            'message_id': message_id, 'message_type': 'CHAT_PHOTO', 'caption': '',
            'photo_url': 'https://photo-stal-15.zdn.vn/no/jpg/f4a2/abc.jpg',
        }, fake)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestRealZaloPayloads(RealPayloadMixin, _ZaloCase):

    def test_file_on_dlfl_cdn_is_stored(self):
        fake = _fake_get(b'\x89PNG' + b'1' * 400, 'image/png')
        msg = self._receive('message.file.received', {
            'message_id': 'real_file', 'message_type': 'CHAT_FILE',
            'file_url': 'https://file-stal-12.dlfl.vn/no/6e62b4f6/2aOboRIY',
            'file_name': 'qr-code.png', 'file_size': 13480,
        }, fake)
        self.assertEqual(msg.attachment_ids.name, 'qr-code.png')

    def test_jpg_mimetype_is_stored_as_jpeg(self):
        msg = self._photo('real_photo_mime')
        self.assertEqual(msg.attachment_ids.mimetype, 'image/jpeg')

    def test_stored_photo_is_not_linked_to_zalo_in_discuss(self):
        msg = self._photo('real_photo_body')
        body = str(msg.mail_message_id.body)
        self.assertTrue(msg.mail_message_id.attachment_ids)
        self.assertNotIn('zdn.vn', body)

    def test_photo_that_could_not_be_stored_still_shows_zalo_picture(self):
        missing = MagicMock(return_value=MagicMock(status_code=404, headers={}))
        msg = self._photo('real_photo_404', fake=missing)
        self.assertFalse(msg.attachment_ids)
        self.assertIn('photo-stal-15.zdn.vn', str(msg.mail_message_id.body))

    def test_stored_sticker_is_not_linked_to_zalo_in_discuss(self):
        fake = _fake_get(b'RIFF' + b'1' * 400, 'image/webp')
        msg = self._receive('message.sticker.received', {
            'message_id': 'real_sticker', 'sticker': 'abc123',
            'sticker_url': 'https://zfcloud.zdn.vn/sticker/abc123.webp',
        }, fake)
        self.assertTrue(msg.attachment_ids)
        self.assertNotIn('zdn.vn', str(msg.mail_message_id.body))

    def test_webhook_test_call_is_acknowledged_quietly(self):
        payload = {'event_name': 'webhook.test', 'message': {
            'date': 1796904769, 'message_id': 'webhook-test',
            'text': 'Zalo Bot Platform webhook test - please respond with HTTP 200'}}
        with self.assertNoLogs(SERVICE_LOGGER, level='WARNING'):
            result = self.bot_a.process_incoming(payload)
        self.assertFalse(result)
        self.assertFalse(self.env['zalo.message'].search([('message_id', '=', 'webhook-test')]))

    def test_connection_notification_names_the_bot(self):
        api = MagicMock()
        api.get_me.return_value = {'ok': True, 'result': {
            'id': '8213', 'account_name': 'bot.RdpKnyHD', 'account_type': 'BASIC',
            'can_join_groups': True, 'display_name': 'Bot Innovasol'}}
        with patch.object(self.bot_a.__class__, '_get_zalo_api_service', return_value=api):
            action = self.bot_a.action_test_connection()
        self.assertEqual(action['params']['message'], 'Bot Innovasol (bot.RdpKnyHD)')
