# -*- coding: utf-8 -*-
from . import models
from . import controllers
from . import services


def _post_init_hook(env):
    """Hook chạy SAU khi install module.

    1. Auto-add admin user vào zalo_chatbot.group_admin
       (để có thể test ngay sau install, không cần manually add qua Settings).
    2. Tạo 1 demo chatbot + 1 conversation nếu DB trống.
    """
    # 1. Add admin to zalo group
    admin_user = env.ref('base.user_admin', raise_if_not_found=False)
    group_admin = env.ref('zalo_chatbot.group_admin', raise_if_not_found=False)
    if admin_user and group_admin:
        if group_admin not in admin_user.all_group_ids:
            admin_user.write({'group_ids': [(4, group_admin.id)]})

    # 2. Create demo chatbot nếu DB trống (idempotent — skip nếu đã có)
    existing = env['zalo.chatbot'].search([], limit=1)
    if not existing:
        bot = env['zalo.chatbot'].create({
            'name': 'Demo CSKH Bot',
            'type': 'personal',
            'bot_token': 'DEMO_TOKEN_REPLACE_ME',
            'webhook_secret': 'demo-webhook-secret-12345678',
            'auto_assign_mode': 'load_balance',
            'welcome_message': 'Xin chào! Chúng tôi có thể giúp gì cho bạn?',
            'offline_message': 'Cảm ơn bạn đã liên hệ. Chúng tôi sẽ phản hồi trong giờ làm việc.',
            'working_hours_start': 8.0,
            'working_hours_end': 17.5,
        })
        # Add admin as agent member (idempotent)
        if admin_user and not env['zalo.chatbot.member'].search([
            ('chatbot_id', '=', bot.id),
            ('user_id', '=', admin_user.id),
        ]):
            env['zalo.chatbot.member'].create({
                'chatbot_id': bot.id,
                'user_id': admin_user.id,
                'role': 'admin',
            })
        # Demo conversation 1 (open, có 2 messages)
        conv1 = env['zalo.conversation'].create({
            'chatbot_id': bot.id,
            'external_user_id': 'demo_user_001',
            'external_user_name': 'Nguyễn Văn A (Demo)',
            'state': 'assigned',
            'assigned_agent_id': admin_user.id if admin_user else False,
            'last_message_preview': 'Cảm ơn bạn đã hỗ trợ!',
        })
        # Sample messages cho conv1
        env['zalo.message'].create({
            'conversation_id': conv1.id,
            'direction': 'incoming',
            'message_type': 'text',
            'text_content': 'Chào shop, cho mình hỏi về sản phẩm X',
            'author_type': 'external',
            'external_user_id': 'demo_user_001',
            'state': 'sent',
        })
        env['zalo.message'].create({
            'conversation_id': conv1.id,
            'direction': 'outgoing',
            'message_type': 'text',
            'text_content': 'Chào bạn! Sản phẩm X hiện có sẵn. Bạn muốn biết thêm thông tin gì?',
            'author_type': 'agent',
            'agent_id': admin_user.id if admin_user else False,
            'state': 'sent',
        })
        env['zalo.message'].create({
            'conversation_id': conv1.id,
            'direction': 'incoming',
            'message_type': 'text',
            'text_content': 'Cảm ơn bạn đã hỗ trợ!',
            'author_type': 'external',
            'external_user_id': 'demo_user_001',
            'state': 'sent',
        })
        # Demo conversation 2 (open, no messages)
        env['zalo.conversation'].create({
            'chatbot_id': bot.id,
            'external_user_id': 'demo_user_002',
            'external_user_name': 'Trần Thị B (Demo)',
            'state': 'open',
            'last_message_preview': '',
        })

    env.cr.commit()
    return True
