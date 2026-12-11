/** @odoo-module **/

import { registry } from "@web/core/registry";
import { steps17 } from "./tour_compat";

// What an agent sees on the chat screen.
registry.category("web_tour.tours").add("zalo_chat_screen_tour", {
    test: true,
    steps: () => steps17([
        {
            content: "Open the chat screen",
            trigger: "button[name='action_open_chat_thread']",
            run: "click",
        },
        {
            content: "The header names the customer, the bot and the state",
            trigger: ".o_zalo_chat_header:contains('Khách UI'):contains('UI bot') .o_zalo_state_open",
        },
        {
            content: "Messages are grouped by day",
            trigger: ".o_zalo_day_separator",
        },
        {
            content: "The day label stays at the top while scrolling",
            trigger: ".o_zalo_day_separator",
            run() {
                if (getComputedStyle(this.anchor).position !== "sticky") {
                    throw new Error("day separator is not sticky");
                }
            },
        },
        {
            content: "Each message shows its time",
            trigger: ".o_message_bubble .o_zalo_msg_time",
        },
        {
            content: "The customer's :d reads as an emoji",
            trigger: ".o_message_bubble:contains('😄')",
        },
        {
            content: "The agent's name heads their messages",
            trigger: ".o_zalo_msg_author:contains('Mitchell Admin')",
        },
        {
            content: "A refused message says why",
            trigger: ".o_zalo_msg_error:contains('Ảnh không hợp lệ')",
        },
        {
            content: "A document shows as a card with its name and size",
            trigger: ".o_zalo_file_card:contains('bao-gia.pdf'):contains('KB')",
        },
        {
            content: "Bubbles are painted (the colours come from Odoo's SCSS variables)",
            trigger: ".o_zalo_msg_outgoing .o_message_bubble",
            run() {
                const style = getComputedStyle(this.anchor);
                if (style.backgroundColor === "rgba(0, 0, 0, 0)" || style.borderTopStyle === "none") {
                    throw new Error(`unpainted bubble: ${style.backgroundColor} / ${style.borderTopStyle}`);
                }
            },
        },
        {
            content: "The composer sits at the bottom of the screen",
            trigger: ".o_zalo_chatbot_composer",
            run() {
                const gap = window.innerHeight - this.anchor.getBoundingClientRect().bottom;
                if (gap > 40) {
                    throw new Error(`composer floats ${gap}px above the bottom`);
                }
            },
        },
    ]),
});
