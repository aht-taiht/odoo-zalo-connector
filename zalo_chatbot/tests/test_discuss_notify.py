# -*- coding: utf-8 -*-
"""Tests: Discuss notification correctness for Zalo chatbot.

Bối cảnh (báo cáo của user): khi có tin nhắn đến chatbot, Discuss có tạo DM
(discuss.channel type 'chat') nhưng agent KHÔNG nhận được thông báo và message
hiển thị như do admin gửi. Nguyên nhân:

  - Channel chỉ có 1 member là admin; agent được assign không phải member.
  - Inbound message lấy author = base.partner_admin (== member duy nhất) nên
    không sinh unread/notification, và hiển thị sai (như admin gửi).
  - subtype = mail.mt_note (internal note) thay vì mt_comment.
  - Chỉ tin text được mirror sang Discuss; image/sticker bị bỏ.

Các test dưới định nghĩa hành vi đúng theo TDD:
  B2  action_assign thêm agent vào channel member.
  B3  inbound author = khách Zalo (linked user partner, hoặc author_id=False +
      email_from=display_name), KHÔNG phải admin.
  B4  inbound subtype = mail.mt_comment.
  B5/B6 inbound image + sticker cũng tạo mail.message trên channel.
"""
from unittest.mock import patch, MagicMock

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestAssignAddsChannelMember(TransactionCase):
    """B2: assign conversation → agent trở thành member của discuss.channel."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Assign Member',
            'type': 'personal',
            'bot_token': 'token_assign_member',
        })
        cls.agent = cls.env['res.users'].create({
            'name': 'Agent Member',
            'login': 'agent_member_b2',
            'email': 'agent_member_b2@example.com',
        })
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.agent.id,
            'role': 'agent',
        })
        # Current user (admin) cần role supervisor để có quyền 'assign'.
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.env.user.id,
            'role': 'supervisor',
        })
        cls.conv = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_assign_b2',
            'external_user_name': 'Customer B2',
        })

    def test_assign_adds_agent_partner_to_channel(self):
        """Sau action_assign, partner của agent phải nằm trong channel members."""
        channel = self.conv._mail_channel_id
        self.assertTrue(channel, "Conv phải có discuss.channel.")
        # Tiền điều kiện: agent CHƯA là member
        self.assertNotIn(
            self.agent.partner_id,
            channel.channel_member_ids.mapped('partner_id'),
            "Agent chưa nên là member trước khi assign.",
        )

        self.conv.action_assign(self.agent)

        self.assertIn(
            self.agent.partner_id,
            channel.channel_member_ids.mapped('partner_id'),
            "Agent được assign phải trở thành member của channel để thấy DM "
            "và nhận thông báo.",
        )


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestInboundAuthorIsCustomer(TransactionCase):
    """B3 + B4: inbound mirror author = khách (không phải admin), subtype comment."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Inbound Author',
            'type': 'personal',
            'bot_token': 'token_inbound_author',
        })

    def _inbound_text_payload(self, ext_id, name, text):
        return {
            'event_name': 'message.text.received',
            'message': {
                'from': {'id': ext_id, 'display_name': name, 'is_bot': False},
                'chat': {'id': ext_id, 'chat_type': 'PRIVATE'},
                'message_id': f'msg_{ext_id}',
                'date': 1750316131602,
                'text': text,
            },
        }

    def _channel_message(self, conv):
        channel = conv._mail_channel_id
        return self.env['mail.message'].search([
            ('model', '=', 'discuss.channel'),
            ('res_id', '=', channel.id),
            ('message_type', '=', 'comment'),
        ], order='id desc', limit=1)

    def test_inbound_author_not_admin_uses_email_from(self):
        """Không có linked user → author_id=False, email_from = display_name."""
        conv = self.chatbot.process_incoming(
            self._inbound_text_payload('user_auth_001', 'Khách Lạ', 'Xin chào')
        )
        msg = self._channel_message(conv)
        self.assertTrue(msg, "Phải có mail.message trên channel.")
        admin_partner = self.env.ref('base.partner_admin')
        self.assertNotEqual(
            msg.author_id, admin_partner,
            "Inbound message KHÔNG được lấy admin làm author.",
        )
        self.assertFalse(
            msg.author_id,
            "Khách không có Odoo user → author_id phải để trống (False).",
        )
        self.assertIn(
            'Khách Lạ', msg.email_from or '',
            "email_from phải chứa tên khách để Discuss hiển thị đúng người gửi.",
        )

    def test_inbound_author_uses_linked_user_partner(self):
        """Có linked user (SSO cùng oauth_uid) → author = partner của user đó."""
        if 'oauth_uid' not in self.env['res.users']._fields:
            self.skipTest("auth_oauth is not installed (optional for zalo_chatbot)")
        linked = self.env['res.users'].create({
            'name': 'Linked Customer',
            'login': 'linked_customer_b3',
            'email': 'linked_customer_b3@example.com',
            'oauth_uid': 'user_auth_linked',
        })
        conv = self.chatbot.process_incoming(
            self._inbound_text_payload('user_auth_linked', 'Linked Customer', 'Hi')
        )
        self.assertEqual(
            conv.linked_user_id, linked,
            "Conv phải link tới user SSO cùng oauth_uid.",
        )
        msg = self._channel_message(conv)
        self.assertEqual(
            msg.author_id, linked.partner_id,
            "Inbound message phải lấy partner của linked user làm author.",
        )

    def test_inbound_subtype_is_comment(self):
        """B4: subtype = mail.mt_comment (message thật, không phải internal note)."""
        conv = self.chatbot.process_incoming(
            self._inbound_text_payload('user_auth_002', 'Khách Hai', 'Test subtype')
        )
        msg = self._channel_message(conv)
        self.assertEqual(
            msg.subtype_id, self.env.ref('mail.mt_comment'),
            "Inbound phải dùng mt_comment để sinh notification, không phải mt_note.",
        )


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestInboundMediaMirrored(TransactionCase):
    """B5/B6: image + sticker inbound cũng được mirror sang Discuss."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Media Mirror',
            'type': 'personal',
            'bot_token': 'token_media_mirror',
        })

    def _channel_messages(self, conv):
        channel = conv._mail_channel_id
        return self.env['mail.message'].search([
            ('model', '=', 'discuss.channel'),
            ('res_id', '=', channel.id),
            ('message_type', '=', 'comment'),
        ])

    def test_inbound_image_creates_channel_message(self):
        """B5: tin ảnh tạo 1 mail.message trên channel."""
        payload = {
            'event_name': 'message.image.received',
            'message': {
                'from': {'id': 'user_img_001', 'display_name': 'Img User', 'is_bot': False},
                'chat': {'id': 'user_img_001', 'chat_type': 'PRIVATE'},
                'message_id': 'msg_img_001',
                'date': 1750316131602,
                'photo': 'https://example.com/photo.jpg',
                'caption': 'Ảnh test',
            },
        }
        conv = self.chatbot.process_incoming(payload)
        msgs = self._channel_messages(conv)
        self.assertEqual(
            len(msgs), 1,
            "Tin ảnh phải tạo đúng 1 mail.message trên channel để hiện trong Discuss.",
        )
        # zalo.message ảnh phải được link tới mail.message
        zalo_msg = self.env['zalo.message'].search([
            ('conversation_id', '=', conv.id),
            ('message_type', '=', 'photo'),
        ], limit=1)
        self.assertEqual(zalo_msg.mail_message_id, msgs[0])

    def test_inbound_sticker_creates_channel_message(self):
        """B6: tin sticker tạo 1 mail.message trên channel."""
        payload = {
            'event_name': 'message.sticker.received',
            'message': {
                'from': {'id': 'user_stk_001', 'display_name': 'Stk User', 'is_bot': False},
                'chat': {'id': 'user_stk_001', 'chat_type': 'PRIVATE'},
                'message_id': 'msg_stk_001',
                'date': 1750316131602,
                'sticker': 'sticker_42',
            },
        }
        conv = self.chatbot.process_incoming(payload)
        msgs = self._channel_messages(conv)
        self.assertEqual(
            len(msgs), 1,
            "Tin sticker phải tạo đúng 1 mail.message trên channel.",
        )
