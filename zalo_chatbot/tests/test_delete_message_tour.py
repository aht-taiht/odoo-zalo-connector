# -*- coding: utf-8 -*-
"""The delete button of the chat screen, clicked in a browser."""
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestDeleteMessageTour(HttpCase):

    def test_supervisor_deletes_a_message_from_the_chat_screen(self):
        bot = self.env['zalo.chatbot'].create({'name': 'Tour bot', 'type': 'personal', 'bot_token': '333:TOUR'})
        admin = self.env.ref('base.user_admin')
        self.env['zalo.chatbot.member'].create({'chatbot_id': bot.id, 'user_id': admin.id, 'role': 'supervisor'})
        conv = self.env['zalo.conversation'].create({'chatbot_id': bot.id, 'external_user_id': 'tour_cust'})
        Msg = self.env['zalo.message']
        for text in ('tin giữ lại', 'tin cần xoá'):
            Msg.create({'conversation_id': conv.id, 'direction': 'incoming', 'message_type': 'text',
                        'text_content': text, 'author_type': 'external'})

        self.start_tour(f'/web#action=zalo_chatbot.action_zalo_conversation&id={conv.id}&view_type=form',
                        'zalo_delete_message_tour', login='admin')

        self.assertEqual(Msg.search([('conversation_id', '=', conv.id)]).mapped('text_content'), ['tin giữ lại'])
