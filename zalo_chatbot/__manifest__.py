# -*- coding: utf-8 -*-
{
    "name": "Zalo Chatbot Management",
    "version": "19.0.1.1.1",
    "category": "Live Chat / Customer Service",
    "summary": "Quản lý chatbot Zalo với inbox CSKH đa người dùng, phân quyền, assignment realtime",
    "description": """
Module quản lý chatbot Zalo cho Odoo 19.

Tính năng chính (v1.1):
- CRUD nhiều Zalo chatbot (Personal Bot + Zalo OA)
- Phân quyền theo user/group (Admin/Supervisor/Agent/Readonly)
- Inbox realtime: kanban Open/Assigned/Closed
- Conversation thread view
- Auto-assign: round_robin / load_balance / first_available
- Audit log mọi action

Xem spec tại zalo_connector/spec/FRS-ZALO-CHATBOT-MANAGEMENT.md
và gap analysis tại zalo_connector/spec/EVAL-ZALO-API-VS-FRS.md.
    """,
    "author": "TT99 Developer",
    "website": "https://example.com",
    "license": "OPL-1",
    "depends": [
        "base",
        "mail",
        "bus",
        "queue_job",
    ],
    "external_dependencies": {
        # TODO: Thêm "requests", "cryptography" khi service layer implement (Cycle 12+)
        # Hiện tại chỉ test models, không cần HTTP client.
    },
    "data": [
        "security/zalo_chatbot_security.xml",
        "security/ir.model.access.csv",
        "data/zalo_chatbot_cron.xml",
        "views/zalo_chatbot_views.xml",
        "views/zalo_chatbot_action_views.xml",
        "views/zalo_conversation_views.xml",
        "views/zalo_message_views.xml",
        "views/zalo_audit_views.xml",
        "views/menu.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "zalo_chatbot/static/src/scss/zalo_chatbot_mobile.scss",
            # Leaf components (no deps) must come before parent components
            "zalo_chatbot/static/src/views/chat_thread/attachment_list.js",
            "zalo_chatbot/static/src/views/chat_thread/attachment_list.xml",
            "zalo_chatbot/static/src/views/chat_thread/message_list.js",
            "zalo_chatbot/static/src/views/chat_thread/message_list.xml",
            "zalo_chatbot/static/src/views/chat_thread/composer.js",
            "zalo_chatbot/static/src/views/chat_thread/composer.xml",
            # Parent components depend on the above
            "zalo_chatbot/static/src/views/chat_thread/chat_thread.js",
            "zalo_chatbot/static/src/views/chat_thread/chat_thread.xml",
            "zalo_chatbot/static/src/views/chat_thread_page/chat_thread_page.js",
            "zalo_chatbot/static/src/views/chat_thread_page/chat_thread_page.xml",
            "zalo_chatbot/static/src/views/inbox_kanban/inbox_kanban.js",
            "zalo_chatbot/static/src/views/inbox_kanban/inbox_kanban.xml",
        ],
    },
    "demo": [],
    "post_init_hook": "_post_init_hook",
    "installable": True,
    "application": True,
    "auto_install": False,
}
