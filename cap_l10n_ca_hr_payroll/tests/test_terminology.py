import importlib.util
import re

import polib

from odoo.tests import TransactionCase, tagged
from odoo.tools import sql
from odoo.tools.misc import file_path

from odoo.addons.cap_l10n_ca_hr_payroll import uninstall_hook

FR_CA = 'fr_CA'
FRANCE_PAYSLIP = re.compile(r'\bbulletins?\b|\bfiches? de paie\b', re.I)

# French the Québec rules would rewrite, kept on purpose (msgid start: reason).
KEPT = {
    # « congé payé d'une durée équivalente »: the wording of the Act respecting labour standards,
    # s. 55, for banked overtime (the rules read it as France's « congés payés », i.e. vacation)
    'Employees can bank their overtime as paid time off': 'LNT s. 55',
    'What the employee chose for their overtime': 'LNT s. 55',
    # « remise à la valeur officielle »: the verb remettre, not a discount
    '\nCanadian payroll rules for Odoo Payroll': 'remettre',
}


def _quebec_rules():
    """cap_fr_ca's rule engine (pure Python), or None when cap_fr_ca is not in the addons path."""
    try:
        path = file_path('cap_fr_ca/lib/fr_ca_rules.py')
    except FileNotFoundError:
        return None
    spec = importlib.util.spec_from_file_location('cap_fr_ca_rules_for_tests', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@tagged('post_install', '-at_install', 'cap_ca_payroll')
class TestQuebecTerminology(TransactionCase):
    """A Québec user reads Québec French: « talon de paie », never France's « bulletin de paie »."""

    def _entries(self):
        for module in ('cap_l10n_ca_hr_payroll', 'cap_l10n_ca_hr_payroll_account'):
            for entry in polib.pofile(file_path(f'{module}/i18n/fr_CA.po')):
                if entry.msgstr and not entry.obsolete:
                    yield module, entry

    def test_our_french_never_says_bulletin_or_fiche_de_paie(self):
        france = [(module, entry.msgstr[:80]) for module, entry in self._entries()
                  if FRANCE_PAYSLIP.search(entry.msgstr)]
        self.assertEqual(france, [])

    def test_our_french_passes_the_quebec_terminology_rules(self):
        rules = _quebec_rules()
        if not rules:
            self.skipTest('cap_fr_ca (Québec terminology rules) is not in the addons path')
        france = []
        for module, entry in self._entries():
            if any(entry.msgid.startswith(start) for start in KEPT):
                continue
            new, changed, flags = rules.rewrite(entry.msgstr, entry.msgid)
            if new != entry.msgstr or flags:
                france.append((module, changed, flags, entry.msgstr[:80]))
        self.assertEqual(france, [])

    def test_kept_exceptions_still_exist(self):
        """An exception whose string is gone must leave the list, or it would hide a new one."""
        msgids = [entry.msgid for _module, entry in self._entries()]
        for start in KEPT:
            self.assertTrue(any(msgid.startswith(start) for msgid in msgids), start)

    def test_legal_value_sources_are_read_in_quebec_french(self):
        self.env['res.lang']._activate_lang(FR_CA)
        self.env['ir.module.module'].search([('name', '=', 'cap_l10n_ca_hr_payroll')])._update_translations(FR_CA)
        parameter = self.env.ref('cap_l10n_ca_hr_payroll.rule_parameter_ca_pension_exemption')
        self.assertIn('Source:', parameter.with_context(lang='en_US').description)
        french = parameter.with_context(lang=FR_CA).description
        self.assertIn('Source :', french)
        self.assertIn('ARC', french)
        # every shipped source has its French
        parameters = self.env['hr.rule.parameter'].search([('code', '=like', 'cap_ca_%')])
        english = parameters.filtered(lambda p: 'Source:' in (p.with_context(lang=FR_CA).description or ''))
        self.assertFalse(english, english.mapped('code'))

    def test_uninstall_gives_payroll_its_plain_text_descriptions_back(self):
        parameter = self.env.ref('cap_l10n_ca_hr_payroll.rule_parameter_ca_pension_exemption')
        english = parameter.with_context(lang='en_US').description
        self.env.flush_all()
        uninstall_hook(self.env)
        self.assertEqual(sql.table_columns(self.env.cr, 'hr_rule_parameter')['description']['udt_name'], 'text')
        self.env.cr.execute("SELECT description FROM hr_rule_parameter WHERE id = %s", [parameter.id])
        self.assertEqual(self.env.cr.fetchone()[0], english)
