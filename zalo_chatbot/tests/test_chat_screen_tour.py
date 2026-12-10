# -*- coding: utf-8 -*-
"""The chat screen, in a browser."""
import base64

from odoo.tests import HttpCase, tagged

PNG_1PX = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==')


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestChatScreenTour(HttpCase):

    def test_stored_sticker_is_shown_once(self):
        bot = self.env['zalo.chatbot'].create({'name': 'Sticker bot', 'type': 'personal', 'bot_token': '555:STK'})
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': bot.id, 'user_id': self.env.ref('base.user_admin').id, 'role': 'supervisor'})
        conv = self.env['zalo.conversation'].create({'chatbot_id': bot.id, 'external_user_id': 'stk_cust'})
        stored = self.env['ir.attachment'].create({
            'name': 'zalo_sticker_1.png', 'raw': PNG_1PX, 'mimetype': 'image/png',
            'res_model': 'zalo.conversation', 'res_id': conv.id})
        self.env['zalo.message'].create({
            'conversation_id': conv.id, 'direction': 'incoming', 'message_type': 'sticker',
            'author_type': 'external', 'sticker_id': '81c8',
            'sticker_url': 'https://zalo-api.zadn.vn/api/emoticon/oasticker?eid=1&size=130',
            'attachment_ids': [(6, 0, stored.ids)]})

        self.start_tour(f'/odoo/action-zalo_chatbot.action_zalo_conversation/{conv.id}',
                        'zalo_sticker_shown_once_tour', login='admin')
