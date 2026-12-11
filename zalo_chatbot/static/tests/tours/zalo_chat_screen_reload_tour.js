/** @odoo-module **/

import { registry } from "@web/core/registry";
import { steps17 } from "./tour_compat";

// The chat screen survives a reload of the page: the URL keeps the conversation.
registry.category("web_tour.tours").add("zalo_chat_screen_reload_tour", {
    test: true,
    steps: () => steps17([
        {
            content: "Open the chat screen",
            trigger: "button[name='action_open_chat_thread']",
            run: "click",
        },
        {
            content: "The chat screen is open",
            trigger: ".o_zalo_chat_header:contains('Khách tải lại')",
        },
        {
            content: "Reload the page",
            trigger: ".o_zalo_chatbot_composer",
            run() {
                window.location.reload();
            },
        },
        {
            content: "The same conversation is shown after the reload",
            trigger: ".o_zalo_chat_header:contains('Khách tải lại')",
        },
    ]),
});
