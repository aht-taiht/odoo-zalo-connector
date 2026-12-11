# -*- coding: utf-8 -*-
"""C19: Verify Composer + MessageList are wired into ChatThread XML.

This is a lightweight "structural" test — we don't have a JS test framework
in the project, so we verify the wiring at the source level:

1. ``chat_thread.js`` declares the two sub-components in ``static components``.
2. ``chat_thread.js`` calls ``action_send_text`` with ``attachment_ids``.
3. ``chat_thread.xml`` references ``<ZaloChatbotComposer>`` + ``<ZaloChatbotMessageList>``.
4. ``__manifest__.py`` assets list includes the two new bundles.
5. The XML file is well-formed (xmllint-equivalent: xml.etree parses it).
"""

import os
import defusedxml.ElementTree as ET
from odoo.tests import TransactionCase, tagged


_MODULE_ROOT = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..")
)


@tagged("post_install", "-at_install", "zalo_chatbot", "c19")
class TestComposerWiring(TransactionCase):
    """Verify C19 wiring without running JS."""

    def _read(self, rel_path):
        path = os.path.join(_MODULE_ROOT, rel_path)
        with open(path, encoding="utf-8") as fh:
            return fh.read(), path

    # ------------------------------------------------------------------
    # chat_thread.js
    # ------------------------------------------------------------------
    def test_chat_thread_js_declares_subcomponents(self):
        src, _ = self._read("static/src/views/chat_thread/chat_thread.js")
        self.assertIn(
            "static components = { ZaloChatbotComposer, ZaloChatbotMessageList }",
            src,
            "ChatThread must register Composer + MessageList as static components",
        )

    def test_chat_thread_js_imports_subcomponents(self):
        src, _ = self._read("static/src/views/chat_thread/chat_thread.js")
        self.assertIn(
            "import { ZaloChatbotComposer } from \"@zalo_chatbot/views/chat_thread/composer\"",
            src,
        )
        self.assertIn(
            "import { ZaloChatbotMessageList } from \"@zalo_chatbot/views/chat_thread/message_list\"",
            src,
        )

    def test_chat_thread_js_passes_attachment_ids(self):
        src, _ = self._read("static/src/views/chat_thread/chat_thread.js")
        self.assertIn("attachment_ids", src)
        # The sendViaComposer helper must forward attachment_ids to the RPC.
        self.assertIn("sendViaComposer", src)
        # The RPC kwargs dict must include attachment_ids.
        self.assertIn("{ text: trimmed, attachment_ids: attIds }", src)

    def test_chat_thread_keeps_bus_subscription(self):
        src, _ = self._read("static/src/views/chat_thread/chat_thread.js")
        # Odoo 17: bus_service has no unsubscribe() and is not reachable through
        # useService(); the "notification" event carries every notification
        # and its listener can be removed.
        self.assertIn('this.env.services.bus_service', src)
        self.assertIn('this.busService.addEventListener("notification", this._onBusNotifications)', src)
        self.assertIn('type === "zalo_chatbot/notification"', src)
        # No string channel: any session could subscribe to it.
        self.assertNotIn("addChannel", src)
        self.assertIn('this.busService.removeEventListener("notification", this._onBusNotifications)', src)
        self.assertIn("onWillUnmount", src)

    # ------------------------------------------------------------------
    # chat_thread.xml
    # ------------------------------------------------------------------
    def test_chat_thread_xml_is_well_formed(self):
        _, path = self._read("static/src/views/chat_thread/chat_thread.xml")
        ET.parse(path)  # raises if not well-formed

    def test_chat_thread_xml_uses_composer(self):
        _, path = self._read("static/src/views/chat_thread/chat_thread.xml")
        body = ET.tostring(ET.parse(path).getroot(), encoding="unicode")
        # Sub-component is referenced as a camelCase OWL tag in QWeb.
        self.assertIn("<ZaloChatbotComposer", body)
        self.assertIn("onSendMessage", body)
        self.assertIn('thread="state.conversation"', body)

    def test_chat_thread_xml_uses_message_list(self):
        body = ET.tostring(
            ET.parse(
                self._read("static/src/views/chat_thread/chat_thread.xml")[1]
            ).getroot(),
            encoding="unicode",
        )
        self.assertIn("ZaloChatbotMessageList", body)
        self.assertIn('messages="state.messages"', body)

    def test_chat_thread_xml_no_inline_textarea(self):
        # The old inline textarea + send button must be gone.
        body = ET.tostring(
            ET.parse(
                self._read("static/src/views/chat_thread/chat_thread.xml")[1]
            ).getroot(),
            encoding="unicode",
        )
        self.assertNotIn("t-model=\"state.inputText\"", body)
        self.assertNotIn("o_thread_input", body)

    # ------------------------------------------------------------------
    # __manifest__.py assets
    # ------------------------------------------------------------------
    def test_manifest_includes_composer_and_message_list_assets(self):
        src, _ = self._read("__manifest__.py")
        for bundle in (
            "zalo_chatbot/static/src/views/chat_thread/message_list.js",
            "zalo_chatbot/static/src/views/chat_thread/message_list.xml",
            "zalo_chatbot/static/src/views/chat_thread/composer.js",
            "zalo_chatbot/static/src/views/chat_thread/composer.xml",
        ):
            self.assertIn(
                bundle,
                src,
                f"{bundle} must be declared in __manifest__.py assets",
            )
