/** @odoo-module **/

import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

import { ZaloChatbotChatThread } from "@zalo_chatbot/views/chat_thread/chat_thread";

/**
 * Client Action: Zalo Chatbot Chat Thread (Cycle 39)
 *
 * Approach thay vì field widget (cycle 38 fail do FormView integration):
 * - Tạo 1 Client Action riêng — full-page OWL component
 * - Click "Open Chat" button trên conversation form → navigate to action này
 * - Component có đầy đủ lifecycle, không conflict với FormView
 *
 * Action context:
 *   - conversation_id: ID của zalo.conversation cần hiển thị
 *
 * URL (Odoo 17): /web#action=zalo_chatbot_chat_thread&active_id=<conversation id>
 */
export class ZaloChatbotChatThreadAction extends Component {
    static template = "zalo_chatbot.ChatThreadPage";
    static components = { ZaloChatbotChatThread };

    setup() {
        this.action = useService("action");
        // After a page reload the router only restores the conversation as
        // active_id (Odoo 17 keeps active_id=<conversation id> in the URL hash
        // when the chat is opened from the conversation's button).
        this.conversationId = this.props.action.context?.conversation_id
            || this.props.action.params?.conversation_id
            || this.props.action.context?.active_id
            || null;
    }

    /**
     * Quay lại form view của conversation.
     */
    onBack() {
        if (this.conversationId) {
            this.action.doAction({
                type: "ir.actions.act_window",
                res_model: "zalo.conversation",
                res_id: this.conversationId,
                views: [[false, "form"]],
                target: "current",
            });
        } else {
            this.action.doAction({
                type: "ir.actions.act_window",
                res_model: "zalo.conversation",
                views: [[false, "list"], [false, "form"]],
            });
        }
    }
}

registry.category("actions").add(
    "zalo_chatbot_chat_thread",
    ZaloChatbotChatThreadAction
);
