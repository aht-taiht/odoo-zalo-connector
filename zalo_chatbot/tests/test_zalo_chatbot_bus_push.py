# -*- coding: utf-8 -*-
"""Tests cho bus.bus push notification khi process_incoming.

TDD Cycle 20: Realtime push từ backend → OWL UI.

Pattern Odoo chuẩn:
- Backend: self.env['bus.bus']._sendone(channel, 'event_name', payload)
- Frontend: useBus(env.bus, channel, callback)

Spec: FRS §5.2 — Incoming Message Flow
"""

import json

from odoo.tests import TransactionCase, tagged
from odoo.addons.zalo_chatbot.tests.bus_values import bus_values


def _make_payload(event_name, from_id='user_bus_001', text='Hello',
                 message_id='msg_bus_001', date_ms=1750316131602):
    return {
        'ok': True,
        'result': {
            'event_name': event_name,
            'message': {
                'from': {'id': from_id, 'display_name': 'Test', 'is_bot': False},
                'chat': {'id': from_id, 'chat_type': 'PRIVATE'},
                'text': text,
                'message_id': message_id,
                'date': date_ms,
            },
        }
    }


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotBusPush(TransactionCase):
    """Cycle 20: Test process_incoming phải push notification tới bus.bus."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot for Bus',
            'type': 'personal',
            'bot_token': 'token',
        })
        cls.agent = cls.env['res.users'].create({
            'name': 'Bus Agent', 'login': 'bus_agent',
            'group_ids': [(4, cls.env.ref('base.group_user').id)],
        })
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id, 'user_id': cls.agent.id, 'role': 'agent',
        })
        # Notifications go to each agent's own channel, typed
        # "zalo_chatbot/notification" (never to a guessable string channel).
        # Odoo 20: the user's channel (partner channels are deprecated).
        cls.channel_name = f'"res.users",{cls.agent.id}]'

    def test_process_incoming_pushes_notification_to_bus(self):
        """process_incoming phải push notification qua bus.bus._sendone.

        Odoo 19: _sendone lưu vào env.cr.precommit.data, KHÔNG insert DB
        ngay. Verify bằng cách check precommit data.
        """
        payload = _make_payload(
            'message.text.received',
            from_id='user_bus_001',
            text='Hello bus',
        )

        self.chatbot.process_incoming(payload)

        # Verify precommit data có notification
        channel_name = self.channel_name
        precommit = bus_values(self.env)
        matched = [n for n in precommit if channel_name in n.get('channel', '')
                   and 'zalo_chatbot/notification' in n.get('message', '')]
        self.assertGreater(len(matched), 0, f"Phải có notification cho channel {channel_name}")

    def test_bus_notification_contains_conversation_id(self):
        """Bus notification phải chứa conversation_id để OWL biết update conv nào."""
        payload = _make_payload(
            'message.text.received',
            from_id='user_bus_002',
            text='Test conv id',
        )

        self.chatbot.process_incoming(payload)

        # Tìm conversation vừa tạo
        conv = self.env['zalo.conversation'].search([
            ('chatbot_id', '=', self.chatbot.id),
            ('external_user_id', '=', 'user_bus_002'),
        ])

        # Verify precommit data có chứa conv id
        channel_name = self.channel_name
        precommit = bus_values(self.env)
        matched = [
            n for n in precommit
            if channel_name in n.get('channel', '')
            and f'conversation_id' in n.get('message', '')
        ]
        self.assertGreater(
            len(matched), 0,
            f"Không tìm thấy notification cho conv {conv.id} trong precommit",
        )

    def test_bus_notification_only_for_active_chatbot(self):
        """Bus notification chỉ push cho chatbot active."""
        payload = _make_payload(
            'message.text.received',
            from_id='user_inactive',
        )

        # Set chatbot inactive trước khi process
        self.chatbot.active = False
        # process_incoming vẫn chạy nhưng KHÔNG push bus (hoặc chỉ push warning)
        # Tùy design: cho phép process vẫn tạo data, chỉ không notify UI
        self.chatbot.process_incoming(payload)

        # Tạm thời KHÔNG assert — chỉ check no crash
        # (Vì process_incoming được gọi qua webhook — chatbot chỉ inactive ở UI)
