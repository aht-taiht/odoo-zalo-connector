# -*- coding: utf-8 -*-
"""Deleting a message from Odoo.

Zalo's Bot API cannot delete or recall a message, so Odoo can only forget its
own copies. A customer's message lives in four places: the zalo.message, its
stored files, the copy posted in Discuss, and the webhook payload kept by the
queue job that processed it. Before, nothing deleted the last three, and
queue_job lets no group delete jobs.
"""
import json

from odoo.exceptions import AccessError
from odoo.tests import tagged

from .test_real_zalo_payloads import RealPayloadMixin
from .test_security_hardening import _ZaloCase


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestDeleteMessage(RealPayloadMixin, _ZaloCase):

    def _photo_with_job(self, message_id):
        """A stored photo, as a webhook delivers it, plus the job that carried it."""
        msg = self._photo(message_id)
        self.bot_a.with_delay(channel='zalo_chatbot.webhook').process_incoming({
            'event_name': 'message.image.received',
            'message': {'message_id': message_id, 'photo_url': msg.photo_url,
                        'from': {'id': 'real_cust'}},
        })
        return msg

    def _jobs_about(self, message_id):
        return self.env['queue.job'].sudo().search([('args', 'ilike', message_id)])

    def test_supervisor_deletes_the_message_and_every_copy(self):
        msg = self._photo_with_job('del_photo_0001')
        attachment, mirror = msg.attachment_ids, msg.mail_message_id
        self.assertTrue(attachment and mirror and self._jobs_about('del_photo_0001'))

        msg.with_user(self.supervisor).action_delete_from_odoo()

        self.assertFalse(msg.exists())
        self.assertFalse(attachment.exists())
        self.assertFalse(mirror.exists())
        self.assertFalse(self._jobs_about('del_photo_0001'))

    def test_jobs_of_other_messages_are_kept(self):
        msg = self._photo_with_job('del_photo_0002')
        self._photo_with_job('keep_photo_0003')
        msg.with_user(self.supervisor).action_delete_from_odoo()
        self.assertTrue(self._jobs_about('keep_photo_0003'))

    def test_agent_cannot_delete(self):
        msg = self._photo('del_photo_0004')
        with self.assertRaises(AccessError):
            msg.with_user(self.agent).action_delete_from_odoo()
        self.assertTrue(msg.exists())

    def test_deletion_is_audited_without_the_content(self):
        msg = self.env['zalo.message'].search([('id', '=', self.msg_a.id)])
        msg.with_user(self.supervisor).action_delete_from_odoo()
        audit = self.env['zalo.chatbot.audit'].search([
            ('action', '=', 'message_deleted'), ('conversation_id', '=', self.conv_a.id)])
        self.assertEqual(audit.actor_id, self.supervisor)
        self.assertNotIn('hello A', audit.details or '')
        self.assertEqual(json.loads(audit.details)['message_type'], 'text')

    def test_admin_delete_from_list_also_removes_copies(self):
        msg = self._photo_with_job('del_photo_0005')
        attachment, mirror = msg.attachment_ids, msg.mail_message_id
        msg.unlink()
        self.assertFalse(attachment.exists())
        self.assertFalse(mirror.exists())
        self.assertFalse(self._jobs_about('del_photo_0005'))

    def test_chat_screen_offers_delete_only_to_supervisors(self):
        sup_view = self.conv_a.with_user(self.supervisor).get_thread_messages()
        agent_view = self.conv_a.with_user(self.agent).get_thread_messages()
        self.assertTrue(all(m['can_delete'] for m in sup_view))
        self.assertFalse(any(m['can_delete'] for m in agent_view))

    def test_inbox_preview_forgets_the_deleted_text(self):
        Msg = self.env['zalo.message']
        Msg.create({'conversation_id': self.conv_a.id, 'direction': 'incoming', 'message_type': 'text',
                    'text_content': 'số tài khoản riêng', 'author_type': 'external'})
        last = Msg.search([('conversation_id', '=', self.conv_a.id)], order='id desc', limit=1)
        self.assertEqual(self.conv_a.last_message_preview, 'số tài khoản riêng')

        last.with_user(self.supervisor).action_delete_from_odoo()

        self.assertNotIn('số tài khoản', self.conv_a.last_message_preview or '')

    def test_deleting_a_conversation_deletes_every_copy(self):
        msg = self._photo_with_job('conv_del_0001')
        conv = msg.conversation_id
        channel = conv._mail_channel_id
        attachment, mirror = msg.attachment_ids, msg.mail_message_id
        self.assertTrue(channel and attachment and mirror and self._jobs_about('conv_del_0001'))

        conv.unlink()

        self.assertFalse(msg.exists())
        self.assertFalse(attachment.exists())
        self.assertFalse(mirror.exists())
        self.assertFalse(self._jobs_about('conv_del_0001'))
        self.assertFalse(channel.exists())
