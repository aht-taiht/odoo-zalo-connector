# -*- coding: utf-8 -*-
"""ZaloBotPlatformService — wrap Zalo Bot API.

Cycle 15: TDD - implement minimum cho 9 API endpoints.

Spec: ZALO-BOT-API-REFERENCE.md
- Base URL: https://bot-api.zaloplatforms.com
- Auth: Bot Token trong URL path
- Method: POST với application/json body
"""

import logging
from typing import Dict, Optional

_logger = logging.getLogger(__name__)


class ZaloBotPlatformService:
    """Service gọi Zalo Bot Platform API.

    Pattern: instance method không có state, có thể inject vào chatbot model.

    Production usage:
        service = ZaloBotPlatformService(bot_token='xxx')
        result = service.send_message(chat_id='user_abc', text='Xin chào')

    Test usage (mock):
        fake = FakeZaloApi(...)
        with patch.object(chatbot, '_get_zalo_api_service', return_value=fake):
            chatbot.send_message(...)
    """

    BASE_URL = "https://bot-api.zaloplatforms.com"

    def __init__(self, bot_token: str, timeout: int = 30):
        if not bot_token:
            raise ValueError("bot_token is required")
        self.bot_token = bot_token
        self.timeout = timeout

    def _call(self, method: str, params: Optional[dict] = None, files: Optional[dict] = None) -> dict:
        """Gọi API endpoint.

        Returns:
            dict: {ok, result?, description?, error_code?}
        """
        url = f"{self.BASE_URL}/bot{self.bot_token}/{method}"

        # Lazy import để tránh hard dependency nếu requests chưa cài
        try:
            import requests
        except ImportError:
            raise RuntimeError(
                "Python 'requests' library chưa được cài. "
                "Cài: pip install requests"
            )

        try:
            if files:
                # Under Odoo's 120 s request limit, so a slow upload fails cleanly instead of being killed.
                response = requests.post(url, data=params or {}, files=files, timeout=max(self.timeout, 60))
            else:
                response = requests.post(url, json=params or {}, timeout=self.timeout)
            # Zalo explains a refusal (file too large, bad type...) in the
            # JSON body, whatever the HTTP status: keep its description.
            try:
                data = response.json()
            except ValueError:
                data = None
            if not isinstance(data, dict) or 'ok' not in data:
                response.raise_for_status()
                raise ValueError("unexpected response from Zalo")
            if not data.get('ok'):
                _logger.warning(
                    "Zalo Bot API error: method=%s code=%s desc=%s",
                    method, data.get('error_code'), data.get('description')
                )
            return data
        except Exception as e:
            # The token is part of the URL, and requests puts the URL in its
            # error messages: never let it reach logs or message records.
            error = str(e).replace(self.bot_token, '***')
            _logger.warning("Zalo Bot API request failed: method=%s error=%s", method, error)
            return {
                'ok': False,
                'error_code': 500,
                'description': f"Network error: {error}",
            }

    def get_me(self) -> dict:
        """Validate token + lấy thông tin bot."""
        return self._call('getMe')

    def send_message(self, chat_id: str, text: str) -> dict:
        """Gửi text message.

        Args:
            chat_id: Zalo user ID hoặc group ID
            text: 1-2000 ký tự

        Returns:
            {ok, result: {message_id, date}, error_code?, description?}
        """
        if not (1 <= len(text) <= 2000):
            return {
                'ok': False,
                'error_code': 400,
                'description': f'Text length {len(text)} not in 1-2000',
            }
        return self._call('sendMessage', {
            'chat_id': chat_id,
            'text': text,
        })

    def send_photo(self, chat_id: str, photo: str, caption: str = '') -> dict:
        """Gửi ảnh (URL) + caption optional.

        Param ``photo`` khớp đúng field của Zalo Bot API (``photo``) VÀ khớp
        keyword mà mọi call site truyền (``send_photo(photo=...)`` ở
        zalo_conversation.action_send_text/action_send_photo, controllers/api).
        """
        params = {'chat_id': chat_id, 'photo': photo}
        if caption:
            if not (1 <= len(caption) <= 2000):
                return {
                    'ok': False,
                    'error_code': 400,
                    'description': f'Caption length {len(caption)} not in 1-2000',
                }
            params['caption'] = caption
        return self._call('sendPhoto', params)

    def send_photo_file(self, chat_id: str, content: bytes, filename: str, mimetype: str,
                        caption: Optional[str] = None) -> dict:
        """Upload a picture (JPEG, PNG or WebP, up to 10 MB) with an optional caption.

        Uploading needs no public URL, which Zalo would only accept up to 2 MB.
        """
        data = {'chat_id': chat_id}
        if caption:
            if len(caption) > 2000:
                return {'ok': False, 'error_code': 400,
                        'description': f'Caption length {len(caption)} not in 1-2000'}
            data['caption'] = caption
        return self._call('sendPhoto', data, files={'photo': (filename, content, mimetype)})

    def send_file(self, chat_id: str, content: bytes, filename: str, mimetype: str,
                  caption: Optional[str] = None) -> dict:
        """Upload a document (up to 50 MB; Zalo's list of types) with an optional caption."""
        data = {'chat_id': chat_id, 'file_name': filename[:255]}
        if caption:
            if len(caption) > 2000:
                return {'ok': False, 'error_code': 400,
                        'description': f'Caption length {len(caption)} not in 1-2000'}
            data['caption'] = caption
        return self._call('sendFile', data, files={'file': (filename, content, mimetype)})

    def send_sticker(self, chat_id: str, sticker: str) -> dict:
        """Gửi sticker (ID từ stickers.zaloapp.com).

        Keyword ``sticker`` matches the Zalo field and the call site in
        ``zalo.conversation.action_send_sticker``.
        """
        return self._call('sendSticker', {
            'chat_id': chat_id,
            'sticker': sticker,
        })

    def send_chat_action(self, chat_id: str, action: str = 'typing') -> dict:
        """Hiển thị 'đang nhập...' cho user.

        Action: 'typing' (cho text), 'upload_photo' (sắp ra mắt).
        """
        return self._call('sendChatAction', {
            'chat_id': chat_id,
            'action': action,
        })

    def set_webhook(self, url: str, secret_token: str) -> dict:
        """Đăng ký webhook URL + secret token (8-256 ký tự)."""
        if not url.startswith('https://'):
            return {
                'ok': False,
                'error_code': 400,
                'description': 'Webhook URL must be HTTPS',
            }
        if not (8 <= len(secret_token) <= 256):
            return {
                'ok': False,
                'error_code': 400,
                'description': f'Secret token must be 8-256 chars (got {len(secret_token)})',
            }
        return self._call('setWebhook', {
            'url': url,
            'secret_token': secret_token,
        })

    def delete_webhook(self) -> dict:
        """Hủy đăng ký webhook."""
        return self._call('deleteWebhook')

    def get_webhook_info(self) -> dict:
        """Xem trạng thái webhook hiện tại."""
        return self._call('getWebhookInfo')

    def get_updates(self, timeout: int = 30) -> dict:
        """Long polling — chỉ dùng cho dev/test, KHÔNG dùng production."""
        return self._call('getUpdates', {'timeout': str(timeout)})
