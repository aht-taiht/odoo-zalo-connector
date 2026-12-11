# -*- coding: utf-8 -*-
{
    "name": "Zalo Chatbot Inbox",
    "version": "19.0.2.4.1",
    "category": "Productivity/Discuss",
    "summary": "Answer Zalo customers from Odoo: shared inbox with per-bot roles, auto-assignment, Discuss integration, audit log (Zalo Bot Platform)",
    "description": """
Connect a Zalo Bot Platform bot to Odoo and answer customers as a team:
webhook intake, shared inbox, per-bot roles, auto-assignment, Discuss
integration and an audit log. See static/description/index.html.
    """,
    "author": "RobertHoang",
    "maintainer": "RobertHoang",
    "website": "https://innovasol.tech",
    "support": "support@innovasol.tech",
    "live_test_url": "https://odoo19.innovasol.tech",
    "license": "LGPL-3",
    "images": ["static/description/banner.png"],
    "depends": [
        "base",
        "mail",
        "bus",
        "queue_job",
    ],
    "external_dependencies": {"python": ["requests", "qrcode"]},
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
        "web.assets_tests": [
            "zalo_chatbot/static/tests/tours/*.js",
        ],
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
        ],
    },
    "demo": ["demo/zalo_chatbot_demo.xml"],
    "post_init_hook": "_post_init_hook",
    "installable": True,
    "application": True,
    "auto_install": False,
}
