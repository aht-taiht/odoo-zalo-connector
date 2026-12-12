# -*- coding: utf-8 -*-
"""Pictures and documents an agent sends reach the customer (Zalo docs of
2026-10-14: sendPhoto, sendFile).

Before:
- documents (PDF, Word, Excel...) were only shown in Odoo: the customer got
  the text, never the file, and a file without text could not be sent;
- only the first of several pictures was sent;
- pictures went as an Odoo URL carrying an access token, which Zalo refuses
  over 2 MB and which made the file public to anyone holding the link.

Now each picture is uploaded with sendPhoto (JPEG/PNG/WebP up to 10 MB) and
every other file with sendFile (up to 50 MB, Zalo's list of types); the text
goes as caption of the first one; each one is a message of its own.
"""
from unittest.mock import MagicMock, patch

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged

from ..services.zalo_bot_api import ZaloBotPlatformService
from .test_security_hardening import _ZaloCase

OK = {'ok': True, 'result': {'message_id': 'zmsg', 'date': 1}}


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestBotApiUploads(_ZaloCase):

    def _post(self):
        resp = MagicMock(status_code=200)
        resp.json.return_value = OK
        return patch('requests.post', return_value=resp)

    def test_send_photo_uploads_the_picture(self):
        with self._post() as post:
            ZaloBotPlatformService('1:T').send_photo_file('cust', b'\xff\xd8jpeg', 'a.jpg', 'image/jpeg', caption='Giá')
        url, kwargs = post.call_args.args[0], post.call_args.kwargs
        self.assertTrue(url.endswith('/sendPhoto'))
        self.assertEqual(kwargs['files']['photo'], ('a.jpg', b'\xff\xd8jpeg', 'image/jpeg'))
        self.assertEqual(kwargs['data'], {'chat_id': 'cust', 'caption': 'Giá'})

    def test_send_file_uploads_the_document(self):
        with self._post() as post:
            ZaloBotPlatformService('1:T').send_file('cust', b'%PDF', 'bao-gia.pdf', 'application/pdf')
        url, kwargs = post.call_args.args[0], post.call_args.kwargs
        self.assertTrue(url.endswith('/sendFile'))
        self.assertEqual(kwargs['files']['file'], ('bao-gia.pdf', b'%PDF', 'application/pdf'))
        self.assertEqual(kwargs['data'], {'chat_id': 'cust', 'file_name': 'bao-gia.pdf'})


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestOutboundMedia(_ZaloCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Att = cls.env['ir.attachment']

        def upload(name, raw, mimetype):
            return Att.create({'name': name, 'raw': raw, 'mimetype': mimetype,
                               'res_model': 'zalo.conversation', 'res_id': cls.conv_a.id})
        cls.pdf = upload('bao-gia.pdf', b'%PDF-1.4 bao gia', 'application/pdf')
        cls.jpg = upload('mau-1.jpg', b'\xff\xd8\xff' + b'1' * 200, 'image/jpeg')
        cls.png = upload('mau-2.png', b'\x89PNG' + b'2' * 200, 'image/png')
        cls.exe = upload('setup.exe', b'MZ' + b'0' * 50, 'application/x-msdownload')

    def _send(self, text, attachments, api=None, user=None):
        api = api or MagicMock(**{
            'send_photo_file.return_value': OK, 'send_file.return_value': OK, 'send_message.return_value': OK})
        conv = self.conv_a.with_user(user or self.agent)
        with patch.object(type(self.bot_a), '_get_zalo_api_service', return_value=api):
            conv.action_send_text(text, attachment_ids=attachments.ids)
        sent = self.env['zalo.message'].search(
            [('conversation_id', '=', self.conv_a.id), ('direction', '=', 'outgoing')], order='id')
        return api, sent

    def test_document_reaches_the_customer(self):
        api, sent = self._send('Báo giá gửi anh', self.pdf)
        api.send_file.assert_called_once()
        call = api.send_file.call_args.kwargs
        self.assertEqual((call['filename'], call['content'], call['caption']),
                         ('bao-gia.pdf', b'%PDF-1.4 bao gia', 'Báo giá gửi anh'))
        api.send_message.assert_not_called()
        self.assertEqual(sent.mapped('message_type'), ['file'])
        self.assertEqual(sent.state, 'sent')

    def test_document_without_text_can_be_sent(self):
        api, sent = self._send('', self.pdf)
        api.send_file.assert_called_once()
        self.assertFalse(api.send_file.call_args.kwargs.get('caption'))

    def test_every_picture_is_sent_and_the_text_captions_the_first(self):
        api, sent = self._send('Hai mẫu', self.jpg | self.png)
        captions = [c.kwargs.get('caption') for c in api.send_photo_file.call_args_list]
        self.assertEqual(captions, ['Hai mẫu', None])
        self.assertEqual(sent.mapped('message_type'), ['photo', 'photo'])
        self.assertEqual(sent.mapped('attachment_ids'), self.jpg | self.png)

    def test_pictures_are_uploaded_not_published(self):
        api, sent = self._send('', self.jpg)
        self.assertEqual(api.send_photo_file.call_args.kwargs['content'], self.jpg.raw.content)
        self.assertFalse(self.jpg.sudo().access_token)

    def test_unsupported_file_is_refused_before_anything_is_sent(self):
        api = MagicMock()
        with self.assertRaises(ValidationError):
            self._send('xem file', self.pdf | self.exe, api=api)
        api.send_file.assert_not_called()
        api.send_message.assert_not_called()

    def test_picture_over_photo_limit_goes_as_a_file(self):
        with patch.object(type(self.env['zalo.conversation']), '_ZALO_PHOTO_MAX_BYTES', 100):
            api, sent = self._send('', self.jpg)
        api.send_photo_file.assert_not_called()
        api.send_file.assert_called_once()

    def test_a_refused_attachment_shows_on_its_own_message(self):
        api = MagicMock()
        api.send_photo_file.side_effect = [OK, {'ok': False, 'error_code': 424, 'description': 'Ảnh không hợp lệ'}]
        api, sent = self._send('', self.jpg | self.png, api=api)
        self.assertEqual(sent.mapped('state'), ['sent', 'failed'])
        self.assertEqual(sent[1].error_message, 'Ảnh không hợp lệ')

    def test_document_posted_in_discuss_reaches_the_customer(self):
        api = MagicMock(**{'send_file.return_value': OK})
        channel = self.conv_a._mail_channel_id
        channel.sudo()._add_members(partners=self.agent.partner_id)  # Odoo 20: add_members(partner_ids=) is gone
        with patch.object(type(self.bot_a), '_get_zalo_api_service', return_value=api):
            channel.with_user(self.agent).message_post(
                body='Hợp đồng', message_type='comment', attachment_ids=self.pdf.ids)
        api.send_file.assert_called_once()
        self.assertEqual(api.send_file.call_args.kwargs['caption'], 'Hợp đồng')

    def test_discuss_says_when_zalo_refused(self):
        api = MagicMock(**{'send_file.return_value': {'ok': False, 'error_code': 433, 'description': 'File quá lớn'}})
        channel = self.conv_a._mail_channel_id
        channel.sudo()._add_members(partners=self.agent.partner_id)  # Odoo 20: add_members(partner_ids=) is gone
        with patch.object(type(self.bot_a), '_get_zalo_api_service', return_value=api):
            channel.with_user(self.agent).message_post(
                body='Hợp đồng', message_type='comment', attachment_ids=self.pdf.ids)
        last = channel.message_ids.sorted('id')[-1]
        self.assertIn('File quá lớn', str(last.body))
        self.assertIn('bao-gia.pdf', str(last.body))

    def test_discuss_post_cannot_send_a_file_its_author_may_not_read(self):
        foreign = self.env['ir.attachment'].create({
            'name': 'hop-dong-bot-b.pdf', 'raw': b'%PDF secret', 'mimetype': 'application/pdf',
            'res_model': 'zalo.conversation', 'res_id': self.conv_b.id})
        api = MagicMock(**{'send_file.return_value': OK})
        channel = self.conv_a._mail_channel_id
        channel.sudo()._add_members(partners=self.agent.partner_id)  # Odoo 20: add_members(partner_ids=) is gone
        with patch.object(type(self.bot_a), '_get_zalo_api_service', return_value=api):
            try:
                channel.with_user(self.agent).message_post(
                    body='xem', message_type='comment', attachment_ids=foreign.ids)
            except AccessError:
                pass
        api.send_file.assert_not_called()

    def test_a_reply_links_only_to_its_own_discuss_post(self):
        foreign_post = self.conv_b._mail_channel_id.sudo().message_post(body='bài của bot B')
        api = MagicMock(**{'send_message.return_value': OK})
        with patch.object(type(self.bot_a), '_get_zalo_api_service', return_value=api):
            sent = self.conv_a.with_user(self.agent).with_context(
                _zalo_skip_forward=True, _zalo_discuss_message_id=foreign_post.id,
            ).action_send_text('x')
        self.assertNotEqual(sent.mail_message_id, foreign_post)
