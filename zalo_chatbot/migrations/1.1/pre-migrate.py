# -*- coding: utf-8 -*-
"""Migration 1.1: (no-op).

Lý do để trống:
    Field ``zalo.conversation._mail_channel_id`` (và ``zalo.message.mail_message_id``)
    là field MỚI của bản 1.1. Trong chu trình upgrade của Odoo 19
    (``modules/loading.py`` → ``load_module_graph``), pre-migrate chạy TRƯỚC
    bước ``init_models()`` → ``_auto_init()`` tạo cột mới. Do đó nếu truy vấn
    ``_mail_channel_id`` ở phase này sẽ ném ``psycopg2.errors.UndefinedColumn``.

    Toàn bộ logic backfill (tạo discuss.channel cho conversation cũ + mirror
    zalo.message → mail.message) đã được dời sang ``post-migrate.py`` — chạy SAU
    khi schema đã cập nhật nên các cột mới đã tồn tại.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """No-op. Xem docstring module — logic đã dời sang post-migrate."""
    if not version:
        return
    _logger.info(
        "Migration 1.1 pre: no-op (backfill đã dời sang post-migrate "
        "vì cột mới chưa tồn tại ở phase pre)"
    )
