# -*- coding: utf-8 -*-
"""Centralized error handler cho Zalo API errors (FRS §8).

Cycle 32: TDD.
Classify Zalo API errors → đưa ra user action phù hợp.

Spec: FRS §8.1
| Error | Category | Retryable | Action |
|-------|----------|-----------|--------|
| 400 | bad_request | False | "Lỗi cú pháp, báo admin" |
| 401 | unauthorized | False | Auto refresh (OA) / notify admin (Personal) |
| 403 | internal_error | True | Retry 1 lần |
| 404 | chat_not_found | False | mark conv 'unreachable' |
| 408 | timeout | True | Retry |
| 429 | rate_limit | True | "Vui lòng đợi", backoff 60s |
"""

import logging

_logger = logging.getLogger(__name__)


# Error classification table
_ERROR_MAP = {
    400: {
        'category': 'bad_request',
        'retryable': False,
        'action': None,
        'user_message': 'Lỗi cú pháp, vui lòng báo admin.',
    },
    401: {
        'category': 'unauthorized',
        'retryable': False,
        'action': 'refresh_token',
        'user_message': 'Token không hợp lệ, đang thử refresh...',
    },
    403: {
        'category': 'internal_error',
        'retryable': True,
        'action': 'retry',
        'user_message': 'Lỗi tạm thời, đang thử lại...',
    },
    404: {
        'category': 'chat_not_found',
        'retryable': False,
        'action': 'mark_unreachable',
        'user_message': 'Khách hàng không khả dụng (đã xóa app?).',
    },
    408: {
        'category': 'timeout',
        'retryable': True,
        'action': 'retry',
        'user_message': 'Timeout, đang thử lại...',
    },
    429: {
        'category': 'rate_limit',
        'retryable': True,
        'action': 'backoff',
        'backoff_seconds': 60,
        'user_message': 'Vui lòng đợi, hệ thống đang xử lý quá nhiều yêu cầu.',
    },
}


def classify_zalo_error(result):
    """Classify Zalo API error response.

    Args:
        result: dict từ Zalo API (có thể có key 'error_code', 'description')

    Returns:
        dict: {
            'category': str,         # 'bad_request' / 'unauthorized' / ...
            'retryable': bool,
            'action': str | None,    # 'refresh_token' / 'retry' / 'mark_unreachable' / 'backoff'
            'backoff_seconds': int,  # chỉ cho 'backoff' action
            'user_message': str,     # user-friendly text tiếng Việt
            'error_code': int,
            'raw_description': str,
        }
    """
    error_code = result.get('error_code', 0)
    description = result.get('description', '')

    if error_code in _ERROR_MAP:
        config = _ERROR_MAP[error_code].copy()
    else:
        config = {
            'category': 'unknown',
            'retryable': False,
            'action': None,
            'user_message': f'Lỗi không xác định: {description}',
        }

    config['error_code'] = error_code
    config['raw_description'] = description

    return config


def handle_zalo_api_error(message, result):
    """Apply error handling cho zalo.message + conversation.

    Cycle 32: TDD.
    Spec: FRS §8.1

    Side effects:
    - message.state = 'failed'
    - message.error_code + error_message set
    - Nếu 404: conversation.state = 'closed', close_reason = 'unreachable'
    - Audit log 'message_failed'
    """
    classification = classify_zalo_error(result)
    error_code = classification['error_code']
    user_message = classification['user_message']
    action = classification.get('action')

    # Update message
    message.write({
        'state': 'failed',
        'error_code': error_code,
        'error_message': f"{user_message} ({classification['raw_description']})",
    })

    # Audit log
    message.env['zalo.chatbot.audit'].sudo().create({
        'chatbot_id': message.conversation_id.chatbot_id.id,
        'conversation_id': message.conversation_id.id,
        'action': 'message_failed',
        'actor_id': message.env.user.id,
        'actor_type': 'system',
        'details': (
            f'{{"error_code": {error_code}, '
            f'"category": "{classification["category"]}", '
            f'"retryable": {str(classification["retryable"]).lower()}}}'
        ),
    })

    # Specific action: mark conv unreachable
    if action == 'mark_unreachable':
        conv = message.conversation_id
        from odoo import fields as _fields
        conv.sudo().write({
            'state': 'closed',
            'close_reason': 'unreachable',
            'closed_at': _fields.Datetime.now(),
            'closed_by': message.env.user.id,
        })
        _logger.warning(
            "Marked conversation %s as unreachable (404 from Zalo)",
            conv.id,
        )

    return classification
