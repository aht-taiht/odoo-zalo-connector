# -*- coding: utf-8 -*-
"""Tests cho zalo.chatbot.process_incoming (webhook service).

TDD Cycle 14: Test xử lý 4 webhook events từ Zalo Bot Platform.

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §3.1, §5.2

Webhook events:
- message.text.received    → incoming text message
- message.image.received   → incoming photo message
- message.sticker.received → incoming sticker message
- message.unsupported.received → protected user (NĐ13/2023)

Lưu ý compliance:
- message.unsupported: KHÔNG lưu content, chỉ đánh dấu protected + gửi default reply
"""

from odoo.tests import TransactionCase, tagged


def _make_payload(event_name, from_id='user_abc_123', from_name='Test User',
                 text=None, photo=None, sticker_id=None, message_id='msg_001',
                 date_ms=1750316131602, chat_type='PRIVATE'):
    """Helper: tạo webhook payload giả lập theo format Zalo Bot Platform."""
    message = {
        'from': {
            'id': from_id,
            'display_name': from_name,
            'is_bot': False,
        },
        'chat': {
            'id': from_id,
            'chat_type': chat_type,
        },
        'message_id': message_id,
        'date': date_ms,
    }
    if text is not None:
        message['text'] = text
    if photo is not None:
        message['photo'] = photo
    if sticker_id is not None:
        message['sticker'] = sticker_id

    return {
        'ok': True,
        'result': {
            'event_name': event_name,
            'message': message,
        }
    }


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotProcessIncomingText(TransactionCase):
    """Cycle 14a: Process text message webhook."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Incoming Text',
            'type': 'personal',
            'bot_token': 'token',
        })

    def test_process_text_message_creates_conversation_and_message(self):
        """Text message từ user mới phải tạo conversation + message."""
        payload = _make_payload(
            'message.text.received',
            from_id='user_text_001',
            text='Xin chào shop',
            message_id='msg_text_001',
        )

        self.chatbot.process_incoming(payload)

        # Verify conversation created
        conv = self.env['zalo.conversation'].search([
            ('chatbot_id', '=', self.chatbot.id),
            ('external_user_id', '=', 'user_text_001'),
        ])
        self.assertEqual(len(conv), 1)
        self.assertEqual(conv.external_user_name, 'Test User')

        # Verify message created
        msg = self.env['zalo.message'].search([
            ('conversation_id', '=', conv.id),
            ('message_id', '=', 'msg_text_001'),
        ])
        self.assertEqual(len(msg), 1)
        self.assertEqual(msg.text_content, 'Xin chào shop')
        self.assertEqual(msg.direction, 'incoming')
        self.assertEqual(msg.message_type, 'text')

    def test_process_second_message_uses_same_conversation(self):
        """Text message thứ 2 từ cùng user phải dùng cùng conversation (no duplicate)."""
        payload1 = _make_payload(
            'message.text.received',
            from_id='user_text_002',
            text='Message 1',
            message_id='msg_a',
        )
        payload2 = _make_payload(
            'message.text.received',
            from_id='user_text_002',
            text='Message 2',
            message_id='msg_b',
        )

        self.chatbot.process_incoming(payload1)
        self.chatbot.process_incoming(payload2)

        # Vẫn chỉ 1 conversation
        convs = self.env['zalo.conversation'].search([
            ('chatbot_id', '=', self.chatbot.id),
            ('external_user_id', '=', 'user_text_002'),
        ])
        self.assertEqual(len(convs), 1)

        # Nhưng 2 messages
        msgs = self.env['zalo.message'].search([
            ('conversation_id', '=', convs.id),
        ])
        self.assertEqual(len(msgs), 2)

    def test_process_text_message_increments_unread(self):
        """Incoming text message phải tăng conversation.unread_count."""
        payload = _make_payload(
            'message.text.received',
            from_id='user_text_003',
            text='Hello',
            message_id='msg_unread',
        )
        self.chatbot.process_incoming(payload)

        conv = self.env['zalo.conversation'].search([
            ('chatbot_id', '=', self.chatbot.id),
            ('external_user_id', '=', 'user_text_003'),
        ])
        self.assertEqual(conv.unread_count, 1)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotProcessIncomingPhoto(TransactionCase):
    """Cycle 14b: Process photo message webhook."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Incoming Photo',
            'type': 'personal',
            'bot_token': 'token',
        })

    def test_process_photo_message(self):
        """Photo message phải tạo message với photo_url + caption."""
        payload = _make_payload(
            'message.image.received',
            from_id='user_photo_001',
            photo='https://example.com/photo.jpg',
            message_id='msg_photo_001',
        )
        # Thêm caption vào message
        payload['result']['message']['caption'] = 'Đây là ảnh test'

        self.chatbot.process_incoming(payload)

        msg = self.env['zalo.message'].search([
            ('message_id', '=', 'msg_photo_001'),
        ])
        self.assertEqual(len(msg), 1)
        self.assertEqual(msg.message_type, 'photo')
        self.assertEqual(msg.photo_url, 'https://example.com/photo.jpg')
        self.assertEqual(msg.photo_caption, 'Đây là ảnh test')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotProcessIncomingSticker(TransactionCase):
    """Cycle 14c: Process sticker message webhook."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Incoming Sticker',
            'type': 'personal',
            'bot_token': 'token',
        })

    def test_process_sticker_message(self):
        """Sticker message phải tạo message với sticker_id."""
        payload = _make_payload(
            'message.sticker.received',
            from_id='user_sticker_001',
            sticker_id='sticker_xyz_123',
            message_id='msg_sticker_001',
        )

        self.chatbot.process_incoming(payload)

        msg = self.env['zalo.message'].search([
            ('message_id', '=', 'msg_sticker_001'),
        ])
        self.assertEqual(len(msg), 1)
        self.assertEqual(msg.message_type, 'sticker')
        self.assertEqual(msg.sticker_id, 'sticker_xyz_123')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotProcessIncomingUnsupported(TransactionCase):
    """Cycle 14d: Process unsupported message (protected user).

    Spec: FRS §4 v1.1 — message.unsupported.received = user bảo vệ
    KHÔNG lưu content, chỉ đánh dấu protected + gửi safe default reply.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Incoming Unsupported',
            'type': 'personal',
            'bot_token': 'token',
        })

    def test_process_unsupported_marks_user_protected(self):
        """Unsupported message phải mark conversation.is_protected_user=True."""
        payload = _make_payload(
            'message.unsupported.received',
            from_id='user_protected_001',
            text='Nội dung không được lưu',
            message_id='msg_unsupp_001',
        )

        self.chatbot.process_incoming(payload)

        conv = self.env['zalo.conversation'].search([
            ('chatbot_id', '=', self.chatbot.id),
            ('external_user_id', '=', 'user_protected_001'),
        ])
        self.assertEqual(len(conv), 1)
        self.assertTrue(conv.is_protected_user)

    def test_process_unsupported_does_not_save_content(self):
        """Unsupported message KHÔNG được lưu text_content (compliance NĐ13).

        Design: tạo 1 message record với state='skipped' + is_protected_content=True
        để có audit trail, nhưng KHÔNG lưu text/photo/sticker content.
        """
        payload = _make_payload(
            'message.unsupported.received',
            from_id='user_protected_002',
            text='Nội dung nhạy cảm không được lưu',
            message_id='msg_unsupp_002',
        )

        self.chatbot.process_incoming(payload)

        # Vẫn có conversation
        conv = self.env['zalo.conversation'].search([
            ('chatbot_id', '=', self.chatbot.id),
            ('external_user_id', '=', 'user_protected_002'),
        ])
        # Có message record (audit trail) NHƯNG state=skipped + không content
        msg = self.env['zalo.message'].search([
            ('message_id', '=', 'msg_unsupp_002'),
        ])
        self.assertEqual(len(msg), 1)
        self.assertEqual(msg.state, 'skipped')
        self.assertTrue(msg.is_protected_content)
        # Quan trọng: text_content phải rỗng (không lưu nội dung)
        self.assertFalse(msg.text_content)
        self.assertFalse(msg.photo_url)
        self.assertFalse(msg.sticker_id)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotProcessIncomingMultiBot(TransactionCase):
    """Cycle 14e: Test multi-bot — same user, different bot = different conversation."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bot_a = cls.env['zalo.chatbot'].create({
            'name': 'Bot A',
            'type': 'personal',
            'bot_token': 'token_a',
        })
        cls.bot_b = cls.env['zalo.chatbot'].create({
            'name': 'Bot B',
            'type': 'personal',
            'bot_token': 'token_b',
        })

    def test_same_user_different_bot_creates_separate_conversations(self):
        """Cùng user nhắn 2 bot khác nhau → 2 conversation riêng biệt."""
        payload_a = _make_payload(
            'message.text.received',
            from_id='user_multi_001',
            text='Cho bot A',
            message_id='msg_a1',
        )
        payload_b = _make_payload(
            'message.text.received',
            from_id='user_multi_001',
            text='Cho bot B',
            message_id='msg_b1',
        )

        self.bot_a.process_incoming(payload_a)
        self.bot_b.process_incoming(payload_b)

        conv_a = self.env['zalo.conversation'].search([
            ('chatbot_id', '=', self.bot_a.id),
            ('external_user_id', '=', 'user_multi_001'),
        ])
        conv_b = self.env['zalo.conversation'].search([
            ('chatbot_id', '=', self.bot_b.id),
            ('external_user_id', '=', 'user_multi_001'),
        ])

        self.assertEqual(len(conv_a), 1)
        self.assertEqual(len(conv_b), 1)
        self.assertNotEqual(conv_a, conv_b)


# ===== Cycle 45b: Defensive parsing for Zalo webhook payload formats =====
# Bug found 2026-06-07: Real Zalo gửi INNER format {event_name, message}
# (không có wrapper {ok, result}) — KHÁC với Zalo API documentation.
# Service code cũ chỉ handle wrapper → silently return None → không tạo conv.
# Fix: service detect và normalize CẢ 2 format.

def _make_payload_inner(event_name, from_id='user_abc_123', from_name='Test User',
                        text=None, photo=None, sticker_id=None, message_id='msg_001',
                        date_ms=1750316131602, chat_type='PRIVATE'):
    """Helper: tạo webhook payload theo format THỰC TẾ của Zalo (INNER, no wrapper)."""
    message = {
        'from': {
            'id': from_id,
            'display_name': from_name,
            'is_bot': False,
        },
        'chat': {
            'id': from_id,
            'chat_type': chat_type,
        },
        'message_id': message_id,
        'date': date_ms,
    }
    if text is not None:
        message['text'] = text
    if photo is not None:
        message['photo'] = photo
    if sticker_id is not None:
        message['sticker'] = sticker_id

    return {
        'event_name': event_name,
        'message': message,
    }


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotProcessIncomingPayloadFormats(TransactionCase):
    """Cycle 45b: Service phải handle CẢ 2 format payload (wrapper + inner)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Format Test',
            'type': 'personal',
            'bot_token': 'token_format_test',
        })

    def test_process_wrapper_format_works(self):
        """Format wrapper {ok, result: {event_name, message}} — theo Zalo docs."""
        payload = _make_payload_inner(  # Reuse helper, just wrap
            'message.text.received',
            from_id='user_format_wrapper',
            text='Wrapper format test',
            message_id='msg_wrapper_001',
        )
        payload = {'ok': True, 'result': payload}

        self.chatbot.process_incoming(payload)

        conv = self.env['zalo.conversation'].search([
            ('chatbot_id', '=', self.chatbot.id),
            ('external_user_id', '=', 'user_format_wrapper'),
        ])
        self.assertEqual(len(conv), 1)
        msg = self.env['zalo.message'].search([
            ('conversation_id', '=', conv.id),
        ])
        self.assertEqual(msg.text_content, 'Wrapper format test')

    def test_process_inner_format_works(self):
        """Format INNER {event_name, message} — REAL Zalo format (no wrapper).

        Regression test for bug found 2026-06-07:
        Real Zalo webhooks stored in queue_job with INNER format only.
        Service cũ return None → silent fail.
        """
        payload = _make_payload_inner(
            'message.text.received',
            from_id='user_format_inner',
            text='Inner format test',
            message_id='msg_inner_001',
        )
        # payload KHÔNG có 'ok' và 'result' keys — chỉ inner

        result = self.chatbot.process_incoming(payload)
        self.assertIsNotNone(result, "process_incoming should NOT return None for inner format")

        conv = self.env['zalo.conversation'].search([
            ('chatbot_id', '=', self.chatbot.id),
            ('external_user_id', '=', 'user_format_inner'),
        ])
        self.assertEqual(len(conv), 1, "Conv should be created from inner format")
        msg = self.env['zalo.message'].search([
            ('conversation_id', '=', conv.id),
        ])
        self.assertEqual(len(msg), 1)
        self.assertEqual(msg.text_content, 'Inner format test')
        self.assertEqual(msg.direction, 'incoming')

    def test_process_inner_format_photo(self):
        """Inner format với photo message cũng phải work."""
        payload = _make_payload_inner(
            'message.image.received',
            from_id='user_format_photo',
            photo='https://example.com/photo.jpg',
            message_id='msg_photo_001',
        )

        self.chatbot.process_incoming(payload)

        conv = self.env['zalo.conversation'].search([
            ('chatbot_id', '=', self.chatbot.id),
            ('external_user_id', '=', 'user_format_photo'),
        ])
        self.assertEqual(len(conv), 1)
        msg = self.env['zalo.message'].search([
            ('conversation_id', '=', conv.id),
        ])
        self.assertEqual(msg.message_type, 'photo')
        self.assertEqual(msg.photo_url, 'https://example.com/photo.jpg')

    def test_process_unknown_format_returns_none(self):
        """Format không nhận dạng được → return None, không crash."""
        payload = {'unknown_key': 'unknown_value', 'data': 'foo'}

        result = self.chatbot.process_incoming(payload)
        self.assertIsNone(result)

    def test_process_inner_format_missing_from_returns_none(self):
        """Inner format nhưng thiếu from.id → return None (no silent crash)."""
        payload = {
            'event_name': 'message.text.received',
            'message': {
                'chat': {'id': 'chat_x', 'chat_type': 'PRIVATE'},
                'message_id': 'msg_no_from',
                'date': 1750316131602,
                'text': 'No from field',
                # ← thiếu 'from'
            }
        }

        result = self.chatbot.process_incoming(payload)
        self.assertIsNone(result)

    def test_process_inner_format_regression_against_real_zalo(self):
        """REGRESSION: replicate real Zalo queue_job args from production 2026-06-07.

        Job #1 args (real Zalo) was INNER format → service silently failed.
        Same user re-sent → job #7 → same INNER format.
        This test ensures the FIX handles these EXACT shapes.
        """
        # Exact shape from production job #1 (Nguyễn Văn Khách, "Hello")
        real_zalo_payload = {
            'event_name': 'message.text.received',
            'message': {
                'date': 1780843399769,
                'chat': {
                    'chat_type': 'PRIVATE',
                    'id': 'a1b2c3d4e5f6a7b8c9d0',
                },
                'message_id': 'regression_msg_001',
                'from': {
                    'id': 'a1b2c3d4e5f6a7b8c9d0',
                    'is_bot': False,
                    'display_name': 'Nguyễn Văn Khách',
                },
                'text': 'Hello',
            }
        }

        result = self.chatbot.process_incoming(real_zalo_payload)
        self.assertIsNotNone(result)
        self.assertEqual(result.external_user_id, 'a1b2c3d4e5f6a7b8c9d0')
        self.assertEqual(result.external_user_name, 'Nguyễn Văn Khách')

        # Verify message created
        msg = self.env['zalo.message'].search([
            ('conversation_id', '=', result.id),
            ('message_id', '=', 'regression_msg_001'),
        ])
        self.assertEqual(len(msg), 1)
        self.assertEqual(msg.text_content, 'Hello')
