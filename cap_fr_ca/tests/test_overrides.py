import glob
import os
import re
from unittest.mock import patch

import polib

from odoo.tests import TransactionCase, tagged
from odoo.tools import translate
from odoo.tools.misc import file_path

from odoo.addons.cap_fr_ca.models.ir_module import APPLY_ALL_PARAM
from odoo.addons.cap_fr_ca.overrides import (
    LANG, _standard_get_code_translations, apply_view_copies, clear_code_caches, override_path,
)

PLACEHOLDER_RE = re.compile(r'%\([^)]*\)[a-zA-Z]|%[sdif]|\{\{.*?\}\}|\$\{[^}]*\}|\{[^{}\s]*\}')


@tagged('post_install', '-at_install')
class TestQuebecOverrides(TransactionCase):
    """The Québec overrides reach records, Python and JavaScript strings, and survive reloads."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if LANG not in dict(cls.env['res.lang'].get_installed()):
            cls.env['res.lang']._activate_lang(LANG)
            cls.env['ir.module.module'].search([('name', 'in', ('base', 'web'))])._update_translations(LANG)
        cls.Fields = cls.env['ir.model.fields'].with_context(lang=LANG)
        cls.base = cls.env['ir.module.module'].search([('name', '=', 'base')])

    def _partner_email_label(self):
        self.env.invalidate_all()
        return self.Fields._get('res.partner', 'email').field_description

    def tearDown(self):
        clear_code_caches()
        super().tearDown()

    def test_field_label_is_quebec(self):
        self.assertEqual(self._partner_email_label(), 'Courriel')

    def test_terms_come_back_after_odoo_reloads_the_standard_translations(self):
        # what Settings > Languages > Update, a module upgrade or a new app install do
        self.base._update_translations(LANG, overwrite=True)
        self.assertEqual(self._partner_email_label(), 'Courriel')

    def test_pending_full_apply_runs_when_the_registry_loads(self):
        field = self.Fields._get('res.partner', 'email')
        field.update_field_translations('field_description', {LANG: 'E-mail'})
        self.assertEqual(self._partner_email_label(), 'E-mail')
        ICP = self.env['ir.config_parameter'].sudo()
        ICP.set_bool(APPLY_ALL_PARAM, True)
        # the registry is not ready yet while Odoo calls the hooks at the end of its loading
        with patch.object(self.registry, 'ready', False):
            self.env['ir.module.module']._register_hook()
        self.assertEqual(self._partner_email_label(), 'Courriel')
        self.assertFalse(ICP.get_bool(APPLY_ALL_PARAM))

    def test_field_label_saved_while_a_full_apply_is_pending_is_kept(self):
        # e.g. after Settings > Languages > Update, before the next restart: saving a label makes
        # Odoo re-setup the loaded registry and call the hooks again
        ICP = self.env['ir.config_parameter'].sudo()
        ICP.set_bool(APPLY_ALL_PARAM, True)
        field = self.Fields._get('res.partner', 'email')
        field.update_field_translations('field_description', {LANG: 'E-mail'})
        self.assertEqual(self._partner_email_label(), 'E-mail')
        self.assertTrue(ICP.get_bool(APPLY_ALL_PARAM))

    def test_python_string_is_quebec(self):
        clear_code_caches()
        source = 'A valid email is required for find_or_create to work properly.'
        translated = translate.code_translations.get_python_translations('base', LANG)[source]
        self.assertIn('courriel', translated)

    def test_javascript_string_is_quebec(self):
        clear_code_caches()
        messages = translate.code_translations.get_web_translations('web', LANG)['messages']
        self.assertIn({'id': 'Email', 'string': 'Courriel'}, [dict(m) for m in messages])

    def test_other_languages_keep_odoo_text(self):
        def python_filter(row):
            return row.get('value') and translate.PYTHON_TRANSLATION_COMMENT in row['comments']
        standard = _standard_get_code_translations('base', 'fr_BE', python_filter)
        wrapped = translate.CodeTranslations._get_code_translations('base', 'fr_BE', python_filter)
        self.assertEqual(standard, wrapped)

    def test_field_label_odoo_left_english_gets_our_translation(self):
        self.env.invalidate_all()
        label = self.Fields._get('ir.model.fields', 'allowed_index_types').field_description
        self.assertEqual(label, "Types d'index autorisés")

    def test_python_string_odoo_left_english_gets_our_translation(self):
        clear_code_caches()
        translations = translate.code_translations.get_python_translations('base', LANG)
        self.assertEqual(translations.get('There is no IBAN code.'), "Il n'y a pas de code IBAN.")

    def test_javascript_string_odoo_left_english_gets_our_translation(self):
        clear_code_caches()
        messages = translate.code_translations.get_web_translations('web', LANG)['messages']
        self.assertIn({'id': 'Deselect all', 'string': 'Tout désélectionner'}, [dict(m) for m in messages])

    def test_chart_of_accounts_names_reach_the_chart_loader(self):
        # the chart loader translates taxes, tax groups... through the module's Python translations
        if not self.env['ir.module.module'].search_count([('name', '=', 'account'), ('state', '=', 'installed')]):
            self.skipTest('account is not installed')
        clear_code_caches()
        translations = translate.code_translations.get_python_translations('account', LANG)
        self.assertEqual(translations.get('Tax 15%'), 'Taxe 15%')

    def test_runtime_view_copy_gets_quebec_terms(self):
        terms = {row['src']: row['value'] for row in translate.PoFileReader(override_path('base'))
                 if row.get('type') == 'model_terms' and row.get('imd_model') == 'ir.ui.view'}
        source = next(src for src, value in terms.items() if 'courriel' in value.lower() and '<' not in src)
        view = self.env['ir.ui.view'].create({
            'name': 'cap_fr_ca test copy', 'type': 'qweb',
            'arch': f'<t t-name="cap_fr_ca.test_copy"><p>{source}</p></t>',
        })
        view.update_field_translations('arch_db', {LANG: {source: 'Votre e-mail'}})
        apply_view_copies(self.env, ['base'])
        self.env.invalidate_all()
        self.assertIn(terms[source], view.with_context(lang=LANG).arch_db)

    def test_runtime_view_copy_keeps_terms_without_france_words(self):
        # an English term can have several translations depending on the view it comes from: a
        # copy keeps whatever French it has unless that French holds a France term
        other = 'Visible to all groups'
        terms = {row['src']: row['value'] for row in translate.PoFileReader(override_path('base'))
                 if row.get('type') == 'model_terms' and row.get('imd_model') == 'ir.ui.view'}
        self.assertIn(other, terms)
        view = self.env['ir.ui.view'].create({
            'name': 'cap_fr_ca test copy', 'type': 'qweb',
            'arch': f'<t t-name="cap_fr_ca.test_copy_2"><p>Email</p><p>{other}</p></t>',
        })
        view.update_field_translations('arch_db', {LANG: {'Email': 'E-mail', other: 'Vu par tous'}})
        apply_view_copies(self.env, ['base'])
        self.env.invalidate_all()
        arch = view.with_context(lang=LANG).arch_db
        self.assertIn('Vu par tous', arch)
        self.assertNotIn(terms[other], arch)

    def test_every_override_keeps_the_placeholders(self):
        folder = os.path.dirname(file_path('cap_fr_ca/i18n_overrides/base.po'))
        broken = []
        for path in glob.glob(os.path.join(folder, '*.po')):
            for entry in polib.pofile(path):
                if sorted(PLACEHOLDER_RE.findall(entry.msgid)) != sorted(PLACEHOLDER_RE.findall(entry.msgstr)):
                    broken.append(f'{os.path.basename(path)}: {entry.msgid!r}')
        self.assertFalse(broken, '\n'.join(broken[:20]))
