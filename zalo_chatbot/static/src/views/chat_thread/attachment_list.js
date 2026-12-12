/** @odoo-module **/

import { Component, t, useProps } from "@odoo/owl";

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
    props = useProps({
        attachments: t.array(),
        readonly: t.boolean().optional(),
    });

    isImage(mimetype) {
        return (mimetype || '').startsWith('image/');
    }

    isAudio(mimetype) {
        return (mimetype || '').startsWith('audio/');
    }

    /** Material Symbol of a file card (Odoo 20 ships no FontAwesome). */
    fileIcon(att) {
        const name = (att.name || "").toLowerCase();
        const mimetype = att.mimetype || "";
        if (mimetype === "application/pdf" || name.endsWith(".pdf")) {
            return "picture_as_pdf";
        }
        if (/\.(docx?|odt|rtf)$/.test(name)) {
            return "description";
        }
        if (/\.(xlsx?|ods|csv)$/.test(name)) {
            return "table_chart";
        }
        if (/\.(pptx?|odp)$/.test(name)) {
            return "slideshow";
        }
        if (/\.(zip|rar|7z|gz)$/.test(name)) {
            return "folder_zip";
        }
        if (mimetype.startsWith("video/")) {
            return "video_file";
        }
        return "description";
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
