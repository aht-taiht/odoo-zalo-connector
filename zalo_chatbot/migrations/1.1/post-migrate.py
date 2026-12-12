# -*- coding: utf-8 -*-
"""Migration 1.1 post-migrate: backfill discuss.channel + mirror mail.message.

Chạy ở phase ``post`` (SAU khi Odoo đã tạo cột mới của bản 1.1), gồm 2 bước:

1. Tạo ``discuss.channel`` cho mỗi ``zalo.conversation`` chưa có
   (backfill ``_mail_channel_id``). Logic này trước đây nằm ở pre-migrate
   nhưng phải dời sang đây vì cột ``_mail_channel_id`` chưa tồn tại ở phase pre.
2. Mirror mỗi ``zalo.message`` chưa có mirror sang ``mail.message`` và link
   ngược lại qua ``zalo.message.mail_message_id``.

Idempotent: chạy lại an toàn (WHERE ... IS NULL ở cả 2 bước).

Note: Script dùng raw SQL để hoạt động trong phase migration trước khi ORM
load đầy đủ. Test code nên dùng env['mail.message'] để verify.
"""
import logging

_logger = logging.getLogger(__name__)


def _backfill_channels(cr):
    """Bước 1: tạo discuss.channel cho conversation chưa có _mail_channel_id.

    LƯU Ý: raw INSERT bypass mọi default từ ORM nên BUỘC phải set:
      * ``active = TRUE`` — nếu thiếu, Odoo 19 ``channels_as_member`` filter
        ``WHERE active=true`` sẽ exclude channel khỏi Discuss sidebar (channel
        có member admin nhưng KHÔNG hiện trong UI). Bug từng gây ra sự cố prod
        "đã nhận tin nhưng không thấy gì trong Discuss" (2026-06-08).
      * ``channel_member_ids`` — admin partner phải là member, nếu không
        message_post() vẫn chạy nhưng không ai nhận unread.
    """
    cr.execute("""
        SELECT id, external_user_id, external_user_name
        FROM zalo_conversation
        WHERE _mail_channel_id IS NULL
          AND active = TRUE
          AND external_user_id IS NOT NULL
    """)
    rows = cr.fetchall()
    if not rows:
        _logger.info("No conversations need channel backfill")
        return
    _logger.info("Backfilling discuss.channel for %d conversations", len(rows))

    # Resolve admin partner id once (base.partner_admin). Fallback uid=2 nếu xref miss.
    cr.execute("""
        SELECT res_id FROM ir_model_data
        WHERE module='base' AND name='partner_admin' AND model='res.partner'
        LIMIT 1
    """)
    row = cr.fetchone()
    if row:
        admin_partner_id = row[0]
    else:
        cr.execute("SELECT partner_id FROM res_users WHERE id=2 LIMIT 1")
        row = cr.fetchone()
        admin_partner_id = row[0] if row else None
    if not admin_partner_id:
        _logger.warning(
            "Cannot resolve admin partner_id for channel members — "
            "Zalo channels will be invisible to admin in Discuss"
        )

    for conv_id, ext_user_id, ext_user_name in rows:
        channel_name = ext_user_name or f"Zalo {ext_user_id}"
        cr.execute("""
            INSERT INTO discuss_channel (name, channel_type, uuid, active, create_date, write_date)
            VALUES (%s, 'group', md5(random()::text || clock_timestamp()::text), TRUE, NOW(), NOW())
            RETURNING id
        """, (channel_name,))
        channel_id = cr.fetchone()[0]
        cr.execute("""
            UPDATE zalo_conversation
            SET _mail_channel_id = %s
            WHERE id = %s
        """, (channel_id, conv_id))
        # Add admin as member với new_message_separator=1 (placeholder).
        # Sẽ được bump khi message_post() chạy lần đầu trên channel này.
        if admin_partner_id:
            cr.execute("""
                INSERT INTO discuss_channel_member
                    (channel_id, partner_id, new_message_separator, create_date, write_date)
                VALUES (%s, %s, 1, NOW(), NOW())
                ON CONFLICT DO NOTHING
            """, (channel_id, admin_partner_id))
    _logger.info("Backfilled %d channels (with admin member if resolvable)", len(rows))


