# -*- coding: utf-8 -*-
"""Deleting a message or a conversation must not delete someone else's data.

Deleting runs as superuser on the records a message or conversation links
to. Before, an agent could point those links anywhere (another channel,
another chatter message, a product picture) and a supervisor's delete then
removed what they pointed at.
"""
from odoo.exceptions import AccessError
from odoo.tests import tagged

from .test_security_hardening import _ZaloCase


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestDeleteOwnership(_ZaloCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.general = cls.env['discuss.channel'].create({'name': 'Kênh chung', 'channel_type': 'channel'})
        cls.foreign_post = cls.general.message_post(body='Thông báo quan trọng')
        cls.foreign_file = cls.env['ir.attachment'].create({
            'name': 'logo.png', 'raw': b'logo', 'res_model': 'res.partner', 'res_id': cls.env.user.partner_id.id})

    # --- the links can no longer be forged ---

    def test_agent_cannot_point_a_conversation_at_another_channel(self):
        with self.assertRaises(AccessError):
            self.conv_a.with_user(self.agent).write({'_mail_channel_id': self.general.id})

    def test_agent_cannot_point_a_message_at_another_post(self):
        with self.assertRaises(AccessError):
            self.msg_a.with_user(self.agent).write({'mail_message_id': self.foreign_post.id})

    def test_agent_cannot_attach_another_records_file(self):
        with self.assertRaises(AccessError):
            self.msg_a.with_user(self.agent).write({'attachment_ids': [(4, self.foreign_file.id)]})

    def test_agent_cannot_create_a_message_with_links(self):
        with self.assertRaises(AccessError):
            self.env['zalo.message'].with_user(self.agent).create({
                'conversation_id': self.conv_a.id, 'direction': 'outgoing', 'message_type': 'text',
                'text_content': 'x', 'author_type': 'agent', 'mail_message_id': self.foreign_post.id})

    # --- and links set before (or by a bug) only delete what is the conversation's own ---

    def test_message_delete_spares_files_of_other_records(self):
        self.msg_a.sudo().attachment_ids = [(4, self.foreign_file.id)]
        self.msg_a.with_user(self.supervisor).action_delete_from_odoo()
        self.assertTrue(self.foreign_file.exists())

    def test_message_delete_spares_posts_outside_its_channel(self):
        self.msg_a.sudo().mail_message_id = self.foreign_post.id
        self.msg_a.with_user(self.supervisor).action_delete_from_odoo()
        self.assertTrue(self.foreign_post.exists())

    def test_conversation_delete_spares_a_channel_it_does_not_own(self):
        self.conv_b.sudo()._mail_channel_id = self.general.id
        self.conv_b.sudo().unlink()
        self.assertTrue(self.general.exists())
        self.assertTrue(self.foreign_post.exists())

    def test_conversation_delete_spares_a_channel_shared_with_another_conversation(self):
        shared = self.conv_a._mail_channel_id
        self.conv_b.sudo()._mail_channel_id = shared.id
        self.conv_b.sudo().unlink()
        self.assertTrue(shared.exists())
