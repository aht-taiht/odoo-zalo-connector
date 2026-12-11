# -*- coding: utf-8 -*-
"""Tests cho JSON-RPC API controller (FRS §4.2).

TDD Cycle 21: 5 endpoints:
1. GET /zalo/chatbot/api/inbox
2. GET /zalo/chatbot/api/conversation/<id>/messages
3. POST /zalo/chatbot/api/conversation/<id>/reply
4. POST /zalo/chatbot/api/conversation/<id>/assign
5. POST /zalo/chatbot/api/conversation/<id>/close

Spec: FRS-ZALO-CHATBOT-MANAGEMENT.md §4.2

Test pattern:
- HttpCase cho HTTP request
- self.authenticate() để login
- self.url_open() với JSON-RPC body format
"""

import json

from odoo.tests import HttpCase, tagged
from unittest.mock import patch, MagicMock


def _jsonrpc_call(url, params):
    """Build JSON-RPC 2.0 request body."""
    return json.dumps({
        'jsonrpc': '2.0',
        'method': 'call',
        'params': params,
    })


def _ok_response(data):
    """Mock response từ Zalo Bot API sendMessage (success)."""
    return {
        'ok': True,
        'result': {'message_id': 'mock_msg_123', 'date': 1717700000000},
    }


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotAPIInbox(HttpCase):
    """Cycle 21a: GET /zalo/chatbot/api/inbox — list conversations."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Admin user for HttpCase auth
        cls.admin_user = cls.env.ref('base.user_admin')

    def setUp(self):
        super().setUp()
        # Setup: tạo chatbot + 2 conversations
        self.bot = self.env['zalo.chatbot'].create({
            'name': 'API Inbox Test Bot',
            'type': 'personal',
            'bot_token': 'fake_token_inbox',
        })
        # Admin cần member access
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.bot.id,
            'user_id': self.admin_user.id,
            'role': 'admin',
        })
        self.conv1 = self.env['zalo.conversation'].create({
            'chatbot_id': self.bot.id,
            'external_user_id': 'u_inbox_001',
            'external_user_name': 'User One',
            'state': 'open',
        })
        self.conv2 = self.env['zalo.conversation'].create({
            'chatbot_id': self.bot.id,
            'external_user_id': 'u_inbox_002',
            'external_user_name': 'User Two',
            'state': 'closed',
        })
        self.authenticate('admin', 'admin')

    def test_inbox_returns_all_accessible_conversations(self):
        """Inbox phải trả về tất cả conversations của bot mà user có quyền."""
        response = self.url_open(
            '/zalo/chatbot/api/inbox',
            data=_jsonrpc_call('/zalo/chatbot/api/inbox', {
                'chatbot_id': self.bot.id,
                'limit': 50,
            }),
            headers={'Content-Type': 'application/json'},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn('result', data)

        result = data['result']
        self.assertIn('conversations', result)
        self.assertIn('total', result)

        conv_ids = [c['id'] for c in result['conversations']]
        self.assertIn(self.conv1.id, conv_ids)
        self.assertIn(self.conv2.id, conv_ids)
        self.assertEqual(result['total'], 2)

    def test_inbox_filters_by_domain(self):
        """Inbox với domain filter (state=open) → chỉ trả về conv open."""
        response = self.url_open(
            '/zalo/chatbot/api/inbox',
            data=_jsonrpc_call('/zalo/chatbot/api/inbox', {
                'chatbot_id': self.bot.id,
                'domain': [('state', '=', 'open')],
            }),
            headers={'Content-Type': 'application/json'},
        )
        data = response.json()
        result = data['result']

        conv_ids = [c['id'] for c in result['conversations']]
        self.assertIn(self.conv1.id, conv_ids)
        self.assertNotIn(self.conv2.id, conv_ids)
        self.assertEqual(result['total'], 1)

    def test_inbox_pagination(self):
        """Inbox với limit=1 + offset=0 → trả 1 conv đầu."""
        response = self.url_open(
            '/zalo/chatbot/api/inbox',
            data=_jsonrpc_call('/zalo/chatbot/api/inbox', {
                'chatbot_id': self.bot.id,
                'limit': 1,
                'offset': 0,
            }),
            headers={'Content-Type': 'application/json'},
        )
        data = response.json()
        result = data['result']

        self.assertEqual(len(result['conversations']), 1)
        self.assertEqual(result['total'], 2)  # Total vẫn là 2

    def test_inbox_unauthenticated_returns_error(self):
        """Không login → JSON-RPC error."""
        # Logout
        self.authenticate(None, None)
        response = self.url_open(
            '/zalo/chatbot/api/inbox',
            data=_jsonrpc_call('/zalo/chatbot/api/inbox', {
                'chatbot_id': self.bot.id,
            }),
            headers={'Content-Type': 'application/json'},
        )
        data = response.json()
        # Odoo JSON-RPC trả error khi auth fail
        self.assertIn('error', data)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotAPIMessages(HttpCase):
    """Cycle 21b: GET /zalo/chatbot/api/conversation/<id>/messages."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.admin_user = cls.env.ref('base.user_admin')

    def setUp(self):
        super().setUp()
        self.bot = self.env['zalo.chatbot'].create({
            'name': 'API Messages Test Bot',
            'type': 'personal',
            'bot_token': 'fake_token_msgs',
        })
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.bot.id,
            'user_id': self.admin_user.id,
            'role': 'admin',
        })
        self.conv = self.env['zalo.conversation'].create({
            'chatbot_id': self.bot.id,
            'external_user_id': 'u_msgs_001',
            'state': 'assigned',
            'assigned_agent_id': self.admin_user.id,
        })
        # Tạo 3 messages
        self.msg1 = self.env['zalo.message'].create({
            'conversation_id': self.conv.id,
            'direction': 'incoming',
            'message_type': 'text',
            'text_content': 'Hello 1',
            'state': 'sent',
        })
        self.msg2 = self.env['zalo.message'].create({
            'conversation_id': self.conv.id,
            'direction': 'outgoing',
            'message_type': 'text',
            'text_content': 'Reply 1',
            'state': 'sent',
        })
        self.msg3 = self.env['zalo.message'].create({
            'conversation_id': self.conv.id,
            'direction': 'incoming',
            'message_type': 'text',
            'text_content': 'Hello 2',
            'state': 'sent',
        })
        self.authenticate('admin', 'admin')

    def test_messages_returns_all_messages(self):
        """Trả về tất cả messages trong conversation."""
        response = self.url_open(
            f'/zalo/chatbot/api/conversation/{self.conv.id}/messages',
            data=_jsonrpc_call(
                f'/zalo/chatbot/api/conversation/{self.conv.id}/messages',
                {'limit': 50}
            ),
            headers={'Content-Type': 'application/json'},
        )
        data = response.json()
        result = data['result']

        self.assertIn('messages', result)
        msg_ids = [m['id'] for m in result['messages']]
        self.assertEqual(len(msg_ids), 3)
        self.assertIn(self.msg1.id, msg_ids)
        self.assertIn(self.msg2.id, msg_ids)
        self.assertIn(self.msg3.id, msg_ids)

    def test_messages_pagination_before_id(self):
        """Pagination với before_id → chỉ trả messages có id < before_id."""
        # Get msg2.id → should only return msg1 (older)
        response = self.url_open(
            f'/zalo/chatbot/api/conversation/{self.conv.id}/messages',
            data=_jsonrpc_call(
                f'/zalo/chatbot/api/conversation/{self.conv.id}/messages',
                {'limit': 50, 'before_id': self.msg2.id}
            ),
            headers={'Content-Type': 'application/json'},
        )
        data = response.json()
        result = data['result']

        msg_ids = [m['id'] for m in result['messages']]
        # Phải có msg1 (id < msg2), KHÔNG có msg2, msg3
        self.assertIn(self.msg1.id, msg_ids)
        self.assertNotIn(self.msg2.id, msg_ids)
        self.assertNotIn(self.msg3.id, msg_ids)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotAPIReply(HttpCase):
    """Cycle 21c: POST /zalo/chatbot/api/conversation/<id>/reply."""

    def setUp(self):
        super().setUp()
        self.bot = self.env['zalo.chatbot'].create({
            'name': 'API Reply Test Bot',
            'type': 'personal',
            'bot_token': 'fake_token_reply',
        })
        self.admin_user = self.env.ref('base.user_admin')
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.bot.id,
            'user_id': self.admin_user.id,
            'role': 'admin',
        })
        self.conv = self.env['zalo.conversation'].create({
            'chatbot_id': self.bot.id,
            'external_user_id': 'u_reply_001',
            'state': 'assigned',
            'assigned_agent_id': self.admin_user.id,
        })
        self.authenticate('admin', 'admin')

    def test_reply_creates_outgoing_message(self):
        """Reply với text → tạo zalo.message outgoing, state=sent."""
        # Mock Zalo API call
        with patch.object(
            self.bot.__class__, '_get_zalo_api_service'
        ) as mock_api_factory:
            mock_api = MagicMock()
            mock_api.send_message.return_value = _ok_response(None)
            mock_api_factory.return_value = mock_api

            response = self.url_open(
                f'/zalo/chatbot/api/conversation/{self.conv.id}/reply',
                data=_jsonrpc_call(
                    f'/zalo/chatbot/api/conversation/{self.conv.id}/reply',
                    {'text': 'Hello from API test'}
                ),
                headers={'Content-Type': 'application/json'},
            )

        data = response.json()
        result = data['result']

        # Verify response contains message info
        self.assertIn('id', result)
        self.assertEqual(result['state'], 'sent')

        # Verify message was created
        msg = self.env['zalo.message'].browse(result['id'])
        self.assertTrue(msg.exists())
        self.assertEqual(msg.text_content, 'Hello from API test')
        self.assertEqual(msg.direction, 'outgoing')
        self.assertEqual(msg.state, 'sent')

    def test_reply_requires_text_or_photo_or_sticker(self):
        """Reply không có text/photo/sticker → ValidationError.

        Note: Odoo 19 JSON-RPC trả 200 status với error trong body
        (không raise HTTPError như Odoo <16). Test check 'error' key.
        """
        response = self.url_open(
            f'/zalo/chatbot/api/conversation/{self.conv.id}/reply',
            data=_jsonrpc_call(
                f'/zalo/chatbot/api/conversation/{self.conv.id}/reply',
                {}  # Không có text/photo/sticker
            ),
            headers={'Content-Type': 'application/json'},
        )
        data = response.json()
        # Odoo 19 JSON-RPC: 200 status + error block
        self.assertIn('error', data)
        # Error message chứa thông tin về missing field
        error_msg = data['error'].get('data', {}).get('message', '')
        self.assertTrue(
            'text' in error_msg.lower() or 'photo' in error_msg.lower() or 'sticker' in error_msg.lower()
        )

    def test_reply_validates_text_length(self):
        """Reply với text > 2000 ký tự → ValidationError (trả error trong body)."""
        long_text = 'x' * 2001
        response = self.url_open(
            f'/zalo/chatbot/api/conversation/{self.conv.id}/reply',
            data=_jsonrpc_call(
                f'/zalo/chatbot/api/conversation/{self.conv.id}/reply',
                {'text': long_text}
            ),
            headers={'Content-Type': 'application/json'},
        )
        data = response.json()
        # Odoo 19 JSON-RPC: error trả về trong body với status 200
        self.assertIn('error', data)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotAPIAssign(HttpCase):
    """Cycle 21d: POST /zalo/chatbot/api/conversation/<id>/assign."""

    def setUp(self):
        super().setUp()
        self.bot = self.env['zalo.chatbot'].create({
            'name': 'API Assign Test Bot',
            'type': 'personal',
            'bot_token': 'fake_token_assign',
        })
        self.admin_user = self.env.ref('base.user_admin')
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.bot.id,
            'user_id': self.admin_user.id,
            'role': 'admin',
        })
        # Tạo target agent
        self.target_agent = self.env['res.users'].create({
            'name': 'Target Agent',
            'login': 'target_agent_api',
            # Odoo 17's HttpCase.authenticate checks the real password
            # (19 patches _check_credentials to accept any).
            'password': 'target_agent_api',
            'groups_id': [(4, self.env.ref('base.group_user').id)],
        })
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.bot.id,
            'user_id': self.target_agent.id,
            'role': 'agent',
        })
        self.conv = self.env['zalo.conversation'].create({
            'chatbot_id': self.bot.id,
            'external_user_id': 'u_assign_001',
            'state': 'open',
        })
        self.authenticate('admin', 'admin')

    def test_assign_sets_assigned_agent(self):
        """Assign → conv.assigned_agent_id = target_agent, state=assigned."""
        response = self.url_open(
            f'/zalo/chatbot/api/conversation/{self.conv.id}/assign',
            data=_jsonrpc_call(
                f'/zalo/chatbot/api/conversation/{self.conv.id}/assign',
                {'agent_id': self.target_agent.id}
            ),
            headers={'Content-Type': 'application/json'},
        )
        data = response.json()
        result = data['result']

        self.assertTrue(result.get('success'))

        # Verify state in DB
        self.conv.invalidate_recordset()
        self.assertEqual(self.conv.assigned_agent_id, self.target_agent)
        self.assertEqual(self.conv.state, 'assigned')

    def test_assign_requires_supervisor_role(self):
        """Agent (không phải supervisor) gọi assign → AccessDenied (error trong body)."""
        # Login as target_agent (chỉ có role='agent')
        self.authenticate('target_agent_api', 'target_agent_api')

        response = self.url_open(
            f'/zalo/chatbot/api/conversation/{self.conv.id}/assign',
            data=_jsonrpc_call(
                f'/zalo/chatbot/api/conversation/{self.conv.id}/assign',
                {'agent_id': self.target_agent.id}
            ),
            headers={'Content-Type': 'application/json'},
        )
        data = response.json()
        # Odoo 19 JSON-RPC: AccessDenied trả về error block
        self.assertIn('error', data)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestZaloChatbotAPIClose(HttpCase):
    """Cycle 21e: POST /zalo/chatbot/api/conversation/<id>/close."""

    def setUp(self):
        super().setUp()
        self.bot = self.env['zalo.chatbot'].create({
            'name': 'API Close Test Bot',
            'type': 'personal',
            'bot_token': 'fake_token_close',
        })
        self.admin_user = self.env.ref('base.user_admin')
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': self.bot.id,
            'user_id': self.admin_user.id,
            'role': 'admin',
        })
        self.conv = self.env['zalo.conversation'].create({
            'chatbot_id': self.bot.id,
            'external_user_id': 'u_close_001',
            'state': 'assigned',
            'assigned_agent_id': self.admin_user.id,
        })
        self.authenticate('admin', 'admin')

    def test_close_changes_state_to_closed(self):
        """Close → conv.state='closed', close_reason='resolved' (default)."""
        response = self.url_open(
            f'/zalo/chatbot/api/conversation/{self.conv.id}/close',
            data=_jsonrpc_call(
                f'/zalo/chatbot/api/conversation/{self.conv.id}/close',
                {}
            ),
            headers={'Content-Type': 'application/json'},
        )
        data = response.json()
        result = data['result']

        self.assertTrue(result.get('success'))

        self.conv.invalidate_recordset()
        self.assertEqual(self.conv.state, 'closed')
        self.assertEqual(self.conv.close_reason, 'resolved')

    def test_close_with_custom_reason(self):
        """Close với reason='spam' → close_reason='spam'."""
        response = self.url_open(
            f'/zalo/chatbot/api/conversation/{self.conv.id}/close',
            data=_jsonrpc_call(
                f'/zalo/chatbot/api/conversation/{self.conv.id}/close',
                {'reason': 'spam'}
            ),
            headers={'Content-Type': 'application/json'},
        )
        data = response.json()
        result = data['result']

        self.assertTrue(result.get('success'))

        self.conv.invalidate_recordset()
        self.assertEqual(self.conv.state, 'closed')
        self.assertEqual(self.conv.close_reason, 'spam')
