# -*- coding: utf-8 -*-
"""Bus notifications queued in the current transaction, for assertions."""
from odoo.addons.bus.tools.notifications import json_dump


def bus_values(env):
    """The ``bus.bus`` rows queued so far, as the precommit hook writes them.

    Odoo 20 queues ``(channel, type, payload)`` tuples and serializes them into
    rows (``channel``, ``message``) only at commit; Odoo 19 queued the rows.
    """
    return [
        {'channel': json_dump(channel), 'message': json_dump({'type': type_, 'payload': payload})}
        for channel, type_, payload in env.cr.precommit.data.get('bus.bus.values', [])
    ]
