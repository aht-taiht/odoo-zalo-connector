# -*- coding: utf-8 -*-
"""What the chat screen gets from the server."""
from odoo.tests import tagged

from .test_security_hardening import _ZaloCase


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestChatScreenData(_ZaloCase):

    def test_customer_smileys_read_as_emoji_like_in_discuss(self):
        self.env['zalo.message'].create({
            'conversation_id': self.conv_a.id, 'direction': 'incoming', 'message_type': 'text',
            'text_content': ':d', 'author_type': 'external'})
        last = self.conv_a.with_user(self.agent).get_thread_messages()[-1]
        self.assertEqual(last['text_display'], '😄')
        self.assertEqual(last['text_content'], ':d')

    def test_attachments_carry_their_size(self):
        att = self.env['ir.attachment'].create({
            'name': 'bao-gia.pdf', 'raw': b'%PDF' + b'1' * 2044, 'mimetype': 'application/pdf',
            'res_model': 'zalo.conversation', 'res_id': self.conv_a.id})
        self.msg_a.sudo().attachment_ids = [(4, att.id)]
        first = self.conv_a.with_user(self.agent).get_thread_messages()[0]
        self.assertEqual(first['attachment_ids'][0]['file_size'], 2048)

    def test_header_gets_bot_state_and_agent(self):
        header = self.conv_a.with_user(self.agent).get_chat_header()
        self.assertEqual(header['bot_name'], 'Hardening A')
        self.assertEqual(header['state'], self.conv_a.state)
        self.assertTrue(header['state_label'])
        self.assertEqual(header['agent_name'], self.agent.name)
