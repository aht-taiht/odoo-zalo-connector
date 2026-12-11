# -*- coding: utf-8 -*-
from . import models
from . import controllers
from . import services


def _post_init_hook(env):
    """Give the main administrator the Zalo Chatbot Admin role.

    Demo bots and conversations live in ``demo/zalo_chatbot_demo.xml`` and are
    only loaded on databases with demo data: a real install must not get a bot
    whose webhook secret is published with the source code.
    """
    admin_user = env.ref('base.user_admin', raise_if_not_found=False)
    group_admin = env.ref('zalo_chatbot.group_admin', raise_if_not_found=False)
    if admin_user and group_admin and group_admin not in admin_user.groups_id:
        admin_user.write({'groups_id': [(4, group_admin.id)]})
