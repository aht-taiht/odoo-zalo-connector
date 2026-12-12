/** @odoo-module **/

import { registry } from "@web/core/registry";

// A refused upload must give the paperclip back (it kept spinning).
registry.category("web_tour.tours").add("zalo_upload_refused_tour", {
    steps: () => [
        {
            content: "Open the chat screen",
            trigger: "button[name='action_open_chat_thread']",
            run: "click",
        },
        {
            content: "Pick a file Zalo does not take",
            trigger: ".o_zalo_attach:not([disabled])",
            run() {
                // The file input itself is hidden behind the paperclip.
                const input = document.querySelector(".o_zalo_chatbot_composer input[type=file]");
                const transfer = new DataTransfer();
                transfer.items.add(new File(["<p>x</p>"], "trang.html", { type: "text/html" }));
                input.files = transfer.files;
                input.dispatchEvent(new Event("change", { bubbles: true }));
            },
        },
        {
            content: "The refusal is shown",
            trigger: ".o_notification:contains('Upload lỗi')",
        },
        {
            content: "The paperclip is back",
            // Odoo 20 has no FontAwesome: the paperclip is the attach_file symbol.
            trigger: ".o_zalo_attach:not([disabled]) .oi[data-icon='attach_file']",
        },
    ],
});
