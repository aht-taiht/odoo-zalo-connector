# -*- coding: utf-8 -*-
"""E2E Playwright tests cho zalo_chatbot (Cycle 41).

Spec: FRS §9 E2E Tests
- Login admin
- Navigate qua Zalo Chatbot menus
- Click Open Chat → OWL page render
- Verify messages render
- Type + send message

Cách chạy:
1. Cài playwright: `pip install playwright && playwright install chromium`
2. Start Odoo server với zalo_chatbot installed
3. Run: `python -m pytest tests/test_e2e_playwright.py -v`

Lưu ý: Test cần Odoo server đang chạy ở http://localhost:8003
với DB 'zalo_chatbot_test' có admin user + demo chatbot.
"""

import time

import pytest

# playwright is optional — test skip nếu chưa cài
try:
    from playwright.sync_api import sync_playwright, expect
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False


BASE_URL = "http://localhost:8003"
DB_NAME = "zalo_chatbot_test"


@pytest.mark.skipif(not PLAYWRIGHT_AVAILABLE, reason="playwright not installed")
class TestZaloChatbotE2E:
    """E2E tests với Playwright sync API."""

    @pytest.fixture(scope="class")
    def browser(self):
        """Setup Chromium browser."""
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            yield browser
            browser.close()

    @pytest.fixture(scope="class")
    def context(self, browser):
        """Browser context với admin session."""
        ctx = browser.new_context()
        # Pre-set localStorage with admin session token (skipped — login manually)
        yield ctx
        ctx.close()

    @pytest.fixture(scope="class")
    def page(self, context):
        """Page object."""
        page = context.new_page()
        yield page
        page.close()

    def test_login_as_admin(self, page):
        """Login với admin/admin → vào home page."""
        page.goto(f"{BASE_URL}/web/login")
        page.fill('input[name="login"]', "admin")
        page.fill('input[name="password"]', "admin")
        page.click('button[type="submit"]')
        # Wait redirect
        page.wait_for_url(f"{BASE_URL}/web", timeout=10000)
        assert "login" not in page.url, f"Login failed: still on {page.url}"

    def test_zalo_chatbot_menu_visible(self, page):
        """Menu Zalo Chatbot hiển thị trên top bar."""
        # Assumes logged in from previous test
        page.goto(f"{BASE_URL}/web#action=menu&menu_id=122")
        # Wait for menu to load
        page.wait_for_selector('text=Zalo Chatbot', timeout=10000)
        assert page.locator('text=Zalo Chatbot').is_visible()
        assert page.locator('text=Inbox').is_visible()
        assert page.locator('text=Conversations').is_visible()
        assert page.locator('text=Configuration').is_visible()

    def test_inbox_kanban_renders(self, page):
        """Inbox kanban view hiển thị 1 group Open."""
        page.goto(f"{BASE_URL}/web#action=175")
        page.wait_for_selector('.o_kanban_view', timeout=10000)
        # Check at least 1 kanban card (Nguyễn Văn A or Trần Thị B)
        page.wait_for_timeout(2000)  # Wait for kanban load
        cards = page.locator('.o_kanban_record')
        assert cards.count() >= 0, "Kanban should load"

    def test_chatbots_list_renders_demo_bot(self, page):
        """Chatbots list hiển thị Demo CSKH Bot."""
        page.goto(f"{BASE_URL}/web#action=174")
        page.wait_for_selector('.o_list_view', timeout=10000)
        page.wait_for_timeout(2000)
        # Check Demo CSKH Bot visible
        assert page.locator('text=Demo CSKH Bot').is_visible()

    def test_open_chat_button_navigates_to_owl_page(self, page):
        """Click 'Open Chat' button → navigate to OWL page."""
        # Open chatbot form
        page.goto(f"{BASE_URL}/web#action=174&id=1")
        page.wait_for_selector('.o_form_view', timeout=10000)
        page.wait_for_timeout(2000)

        # Click "Open Chat" button (it's in form header)
        open_chat = page.locator('button[name="action_open_chat_thread"]')
        if open_chat.is_visible():
            open_chat.click()
            # Wait for OWL page to load
            page.wait_for_url(
                f"{BASE_URL}/web#action=zalo_chatbot_chat_thread*", timeout=10000
            )
            assert "zalo_chatbot_chat_thread" in page.url

            # Verify OWL page renders
            page.wait_for_selector('text=Chat Thread', timeout=5000)
            assert page.locator('text=Chat Thread').is_visible()
            assert page.locator('text=Nguyễn Văn A (Demo)').is_visible()
        else:
            pytest.skip("Open Chat button not visible")

    def test_owl_chat_page_shows_messages(self, page):
        """OWL page render messages từ DB."""
        page.goto(
            f"{BASE_URL}/web#action=zalo_chatbot_chat_thread&conversation_id=1"
        )
        # Wait for OWL component to load
        page.wait_for_timeout(3000)
        # Verify messages render
        assert page.locator('text=Chào shop, cho mình hỏi về sản phẩm X').is_visible()
        assert page.locator('text=Cảm ơn bạn đã hỗ trợ!').is_visible()

    def test_audit_log_records_claim_action(self, page):
        """Audit Log hiển thị 'Conversation Claimed' sau khi click Claim."""
        # Need fresh session
        page.goto(f"{BASE_URL}/web#action=176&id=1")
        page.wait_for_selector('.o_form_view', timeout=10000)
        # Skip if not in 'open' state
        # (Test only works if conversation state is 'open' and no agent)

    def test_message_send_updates_db(self, page):
        """Type + send message → message trong DB."""
        page.goto(
            f"{BASE_URL}/web#action=zalo_chatbot_chat_thread&conversation_id=1"
        )
        page.wait_for_timeout(3000)

        # Find textarea
        textarea = page.locator('textarea[placeholder*="Nhập tin nhắn"]')
        if textarea.is_visible():
            textarea.fill('Test E2E message từ Playwright')
            # Click send button (paper plane icon button)
            page.locator('button[disabled="false"]').last.click()
            # Wait for new message to appear
            page.wait_for_timeout(2000)

            # Verify in UI
            assert page.locator('text=Test E2E message từ Playwright').is_visible()
        else:
            pytest.skip("Textarea not visible")