def _fix_pre_existing_channels_active(cr):
    """Bonus fix: nếu chạy lần này trên DB đã upgrade trước đó (cùng bug),
    backfill `active = TRUE` cho các channel Zalo cũ đang có `active IS NULL`.
    Idempotent — không động đến channel đã active=true hoặc =false rõ ràng.
    """
    cr.execute("""
        UPDATE discuss_channel SET active = TRUE
        WHERE id IN (SELECT _mail_channel_id FROM zalo_conversation
                     WHERE _mail_channel_id IS NOT NULL)
          AND active IS NULL
    """)
    if cr.rowcount:
        _logger.info("Healed active=NULL on %d existing Zalo channels", cr.rowcount)


def migrate(cr, version):
    """Post-migration hook for zalo_chatbot 1.1.0."""
    if not version:
        return

    # Bước 1: backfill channels (trước đây ở pre-migrate)
    _backfill_channels(cr)

    # Bước 1a: heal active=NULL cho các channel Zalo đã backfill trong bản
    # trước (khi raw INSERT chưa kèm active=TRUE). Bug đã từng làm channel
    # invisible trong Discuss UI (xem docstring _backfill_channels).
    _fix_pre_existing_channels_active(cr)

    # Bước 1b: convert các channel Zalo cũ từ 'chat' → 'group'.
    # 'chat' bị giới hạn 2 member và kích hoạt OdooBot auto-reply; 'group' cho
    # phép thêm agent được assign và không bị OdooBot can thiệp.
    # Odoo 20: only chats carry member_indices (CHECK constraints both ways).
    cr.execute("""
        UPDATE discuss_channel
        SET channel_type = 'group', member_indices = NULL
        WHERE channel_type = 'chat'
          AND id IN (
              SELECT _mail_channel_id FROM zalo_conversation
              WHERE _mail_channel_id IS NOT NULL
          )
    """)
    _logger.info("Converted %d legacy Zalo channels chat→group", cr.rowcount)

    # Bước 2: mirror zalo.message → mail.message
    _logger.info(
        "Migration 1.1 post: Mirroring zalo.message → mail.message"
    )

    cr.execute("""
        SELECT zm.id, zm.conversation_id, zm.text_content, zm.photo_url,
               zm.photo_caption, zm.sticker_id, zm.message_type,
               zm.is_protected_content, zm.sent_at, zc.create_uid
        FROM zalo_message zm
        JOIN zalo_conversation zc ON zc.id = zm.conversation_id
        WHERE zm.mail_message_id IS NULL
          AND zc._mail_channel_id IS NOT NULL
        ORDER BY zm.sent_at ASC, zm.id ASC
    """)
    rows = cr.fetchall()
    if not rows:
        _logger.info("No messages need mirroring")
        return

    _logger.info("Mirroring %d messages to mail.message", len(rows))
    mirrored = 0
    skipped = 0

    for row in rows:
        (zm_id, conv_id, text_content, _photo_url, photo_caption,
         sticker_id, message_type, is_protected_content, sent_at, create_uid) = row

        # Build body HTML
        if is_protected_content:
            body = "<p><em>🔒 Nội dung được bảo vệ (NĐ13/2023)</em></p>"
        elif message_type == 'text' and text_content:
            escaped = (
                str(text_content)
                .replace('&', '&amp;')
                .replace('<', '&lt;')
                .replace('>', '&gt;')
            )
            body = f"<p>{escaped}</p>"
        elif message_type == 'photo':
            caption = photo_caption or ''
            body = f"<p><em>📷 Photo</em>{(': ' + caption) if caption else ''}</p>"
        elif message_type == 'sticker':
            body = f"<p><em>😊 Sticker ({sticker_id})</em></p>"
        else:
            body = f"<p><em>[{message_type}]</em></p>"

        # Use savepoint for isolation per row
        sp = f"sp_mig_{zm_id}"
        try:
            cr.execute(f"SAVEPOINT {sp}")
            cr.execute("""
                INSERT INTO mail_message (
                    model, res_id, message_type, body,
                    date, create_date, write_date, create_uid, write_uid
                ) VALUES (
                    'zalo.conversation', %s, 'comment', %s,
                    %s, NOW(), NOW(), %s, %s
                )
                RETURNING id
            """, (conv_id, body, sent_at, create_uid, create_uid))
            mail_msg_id = cr.fetchone()[0]
            cr.execute("""
                UPDATE zalo_message
                SET mail_message_id = %s
                WHERE id = %s
            """, (mail_msg_id, zm_id))
            cr.execute(f"RELEASE SAVEPOINT {sp}")
            mirrored += 1
        except Exception as e:
            cr.execute(f"ROLLBACK TO SAVEPOINT {sp}")
            _logger.warning("Failed mirror for zm %s: %s", zm_id, e)
            skipped += 1

    _logger.info("Mirrored %d, skipped %d", mirrored, skipped)
