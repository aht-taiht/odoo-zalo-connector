# Zalo for Odoo

Odoo modules for working with Zalo customers. Each Odoo series is a branch (`20.0` here); modules sit at
the root of the branch.

| Module | What it does | Depends on |
|---|---|---|
| `zalo_chatbot` | Shared inbox for a Zalo Bot Platform bot: webhook intake, per-bot roles, auto-assignment, Discuss integration, audit log | `mail`, `bus`, `queue_job` (OCA) |

Store page: <https://apps.odoo.com/apps/modules/20.0/zalo_chatbot> · Related: [Zalo SSO Login](https://apps.odoo.com/apps/modules/19.0/zalo_sso)

## Setup

1. Install [`queue_job`](https://github.com/OCA/queue) and run its job runner:
   `server_wide_modules = web,queue_job` and `workers > 0` in the Odoo configuration.
   Incoming webhooks are processed as jobs; without the runner they wait in the queue.
   `queue_job` 20.0 needs the Python package `openupgradelib`.
2. Install `zalo_chatbot`. The administrator gets the *Zalo Chatbot / Admin* group.
3. Create the bot on Zalo ([Zalo's guide](https://bot.zapps.me/docs/create-bot/)): in the Zalo app,
   open the Official Account *Zalo Bot Manager*, tap *Tạo bot* in its chat menu and name the bot with
   the "Bot" prefix. Zalo sends the **Bot Token** in a chat message.
4. In *Zalo Chatbot → Configuration → Chatbots*, create a *Personal Bot*: bot token, a webhook secret
   (8–256 characters), the people or groups who work on it, then **Test Connection** and
   **Register Webhook**. The webhook URL is built from `web.base.url` and must be public HTTPS:
   Zalo refuses localhost and private IPs.

Zalo Official Account (OA) bots are not supported yet. The *Zalo Chatbot* feature of Official
Accounts ([scripted auto-replies in oa.zalo.me](https://oa.zalo.me/home/documents/vie/guides/huong-dan-su-dung-zalo-chatbot))
is a different tool; this module does not connect to it.

## Access model

- A role on a bot (Admin, Supervisor, Agent, Read-only), given to a user or to a group, decides
  what that person sees. Giving a role also gives the matching *Zalo Chatbot* group (a bot Admin
  gets the Supervisor group). The global *Admin* group — every bot of the company, bot
  configuration — is assigned by hand in the user settings.
- Access follows the role on each bot: agents see the conversations assigned to them and unassigned
  ones and change only their own; read-only members see what is assigned to them; supervisors and
  admins of a bot see all of that bot's. A supervisor of one bot is only an agent on another where
  that is their role; archived members and inactive access groups open nothing. Messages follow
  their conversation and are written by the module only.
- State and assignment change through the conversation's buttons; changing the assignee on the
  form assigns through the same checks (eligible agent, audit, Discuss channel).
- With an assignment mode on the bot, a customer's message assigns a conversation nobody handles.
- The global Zalo Admin group is admin of every bot.
- Bot tokens and secrets are readable by Zalo administrators only.
- Supervisors and Admins of a bot can delete a message from Odoo (trash icon in the chat). Its files,
  its copy in Discuss and the webhook payload kept by its queue job are deleted too; the audit log
  records who deleted which kind of message, not what it said. Zalo keeps the customer's copy: the
  Bot API has no way to recall a message.
- Deleting a conversation (Admins) deletes its messages the same way, and its Discuss channel.

Sharing a bot: paste its share link from the Zalo app in **Chat Link** on the bot form; Odoo draws the
QR code to print or post. Zalo's Bot API returns no link or QR code for a bot.
- The webhook refuses calls without the bot's secret (and with a wrong `X-Bot-Signature` when Zalo
  sends one). A bot without a secret accepts nothing.
- Replies upload pictures (sendPhoto, JPEG/PNG/WebP up to 10 MB) and documents (sendFile, up to
  50 MB, Zalo's list of types) to Zalo: no public link to an Odoo file is made. Upgrading to 2.4.0
  withdraws the links earlier versions made for pictures.
- Customer pictures are private attachments of the conversation, downloaded only from Zalo media
  domains (system parameter `zalo_chatbot.media_domains`).

## Upgrading from 1.x

Version 1.x created a demo bot on every install whose webhook secret is in the public source. The
2.0 migration clears that secret and archives the bot when it still has the placeholder token.
Access is now limited to people with a role on a bot: check the *Access Control* tab of your bots
after upgrading.

## Tests

```bash
odoo-bin --addons-path=<odoo>/addons,<queue_job>,<this repo> -d <test db> \
  -i zalo_chatbot --test-enable --stop-after-init --test-tags=/zalo_chatbot
```

License: LGPL-3. Author: RobertHoang — <https://innovasol.tech>
