/** @odoo-module **/

import { Component } from "@odoo/owl";
import { ZaloChatbotAttachmentList } from "@zalo_chatbot/views/chat_thread/attachment_list";

/**
 * MessageList: renders list of zalo.message with attachments.
 * Cycle 45d: replaces inline template in chat_thread.xml.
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
