/** @odoo-module **/

import { registry } from "@web/core/registry";
import { steps17 } from "./tour_compat";

// A stored sticker shows once: the stored copy, not Zalo's as well.
registry.category("web_tour.tours").add("zalo_sticker_shown_once_tour", {
    test: true,
    steps: () => steps17([
        {
            content: "Open the chat screen",
            trigger: "button[name='action_open_chat_thread']",
            run: "click",
        },
        {
            content: "The sticker shows its stored copy",
            trigger: ".o_message_bubble img[src^='/web/image/']",
        },
        {
            content: "and not Zalo's copy too",
            trigger: ".o_message_list:not(:has(img[src*='oasticker']))",
        },
    ]),
});
