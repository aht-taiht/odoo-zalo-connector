/** @odoo-module **/

import { Component } from "@odoo/owl";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { ZaloChatbotAttachmentList } from "@zalo_chatbot/views/chat_thread/attachment_list";

const { DateTime } = luxon;

/**
 * MessageList: the conversation, oldest first, split by day.
 *
 * Rows are either a day separator or a message; an agent's name heads each
 * run of their messages.
 */
export class ZaloChatbotMessageList extends Component {
    static template = "zalo_chatbot.MessageList";
    static components = { ZaloChatbotAttachmentList };
    static props = {
        messages: { type: Array },
        isProtected: { type: Boolean, optional: true },
        onDeleteMessage: { type: Function, optional: true },
    };

    get isEmpty() {
        return !this.props.messages || this.props.messages.length === 0;
    }

    get rows() {
        const rows = [];
        let lastDay = null;
        let lastAuthor = null;
        for (const msg of this.props.messages) {
            const when = msg.sent_at ? deserializeDateTime(msg.sent_at) : null;
            const day = when ? when.toISODate() : "";
            if (day !== lastDay) {
                rows.push({ key: `day-${day}`, isDay: true, label: this.dayLabel(when) });
                lastDay = day;
                lastAuthor = null;
            }
            const author = msg.direction === "outgoing" ? (msg.agent_id ? msg.agent_id[1] : "") : null;
            rows.push({
                key: `msg-${msg.id}`,
                isDay: false,
                msg,
                time: when ? when.toFormat("HH:mm") : "",
                author: author && author !== lastAuthor ? author : "",
            });
            lastAuthor = author;
        }
        return rows;
    }

    dayLabel(when) {
        if (!when) {
            return "";
        }
        const today = DateTime.local().startOf("day");
        const day = when.startOf("day");
        if (+day === +today) {
            return "Hôm nay";
        }
        if (+day === +today.minus({ days: 1 })) {
            return "Hôm qua";
        }
        return when.toFormat("dd/MM/yyyy");
    }

    /**
     * @param {Object} msg
     * @returns {boolean} true if message has attachments to display
     */
    hasAttachments(msg) {
        return msg.attachment_ids && msg.attachment_ids.length > 0;
    }

    /**
     * URLs from the customer's payload become links only when http(s).
     * @param {string|false} url
     * @returns {boolean}
     */
    isWebUrl(url) {
        return typeof url === "string" && /^https?:\/\//i.test(url);
    }
}
