/** @odoo-module **/

import { Component, useState, useRef } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

/**
 * Composer: text + attachment input for sending Zalo messages.
 * Cycle 45d: Replaces plain textarea in chat_thread.xml.
 *
 * - Text input (Enter to send, Shift+Enter newline)
 * - File upload button (opens file picker)
 * - Drag/drop upload (TODO: add in C30)
 * - Send button
 */
export class ZaloChatbotComposer extends Component {
    static template = "zalo_chatbot.Composer";
    static props = {
        thread: { type: Object, optional: true },
        composerModel: { type: Object, optional: true },
        onSendMessage: { type: Function },
    };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.http = useService("http");
        this.fileInputRef = useRef("fileInput");
        this.state = useState({
            text: "",
            attachments: [],
            uploading: false,
            sending: false,
        });
    }

    onUploadClick() {
        if (this.fileInputRef.el) {
            this.fileInputRef.el.click();
        }
    }

    async onFileSelected(ev) {
        const files = ev.target.files || (ev.dataTransfer && ev.dataTransfer.files);
        if (!files || files.length === 0) return;
        const convId = this.props.thread?.id;
        if (!convId) {
            this.notification.add("Conversation chưa load xong", { type: "warning" });
            return;
        }
        for (const file of files) {
            await this._uploadFile(file, convId);
        }
        ev.target.value = "";
    }

    async _uploadFile(file, convId) {
        this.state.uploading = true;
        // finally: a refused upload (wrong type, too big) must give the paperclip back.
        try {
            const formData = new FormData();
            formData.append("conversation_id", convId);
            formData.append("file", file);
            formData.append("csrf_token", odoo.csrf_token);
            // http.post(route, params, readMethod="json") parses the JSON body.
            const result = await this.http.post("/zalo/chatbot/upload", formData);
            if (result.error) {
                this.notification.add(`Upload lỗi: ${result.error}`, { type: "danger" });
                return;
            }
            this.state.attachments.push({
                id: result.id,
                name: result.name,
                mimetype: result.mimetype,
                url: result.url,
            });
            this.notification.add(`Uploaded: ${result.name}`, { type: "success" });
        } catch (e) {
            this.notification.add(`Upload thất bại: ${e.message}`, { type: "danger" });
        } finally {
            this.state.uploading = false;
        }
    }

    removeAttachment(attId) {
        this.state.attachments = this.state.attachments.filter(a => a.id !== attId);
    }

    async sendMessage() {
        const text = this.state.text.trim();
        if ((!text && this.state.attachments.length === 0) || this.state.sending) return;
        if (text.length > 2000) {
            this.notification.add("Text 1-2000 ký tự", { type: "warning" });
            return;
        }
        this.state.sending = true;
        try {
            const accepted = await this.props.onSendMessage(
                text,
                this.state.attachments.map(a => a.id)
            );
            // Keep what the agent wrote when the server refused it.
            if (accepted !== false) {
                this.state.text = "";
                this.state.attachments = [];
            }
        } catch (e) {
            this.notification.add(`Gửi thất bại: ${e.message}`, { type: "danger" });
        }
        this.state.sending = false;
    }

    get canSend() {
        const length = this.state.text.trim().length;
        return !this.state.sending && length <= 2000 && (length > 0 || this.state.attachments.length > 0);
    }

    get charsLeft() {
        return 2000 - this.state.text.length;
    }

    /** What Zalo can receive (sendPhoto, sendFile), for the file picker. */
    get acceptedFiles() {
        return [
            "image/jpeg", "image/png", "image/webp", "image/gif",
            ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp",
            ".rtf", ".txt", ".csv", ".zip", ".rar", ".7z", ".gz",
            ".mp3", ".m4a", ".aac", ".wav", ".mp4", ".mov",
        ].join(",");
    }

    _onKeyDown(ev) {
        if (ev.key === "Enter" && !ev.shiftKey) {
            ev.preventDefault();
            this.sendMessage();
        }
    }
}
