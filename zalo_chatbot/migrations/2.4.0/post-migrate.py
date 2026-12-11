# -*- coding: utf-8 -*-
"""2.4.0: withdraw the public links made for pictures sent before.

Up to 2.3.x a picture went to Zalo as /web/image/<id>?access_token=<token>:
the token, stored in zalo.message.photo_url and on the attachment, opened the
file to anyone holding the link, for good. Pictures are uploaded now; the
tokens of the attachments those links name are cleared and the links kept
without them.
"""
import logging
import re

_logger = logging.getLogger(__name__)

TOKEN_LINK = re.compile(r'/web/image/(\d+)\?access_token=')


def migrate(cr, version):
    cr.execute("SELECT id, photo_url FROM zalo_message WHERE photo_url LIKE '%%/web/image/%%access_token=%%'")
    attachment_ids = set()
    for message_id, url in cr.fetchall():
        match = TOKEN_LINK.search(url)
        if not match:
            continue
        attachment_ids.add(int(match.group(1)))
        cr.execute("UPDATE zalo_message SET photo_url = %s WHERE id = %s", (url.split('?access_token=')[0], message_id))
    if attachment_ids:
        cr.execute("UPDATE ir_attachment SET access_token = NULL WHERE id = ANY(%s)", (sorted(attachment_ids),))
        _logger.info("zalo_chatbot: withdrew the public links of %s pictures sent to Zalo", len(attachment_ids))
