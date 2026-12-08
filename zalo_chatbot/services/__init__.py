# -*- coding: utf-8 -*-
"""Services layer cho zalo_chatbot.

Cycle 15+ sẽ implement các service gọi Zalo API.

Pattern: dependency injection — chatbot model gọi qua
`_get_zalo_api_service()` method. Test có thể monkey-patch
method này để inject mock service.
"""

from . import zalo_bot_api
from . import zalo_chatbot_service
from . import error_handler
