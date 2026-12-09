from unittest.mock import MagicMock, patch

import requests

from odoo.tests import TransactionCase, tagged

from odoo.addons.cap_fr_ca_demo.hooks import LANG
from odoo.addons.cap_fr_ca_demo_ai import website_text
from odoo.addons.cap_fr_ca_demo_ai.models import demo_data

HOME = """<html><head><title>Boulangerie Test</title>
<meta name="description" content="Pains artisanaux à Montréal"></head>
<body><nav><a href="/a-propos">À propos</a><a href="/panier">Panier</a></nav>
<h1>Nos pains</h1><p>Levain, baguettes et viennoiseries depuis 1998.</p>
<script>var tracking = 1;</script></body></html>"""
ABOUT = "<html><body><h2>Notre histoire</h2><p>Trois générations de boulangers.</p></body></html>"


def fake_get(url, **kwargs):
    response = MagicMock(headers={'Content-Type': 'text/html; charset=utf-8'})
    response.text = ABOUT if url.endswith('/a-propos') else HOME
    return response


@tagged('post_install', '-at_install')
class TestWebsiteText(TransactionCase):
    """The prospect's website is read for the AI: home page and its "about" page."""

    def test_home_and_about_pages_are_read_without_scripts(self):
        with patch.object(website_text.requests, 'get', side_effect=fake_get) as get:
            text = website_text.fetch_website_text('boulangerie.example.com')
        self.assertIn('Levain, baguettes', text)
        self.assertIn('Pains artisanaux à Montréal', text)
        self.assertIn('Trois générations', text)  # the "À propos" page
        self.assertNotIn('tracking', text)
        self.assertEqual(get.call_args_list[0].args[0], 'https://boulangerie.example.com')
        self.assertNotIn('https://boulangerie.example.com/panier', [c.args[0] for c in get.call_args_list])

    def test_unreachable_site_gives_no_text(self):
        # the expected warning is captured: logged during a test, Odoo.sh flags the build
        with patch.object(website_text.requests, 'get', side_effect=requests.ConnectionError('down')), \
                self.assertLogs(website_text._logger, 'WARNING') as logs:
            self.assertEqual(website_text.fetch_website_text('https://down.example.com'), '')
        self.assertIn('cannot read https://down.example.com', logs.output[0])

    def test_only_web_addresses_are_read(self):
        with patch.object(website_text.requests, 'get') as get:
            self.assertEqual(website_text.fetch_website_text('file:///etc/passwd'), '')
        get.assert_not_called()


