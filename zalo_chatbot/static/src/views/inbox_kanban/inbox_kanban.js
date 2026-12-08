/** @odoo-module **/

import { Component, useState, onMounted, onWillUnmount } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

/**
 * OWL Inbox Kanban Component (Cycle 21, fixed Cycle 45c)
 *
 * Hiển thị conversations của chatbot dạng Kanban, subscribe bus.bus
 * để update realtime khi có message mới từ Zalo.
 *
 * Cycle 45c fix: dùng bus_service.subscribe() thay vì useBus() trên env.bus
 *
 * Mounted via:
 *   <field name="js_class">zalo_chatbot_inbox_kanban</field>
 *
 * Channel: zalo_chatbot_<bot_id>
 * Events: 'incoming_message', 'conversation_assigned', 'conversation_closed'
 */
export class ZaloChatbotInboxKanban extends Component {
    static template = "zalo_chatbot.InboxKanban";
    static props = {
        chatbotId: { type: Number, optional: true },
    };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.busService = useService("bus_service");

        this.state = useState({
            conversations: [],
            loading: true,
            selectedId: null,
        });

        // Cycle 45c: bus_service pattern (not env.bus)
        this._busSubscriptionCallback = (payload) => {
            this._onBusNotification(payload);
        };
        this.busService.subscribe("notification", this._busSubscriptionCallback);

        onMounted(() => {
            this._addBusChannel();
            this.loadInbox();
        });

        onWillUnmount(() => {
            if (this._busSubscriptionCallback) {
                this.busService.unsubscribe("notification", this._busSubscriptionCallback);
            }
        });
    }

    async _addBusChannel() {
        const channel = this._getChannel();
        await this.busService.addChannel(channel);
    }

    _getChannel() {
        const id = this.props.chatbotId || 0;
        return `zalo_chatbot_${id}`;
    }

    async loadInbox() {
        this.state.loading = true;
        try {
            const domain = this.props.chatbotId
                ? [["chatbot_id", "=", this.props.chatbotId]]
                : [];
            const conversations = await this.orm.searchRead(
                "zalo.conversation",
                domain,
                ["id", "name", "state", "external_user_name",
                 "last_message_preview", "last_message_at",
                 "unread_count", "assigned_agent_id",
                 "is_protected_user", "customer_priority"],
                { order: "last_message_at desc", limit: 100 }
            );
            this.state.conversations = conversations;
        } catch (e) {
            this.notification.add("Lỗi load inbox: " + e.message, { type: "danger" });
        }
        this.state.loading = false;
    }

    /**
     * Cycle 45c: Handle bus notification.
     * Bus fires 'notification' type; we filter by channel inside payload.
     */
    _onBusNotification(notif) {
        // Odoo's bus_service subscribe callback gets the full notification object:
        // {id, type: "notification", payload: {...}, channel: "..."}
        const inner = notif?.payload || notif;
        if (!inner) return;

        const { event, conversation_id } = inner;

        if (event === "incoming_message") {
            this._onIncomingMessage(conversation_id, inner);
        } else if (event === "conversation_assigned" || event === "conversation_closed") {
            this.loadInbox();
        }
    }

    _onIncomingMessage(conversation_id, payload) {
        const idx = this.state.conversations.findIndex(
            c => c.id === conversation_id
        );
        if (idx >= 0) {
            // Update existing
            this.state.conversations[idx] = {
                ...this.state.conversations[idx],
                last_message_preview: payload.snippet || "",
                unread_count: (this.state.conversations[idx].unread_count || 0) + 1,
            };
        } else {
            // Reload to pick up new conversation
            this.loadInbox();
        }
    }

    selectConversation(convId) {
        this.state.selectedId = convId;
    }
}
