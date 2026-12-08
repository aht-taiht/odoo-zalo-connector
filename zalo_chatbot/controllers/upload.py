# -*- coding: utf-8 -*-
"""File upload endpoint for Zalo Chatbot composer (Cycle 45d).

Spec: FRS §3.7 (composer upload)
- POST /zalo/chatbot/upload
- multipart/form-data with `conversation_id` + `file` field
- Validates size (10MB max, Zalo Bot Platform limit) + mimetype
- Creates ir.attachment linked to zalo.conversation
- Returns JSON with attachment id + url
"""
import base64
import json
import logging

from odoo import http
from odoo.exceptions import AccessDenied, AccessError
from odoo.http import request

_logger = logging.getLogger(__name__)

# 10 MB max (Zalo Bot Platform limit)
MAX_FILE_SIZE = 10 * 1024 * 1024
ALLOWED_TYPES = {
    'image/jpeg',
    'image/png',
    'image/gif',
    'image/webp',
    'application/pdf',
    'application/msword',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/vnd.ms-excel',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
}


class ZaloChatbotUploadController(http.Controller):
    """Upload files for Zalo chatbot composer."""

    @http.route(
        '/zalo/chatbot/upload',
        type='http',
        auth='user',
        methods=['POST'],
    )
    def upload(self, **kw):
        """Upload file → ir.attachment linked to zalo.conversation."""
        # 1. Validate conversation_id
        conv_id_str = kw.get('conversation_id')
        if not conv_id_str:
            return self._error(400, 'missing_conversation_id')
        try:
            conv_id = int(conv_id_str)
        except (TypeError, ValueError):
            return self._error(400, 'invalid_conversation_id')

        conv = request.env['zalo.conversation'].browse(conv_id)
        if not conv.exists():
            return self._error(404, 'conversation_not_found')
        # Same rule as replying: only people who may write in this conversation.
        try:
            conv._check_user_access('write')
        except (AccessDenied, AccessError):
            return self._error(403, 'forbidden')

        # 2. Get file (multipart uploads live in request.httprequest.files)
        file = request.httprequest.files.get('file')
        if not file:
            return self._error(400, 'no_file')

        file_data = file.read()

        # 3. Validate size
        if len(file_data) > MAX_FILE_SIZE:
            return self._error(
                413, 'file_too_large', max_bytes=MAX_FILE_SIZE,
            )

        # 4. Validate mimetype
        mimetype = file.content_type or 'application/octet-stream'
        if mimetype not in ALLOWED_TYPES:
            return self._error(415, 'type_not_allowed', mimetype=mimetype)

        # 5. Create ir.attachment
        attachment = request.env['ir.attachment'].sudo().create({
            'name': file.filename,
            'datas': base64.b64encode(file_data).decode(),
            'mimetype': mimetype,
            'res_model': 'zalo.conversation',
            'res_id': conv_id,
        })

        return request.make_response(
            json.dumps({
                'id': attachment.id,
                'name': attachment.name,
                'mimetype': mimetype,
                'url': f'/web/content/{attachment.id}',
            }),
            status=200,
            headers=[('Content-Type', 'application/json')],
        )

    @staticmethod
    def _error(status_code, error_code, **kwargs):
        body = {'error': error_code}
        body.update(kwargs)
        return request.make_response(
            json.dumps(body),
            status=status_code,
            headers=[('Content-Type', 'application/json')],
        )
