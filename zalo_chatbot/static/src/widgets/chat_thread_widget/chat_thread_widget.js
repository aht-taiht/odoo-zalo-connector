/** @odoo-module **/

import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

import { ZaloChatbotChatThread } from "@zalo_chatbot/views/chat_thread/chat_thread";

/**
 * Odoo 19 Field Widget: zalo_chat_thread
 *
 * Cycle 38 polish: Wrap OWL chat thread component vào form view qua field widget.
 * Đăng ký trong fieldRegistry với key "zalo_chat_thread".
 *
 * Sử dụng:
 *   <field name="id" widget="zalo_chat_thread" readonly="1" invisible="1"/>
 *
 * Widget lấy conversationId từ record.resId (field id của record).
 * Component con (ZaloChatbotChatThread) handle load messages + input.
 */
export class ZaloChatThreadField extends Component {
    static template = "zalo_chatbot.ChatThreadField";
    static props = {
        ...standardFieldProps,
    };
    static components = { ZaloChatbotChatThread };
}

registry.category("fields").add("zalo_chat_thread", ZaloChatThreadField);