@tagged('post_install', '-at_install')
class TestQuebecDemoDataAI(TransactionCase):
    """A Canadian Demo Data AI demo is generated for Québec."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['api.key'].create({'name': 'test-key'})
        cls.canada = cls.env.ref('base.ca')
        cls.quebec = cls.env.ref('base.state_ca_qc')
        cls.demo = cls.env['demo.data'].create({
            'name': 'Boulangerie Test', 'country_id': cls.canada.id,
            'website_url': 'https://boulangerie.example.com',
            'business_sector': 'Bakery', 'influence': 'Local', 'average_customer': 'Families',
        })
        cls.french_demo = cls.env['demo.data'].create({
            'name': 'Boulangerie Paris', 'country_id': cls.env.ref('base.fr').id,
            'website_url': 'https://paris.example.com',
            'business_sector': 'Bakery', 'influence': 'Local', 'average_customer': 'Families',
        })

    def test_canadian_demo_asks_the_ai_for_quebec_french_and_the_website_facts(self):
        with patch.object(website_text, 'fetch_website_text', return_value='Pains au levain') as fetch:
            info = self.demo._synthesize_info()
            self.demo._synthesize_info()  # both prompts: the site is read once
        self.assertIn('Québec French', info)
        self.assertIn('TPS', info)
        self.assertIn('Pains au levain', info)
        fetch.assert_called_once_with('https://boulangerie.example.com')

    def test_other_countries_get_the_website_facts_only(self):
        with patch.object(website_text, 'fetch_website_text', return_value='Pains de Paris'):
            info = self.french_demo._synthesize_info()
        self.assertNotIn('Québec French', info)
        self.assertIn('Pains de Paris', info)

    def test_generated_canadian_contacts_are_in_quebec_french(self):
        self.env['res.lang']._activate_lang(LANG)
        action = self.env['module.load.action'].new({'demo_data_id': self.demo.id})
        self.assertEqual(action._partner_lang('Canada'), LANG)

    def test_contacts_of_a_french_demo_keep_demo_data_ai_language(self):
        action = self.env['module.load.action'].new({'demo_data_id': self.french_demo.id})
        self.assertEqual(action._partner_lang('France'), 'fr_FR')

    def test_company_wizard_proposes_quebec_for_canada(self):
        wizard = self.env['demo.data.wizard'].new({'name': 'X', 'country_id': self.canada.id,
                                                   'demo_data_id': self.demo.id})
        self.assertEqual(wizard.state_id, self.quebec)
        wizard.country_id = self.env.ref('base.fr')
        self.assertFalse(wizard.state_id)

    def test_company_created_by_the_wizard_gets_its_province(self):
        company = self.env['res.company'].with_context(cap_demo_company_state_id=self.quebec.id).create({
            'name': 'Boulangerie Test', 'country_id': self.canada.id,
        })
        self.assertEqual(company.state_id, self.quebec)

    def test_company_gets_the_canadian_chart_and_quebec_french_before_generation(self):
        company = self.env['res.company'].create({'name': 'Boulangerie Test', 'country_id': self.canada.id})
        self.demo.company_id = company
        chart = self.registry['account.chart.template']
        with patch.object(chart, 'try_loading', autospec=True) as try_loading, \
                patch.object(demo_data.hooks, 'apply_quebec_defaults') as defaults:
            self.demo._cap_prepare_quebec_company()
        self.assertEqual(company.state_id, self.quebec)
        try_loading.assert_called_once()
        self.assertEqual(try_loading.call_args.args[1:], (demo_data.CHART, company))
        defaults.assert_called_once()

    def test_generated_canadian_contacts_get_their_province_from_the_postal_code(self):
        Partner = self.env['res.partner']
        montreal = Partner.create({'name': 'SAQ Test', 'country_id': self.canada.id, 'zip': 'H3G 1T7'})
        toronto = Partner.create({'name': 'Toronto Test', 'country_id': self.canada.id, 'zip': 'M5J 1J1'})
        no_zip = Partner.create({'name': 'No zip', 'country_id': self.canada.id})
        action = self.env['module.load.action'].new({'demo_data_id': self.demo.id})
        action._cap_set_canadian_provinces()
        self.assertEqual(montreal.state_id, self.quebec)
        self.assertEqual(toronto.state_id, self.env.ref('base.state_ca_on'))
        self.assertEqual(no_zip.state_id, self.quebec)

    def test_each_generation_step_of_a_canadian_demo_sets_the_provinces(self):
        Action = self.registry['module.load.action']
        action = self.env['module.load.action'].new({'demo_data_id': self.demo.id})
        with patch.object(Action, '_cap_set_canadian_provinces') as fix, \
                patch('odoo.addons.cap_DemoDataAI.models.cap_module_load_action.ModuleLoadAction.exec_action',
                      return_value=True):
            action.exec_action()
        fix.assert_called_once()


@tagged('post_install', '-at_install')
class TestQuebecPayrollStep(TransactionCase):
    """'Payroll (Québec)' on a Canadian demo: the payroll module is installed and a last step seeds
    the pay runs."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['api.key'].create({'name': 'test-key'})
        cls.company = cls.env['res.company'].create({'name': 'Paie Démo inc.', 'country_id': cls.env.ref('base.ca').id})
        cls.demo = cls.env['demo.data'].create({
            'name': 'Paie Démo inc.', 'country_id': cls.env.ref('base.ca').id, 'company_id': cls.company.id,
            'website_url': 'https://paie.example.com', 'hr': True, 'cap_payroll': True,
            'business_sector': 'Bakery', 'influence': 'Local', 'average_customer': 'Families',
        })

    def _payroll_actions(self, demo):
        return self.env['module.load.action'].search(
            [('demo_data_id', '=', demo.id), ('name', '=', demo_data.PAYROLL_ACTION)])

    def test_payroll_step_comes_last(self):
        self.demo._more_modules()
        actions = self.env['module.load.action'].search([('demo_data_id', '=', self.demo.id)], order='id')
        self.assertEqual(actions[-1].name, demo_data.PAYROLL_ACTION)

    def test_no_payroll_step_without_the_box_or_outside_canada(self):
        unchecked = self.demo.copy({'name': 'Sans paie', 'cap_payroll': False})
        french = self.demo.copy({'name': 'Paie France', 'country_id': self.env.ref('base.fr').id})
        unchecked._more_modules()
        french._more_modules()
        self.assertFalse(self._payroll_actions(unchecked) | self._payroll_actions(french))

    def test_checking_payroll_turns_employees_on(self):
        demo = self.env['demo.data'].new({'country_id': self.env.ref('base.ca').id, 'cap_payroll': True})
        self.assertEqual(demo.nb_employees, 1)  # Demo Data AI's default
        demo._onchange_cap_payroll()
        self.assertTrue(demo.hr)
        self.assertEqual(demo.nb_employees, demo_data.PAYROLL_EMPLOYEES)

    def test_payroll_module_installed_with_the_demo_apps(self):
        modules = self.env['ir.module.module'].search([('name', 'in', demo_data.PAYROLL_MODULES)])
        self.assertEqual(len(modules), 2)
        modules.state = 'uninstalled'  # as on a new demo database
        with patch.object(type(self.demo), '_immediate_install') as install:
            self.demo._install_modules()
        installed = self.env['ir.module.module'].concat([call.args[0] for call in install.call_args_list])
        self.assertEqual(installed & modules, modules)  # payroll and the Timesheets app

    def test_payroll_step_seeds_the_pay_runs(self):
        self.demo._more_modules()
        action = self._payroll_actions(self.demo)
        if 'hr.payslip.run' not in self.env or not hasattr(self.env['hr.payslip.run'], '_cap_ca_seed_demo_payroll'):
            self.skipTest('cap_l10n_ca_hr_payroll is not installed in this database')
        with patch.object(type(self.env['hr.payslip.run']), '_cap_ca_seed_demo_payroll') as seed:
            action.load_data()
        seed.assert_called_once_with(self.company)
