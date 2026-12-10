/** @odoo-module **/

import { Component } from "@odoo/owl";

/**
 * ZaloChatbotAttachmentList: render attachments for a single message.
 *
 * Cycle 45+ (C23-C24): Per Design §3.5 - render attachment list with:
 * - Images: <img> preview
 * - Files: <a> download link
 *
 * Props:
 * - attachments: array of {id, name, mimetype, url}
 * - readonly: bool (default true; for sent messages)
 */
export class ZaloChatbotAttachmentList extends Component {
    static template = "zalo_chatbot.AttachmentList";
    static props = {
        attachments: { type: Array },
        readonly: { type: Boolean, optional: true },
    };

    isImage(mimetype) {
        return (mimetype || '').startsWith('image/');
    }

    isAudio(mimetype) {
        return (mimetype || '').startsWith('audio/');
    }
}
