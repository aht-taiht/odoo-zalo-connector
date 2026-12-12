# -*- coding: utf-8 -*-
"""Migration 1.1.1 post-migrate: làm các discuss.channel Zalo hiện được trong Discuss.

Bối cảnh: ở bản 1.1.0, channel cho conversation cũ được backfill bằng raw SQL
(``migrations/1.1/post-migrate.py``) KHÔNG gán member nào, và tạo với
``channel_type='chat'``. Hệ quả:

  - Channel không có member → KHÔNG hiện trong Discuss sidebar của bất kỳ ai
    (kể cả admin), dù message đã nằm đúng trên channel.
  - ``chat`` bị giới hạn 2 member + kích hoạt OdooBot auto-reply.

Migration này (idempotent) sửa toàn bộ channel Zalo HIỆN CÓ:
  1. Convert ``chat`` → ``group`` (cho phép nhiều member, tắt OdooBot).
  2. Gán ``base.partner_admin`` làm member cho mọi channel Zalo đang rỗng member
     → admin thấy lại tất cả hội thoại trong Discuss. Agent được thêm tự động
     khi ``action_assign`` (code runtime bản 1.1+).

Lưu ý: bump manifest lên 19.0.1.1.1 để migration này chạy khi upgrade từ 1.1.0.
"""
import logging

from odoo import api, SUPERUSER_ID

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return

    # 1. chat → group cho các channel Zalo (raw SQL — đổi channel_type)
    cr.execute("""
        UPDATE discuss_channel
        SET channel_type = 'group', member_indices = NULL
        WHERE channel_type = 'chat'
          AND id IN (
              SELECT _mail_channel_id FROM zalo_conversation
              WHERE _mail_channel_id IS NOT NULL
          )
    """)
    _logger.info("1.1.1: converted %d Zalo channels chat→group", cr.rowcount)

    # 1b. Backfill cột ``uuid`` còn thiếu. Channel do migration 1.1 tạo bằng
    #     raw SQL KHÔNG set ``uuid`` (default ORM ``_generate_random_token``
    #     bị bỏ qua) → uuid = NULL. Khi _add_members kích hoạt tính avatar,
    #     ``get_hsl_from_seed(self.uuid)`` gọi ``False.encode()`` → crash
    #     ``AttributeError: 'bool' object has no attribute 'encode'``.
    #     md5(random()||clock_timestamp()) cho token 32 ký tự (fits size=50),
    #     không phụ thuộc extension nào.
    cr.execute("""
        UPDATE discuss_channel
        SET uuid = md5(random()::text || clock_timestamp()::text)
        WHERE uuid IS NULL
          AND id IN (
              SELECT _mail_channel_id FROM zalo_conversation
              WHERE _mail_channel_id IS NOT NULL
          )
    """)
    _logger.info("1.1.1: backfilled uuid for %d Zalo channels", cr.rowcount)

    # 2. Gán admin làm member cho channel Zalo rỗng member (ORM để đảm bảo
    #    đúng invariant của discuss.channel.member).
    cr.execute("""
        SELECT DISTINCT _mail_channel_id FROM zalo_conversation
        WHERE _mail_channel_id IS NOT NULL
    """)
    channel_ids = [r[0] for r in cr.fetchall()]
    if not channel_ids:
        _logger.info("1.1.1: no Zalo channels to backfill members")
        return

    env = api.Environment(cr, SUPERUSER_ID, {})
    admin_partner = env.ref('base.partner_admin')
    channels = env['discuss.channel'].browse(channel_ids).exists()
    added = 0
    for ch in channels:
        if not ch.channel_member_ids:
            ch._add_members(  # Odoo 20: add_members(partner_ids=...) is gone
                partners=admin_partner,
                post_joined_message=False,
            )
            added += 1
    _logger.info(
        "1.1.1: added admin member to %d memberless Zalo channels", added,
    )
