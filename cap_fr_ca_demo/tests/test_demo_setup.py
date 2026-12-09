from unittest.mock import patch

from odoo.tests import TransactionCase, tagged
from odoo.tools.convert import convert_file

from odoo.addons.cap_fr_ca_demo import hooks
from odoo.addons.cap_fr_ca_demo.hooks import (
    DEMO_TZ, LANG, TZ, apply_quebec_dataset, move_company_to_quebec, normalize_demo_companies,
    setup_quebec_demo, uninstall_hook,
)


@tagged('post_install', '-at_install')
class TestQuebecDemoSetup(TransactionCase):
    """A demo database starts in Québec French; a real database is left alone."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('fr_FR')
        cls.base = cls.env['ir.module.module'].search([('name', '=', 'base')])
        cls.base.demo = True
        cls.english = cls.env['res.partner'].create({'name': 'English contact', 'lang': 'en_US'})
        cls.french = cls.env['res.partner'].create({'name': 'France contact', 'lang': 'fr_FR'})
        cls.user = cls.env['res.users'].create({
            'name': 'English user', 'login': 'cap_fr_ca_demo_user', 'lang': 'en_US',
        })

    def test_english_contacts_and_users_switch_to_quebec_french(self):
        self.assertTrue(setup_quebec_demo(self.env))
        self.assertEqual(self.english.lang, LANG)
        self.assertEqual(self.user.lang, LANG)

    def test_contacts_in_another_language_keep_it(self):
        setup_quebec_demo(self.env)
        self.assertEqual(self.french.lang, 'fr_FR')

    def test_new_contacts_and_users_default_to_quebec_french(self):
        setup_quebec_demo(self.env)
        partner = self.env['res.partner'].with_context(lang='en_US').create({'name': 'New contact'})
        user = self.env['res.users'].with_context(lang='en_US').create({'name': 'New user', 'login': 'cap_fr_ca_demo_new'})
        self.assertEqual(partner.lang, LANG)
        self.assertEqual(user.lang, LANG)

    def test_database_without_demo_data_is_left_alone(self):
        uninstall_hook(self.env)  # this database may already have the default from the real install
        self.base.demo = False
        self.assertFalse(setup_quebec_demo(self.env))
        self.assertEqual(self.english.lang, 'en_US')
        self.assertFalse(self.env['ir.default']._get('res.partner', 'lang'))

    def test_websites_default_to_quebec_french(self):
        if 'language_ids' not in self.env['website']._fields:
            self.skipTest('the Website app is not installed')
        english = self.env['res.lang']._lang_get('en_US')
        website = self.env['website'].create({
            'name': 'English site', 'language_ids': [(6, 0, english.ids)], 'default_lang_id': english.id,
        })
        setup_quebec_demo(self.env)
        self.assertEqual(website.default_lang_id.code, LANG)
        self.assertIn(LANG, website.language_ids.mapped('code'))

    def test_uninstall_stops_the_quebec_default(self):
        setup_quebec_demo(self.env)
        uninstall_hook(self.env)
        self.assertFalse(self.env['ir.default']._get('res.partner', 'lang'))
        self.assertEqual(self.english.lang, LANG)  # what was set stays

    def test_company_moves_to_quebec_in_canadian_dollars(self):
        company = self.env['res.company'].create({
            'name': 'US demo company', 'city': 'San Francisco', 'zip': '94134',
            'country_id': self.env.ref('base.us').id, 'currency_id': self.env.ref('base.USD').id,
        })
        move_company_to_quebec(company)
        self.assertEqual(company.country_id.code, 'CA')
        self.assertEqual(company.state_id, self.env.ref('base.state_ca_qc'))
        self.assertEqual(company.currency_id.name, 'CAD')
        self.assertEqual(company.city, 'Montréal')
        self.assertFalse(company.zip)

    def test_moved_company_pricelists_switch_to_canadian_dollars(self):
        if 'product.pricelist' not in self.env:
            self.skipTest('the Product module is not installed')
        company = self.env['res.company'].create({
            'name': 'US demo company', 'country_id': self.env.ref('base.us').id,
            'currency_id': self.env.ref('base.USD').id,
        })
        pricelist = self.env['product.pricelist'].create({
            'name': 'US prices', 'company_id': company.id, 'currency_id': self.env.ref('base.USD').id,
        })
        move_company_to_quebec(company)
        self.assertEqual(pricelist.currency_id.name, 'CAD')

    def test_main_company_moves_while_accounting_is_not_installed(self):
        with patch.object(hooks, '_accounting_installed', return_value=False), \
                patch.object(hooks, 'move_company_to_quebec') as move:
            setup_quebec_demo(self.env)
        move.assert_any_call(self.env.ref('base.main_company'))

    def test_company_left_alone_once_accounting_is_installed(self):
        with patch.object(hooks, '_accounting_installed', return_value=True), \
                patch.object(hooks, 'move_company_to_quebec') as move:
            setup_quebec_demo(self.env)
        move.assert_not_called()

    def test_demo_data_file_runs_the_setup_on_install_and_demo_load(self):
        # install with demo data, or demo data loaded later (force_demo): mode 'init'
        with patch.object(hooks, 'setup_quebec_demo') as setup:
            convert_file(self.env, 'cap_fr_ca_demo', 'demo/demo.xml', {}, mode='init', noupdate=True)
        setup.assert_called_once()

    def test_demo_data_file_does_not_run_on_upgrade(self):
        with patch.object(hooks, 'setup_quebec_demo') as setup:
            convert_file(self.env, 'cap_fr_ca_demo', 'demo/demo.xml', {}, mode='update', noupdate=True)
        setup.assert_not_called()

    def test_users_in_brussels_time_move_to_montreal_time(self):
        self.user.tz = DEMO_TZ
        other = self.env['res.users'].create({'name': 'Vancouver user', 'login': 'cap_fr_ca_demo_van', 'tz': 'America/Vancouver'})
        setup_quebec_demo(self.env)
        self.assertEqual(self.user.tz, TZ)
        self.assertEqual(other.tz, 'America/Vancouver')  # a time zone chosen on purpose stays

    def test_new_users_get_montreal_time(self):
        setup_quebec_demo(self.env)
        user = self.env['res.users'].with_context(tz=DEMO_TZ).create({'name': 'New user', 'login': 'cap_fr_ca_demo_tz'})
        self.assertEqual(user.tz, TZ)

    def test_company_and_employee_time_zones_move_to_montreal_time(self):
        if 'tz' not in self.env['res.company']._fields:
            self.skipTest('resource is not installed')
        company = self.env['res.company'].create({'name': 'Brussels company', 'tz': DEMO_TZ})
        setup_quebec_demo(self.env)
        self.assertEqual(company.tz, TZ)

    def test_brussels_time_set_by_an_app_installed_later_is_moved_at_the_next_load(self):
        # e.g. planning's demo data puts the demo user back in Brussels after the setup
        setup_quebec_demo(self.env)
        self.user.tz = DEMO_TZ
        self.env.registry.ready = False
        try:
            self.env['res.lang']._register_hook()
        finally:
            self.env.registry.ready = True
        self.assertEqual(self.user.tz, TZ)

    def test_no_time_zone_change_once_the_registry_is_ready(self):
        self.user.tz = DEMO_TZ
        self.env['res.lang']._register_hook()  # registry ready: e.g. in the middle of a save
        self.assertEqual(self.user.tz, DEMO_TZ)

    def test_main_company_named_after_san_francisco_is_renamed_once_in_quebec(self):
        main = self.env.ref('base.main_company')
        country = main.country_id
        main.write({'name': 'My Company (San Francisco)', 'country_id': self.env.ref('base.ca').id})
        normalize_demo_companies(self.env)
        self.assertEqual(main.name, 'My Company (Montréal)')
        main.country_id = country

    def test_main_company_named_yourcompany_is_renamed_once_in_quebec(self):
        main = self.env.ref('base.main_company')
        main.write({'name': 'YourCompany', 'country_id': self.env.ref('base.ca').id})
        normalize_demo_companies(self.env)
        self.assertEqual(main.name, 'My Company (Montréal)')

    def test_us_company_keeps_its_name_while_still_in_the_us(self):
        main = self.env.ref('base.main_company')
        main.write({'name': 'My Company (San Francisco)', 'country_id': self.env.ref('base.us').id})
        with patch.object(hooks, '_accounting_installed', return_value=True):
            normalize_demo_companies(self.env)
        self.assertEqual(main.name, 'My Company (San Francisco)')

    def test_chicago_company_moves_to_quebec_city_before_accounting(self):
        chicago = self.env.ref('stock.res_company_1', raise_if_not_found=False)
        if not chicago:
            self.skipTest("stock's demo company is not in this database")
        with patch.object(hooks, '_accounting_installed', return_value=False), \
                patch.object(hooks, 'move_company_to_quebec') as move:
            normalize_demo_companies(self.env)
        if chicago.country_id.code == 'US':
            move.assert_any_call(chicago, 'Québec')

    def test_us_company_without_chart_moves_even_with_accounting_installed(self):
        company = self.env['res.company'].create({
            'name': 'My Company (Chicago)', 'country_id': self.env.ref('base.us').id,
            'currency_id': self.env.ref('base.USD').id,
        })
        if 'chart_template' in company._fields:
            self.assertFalse(company.chart_template)
        self.env['ir.model.data'].create({
            'module': 'cap_fr_ca_demo_test', 'name': 'chicago', 'model': 'res.company', 'res_id': company.id,
        })
        names = {'cap_fr_ca_demo_test.chicago': (('My Company (Chicago)',), 'My Company (Québec)', 'Québec')}
        with patch.object(hooks, 'DEMO_COMPANY_NAMES', names), \
                patch.object(hooks, '_accounting_installed', return_value=True):
            normalize_demo_companies(self.env)
        self.assertEqual(company.country_id.code, 'CA')
        self.assertEqual(company.city, 'Québec')
        self.assertEqual(company.name, 'My Company (Québec)')


@tagged('post_install', '-at_install')
class TestQuebecDataset(TransactionCase):
    """Odoo's demo records get Québec values, without overwriting what someone changed."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({
            'name': 'Deco Addict', 'city': 'San Francisco', 'country_id': cls.env.ref('base.us').id,
        })
        cls.category = cls.env['res.partner.category'].create({'name': 'Office Furniture'})
        imd = cls.env['ir.model.data']
        for name, record in (('deco', cls.partner), ('category', cls.category)):
            imd.create({'module': 'cap_qc_test', 'name': name, 'model': record._name, 'res_id': record.id})
        cls.env['res.lang']._activate_lang(LANG)

    def rows(self):
        return [
            {'model': 'res.partner', 'xmlid': 'cap_qc_test.deco', 'field': 'name',
             'odoo_value': 'Deco Addict', 'quebec_value': 'Déco Passion inc.'},
            {'model': 'res.partner', 'xmlid': 'cap_qc_test.deco', 'field': 'city',
             'odoo_value': 'San Francisco', 'quebec_value': 'Laval'},
            {'model': 'res.partner', 'xmlid': 'cap_qc_test.deco', 'field': 'country_id',
             'odoo_value': 'base.us', 'quebec_value': 'base.ca'},
            {'model': 'res.partner.category', 'xmlid': 'cap_qc_test.category', 'field': 'name',
             'odoo_value': 'Office Furniture', 'quebec_value': 'Mobilier de bureau'},
            {'model': 'res.partner', 'xmlid': 'cap_qc_test.missing', 'field': 'name',
             'odoo_value': 'Gone', 'quebec_value': 'Parti'},
        ]

    def test_demo_contact_gets_a_quebec_name_and_address(self):
        self.assertEqual(apply_quebec_dataset(self.env, self.rows()), 2)
        self.assertEqual(self.partner.name, 'Déco Passion inc.')
        self.assertEqual(self.partner.city, 'Laval')
        self.assertEqual(self.partner.country_id, self.env.ref('base.ca'))

    def test_translatable_name_gets_a_quebec_french_translation_only(self):
        apply_quebec_dataset(self.env, self.rows())
        self.assertEqual(self.category.with_context(lang=LANG).name, 'Mobilier de bureau')
        self.assertEqual(self.category.with_context(lang='en_US').name, 'Office Furniture')

    def test_value_someone_changed_is_kept(self):
        self.partner.city = 'Boston'
        self.category.with_context(lang=LANG).name = 'Meubles'
        apply_quebec_dataset(self.env, self.rows())
        self.assertEqual(self.partner.city, 'Boston')
        self.assertEqual(self.partner.name, 'Déco Passion inc.')  # the other fields still apply
        self.assertEqual(self.category.with_context(lang=LANG).name, 'Meubles')

    def test_running_again_changes_nothing(self):
        apply_quebec_dataset(self.env, self.rows())
        self.assertEqual(apply_quebec_dataset(self.env, self.rows()), 0)

    def test_employee_legal_name_follows_the_name(self):
        if 'hr.employee' not in self.env:
            self.skipTest('hr not installed')
        employee = self.env['hr.employee'].create({'name': 'Abigail Peterson'})
        self.env['ir.model.data'].create({'module': 'cap_qc_test', 'name': 'abigail', 'model': 'hr.employee',
                                          'res_id': employee.id})
        rows = [{'model': 'hr.employee', 'xmlid': 'cap_qc_test.abigail', 'field': 'name',
                 'odoo_value': 'Abigail Peterson', 'quebec_value': 'Amélie Lachance'}]
        apply_quebec_dataset(self.env, rows)
        self.assertEqual((employee.name, employee.legal_name), ('Amélie Lachance', 'Amélie Lachance'))
        # a database renamed before: the legal name is still fixed at the next run
        employee.legal_name = 'Abigail Peterson'
        apply_quebec_dataset(self.env, rows)
        self.assertEqual(employee.legal_name, 'Amélie Lachance')

    def test_payroll_tax_agency_gets_its_quebec_french_name(self):
        cra = self.env.ref('cap_l10n_ca_hr_payroll_account.res_partner_cra', raise_if_not_found=False)
        if not cra:
            self.skipTest('cap_l10n_ca_hr_payroll_account not installed')
        cra.name = 'Canada Revenue Agency'
        xmlid = 'cap_l10n_ca_hr_payroll_account.res_partner_cra'
        apply_quebec_dataset(self.env, [row for row in hooks._dataset() if row['xmlid'] == xmlid])
        self.assertEqual(cra.name, 'Agence du revenu du Canada')

    def test_dataset_file_rows_are_complete(self):
        rows = hooks._dataset()
        if not rows:
            self.skipTest('no dataset file')
        for row in rows:
            self.assertTrue(row['quebec_value'].strip(), row)
            self.assertNotEqual(row['quebec_value'], row['odoo_value'], row)

    def test_setup_applies_the_dataset(self):
        self.env['ir.module.module'].search([('name', '=', 'base')]).demo = True
        with patch.object(hooks, 'apply_quebec_dataset') as apply:
            setup_quebec_demo(self.env)
        apply.assert_called()

    def test_contact_with_a_us_tax_number_moves_to_canada_without_it(self):
        self.partner.with_context(no_vat_validation=True).vat = 'US12345673'
        self.partner.is_company = True
        apply_quebec_dataset(self.env, self.rows())
        self.assertEqual(self.partner.country_id, self.env.ref('base.ca'))
        self.assertFalse(self.partner.vat)

    def test_record_that_cannot_be_written_does_not_stop_the_others(self):
        Category = self.registry['res.partner.category']
        with patch.object(Category, 'update_field_translations', side_effect=ValueError('locked')), \
                self.assertLogs('odoo.addons.cap_fr_ca_demo.hooks', 'WARNING'):
            self.assertEqual(apply_quebec_dataset(self.env, self.rows()), 1)
        self.assertEqual(self.partner.name, 'Déco Passion inc.')

    def test_database_still_loads_when_the_demo_data_cannot_be_normalized(self):
        Module = self.registry['ir.module.module']
        with patch.object(hooks, 'normalize_demo', side_effect=ValueError('broken')), \
                patch.object(self.env.registry, 'ready', False), \
                patch.object(hooks, '_has_demo_data', return_value=True), \
                patch.object(Module, 'search_count', return_value=1), \
                self.assertLogs('odoo.addons.cap_fr_ca_demo.models.res_lang', 'WARNING'):
            self.env['res.lang']._register_hook()

    def test_each_database_load_applies_it_for_apps_installed_later(self):
        with patch.object(hooks, 'apply_quebec_dataset') as apply:
            hooks.normalize_demo(self.env)  # what the registry load runs on a demo database
        apply.assert_called()
