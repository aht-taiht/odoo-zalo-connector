# -*- coding: utf-8 -*-
"""Tests for ZaloChatbotAttachmentList component (C23-C24)."""
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestAttachmentListComponent(TransactionCase):
    """C23-C24: attachment_list component renders images + files correctly."""

    def _read_file(self, path):
        with open(path) as f:
            return f.read()

    def test_attachment_list_js_exists(self):
        """attachment_list.js file exists."""
        import os
        path = '/Users/apple/Documents/Project/TaiHT_TT99/zalo_connector/addons/zalo_chatbot/static/src/views/chat_thread/attachment_list.js'
        self.assertTrue(os.path.exists(path))

    def test_attachment_list_xml_exists(self):
        """attachment_list.xml file exists."""
        import os
        path = '/Users/apple/Documents/Project/TaiHT_TT99/zalo_connector/addons/zalo_chatbot/static/src/views/chat_thread/attachment_list.xml'
        self.assertTrue(os.path.exists(path))

    def test_attachment_list_exports_class(self):
        """attachment_list.js exports ZaloChatbotAttachmentList class."""
        content = self._read_file('/Users/apple/Documents/Project/TaiHT_TT99/zalo_connector/addons/zalo_chatbot/static/src/views/chat_thread/attachment_list.js')
        self.assertIn('export class ZaloChatbotAttachmentList', content)
        self.assertIn('static template = "zalo_chatbot.AttachmentList"', content)
        self.assertIn('isImage', content)

    def test_attachment_list_xml_renders_images_and_files(self):
        """XML has t-if for isImage + t-else for file."""
        import defusedxml.ElementTree as ET
        path = '/Users/apple/Documents/Project/TaiHT_TT99/zalo_connector/addons/zalo_chatbot/static/src/views/chat_thread/attachment_list.xml'
        tree = ET.parse(path)
        root = tree.getroot()
        # Should have t-if isImage
        xml_str = ET.tostring(root, encoding='unicode')
        self.assertIn('isImage', xml_str)
        # Should have <img> tag for images
        self.assertIn('<img', xml_str)
        # Should have download attribute for files
        self.assertIn('download', xml_str)

    def test_message_list_imports_attachment_list(self):
        """message_list.js imports ZaloChatbotAttachmentList."""
        content = self._read_file('/Users/apple/Documents/Project/TaiHT_TT99/zalo_connector/addons/zalo_chatbot/static/src/views/chat_thread/message_list.js')
        self.assertIn('ZaloChatbotAttachmentList', content)
        # Should NOT be null (must be real import)
        self.assertNotIn('ZaloChatbotAttachmentList: null', content)

    def test_manifest_includes_attachment_list_assets(self):
        """__manifest__.py assets include attachment_list.js and .xml."""
        manifest = self._read_file('/Users/apple/Documents/Project/TaiHT_TT99/zalo_connector/addons/zalo_chatbot/__manifest__.py')
        self.assertIn('attachment_list.js', manifest)
        self.assertIn('attachment_list.xml', manifest)
