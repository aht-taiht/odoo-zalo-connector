/** @odoo-module **/

import { Component, useState, useRef, onMounted, onWillUnmount } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

import { ZaloChatbotComposer } from "@zalo_chatbot/views/chat_thread/composer";
import { ZaloChatbotMessageList } from "@zalo_chatbot/views/chat_thread/message_list";

/**
 * OWL Chat Thread Component (Cycle 22, fixed Cycle 45c, refactored C19)
 *
 * Hiển thị messages trong 1 conversation, input để reply.
 * Subscribe bus.bus để nhận message mới realtime.
 *
 * Odoo 17: listens to bus_service's "notification" event and keeps the
 * "zalo_chatbot/notification" ones. 17's bus_service has no unsubscribe()
 * (subscribe() cannot be undone) and is not reachable through useService()
 * (its `async: true` metadata is not a method list): the listener is added
 * on env.services.bus_service and removed when the screen closes.
 *
 * C19 refactor: delegates rendering to <MessageList> + input to <Composer>.
 * Per Design §3.4, the parent (ChatThread) is just an orchestrator that wires
 * the bus subscription and the send RPC; the visual concerns live in
 * <MessageList/> and <Composer/>.
 *
 * Mounted via:
 *   <field name="js_class">zalo_chatbot_chat_thread</field>
 *   <field name="conversation_id"/>
 */
export class ZaloChatbotChatThread extends Component {
    static template = "zalo_chatbot.ChatThread";
    static components = { ZaloChatbotComposer, ZaloChatbotMessageList };
    static props = {
        conversationId: { type: Number },
        onBack: { type: Function, optional: true },
    };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.busService = this.env.services.bus_service;
        this.dialog = useService("dialog");

        this.state = useState({
            conversation: null,
            header: null,
            messages: [],
            sending: false,
        });

        this.threadRef = useRef("thread");

        // The server sends "zalo_chatbot/notification" to each agent's own
        // partner channel, which every logged-in session already listens to.
        // The "notification" event carries a batch of {type, payload, id}.
        this._onBusNotifications = ({ detail: notifications }) => {
            for (const { type, payload, id } of notifications || []) {
                if (type === "zalo_chatbot/notification") {
                    this._onBusNotification(payload, id);
                }
            }
        };
        this.busService.addEventListener("notification", this._onBusNotifications);

        onMounted(async () => {
            await this.loadConversation();
        });

        onWillUnmount(() => {
            this.busService.removeEventListener("notification", this._onBusNotifications);
        });
    }

    _getBotId() {
        // Bot ID có thể lấy từ conversation record
        return this.state.conversation?.chatbot_id?.[0] || 0;
    }

    async loadConversation() {
        try {
            const [conv] = await this.orm.read(
                "zalo.conversation",
                [this.props.conversationId],
                ["id", "name", "external_user_name", "external_user_phone",
                 "chatbot_id", "state", "assigned_agent_id",
                 "is_protected_user", "customer_priority"]
            );
            this.state.conversation = conv;
            this.state.header = await this.orm.call(
                "zalo.conversation", "get_chat_header", [[this.props.conversationId]]
            );

            // Server checks the conversation access and returns each message
            // with its attachments as {id, name, mimetype, url}.
            const messages = await this.orm.call(
                "zalo.conversation",
                "get_thread_messages",
                [[this.props.conversationId]]
            );
            this.state.messages = messages;
            this._scrollToBottom();
        } catch (e) {
            this.notification.add("Lỗi load conversation: " + e.message, { type: "danger" });
        }
    }

    /**
     * Cycle 45c: Handle bus.bus notification.
     * Odoo's bus_service fires 'notification' type events.
     * The 'channel' field tells us which channel the notification came from.
     * The 'payload' field contains our custom data (event, conversation_id, etc).
     */
    _onBusNotification(payload, notifId) {
        // payload structure from bus.bus table:
        // {type: "notification", payload: {event, conversation_id, ...}, id, channel}
        // OR just the inner payload depending on Odoo version.
        // Defensive: handle both.
        const inner = payload?.payload || payload;
        if (!inner || inner.event !== "incoming_message") return;
        if (inner.conversation_id !== this.props.conversationId) return;

        // Reload messages (simple approach)
        this.loadConversation();
        // Also show a toast for awareness (Cycle 45c enhancement)
        if (inner.snippet) {
            this.notification.add(`💬 Tin nhắn mới: ${inner.snippet}`, {
                type: "info",
                title: "Zalo Chatbot",
            });
        }
    }

    /**
     * C19: Called by <Composer> via props.onSendMessage(text, attachmentIds).
     * Wraps action_send_text and forwards attachment_ids so the backend can
     * persist outgoing attachments (per Design §3.4: "passes attachment_ids through").
     *
     * Returns whether the server took the message: on a refusal (a file Zalo
     * cannot take, a role that may not reply) the composer keeps the text and
     * the files instead of losing them.
     */
    async sendViaComposer(text, attachmentIds) {
        if (this.state.sending) return false;
        const trimmed = (text || "").trim();
        const attIds = Array.isArray(attachmentIds) ? attachmentIds : [];
        if (!trimmed && attIds.length === 0) return false;
        if (trimmed.length > 2000) {
            this.notification.add("Text 1-2000 ký tự", { type: "warning" });
            return false;
        }
        this.state.sending = true;
        let accepted = false;
        try {
            await this.orm.call(
                "zalo.conversation",
                "action_send_text",
                [this.props.conversationId],
                { text: trimmed, attachment_ids: attIds }
            );
            accepted = true;
            await this.loadConversation();
        } catch (e) {
            const reason = e.data?.message || e.message;
            this.notification.add("Gửi thất bại: " + reason, { type: "danger" });
        }
        this.state.sending = false;
        return accepted;
    }

    /**
     * Called by <MessageList> for Supervisors and Admins (msg.can_delete).
     * Zalo's Bot API cannot recall a message: only Odoo's copies go.
     */
    deleteMessage(msg) {
        this.dialog.add(ConfirmationDialog, {
            title: "Xoá tin nhắn khỏi Odoo",
            body:
                "Tin nhắn, file đính kèm và bản sao trong Discuss sẽ bị xoá khỏi Odoo, không khôi phục được. " +
                "Zalo không cho bot thu hồi tin: tin vẫn còn trong Zalo của khách.",
            confirmLabel: "Xoá",
            confirmClass: "btn-danger",
            confirm: async () => {
                try {
                    await this.orm.call("zalo.message", "action_delete_from_odoo", [[msg.id]]);
                    await this.loadConversation();
                } catch (e) {
                    this.notification.add("Xoá thất bại: " + e.message, { type: "danger" });
                }
            },
            cancel: () => {},
        });
    }

    _scrollToBottom() {
        if (this.threadRef.el) {
            this.threadRef.el.scrollTop = this.threadRef.el.scrollHeight;
        }
    }
}
