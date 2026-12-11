/** @odoo-module **/

import { registry } from "@web/core/registry";
import { steps17 } from "./tour_compat";

// Leaving the chat screen: back to the conversation, without an error on the
// way out (the screen stops listening to the bus when it closes).
registry.category("web_tour.tours").add("zalo_chat_screen_back_tour", {
    test: true,
    steps: () => steps17([
        {
            content: "Open the chat screen",
            trigger: "button[name='action_open_chat_thread']",
            run: "click",
        },
        {
            content: "The chat screen is open",
            trigger: ".o_zalo_chat_header:contains('Khách quay lại')",
        },
        {
            content: "Go back",
            trigger: ".o_zalo_back",
            run: "click",
        },
        {
            content: "The conversation's form is shown again",
            trigger: ".o_form_view button[name='action_open_chat_thread']",
        },
    ]),
});
