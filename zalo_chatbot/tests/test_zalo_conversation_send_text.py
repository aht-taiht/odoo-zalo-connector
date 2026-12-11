# -*- coding: utf-8 -*-
"""Tests cho zalo.conversation.action_send_text (outbound service).

TDD Cycle 15: Test gọi Zalo API + audit log + state transitions.
TDD Cycle 17: action_send_text với attachment_ids (image/file).

Spec: FRS §3.1 send_text method + Design §3.3 outbound flow.

Flow:
1. Validate text (1-2000 ký tự theo Zalo spec)
2. Check user permission (write)
3. Create zalo.message (state=pending, direction=outgoing)
4. Call Zalo API
5. On success: state=sent, set message_id từ response
6. On failure: state=failed, set error_code, error_message
7. Write audit log
8. Mirror sang mail.message qua discuss.channel.message_post()
   (kèm attachment_ids nếu có)

Test pattern: dùng mock service để không gọi network thật.
"""

import base64
from unittest.mock import patch, MagicMock

from odoo.tests import TransactionCase, tagged
from odoo.exceptions import AccessDenied, ValidationError


def _create_test_user(env, login, name):
    group_user = env.ref('base.group_user')
    return env['res.users'].create({
        'name': name,
        'login': login,
        'groups_id': [(4, group_user.id)],
    })


