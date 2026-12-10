# -*- coding: utf-8 -*-
"""2.1.1: photos stored before this version kept Zalo's ``image/jpg``.

Odoo's file viewer only shows ``image/jpeg`` as a picture, so Discuss listed
those photos as files. Only attachments of Zalo conversations are touched.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    cr.execute(
        """
        UPDATE ir_attachment
           SET mimetype = 'image/jpeg'
         WHERE mimetype = 'image/jpg'
           AND res_model = 'zalo.conversation'
        """
    )
    if cr.rowcount:
        _logger.info("zalo_chatbot: %s Zalo photos now image/jpeg", cr.rowcount)
