# -*- coding: utf-8 -*-
"""2.0.0: disarm the demo bot that 1.x created on every install.

Its webhook secret is published with the source code, so anyone could post
fake customer messages to it. Clear that secret (the webhook then refuses
every request) and archive the bot if it still has the placeholder token.
A bot whose owner set a real secret is not touched.
"""
import logging

_logger = logging.getLogger(__name__)

KNOWN_DEMO_SECRET = 'demo-webhook-secret-12345678'
PLACEHOLDER_TOKEN = 'DEMO_TOKEN_REPLACE_ME'


def migrate(cr, version):
    cr.execute(
        """
        UPDATE zalo_chatbot
           SET webhook_secret = NULL,
               active = CASE WHEN bot_token = %s THEN FALSE ELSE active END
         WHERE webhook_secret = %s
     RETURNING id
        """,
        (PLACEHOLDER_TOKEN, KNOWN_DEMO_SECRET),
    )
    ids = [row[0] for row in cr.fetchall()]
    if ids:
        _logger.warning("zalo_chatbot: cleared the published demo webhook secret on bots %s", ids)