class FakeZaloApi:
    """Mock Zalo API service — không gọi network thật."""

    def __init__(
        self,
        send_message_response=None,
        send_photo_response=None,
        raise_on_send=None,
    ):
        self.send_message_response = send_message_response or {
            'ok': True,
            'result': {
                'message_id': 'fake_zalo_msg_123',
                'date': 1750316131602,
            }
        }
        self.send_photo_response = send_photo_response or {
            'ok': True,
            'result': {
                'message_id': 'fake_zalo_photo_456',
                'date': 1750316131602,
            }
        }
        self.raise_on_send = raise_on_send
        self.calls = []
        self.photo_calls = []
        self.file_calls = []

    def send_message(self, chat_id, text):
        self.calls.append({'chat_id': chat_id, 'text': text})
        if self.raise_on_send:
            raise self.raise_on_send
        return self.send_message_response

    def send_photo(self, chat_id, photo, caption=''):
        self.photo_calls.append({
            'chat_id': chat_id,
            'photo': photo,
            'caption': caption,
        })
        return self.send_photo_response

    def send_photo_file(self, chat_id, content, filename, mimetype, caption=None):
        self.photo_calls.append({
            'chat_id': chat_id, 'content': content, 'filename': filename,
            'mimetype': mimetype, 'caption': caption,
        })
        return self.send_photo_response

    def send_file(self, chat_id, content, filename, mimetype, caption=None):
        self.file_calls.append({
            'chat_id': chat_id, 'content': content, 'filename': filename,
            'mimetype': mimetype, 'caption': caption,
        })
        return self.send_photo_response


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloConversationActionSendText(TransactionCase):
    """Cycle 15: Test action_send_text với mocked Zalo API."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Send Text',
            'type': 'personal',
            'bot_token': 'real_token_will_be_replaced',
        })
        cls.agent = _create_test_user(cls.env, 'send_text_agent', 'Send Text Agent')
        cls.readonly_user = _create_test_user(cls.env, 'send_text_readonly', 'Readonly')
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.agent.id,
            'role': 'agent',
        })
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.readonly_user.id,
            'role': 'readonly',
        })
        cls.conversation = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_send_text_001',
            'assigned_agent_id': cls.agent.id,
        })

    # ===== Happy path =====

    def test_send_text_creates_outgoing_message(self):
        """send_text phải tạo zalo.message với direction='outgoing'."""
        fake_api = FakeZaloApi()

        with patch.object(
            type(self.chatbot), '_get_zalo_api_service',
            return_value=fake_api,
        ):
            self.conversation.with_user(self.agent).action_send_text(
                'Xin chào bạn'
            )

        # Verify message created
        msg = self.env['zalo.message'].search([
            ('conversation_id', '=', self.conversation.id),
            ('direction', '=', 'outgoing'),
        ])
        self.assertEqual(len(msg), 1)
        self.assertEqual(msg.text_content, 'Xin chào bạn')
        self.assertEqual(msg.author_type, 'agent')
        self.assertEqual(msg.agent_id, self.agent)
        # State phải là 'sent' (vì fake API trả về ok)
        self.assertEqual(msg.state, 'sent')
        # message_id từ Zalo response
        self.assertEqual(msg.message_id, 'fake_zalo_msg_123')

    def test_send_text_calls_zalo_api(self):
        """send_text phải gọi Zalo API với chat_id + text."""
        fake_api = FakeZaloApi()

        with patch.object(
            type(self.chatbot), '_get_zalo_api_service',
            return_value=fake_api,
        ):
            self.conversation.with_user(self.agent).action_send_text(
                'Hello world'
            )

        self.assertEqual(len(fake_api.calls), 1)
        self.assertEqual(fake_api.calls[0]['chat_id'], 'user_send_text_001')
        self.assertEqual(fake_api.calls[0]['text'], 'Hello world')

    def test_send_text_writes_audit_log(self):
        """send_text phải ghi audit log 'message_sent'."""
        fake_api = FakeZaloApi()

        with patch.object(
            type(self.chatbot), '_get_zalo_api_service',
            return_value=fake_api,
        ):
            self.conversation.with_user(self.agent).action_send_text(
                'Test audit'
            )

        audit = self.env['zalo.chatbot.audit'].search([
            ('conversation_id', '=', self.conversation.id),
            ('action', '=', 'message_sent'),
        ])
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit.actor_id, self.agent)
        self.assertEqual(audit.actor_type, 'user')

    # ===== Validation =====

    def test_send_text_empty_raises(self):
        """Text rỗng phải raise ValidationError."""
        with patch.object(
            type(self.chatbot), '_get_zalo_api_service',
            return_value=FakeZaloApi(),
        ):
            with self.assertRaises(ValidationError):
                self.conversation.with_user(self.agent).action_send_text('')

    def test_send_text_too_long_raises(self):
        """Text > 2000 ký tự phải raise ValidationError (Zalo spec)."""
        long_text = 'a' * 2001
        with patch.object(
            type(self.chatbot), '_get_zalo_api_service',
            return_value=FakeZaloApi(),
        ):
            with self.assertRaises(ValidationError):
                self.conversation.with_user(self.agent).action_send_text(long_text)

    # ===== Error path =====

    def test_send_text_failure_marks_message_failed(self):
        """Khi Zalo API fail, message state='failed', error_message set."""
        fake_api = FakeZaloApi(send_message_response={
            'ok': False,
            'error_code': 429,
            'description': 'Rate limited',
        })

        with patch.object(
            type(self.chatbot), '_get_zalo_api_service',
            return_value=fake_api,
        ):
            # Khi fail, action_send_text KHÔNG raise — để caller biết state
            # (Hoặc raise tùy design)
            result = self.conversation.with_user(self.agent).action_send_text(
                'Test fail'
            )

        msg = self.env['zalo.message'].search([
            ('conversation_id', '=', self.conversation.id),
            ('direction', '=', 'outgoing'),
        ])
        self.assertEqual(len(msg), 1)
        self.assertEqual(msg.state, 'failed')
        self.assertEqual(msg.error_code, 429)
        self.assertIn('Rate limited', msg.error_message or '')

    def test_send_text_failure_writes_audit_log(self):
        """Khi Zalo fail, audit log vẫn phải ghi với details lỗi."""
        fake_api = FakeZaloApi(send_message_response={
            'ok': False,
            'error_code': 401,
            'description': 'Invalid token',
        })

        with patch.object(
            type(self.chatbot), '_get_zalo_api_service',
            return_value=fake_api,
        ):
            self.conversation.with_user(self.agent).action_send_text('Test')

        # Audit log ghi message_failed
        audit = self.env['zalo.chatbot.audit'].search([
            ('conversation_id', '=', self.conversation.id),
            ('action', '=', 'message_failed'),
        ])
        self.assertEqual(len(audit), 1)
        self.assertIn('401', audit.details or '')

    # ===== Permission =====

    def test_readonly_cannot_send_text(self):
        """Readonly KHÔNG thể send text (cần write permission)."""
        with patch.object(
            type(self.chatbot), '_get_zalo_api_service',
            return_value=FakeZaloApi(),
        ):
            with self.assertRaises(AccessDenied):
                self.conversation.with_user(self.readonly_user).action_send_text(
                    'Test readonly'
                )

    # ===== C17: attachment_ids support (Design §3.3) =====

    def _create_image_attachment(self, conv):
        """Helper: tạo ir.attachment image/png."""
        att = self.env['ir.attachment'].create({
            'name': 'test_photo.png',
            'datas': base64.b64encode(b'\x89PNG\r\n\x1a\n fake image data'),
            'res_model': 'zalo.conversation',
            'res_id': conv.id,
            'type': 'binary',
        })
        # mimetype auto-computed từ name extension (image/png)
        return att

    def _create_file_attachment(self, conv):
        """Helper: tạo ir.attachment application/pdf (file không phải image)."""
        att = self.env['ir.attachment'].create({
            'name': 'report.pdf',
            'datas': base64.b64encode(b'%PDF-1.4 fake pdf content'),
            'res_model': 'zalo.conversation',
            'res_id': conv.id,
            'type': 'binary',
        })
        return att

    def test_send_text_without_attachment_works_as_before(self):
        """Regression: text-only KHÔNG có attachment → vẫn gọi sendMessage
        như cũ, mirror mail.message không có attachment_ids.
        """
        fake_api = FakeZaloApi()

        with patch.object(
            type(self.chatbot), '_get_zalo_api_service',
            return_value=fake_api,
        ):
            msg = self.conversation.with_user(self.agent).action_send_text(
                'Plain text no attachment'
            )

        # Zalo API: chỉ gọi sendMessage (không gọi sendPhoto)
        self.assertEqual(len(fake_api.calls), 1)
        self.assertEqual(fake_api.calls[0]['text'], 'Plain text no attachment')
        self.assertEqual(len(fake_api.photo_calls), 0)

        # zalo.message created normally
        self.assertEqual(msg.state, 'sent')

        # mail.message mirror: tồn tại, KHÔNG có attachment_ids
        self.assertTrue(msg.mail_message_id)
        self.assertFalse(msg.mail_message_id.attachment_ids)

    def test_send_text_with_image_attachment_creates_photo_message(self):
        """Image attachment → gọi sendPhoto + tạo mail.message với attachment_ids.

        The picture is uploaded to Zalo (sendPhoto, multipart), not linked by
        URL: Zalo refuses URLs over 2 MB and the link made the file public.
        """
        image_att = self._create_image_attachment(self.conversation)
        fake_api = FakeZaloApi()

        with patch.object(
            type(self.chatbot), '_get_zalo_api_service',
            return_value=fake_api,
        ):
            msg = self.conversation.with_user(self.agent).action_send_text(
                'Xem ảnh nè', attachment_ids=[image_att.id],
            )

        # Zalo API: sendPhoto with the picture's bytes
        self.assertEqual(len(fake_api.photo_calls), 1)
        photo_call = fake_api.photo_calls[0]
        self.assertEqual(photo_call['chat_id'], 'user_send_text_001')
        self.assertEqual(photo_call['content'], image_att.raw)
        self.assertEqual(photo_call['caption'], 'Xem ảnh nè')

        # zalo.message state=sent
        self.assertEqual(msg.state, 'sent')
        # zalo.message.mail_message_id được link
        self.assertTrue(msg.mail_message_id)

        # mail.message phải có attachment_ids gồm image
        self.assertIn(image_att, msg.mail_message_id.attachment_ids)

    def test_send_text_with_file_attachment_creates_message_with_attachment(self):
        """A document goes to the customer with sendFile, the text as caption,
        and shows in Discuss. Before, only the text left: the file stayed in Odoo.
        """
        file_att = self._create_file_attachment(self.conversation)
        fake_api = FakeZaloApi()

        with patch.object(
            type(self.chatbot), '_get_zalo_api_service',
            return_value=fake_api,
        ):
            msg = self.conversation.with_user(self.agent).action_send_text(
                'Xem file', attachment_ids=[file_att.id],
            )

        # Zalo API: sendFile with the document, not sendPhoto nor a bare text
        self.assertEqual(len(fake_api.photo_calls), 0)
        self.assertEqual(len(fake_api.calls), 0)
        self.assertEqual(len(fake_api.file_calls), 1)
        self.assertEqual(fake_api.file_calls[0]['caption'], 'Xem file')
        self.assertEqual(msg.message_type, 'file')

        # zalo.message vẫn created
        self.assertEqual(msg.state, 'sent')
        # mail.message có attachment_ids gồm file
        self.assertTrue(msg.mail_message_id)
        self.assertIn(file_att, msg.mail_message_id.attachment_ids)

    # ===== C17-fix: bus notification on send_text success =====

    def test_send_text_notifies_bus_on_success(self):
        """Sau khi gửi thành công, bus.bus phải nhận notification
        event='incoming_message' để OWL thread refresh (Design §3.3 point 3c).

        Spec: "Bus notify event='incoming_message' (for own messages too)".
        Pattern: dùng precommit.data['bus.bus.values'] giống
        test_zalo_chatbot_bus_push.py.
        """
        fake_api = FakeZaloApi()

        with patch.object(
            type(self.chatbot), '_get_zalo_api_service',
            return_value=fake_api,
        ):
            self.conversation.with_user(self.agent).action_send_text(
                'Hello with bus push'
            )

        # Sent to the agent's own partner channel, typed zalo_chatbot/notification
        channel_name = f'"res.partner",{self.agent.partner_id.id}]'
        precommit = self.env.cr.precommit.data.get('bus.bus.values', [])
        matched = [
            n for n in precommit
            if channel_name in n.get('channel', '')
            and 'zalo_chatbot/notification' in n.get('message', '')
        ]
        self.assertGreater(
            len(matched), 0,
            f"Phải có bus notification cho channel {channel_name} "
            f"sau khi gửi thành công",
        )

        # Verify payload có event='incoming_message' và conversation_id
        # đúng với conv vừa gửi
        msg_str = str(matched[0].get('message', ''))
        self.assertIn('incoming_message', msg_str)
        self.assertIn(str(self.conversation.id), msg_str)

    def test_send_text_no_bus_notify_on_failure(self):
        """Khi Zalo API fail, KHÔNG push bus (chỉ success branch mới notify).

        Lý do: fail branch KHÔNG tạo zalo.message visible cho client —
        nếu vẫn notify, OWL sẽ render message không tồn tại hoặc stale.
        """
        fake_api = FakeZaloApi(send_message_response={
            'ok': False,
            'error_code': 429,
            'description': 'Rate limited',
        })

        with patch.object(
            type(self.chatbot), '_get_zalo_api_service',
            return_value=fake_api,
        ):
            self.conversation.with_user(self.agent).action_send_text(
                'Will fail'
            )

        # Sent to the agent's own partner channel, typed zalo_chatbot/notification
        channel_name = f'"res.partner",{self.agent.partner_id.id}]'
        precommit = self.env.cr.precommit.data.get('bus.bus.values', [])
        matched = [
            n for n in precommit
            if channel_name in n.get('channel', '')
            and 'zalo_chatbot/notification' in n.get('message', '')
        ]
        self.assertEqual(
            len(matched), 0,
            "Fail branch KHÔNG được push bus notification",
        )
