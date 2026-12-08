# zalo_chatbot — Odoo 19 Zalo Chatbot Management

**Module Version:** 19.0.1.0.0 (v1.1 spec)
**Status:** 🚧 In Development — TDD Cycles 1-8 done
**Spec:** [FRS-ZALO-CHATBOT-MANAGEMENT.md](../spec/FRS-ZALO-CHATBOT-MANAGEMENT.md)
**Gap Analysis:** [EVAL-ZALO-API-VS-FRS.md](../spec/EVAL-ZALO-API-VS-FRS.md)

---

## Tổng quan

Module quản lý chatbot Zalo cho Odoo 19. Cho phép nhiều nhân viên cùng truy cập, đọc và trả lời tin nhắn từ khách hàng (người ngoài hệ thống) thông qua giao diện hội thoại tập trung.

**Tính năng chính (theo FRS v1.1):**
- CRUD nhiều Zalo chatbot (Personal Bot + Zalo OA)
- Phân quyền theo user/group (Admin / Supervisor / Agent / Read-Only)
- Inbox realtime: kanban Open / Assigned / Waiting / Closed
- Conversation thread view (giống Odoo Discuss)
- Auto-assign: round_robin / load_balance / first_available
- Audit log mọi action
- Tuân thủ `message.unsupported.received` (user bảo vệ — NĐ13/2023/NĐ-CP)

**Đã loại bỏ** (do Zalo Bot Platform limitation, xem EVAL):
- ~~Typing indicator (khách gõ)~~
- ~~Read receipt ✓✓~~
- ~~Threading (reply-to)~~
- ~~File upload API~~ → workaround W1
- ~~User presence~~ → workaround W4

---

## Cấu trúc thư mục

```
zalo_chatbot/
├── __manifest__.py             # Module metadata
├── __init__.py                 # Top-level imports
├── README.md                   # File này
│
├── models/                     # ORM models
│   ├── __init__.py
│   ├── zalo_chatbot.py        # ✅ Cycle 1-4
│   ├── zalo_chatbot_member.py # ✅ Cycle 8
│   ├── zalo_chatbot_group_access.py  # ⏳ Cycle 9 (todo)
│   ├── zalo_conversation.py   # ✅ Cycle 5-6
│   ├── zalo_message.py        # ✅ Cycle 7
│   └── zalo_chatbot_audit.py  # ⏳ Cycle 10 (todo)
│
├── tests/                      # Unit tests (TDD)
│   ├── __init__.py
│   ├── test_zalo_chatbot.py        # Cycle 1-4
│   ├── test_zalo_conversation.py   # Cycle 5-6
│   ├── test_zalo_message.py        # Cycle 7
│   └── test_zalo_chatbot_member.py # Cycle 8
│
├── controllers/                # HTTP routes (todo)
├── services/                   # Zalo API wrapper (todo)
├── security/                   # ir.model.access.csv + record rules
├── views/                      # Form/Kanban views (todo)
└── data/                       # Cron jobs (todo)
```

---

## TDD Progress

### ✅ Cycles đã hoàn thành

| Cycle | Test File | Test Class | Implementation | Status |
|-------|-----------|------------|----------------|--------|
| **1** | `test_zalo_chatbot.py` | `TestZaloChatbotBasicCreate` (3 tests) | `zalo.chatbot` model với name/type/active | ✅ |
| **2** | `test_zalo_chatbot.py` | `TestZaloChatbotPersonalValidation` (1 test) | `_check_personal_token` constraint | ✅ |
| **3** | `test_zalo_chatbot.py` | `TestZaloChatbotOAValidation` (4 tests) | `_check_oa_credentials` constraint | ✅ |
| **4** | `test_zalo_chatbot.py` | `TestZaloChatbotWebhookSecret` (5 tests) | `_check_webhook_secret` constraint | ✅ |
| **5** | `test_zalo_conversation.py` | `TestZaloConversationBasicCreate` (2 tests) | `zalo.conversation` model | ✅ |
| **6** | `test_zalo_conversation.py` | `TestZaloConversationUniqueConstraint` (2 tests) | `_sql_constraints` UNIQUE | ✅ |
| **7** | `test_zalo_message.py` | `TestZaloMessageBasicCreate` (2 tests) | `zalo.message` model + state | ✅ |
| **7+** | `test_zalo_message.py` | `TestZaloMessageDirection` (2 tests) | `create()` override → update unread_count | ✅ |
| **7+** | `test_zalo_message.py` | `TestZaloMessageIdempotency` (1 test) | `message_id` UNIQUE | ✅ |
| **8** | `test_zalo_chatbot_member.py` | `TestZaloChatbotMemberBasic` (2 tests) | `zalo.chatbot.member` model | ✅ |
| **8+** | `test_zalo_chatbot_member.py` | `TestZaloChatbotMemberUnique` (2 tests) | member UNIQUE constraint | ✅ |

