# -*- coding: utf-8 -*-
"""Test rằng mobile CSS asset được load.

TDD Cycle 28: SCSS cho mobile viewport.
Spec: FRS §5 (mobile responsive).

Verify file SCSS tồn tại trong static/src/scss/ và được load qua manifest.
"""

import os

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'zalo_chatbot')
class TestMobileCSSAsset(TransactionCase):
    """Cycle 28: Verify CSS asset được register."""

    def test_mobile_scss_file_exists(self):
        """File SCSS phải tồn tại trong static/src/scss/."""
        module_path = os.path.dirname(os.path.dirname(__file__))
        scss_path = os.path.join(
            module_path, 'static', 'src', 'scss', 'zalo_chatbot_mobile.scss'
        )
        self.assertTrue(
            os.path.exists(scss_path),
            f"SCSS file phải tồn tại: {scss_path}"
        )

    def test_manifest_references_scss(self):
        """__manifest__.py phải reference file SCSS trong assets section."""
        # tests/ is the current dir; go up to module root
        module_path = os.path.dirname(os.path.dirname(__file__))
        manifest_path = os.path.join(module_path, '__manifest__.py')

        with open(manifest_path, 'r') as f:
            content = f.read()

        self.assertIn('assets', content)
        self.assertIn('zalo_chatbot_mobile.scss', content)
        self.assertIn('web.assets_backend', content)
