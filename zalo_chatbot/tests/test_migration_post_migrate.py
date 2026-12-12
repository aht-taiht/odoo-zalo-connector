# -*- coding: utf-8 -*-
"""Tests for migrations/1.1/post-migrate.py (C26, C27).

Validates the post-migration script structure + behavior using a
lightweight approach: load the migration module via importlib, set up
test data via raw SQL (bypassing the ORM's savepoint isolation), and
verify the migration processes the data correctly.

Why raw SQL: TransactionCase wraps each test in a savepoint. The
post-migrate script's `cr.execute(SELECT...)` runs at the parent
transaction level, which does NOT see the test savepoint's uncommitted
data. Setting up data via raw `cr.execute` ensures it's visible to the
migration script.

C26: post-migrate creates mail.message for each zalo.message
C27: re-running post-migrate is safe (idempotent)
"""
import importlib.util
import os

from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger


def _load_post_migrate():
    """Load migrations/1.1/post-migrate.py via importlib (path has dots)."""
    test_dir = os.path.dirname(os.path.abspath(__file__))
    path = os.path.normpath(os.path.join(
        test_dir, '..', 'migrations', '1.1', 'post-migrate.py',
    ))
    assert os.path.exists(path), f"post-migrate.py not found at {path}"
    spec = importlib.util.spec_from_file_location('zalo_post_migrate', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.migrate


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestPostMigrateScript(TransactionCase):
    """C26/C27: post-migrate mirrors existing zalo.message → mail.message."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Migrate Test',
            'type': 'personal',
            'bot_token': 'token_mig',
        })

    def _setup_data_via_sql(self, ext_user_id, n_text=2):
        """Create conv + messages via raw SQL (visible to migration script).

        Returns (conv_id, [msg_ids]).
        """
        self.env.cr.execute("""
            INSERT INTO zalo_conversation (
                name, chatbot_id, external_user_id, external_user_name,
                state, create_uid, create_date, write_uid, write_date
            ) VALUES (
                %s, %s, %s, %s,
                'open', 1, NOW(), 1, NOW()
            )
            RETURNING id
        """, (f"User {ext_user_id}", self.chatbot.id, ext_user_id, f"User {ext_user_id}"))
        conv_id = self.env.cr.fetchone()[0]

        # Create channel manually (simulating pre-migrate.py). Odoo 20 requires
        # a chat to carry its member_indices (CHECK constraint); the legacy
        # channels had the admin as member.
        self.env.cr.execute("""
            INSERT INTO discuss_channel (
                name, channel_type, member_indices, create_date, write_date,
                create_uid, write_uid
            ) VALUES (
                %s, 'chat', %s, NOW(), NOW(), 1, 1
            )
            RETURNING id
        """, (f"Channel {ext_user_id}", f"p{self.env.ref('base.partner_admin').id}"))
        channel_id = self.env.cr.fetchone()[0]

        # Link conv to channel
        self.env.cr.execute("""
            UPDATE zalo_conversation
            SET _mail_channel_id = %s
            WHERE id = %s
        """, (channel_id, conv_id))

        # Create messages
        msg_ids = []
        for i in range(n_text):
            self.env.cr.execute("""
                INSERT INTO zalo_message (
                    conversation_id, direction, message_type, text_content,
                    author_type, external_user_id, state, sent_at,
                    create_uid, write_uid, create_date, write_date
                ) VALUES (
                    %s, 'incoming', 'text', %s,
                    'external', %s, 'pending', NOW(),
                    1, 1, NOW(), NOW()
                )
                RETURNING id
            """, (conv_id, f"Existing message {i+1}", ext_user_id))
            msg_ids.append(self.env.cr.fetchone()[0])
        return conv_id, msg_ids

    def test_post_migrate_mirrors_unmirrored_messages(self):
        """C26: post-migrate creates mail.message for each zalo.message without one."""
        conv_id, msg_ids = self._setup_data_via_sql('mig_user_001', n_text=3)
        self.assertEqual(len(msg_ids), 3)

        # Run the migration
        migrate = _load_post_migrate()
        with mute_logger('odoo.sql_db'):
            migrate(self.env.cr, version='1.1.0')

        # Verify by direct SQL query
        self.env.cr.execute("""
            SELECT id, mail_message_id
            FROM zalo_message
            WHERE conversation_id = %s
            ORDER BY id
        """, (conv_id,))
        rows = self.env.cr.fetchall()
        self.assertEqual(len(rows), 3, "Should have 3 test messages")
        for msg_id, mail_msg_id in rows:
            self.assertTrue(
                mail_msg_id,
                f"Message {msg_id} should have mail_message_id after migration",
            )
            self.env.cr.execute("""
                SELECT body FROM mail_message WHERE id = %s
            """, (mail_msg_id,))
            body = self.env.cr.fetchone()[0]
            self.assertIn('Existing message', body)

    def test_post_migrate_is_idempotent(self):
        """C27: re-running post-migrate doesn't create duplicate mail.message."""
        conv_id, _msg_ids = self._setup_data_via_sql('mig_user_002', n_text=2)

        migrate = _load_post_migrate()

        # First run
        with mute_logger('odoo.sql_db'):
            migrate(self.env.cr, version='1.1.0')
        self.env.cr.execute("""
            SELECT COUNT(*) FROM mail_message
            WHERE model = 'zalo.conversation' AND res_id = %s
        """, (conv_id,))
        first_count = self.env.cr.fetchone()[0]
        self.assertEqual(first_count, 2, "First run should create 2 mail.message")

        # Second run — should be a no-op
        with mute_logger('odoo.sql_db'):
            migrate(self.env.cr, version='1.1.0')
        self.env.cr.execute("""
            SELECT COUNT(*) FROM mail_message
            WHERE model = 'zalo.conversation' AND res_id = %s
        """, (conv_id,))
        second_count = self.env.cr.fetchone()[0]
        self.assertEqual(
            first_count, second_count,
            "Re-running post-migrate must not create duplicate mail.message",
        )

    def test_post_migrate_skips_conv_without_channel(self):
        """Post-migrate skips conversations without _mail_channel_id."""
        # Create conv without channel (raw SQL, no auto-create)
        self.env.cr.execute("""
            INSERT INTO zalo_conversation (
                name, chatbot_id, external_user_name,
                state, create_uid, create_date, write_uid, write_date
            ) VALUES (
                'No Channel Conv', %s, 'No Channel User',
                'open', 1, NOW(), 1, NOW()
            )
            RETURNING id
        """, (self.chatbot.id,))
        conv_id = self.env.cr.fetchone()[0]

        # Create a message in this channel-less conv
        self.env.cr.execute("""
            INSERT INTO zalo_message (
                conversation_id, direction, message_type, text_content,
                author_type, state, sent_at,
                create_uid, write_uid, create_date, write_date
            ) VALUES (
                %s, 'incoming', 'text', 'No-channel message',
                'external', 'pending', NOW(),
                1, 1, NOW(), NOW()
            )
            RETURNING id
        """, (conv_id,))
        msg_id = self.env.cr.fetchone()[0]

        migrate = _load_post_migrate()
        with mute_logger('odoo.sql_db'):
            migrate(self.env.cr, version='1.1.0')

        # Verify: this message should NOT be mirrored
        self.env.cr.execute("""
            SELECT mail_message_id FROM zalo_message WHERE id = %s
        """, (msg_id,))
        row = self.env.cr.fetchone()
        self.assertFalse(
            row[0],
            "Messages in convs without _mail_channel_id must be skipped",
        )