**Tổng: 26 tests passed (sau khi chạy)**

### ⏳ Cycles sẽ làm tiếp

| Cycle | Test target | Implementation |
|-------|-------------|----------------|
| **9** | `zalo.chatbot.group.access` | Per-group role + UNIQUE |
| **10** | `zalo.chatbot.audit` | Audit log khi action xảy ra |
| **11** | `ZaloChatbotService._get_user_role` | Resolve role từ member + group |
| **12** | Controller webhook verify secret | `/zalo/chatbot/webhook/<bot_id>` |
| **13** | Controller reply API | `/api/conversation/<id>/reply` |
| **14** | `process_incoming` service | Parse webhook + create conversation/message |
| **15** | `send_text` service | Call Zalo API + handle response |
| **16** | `send_photo` (W1 workaround) | Host qua Odoo + sendPhoto |
| **17** | Auto-assign `_pick_load_balance` | Cron job |
| **18** | Auto-assign `_pick_round_robin` | Cron job |
| **19** | Record rules security | Agent thấy conv của mình |
| **20** | Kanban inbox view | OWL component |
| **21** | Chat thread view | OWL component |
| **22** | bus.bus push realtime | Notification to OWL |

---

## Chạy tests

### Bước 1: Khởi động Odoo (nếu chưa chạy)

```bash
cd /Users/apple/Documents/Project/TaiHT_TT99
# Add zalo_connector to addons path nếu chưa có
python3 odoo/odoo-bin -c themes/odoo.conf -d theme_v2 \
  --addons-path=custom_addons,themes/backend/v2,zalo_connector
```

### Bước 2: Cài module + chạy tests

```bash
python3 odoo/odoo-bin -c themes/odoo.conf -d theme_v2 \
  -i zalo_chatbot \
  --test-enable \
  --stop-after-init \
  --log-level=test \
  --test-tags=zalo_chatbot
```

### Bước 3: Verify output

Expected output (khi tất cả tests pass):
```
INFO zalo_chatbot.models.test_zalo_chatbot: === Cycle 1: Basic Create ===
INFO zalo_chatbot: test_create_personal_bot_minimum_fields OK
INFO zalo_chatbot: test_create_oa_bot_minimum_fields OK
INFO zalo_chatbot: test_default_state_is_draft OK
...
Ran 26 tests in 5.234s

OK
```

### Bước 4: Chạy riêng từng cycle

```bash
# Chỉ chạy tests của Cycle 1
--test-tags=zalo_chatbot.TestZaloChatbotBasicCreate

# Chỉ chạy Cycle 5-6 (conversation)
--test-tags=zalo_chatbot.TestZaloConversationBasicCreate,zalo_chatbot.TestZaloConversationUniqueConstraint
```

---

## TDD Discipline Checklist

Khi implement mỗi cycle mới, đảm bảo:

- [ ] Viết test TRƯỚC, watch it FAIL (RED)
- [ ] Implement MINIMUM code để pass test (GREEN)
- [ ] KHÔNG sửa test để pass implementation
- [ ] Chạy lại toàn bộ tests, đảm bảo tất cả vẫn xanh
- [ ] Refactor nếu cần, giữ tests xanh
- [ ] Commit với message rõ ràng (vd: `[GREEN] Cycle 7: zalo.message model`)

**Iron Law:** NO PRODUCTION CODE WITHOUT A FAILING TEST FIRST.

---

## Dependencies

| Module | Version | Purpose |
|--------|---------|---------|
| `base` | 19.0 | Standard |
| `mail` | 19.0 | mail.thread pattern |
| `bus` | 19.0 | Realtime bus notification |
| `queue_job` | 19.0 (OCA) | Async webhook processing |

**Python libs:** `requests`, `cryptography`

---

## Roadmap (4 phases)

| Phase | Thời gian | Nội dung |
|-------|-----------|----------|
| **Phase 1: MVP** | Done (8 cycles) | 4 models cơ bản + constraints |
| **Phase 2: Multi-user** | 2 tuần | Audit log + permission + group access |
| **Phase 3: Realtime** | 2 tuần | Webhook controller + bus + OWL |
| **Phase 4: Polish** | 1 tuần | Views + dashboard + auto-assign cron |

---

## Liên kết

- **Spec đầy đủ:** `../spec/FRS-ZALO-CHATBOT-MANAGEMENT.md`
- **BRD:** `../spec/BRD-ZALO-CHATBOT-MANAGEMENT.md`
- **Gap analysis (5 features bị loại bỏ):** `../spec/EVAL-ZALO-API-VS-FRS.md`
- **Zalo Bot API Reference:** `../spec/ZALO-BOT-API-REFERENCE.md`
- **Module spec gốc:** `../spec/ODOO-INTEGRATION-ARCHITECTURE.md`

---

## Tác giả

**TT99 Developer** — 2026-06-05
Theo phương pháp TDD (Test-Driven Development).
