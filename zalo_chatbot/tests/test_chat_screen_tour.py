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

        self.start_tour(f'/web#action=zalo_chatbot.action_zalo_conversation&id={conv.id}&view_type=form',
                        'zalo_sticker_shown_once_tour', login='admin')

    def test_chat_screen_shows_who_when_and_what_failed(self):
        bot = self.env['zalo.chatbot'].create({'name': 'UI bot', 'type': 'personal', 'bot_token': '666:UI'})
        admin = self.env.ref('base.user_admin')
        self.env['zalo.chatbot.member'].create({'chatbot_id': bot.id, 'user_id': admin.id, 'role': 'supervisor'})
        conv = self.env['zalo.conversation'].create({
            'chatbot_id': bot.id, 'external_user_id': 'ui_cust', 'external_user_name': 'Khách UI'})
        Msg = self.env['zalo.message']
        Msg.create({'conversation_id': conv.id, 'direction': 'incoming', 'message_type': 'text',
                    'text_content': ':d', 'author_type': 'external'})
        pdf = self.env['ir.attachment'].create({
            'name': 'bao-gia.pdf', 'raw': b'%PDF' + b'1' * 3000, 'mimetype': 'application/pdf',
            'res_model': 'zalo.conversation', 'res_id': conv.id})
        Msg.create({'conversation_id': conv.id, 'direction': 'outgoing', 'message_type': 'file',
                    'file_name': 'bao-gia.pdf', 'author_type': 'agent', 'agent_id': admin.id,
                    'state': 'sent', 'attachment_ids': [(6, 0, pdf.ids)]})
        Msg.create({'conversation_id': conv.id, 'direction': 'outgoing', 'message_type': 'photo',
                    'author_type': 'agent', 'agent_id': admin.id, 'state': 'failed',
                    'error_message': 'Ảnh không hợp lệ'})
        conv.sudo().write({'state': 'open'})

        self.start_tour(f'/web#action=zalo_chatbot.action_zalo_conversation&id={conv.id}&view_type=form',
                        'zalo_chat_screen_tour', login='admin')

    def test_refused_upload_gives_the_paperclip_back(self):
        bot = self.env['zalo.chatbot'].create({'name': 'Upload bot', 'type': 'personal', 'bot_token': '888:U'})
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': bot.id, 'user_id': self.env.ref('base.user_admin').id, 'role': 'supervisor'})
        conv = self.env['zalo.conversation'].create({'chatbot_id': bot.id, 'external_user_id': 'up_cust'})
        self.start_tour(f'/web#action=zalo_chatbot.action_zalo_conversation&id={conv.id}&view_type=form',
                        'zalo_upload_refused_tour', login='admin')

    def test_back_from_the_chat_screen(self):
        bot = self.env['zalo.chatbot'].create({'name': 'Back bot', 'type': 'personal', 'bot_token': '999:B'})
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': bot.id, 'user_id': self.env.ref('base.user_admin').id, 'role': 'supervisor'})
        conv = self.env['zalo.conversation'].create({
            'chatbot_id': bot.id, 'external_user_id': 'back_cust', 'external_user_name': 'Khách quay lại'})
        self.start_tour(f'/web#action=zalo_chatbot.action_zalo_conversation&id={conv.id}&view_type=form',
                        'zalo_chat_screen_back_tour', login='admin')

    def test_chat_screen_survives_a_reload(self):
        bot = self.env['zalo.chatbot'].create({'name': 'Reload bot', 'type': 'personal', 'bot_token': '777:R'})
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': bot.id, 'user_id': self.env.ref('base.user_admin').id, 'role': 'supervisor'})
        conv = self.env['zalo.conversation'].create({
            'chatbot_id': bot.id, 'external_user_id': 'reload_cust', 'external_user_name': 'Khách tải lại'})
        self.start_tour(f'/web#action=zalo_chatbot.action_zalo_conversation&id={conv.id}&view_type=form',
                        'zalo_chat_screen_reload_tour', login='admin')

    def test_inbox_shows_cards_and_rows(self):
        bot = self.env['zalo.chatbot'].create({'name': 'Inbox bot', 'type': 'personal', 'bot_token': '444:I'})
        self.env['zalo.chatbot.member'].create({
            'chatbot_id': bot.id, 'user_id': self.env.ref('base.user_admin').id, 'role': 'supervisor'})
        conv = self.env['zalo.conversation'].create({
            'chatbot_id': bot.id, 'external_user_id': 'inbox_cust', 'external_user_name': 'Khách hộp thư',
            'customer_priority': 'vip'})
        self.env['zalo.message'].create({
            'conversation_id': conv.id, 'direction': 'incoming', 'message_type': 'text',
            'text_content': 'Cho mình hỏi giá', 'author_type': 'external'})
        self.start_tour('/web#action=zalo_chatbot.action_zalo_conversation_inbox', 'zalo_inbox_tour', login='admin')
