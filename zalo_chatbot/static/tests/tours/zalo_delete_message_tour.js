/** @odoo-module **/

import { registry } from "@web/core/registry";
import { steps17 } from "./tour_compat";

// A supervisor deletes a customer's message from the chat screen.
registry.category("web_tour.tours").add("zalo_delete_message_tour", {
    test: true,
    steps: () => steps17([
        {
            content: "Open the chat screen",
            trigger: "button[name='action_open_chat_thread']",
            run: "click",
        },
        {
            content: "The message to delete is shown",
            trigger: ".o_message_bubble:contains('tin cần xoá')",
        },
        {
            content: "Delete it",
            trigger: ".o_message_bubble:contains('tin cần xoá') .o_zalo_delete_message",
            run: "click",
        },
        {
            content: "Confirm",
            trigger: ".modal-footer .btn-danger",
            run: "click",
        },
        {
            content: "The deleted message is gone",
            trigger: ".o_message_list:not(:contains('tin cần xoá'))",
        },
        {
            content: "The other message stays",
            trigger: ".o_message_bubble:contains('tin giữ lại')",
        },
    ]),
});
