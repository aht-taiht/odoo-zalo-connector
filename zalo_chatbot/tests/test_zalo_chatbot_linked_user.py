# -*- coding: utf-8 -*-
"""Tests for zalo.conversation.linked_user_id (Cycle 45d §3.8).

C34: linked_user_id matches res.users.oauth_uid
C35: linked_user_id = False when no match
C36: linked_user_id displays in inbox kanban (badge "Odoo User")
C37: linked_user_id recomputes when external_user_id changes
"""
import defusedxml.ElementTree as DET

import unittest

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestLinkedUserId(TransactionCase):
    """linked_user_id matches res.users.oauth_uid (Zalo provider)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if 'auth.oauth.provider' not in cls.env:
            raise unittest.SkipTest("auth_oauth is not installed (optional for zalo_chatbot)")
        # Create Zalo OAuth provider
        cls.zalo_provider = cls.env['auth.oauth.provider'].sudo().create({
            'name': 'Zalo',
            'auth_endpoint': 'https://oauth.zaloapp.com/v4/permission',
            'validation_endpoint': 'https://graph.zalo.me/v2.0/me',
            'client_id': 'fake_client_id_test',
            'body': 'Login with Zalo',
        })

    def test_linked_user_id_matches_oauth_uid(self):
        """C34: Conv's external_user_id matches res.users.oauth_uid."""
        linked_user = self.env['res.users'].sudo().create({
            'name': 'Zalo User 001',
            'login': 'zalo_user_001_test',
            'oauth_uid': 'zalo_uid_001_test',
            'oauth_provider_id': self.zalo_provider.id,
        })
        chatbot = self.env['zalo.chatbot'].create({
            'name': 'Bot Linked Test',
            'type': 'personal',
            'bot_token': 't_linked',
        })
        conv = self.env['zalo.conversation'].create({
            'chatbot_id': chatbot.id,
            'external_user_id': 'zalo_uid_001_test',
        })
        self.assertEqual(conv.linked_user_id, linked_user)

    def test_linked_user_id_false_when_no_match(self):
        """C35: Conv without matching Odoo user → linked_user_id = False."""
        chatbot = self.env['zalo.chatbot'].create({
            'name': 'Bot NoMatch',
            'type': 'personal',
            'bot_token': 't_nomatch',
        })
        conv = self.env['zalo.conversation'].create({
            'chatbot_id': chatbot.id,
            'external_user_id': 'nonexistent_zalo_id_xyz',
        })
        self.assertFalse(conv.linked_user_id)

    def test_linked_user_id_updates_on_external_user_id_change(self):
        """C37: linked_user_id recomputes when external_user_id changes."""
        # Create 2 users with different oauth_uids
        user_a = self.env['res.users'].sudo().create({
            'name': 'Zalo User A',
            'login': 'zalo_user_a_test',
            'oauth_uid': 'zalo_uid_a_test',
            'oauth_provider_id': self.zalo_provider.id,
        })
        user_b = self.env['res.users'].sudo().create({
            'name': 'Zalo User B',
            'login': 'zalo_user_b_test',
            'oauth_uid': 'zalo_uid_b_test',
            'oauth_provider_id': self.zalo_provider.id,
        })
        chatbot = self.env['zalo.chatbot'].create({
            'name': 'Bot Recompute',
            'type': 'personal',
            'bot_token': 't_recompute',
        })
        # Create conv initially linked to user_a
        conv = self.env['zalo.conversation'].create({
            'chatbot_id': chatbot.id,
            'external_user_id': 'zalo_uid_a_test',
        })
        self.assertEqual(conv.linked_user_id, user_a)

        # Change external_user_id to user_b's oauth_uid
        conv.write({'external_user_id': 'zalo_uid_b_test'})
        self.assertEqual(
            conv.linked_user_id, user_b,
            "linked_user_id should recompute when external_user_id changes",
        )

        # Change to a non-matching ID
        conv.write({'external_user_id': 'no_such_user'})
        self.assertFalse(
            conv.linked_user_id,
            "linked_user_id should become False when no Odoo user matches",
        )


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestLinkedUserIdViewIndicator(TransactionCase):
    """C36: linked_user_id displays in inbox kanban + form views."""

    def test_kanban_view_includes_linked_user_badge(self):
        """C36: Kanban view has 'Odoo User' badge tied to linked_user_id."""
        view = self.env.ref('zalo_chatbot.view_zalo_conversation_kanban_inbox')
        self.assertTrue(view, "Kanban view must exist")
        arch = view.arch
        self.assertIn('linked_user_id', arch,
                      "Kanban view must reference linked_user_id field")
        self.assertIn('Odoo User', arch,
                      "Kanban view must show 'Odoo User' badge text")
        # Verify the XML structure has a badge t-if condition
        tree = DET.fromstring(arch)
        ns = {'t': 't'}  # not a real namespace, but defusedxml handles
        # Find all <t t-if> conditions that reference linked_user_id
        found = False
        for elem in tree.iter():
            t_if = elem.get('t-if', '')
            if 'linked_user_id' in t_if:
                found = True
                break
        self.assertTrue(
            found,
            "Kanban view must have t-if condition on linked_user_id for badge",
        )

    def test_form_view_includes_linked_user_link(self):
        """C36: Form view shows 'Odoo Account:' link when linked_user_id set."""
        view = self.env.ref('zalo_chatbot.view_zalo_conversation_form')
        self.assertTrue(view, "Form view must exist")
        arch = view.arch
        self.assertIn('linked_user_id', arch,
                      "Form view must reference linked_user_id field")
        self.assertIn('Odoo Account', arch,
                      "Form view must show 'Odoo Account' label")

    def test_list_view_includes_linked_user_column(self):
        """C36: List view has 'Odoo User' column for linked_user_id."""
        view = self.env.ref('zalo_chatbot.view_zalo_conversation_tree')
        self.assertTrue(view, "List view must exist")
        arch = view.arch
        self.assertIn('linked_user_id', arch,
                      "List view must reference linked_user_id field")
        self.assertIn('Odoo User', arch,
                      "List view must show 'Odoo User' column header")
