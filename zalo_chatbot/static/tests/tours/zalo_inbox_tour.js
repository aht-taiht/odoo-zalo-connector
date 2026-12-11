/** @odoo-module **/

import { registry } from "@web/core/registry";
import { steps17 } from "./tour_compat";

// The Inbox shows conversations as cards, and as rows in the list.
registry.category("web_tour.tours").add("zalo_inbox_tour", {
    test: true,
    steps: () => steps17([
        {
            content: "The customer's card is in the Open column",
            trigger: ".o_kanban_group:contains('Open') .o_kanban_record:contains('Khách hộp thư')",
        },
        {
            content: "The card shows the VIP badge and the last message",
            trigger: ".o_kanban_record:contains('Khách hộp thư') .badge:contains('VIP')",
        },
        {
            content: "and the last message",
            trigger: ".o_kanban_record:contains('Khách hộp thư'):contains('Cho mình hỏi giá')",
        },
        {
            content: "Switch to the list",
            trigger: ".o_switch_view.o_list",
            run: "click",
        },
        {
            content: "The conversation is a row of the list",
            trigger: ".o_list_view .o_data_row:contains('Khách hộp thư')",
        },
    ]),
});
