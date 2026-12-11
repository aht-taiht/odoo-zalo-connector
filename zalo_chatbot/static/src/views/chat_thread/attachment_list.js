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

    fileIcon(att) {
        const name = (att.name || "").toLowerCase();
        const mimetype = att.mimetype || "";
        if (mimetype === "application/pdf" || name.endsWith(".pdf")) {
            return "fa-file-pdf-o";
        }
        if (/\.(docx?|odt|rtf)$/.test(name)) {
            return "fa-file-word-o";
        }
        if (/\.(xlsx?|ods|csv)$/.test(name)) {
            return "fa-file-excel-o";
        }
        if (/\.(pptx?|odp)$/.test(name)) {
            return "fa-file-powerpoint-o";
        }
        if (/\.(zip|rar|7z|gz)$/.test(name)) {
            return "fa-file-archive-o";
        }
        if (mimetype.startsWith("video/")) {
            return "fa-file-video-o";
        }
        return "fa-file-o";
    }

    formatSize(bytes) {
        if (bytes < 1024) {
            return `${bytes} B`;
        }
        if (bytes < 1024 * 1024) {
            return `${Math.round(bytes / 1024)} KB`;
        }
        return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
    }
}
