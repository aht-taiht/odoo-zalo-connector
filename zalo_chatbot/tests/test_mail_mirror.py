# -*- coding: utf-8 -*-
"""Tests for mail.message mirror to zalo.message (Cycle 45+).

Task 1: Auto-create discuss.channel for new zalo.conversation.
Task 4: Outbound action_send_text mirrors to mail.message.
"""
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestMailChannelAutoCreate(TransactionCase):
    """C1: Auto-create discuss.channel when zalo.conversation is created.

    Trong Odoo 19, model tương đương ``mail.channel`` của Odoo 18 đã được
    đổi tên thành ``discuss.channel`` (xem
    ``odoo/addons/mail/models/discuss/discuss_channel.py``).
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Channel Test',
            'type': 'personal',
            'bot_token': 'token_ch',
        })

    def _get_mail_channel_field(self):
        """Trả về Many2one field name cho channel, dù mail.channel (Odoo<=18)
        hay discuss.channel (Odoo 19)."""
        Model = self.env['zalo.conversation']
        if 'mail_channel_id' in Model._fields:
            return 'mail_channel_id'
        if '_mail_channel_id' in Model._fields:
            return '_mail_channel_id'
        if 'discuss_channel_id' in Model._fields:
            return 'discuss_channel_id'
        return None

    def _get_channel_model(self):
        """Trả về model recordset cho channel (mail.channel hoặc discuss.channel)."""
        if 'mail.channel' in self.env:
            return self.env['mail.channel']
        return self.env['discuss.channel']

    def test_create_conv_creates_channel(self):
        """Creating zalo.conversation auto-creates a 1-1 channel.

        Kiểm tra: sau khi ``zalo.conversation.create()`` xong, field
        ``_mail_channel_id`` (hoặc tên tương đương) phải được set và
        channel phải tồn tại với ``channel_type='group'``.
        """
        field_name = self._get_mail_channel_field()
        self.assertTrue(
            field_name,
            "zalo.conversation phải có field M2O tới channel (mail.channel "
            "hoặc discuss.channel).",
        )

        conv = self.env['zalo.conversation'].create({
            'chatbot_id': self.chatbot.id,
            'external_user_id': 'user_ch_001',
            'external_user_name': 'Channel User',
        })

        channel = getattr(conv, field_name)
        self.assertTrue(
            channel,
            "Channel phải được auto-create khi tạo conversation.",
        )
        self.assertEqual(channel.channel_type, 'group')
        # Tên channel nên dùng tên user Zalo
        self.assertEqual(channel.name, 'Channel User')

    def test_create_conv_channel_has_admin_member(self):
        """Channel auto-created phải có admin user làm member (1-1)."""
        field_name = self._get_mail_channel_field()
        if not field_name:
            self.skipTest("Field channel chưa được thêm vào zalo.conversation.")

        conv = self.env['zalo.conversation'].create({
            'chatbot_id': self.chatbot.id,
            'external_user_id': 'user_ch_002',
            'external_user_name': 'User Two',
        })

        channel = getattr(conv, field_name)
        # Member của channel phải chứa admin (superuser)
        admin_partner = self.env.ref('base.partner_admin')
        # Channel dùng channel_member_ids (One2many discuss.channel.member)
        member_partners = channel.channel_member_ids.mapped('partner_id')
        self.assertIn(
            admin_partner, member_partners,
            "Channel phải có admin partner làm member.",
        )

    def test_create_conv_without_external_user_id_skips_channel(self):
        """Nếu không có external_user_id thì KHÔNG tạo channel.

        Spec FRS §2.4: ``create()`` skip auto-create discuss.channel khi
        ``external_user_id`` rỗng. Branch này dùng cho conv placeholder
        (tạo trước khi nhận webhook) — channel sẽ được tạo ở task sau
        khi webhook tới và update ``external_user_id``.
        """
        field_name = self._get_mail_channel_field()
        if not field_name:
            self.skipTest("Field channel chưa được thêm vào zalo.conversation.")

        ChannelModel = self._get_channel_model()
        channel_count_before = ChannelModel.search_count([])

        # Conv KHÔNG có external_user_id — branch skip channel phải chạy
        conv = self.env['zalo.conversation'].create({
            'chatbot_id': self.chatbot.id,
            # external_user_id bị bỏ qua cố ý
        })

        # Channel KHÔNG được tạo
        self.assertFalse(
            getattr(conv, field_name),
            "Conv không có external_user_id phải skip auto-create channel "
            "(branch 'if not conv.external_user_id: continue').",
        )
        # Sanity: tổng số channel không đổi
        self.assertEqual(
            ChannelModel.search_count([]), channel_count_before,
            "Không được tạo thêm discuss.channel nào khi skip.",
        )


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestInboundCreatesMailMessage(TransactionCase):
    """C5: Inbound webhook creates mail.message + zalo.message mirror.

    Task 2 (Cycle 45d): Sau Task 1 đã auto-create discuss.channel, giờ
    inbound webhook phải mirror từng zalo.message sang mail.message
    thông qua ``discuss.channel.message_post()``.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Inbound Test',
            'type': 'personal',
            'bot_token': 'token_ib',
        })

    def test_inbound_creates_mail_message(self):
        """process_incoming creates BOTH zalo.message AND mail.message."""
        # Use real-Zalo format (INNER, no wrapper — see C53 fix)
        payload = {
            'event_name': 'message.text.received',
            'message': {
                'from': {'id': 'user_ib_001', 'display_name': 'Inbound User', 'is_bot': False},
                'chat': {'id': 'user_ib_001', 'chat_type': 'PRIVATE'},
                'message_id': 'msg_ib_001',
                'date': 1750316131602,
                'text': 'Hello inbound',
            }
        }
        conv = self.chatbot.process_incoming(payload)
        # mail.message created ON THE CHANNEL (model='discuss.channel'):
        # mirror dùng channel.message_post() và KHÔNG re-target về
        # zalo.conversation (re-target sẽ ẩn message khỏi Discuss UI).
        channel = conv._mail_channel_id
        mail_msgs = self.env['mail.message'].search([
            ('res_id', '=', channel.id),
            ('model', '=', 'discuss.channel'),
            ('message_type', '=', 'comment'),
        ])
        self.assertEqual(len(mail_msgs), 1)
        self.assertIn('Hello inbound', mail_msgs.body)
        # zalo.message mirror created
        zalo_msgs = self.env['zalo.message'].search([
            ('conversation_id', '=', conv.id),
        ])
        self.assertEqual(len(zalo_msgs), 1)
        # Both reference same text
        self.assertEqual(zalo_msgs.text_content, 'Hello inbound')
        # mail_message_id field set
        self.assertEqual(zalo_msgs.mail_message_id.id, mail_msgs[0].id)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestOutboundCreatesMailMessage(TransactionCase):
    """C6: action_send_text creates mail.message mirror.

    Task 4 (Cycle 45d): Sau Task 2 đã mirror inbound → mail.message, giờ
    outbound ``action_send_text`` cũng phải mirror mỗi outgoing text
    message sang ``mail.message`` thông qua ``discuss.channel.message_post()``.
    Mục tiêu: agent reply hiện được trong Discuss UI như 1 message bình
    thường, với subtype ``mail.mt_note`` để tránh gửi email cho khách.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Outbound Test',
            'type': 'personal',
            'bot_token': 'token_ob',
        })
        # Grant admin (default test user) agent access to this chatbot
        # so _check_user_access('write') passes.
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.env.user.id,
            'role': 'agent',
        })
        # Create a conv that's already in 'open' state with the bot
        cls.conv = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_ob_001',
            'external_user_name': 'Outbound User',
            'state': 'open',
            'assigned_agent_id': cls.env.user.id,
        })

    def test_outbound_creates_mail_message(self):
        """action_send_text creates BOTH zalo.message AND mail.message."""
        from unittest.mock import patch, MagicMock
        mock_api = MagicMock()
        mock_api.send_message.return_value = {'ok': True, 'message_id': 'zalo_ob_001'}
        with patch.object(
            self.chatbot.__class__, '_get_zalo_api_service',
            return_value=mock_api,
        ):
            self.conv.with_user(self.env.user).action_send_text('Reply to user')

        # mail.message created ON THE CHANNEL (model='discuss.channel')
        channel = self.conv._mail_channel_id
        mail_msgs = self.env['mail.message'].search([
            ('model', '=', 'discuss.channel'),
            ('res_id', '=', channel.id),
            ('message_type', '=', 'comment'),
        ])
        self.assertEqual(len(mail_msgs), 1)
        self.assertIn('Reply to user', mail_msgs.body)

        # zalo.message created
        zalo_msgs = self.env['zalo.message'].search([
            ('conversation_id', '=', self.conv.id),
            ('direction', '=', 'outgoing'),
        ])
        self.assertEqual(len(zalo_msgs), 1)
        self.assertEqual(zalo_msgs.text_content, 'Reply to user')

        # mail_message_id linked
        self.assertTrue(zalo_msgs.mail_message_id, "mail_message_id should be set")
        self.assertEqual(zalo_msgs.mail_message_id.id, mail_msgs[0].id)

    def test_send_photo_signature_accepts_photo_kwarg(self):
        """Defect B: call sites gọi ``send_photo(photo=...)`` — signature THẬT
        của ``ZaloBotPlatformService.send_photo`` phải nhận đúng kwarg ``photo``.

        Bug: signature dùng param ``photo_url`` trong khi mọi call site
        (action_send_text:485, action_send_photo:666, controllers/api.py) lại
        truyền ``photo=``. Unit test trước đây mock api service nên Mock nuốt
        mọi kwarg → mismatch không bị phát hiện. Test này gọi service THẬT
        (chỉ mock ``_call`` để khỏi HTTP) nên sẽ raise TypeError nếu còn sai.
        """
        from unittest.mock import patch
        from odoo.addons.zalo_chatbot.services.zalo_bot_api import (
            ZaloBotPlatformService,
        )
        svc = ZaloBotPlatformService(bot_token='token_sig')
        with patch.object(
            ZaloBotPlatformService, '_call', return_value={'ok': True},
        ) as mock_call:
            # Gọi y hệt các call site: keyword ``photo`` (KHÔNG phải photo_url)
            svc.send_photo(
                chat_id='chat_1',
                photo='https://host/web/image/42',
                caption='hello',
            )
        method, params = mock_call.call_args[0]
        self.assertEqual(method, 'sendPhoto')
        self.assertEqual(
            params['photo'], 'https://host/web/image/42',
            "send_photo phải forward URL vào field Zalo 'photo'.",
        )

    def test_outbound_skips_mirror_without_channel(self):
        """Nếu conv không có _mail_channel_id thì KHÔNG mirror (skip branch).

        Conv tạo với external_user_id rỗng sẽ không có channel (Task 1
        skip branch). action_send_text vẫn phải gửi Zalo API thành công
        và tạo zalo.message, NHƯNG không tạo mail.message mirror.
        """
        # Conv placeholder — KHÔNG có external_user_id nên skip auto-channel
        conv_no_ch = self.env['zalo.conversation'].create({
            'chatbot_id': self.chatbot.id,
            'external_user_name': 'No Channel User',
            'state': 'open',
            'assigned_agent_id': self.env.user.id,
        })
        self.assertFalse(conv_no_ch._mail_channel_id)

        from unittest.mock import patch, MagicMock
        mock_api = MagicMock()
        mock_api.send_message.return_value = {'ok': True, 'message_id': 'zalo_ob_no_ch'}
        with patch.object(
            self.chatbot.__class__, '_get_zalo_api_service',
            return_value=mock_api,
        ):
            conv_no_ch.with_user(self.env.user).action_send_text('No channel reply')

        # zalo.message vẫn được tạo
        zalo_msgs = self.env['zalo.message'].search([
            ('conversation_id', '=', conv_no_ch.id),
            ('direction', '=', 'outgoing'),
        ])
        self.assertEqual(len(zalo_msgs), 1)
        # mail.message KHÔNG được tạo
        self.assertFalse(
            zalo_msgs.mail_message_id,
            "Conv không có _mail_channel_id phải skip mail mirror.",
        )


# 1x1 PNG (base64-decoded) dùng làm fixture ảnh nhỏ nhất hợp lệ.
_PNG_1X1_B64 = (
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR4nGNgYAAA'
    'AAMAASsJTYQAAAAASUVORK5CYII='
)


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestDiscussImageForward(TransactionCase):
    """Defect A: agent thả ẢNH vào composer Discuss phải được forward sang Zalo.

    ``discuss.channel.message_post`` override (Bug E) chỉ forward PLAIN TEXT
    qua ``action_send_text``. Khi agent post 1 message chỉ có image attachment
    (body rỗng), ``text`` rỗng → handler ``continue`` → ảnh KHÔNG bao giờ tới
    Zalo. Test này post 1 mail.message kèm image attachment và assert rằng
    ``send_photo`` được gọi với URL ``/web/image/<att_id>``.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Post phải dưới user NGƯỜI THẬT (không phải SUPERUSER): default
        # ``self.env.user`` trong TransactionCase là ``__system__`` (uid 1) mà
        # partner của nó CHÍNH là ``base.partner_root`` (OdooBot) → override
        # message_post sẽ skip "OdooBot tự trả lời". Dùng ``base.user_admin``
        # (partner_admin, KHÁC partner_root) để mô phỏng agent người thật.
        cls.agent_user = cls.env.ref('base.user_admin')
        cls.chatbot = cls.env['zalo.chatbot'].create({
            'name': 'Bot Img Fwd',
            'type': 'personal',
            'bot_token': 'token_imgfwd',
        })
        cls.env['zalo.chatbot.member'].create({
            'chatbot_id': cls.chatbot.id,
            'user_id': cls.agent_user.id,
            'role': 'agent',
        })
        cls.conv = cls.env['zalo.conversation'].create({
            'chatbot_id': cls.chatbot.id,
            'external_user_id': 'user_imgfwd_001',
            'external_user_name': 'Img User',
            'state': 'open',
            'assigned_agent_id': cls.agent_user.id,
        })

    def _make_image_attachment(self, name='pic.png'):
        return self.env['ir.attachment'].create({
            'name': name,
            'datas': _PNG_1X1_B64,
            'mimetype': 'image/png',
        })

    def _post_to_channel(self, mock_api, **post_kwargs):
        from unittest.mock import patch
        channel = self.conv._mail_channel_id
        self.assertTrue(channel, "conv phải có _mail_channel_id để test forward.")
        with patch.object(
            self.chatbot.__class__, '_get_zalo_api_service',
            return_value=mock_api,
        ):
            channel.with_user(self.agent_user).message_post(
                message_type='comment',
                subtype_xmlid='mail.mt_comment',
                **post_kwargs,
            )

    def test_image_only_discuss_post_forwarded_via_send_photo(self):
        """Post image-only (body rỗng) → send_photo được gọi, KHÔNG send_message."""
        from unittest.mock import MagicMock
        att = self._make_image_attachment()
        mock_api = MagicMock()
        mock_api.send_photo.return_value = {'ok': True, 'result': {'message_id': 'z_img'}}
        mock_api.send_message.return_value = {'ok': True, 'result': {'message_id': 'z_txt'}}

        self._post_to_channel(mock_api, body='', attachment_ids=[att.id])

        self.assertTrue(
            mock_api.send_photo.called,
            "Ảnh post trong Discuss phải được forward sang Zalo qua send_photo.",
        )
        self.assertFalse(
            mock_api.send_message.called,
            "Image-only post KHÔNG được gửi text rỗng qua send_message.",
        )
        photo_arg = mock_api.send_photo.call_args.kwargs.get('photo', '')
        self.assertIn(
            f'/web/image/{att.id}', photo_arg,
            "send_photo phải nhận URL /web/image/<att_id> của ảnh.",
        )

    def test_image_with_text_uses_text_as_caption(self):
        """Post ảnh + text → send_photo với caption=text."""
        from unittest.mock import MagicMock
        att = self._make_image_attachment(name='pic2.png')
        mock_api = MagicMock()
        mock_api.send_photo.return_value = {'ok': True, 'result': {'message_id': 'z_img2'}}

        # Body plain text: composer Discuss thật gửi HTML cấu trúc; message_post
        # tự bọc thành <p>...</p>. Truyền plain để khỏi bị double-escape trong
        # test (nếu tự bọc <p> Odoo sẽ escape tag thành text literal).
        self._post_to_channel(
            mock_api, body='Đây là ảnh', attachment_ids=[att.id],
        )

        self.assertTrue(mock_api.send_photo.called)
        self.assertEqual(
            mock_api.send_photo.call_args.kwargs.get('caption'), 'Đây là ảnh',
            "Text đi kèm ảnh phải trở thành caption của send_photo.",
        )

    def test_photo_url_includes_access_token(self):
        """Defect C: URL ảnh gửi sang Zalo phải kèm ``access_token``.

        Server Zalo fetch URL ẨN DANH (không có session Odoo). Attachment của
        Discuss/mail.message bị access-control → ``/web/image/<id>`` trả 403 →
        ảnh KHÔNG render dù sendPhoto ack ``ok=true``. Phải append
        ``?access_token=<token>`` (route /web/image hỗ trợ) để Zalo tải được.
        """
        att = self._make_image_attachment(name='pic_token.png')
        url = self.conv._get_photo_url_from_attachment(att.id)
        self.assertIn(f'/web/image/{att.id}', url)
        self.assertIn('access_token=', url)
        # Token trong URL phải khớp token đã lưu trên attachment (verify được).
        self.assertTrue(att.access_token, "Attachment phải được cấp access_token.")
        self.assertIn(att.access_token, url)

    def test_text_only_post_still_uses_send_message(self):
        """Regression: post text thuần (không ảnh) vẫn đi qua send_message."""
        from unittest.mock import MagicMock
        mock_api = MagicMock()
        mock_api.send_message.return_value = {'ok': True, 'result': {'message_id': 'z_t'}}

        self._post_to_channel(mock_api, body='<p>Chỉ có chữ</p>')

        self.assertTrue(mock_api.send_message.called)
        self.assertFalse(mock_api.send_photo.called)
