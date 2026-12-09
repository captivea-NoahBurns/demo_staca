from unittest.mock import patch

from odoo.tests import TransactionCase, tagged
from odoo.tools.convert import convert_file

from odoo.addons.cap_fr_ca_demo_l10n_ca.models import res_company

COMPANY = 'odoo.addons.cap_fr_ca_demo_l10n_ca.models.res_company.ResCompany'


@tagged('post_install', '-at_install')
class TestCanadianDemoCompany(TransactionCase):
    """Odoo's Canadian demo company ends up in Québec when it is kept."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.ref('base.demo_company_ca', raise_if_not_found=False)

    def setUp(self):
        super().setUp()
        if not self.company:
            self.skipTest("l10n_ca's demo company is not in this database")
        self.company.state_id = self.env.ref('base.state_ca_yt')
        # the main company stays on its chart here: see TestCanadianMainCompany
        patcher = patch(f'{COMPANY}._cap_fr_ca_demo_load_canadian_chart', return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_canadian_demo_company_moves_to_quebec(self):
        self.env['res.company']._cap_fr_ca_demo_l10n_ca_setup()
        self.assertEqual(self.company.state_id, self.env.ref('base.state_ca_qc'))
        self.assertEqual(self.company.city, 'Longueuil')  # the rest of Odoo's address stays
        self.assertTrue(self.company.active)

    def test_demo_data_file_moves_it_on_install_or_demo_load(self):
        convert_file(self.env, 'cap_fr_ca_demo_l10n_ca', 'demo/demo.xml', {}, mode='init', noupdate=True)
        self.assertEqual(self.company.state_id, self.env.ref('base.state_ca_qc'))

    def test_module_upgrade_leaves_it_alone(self):
        convert_file(self.env, 'cap_fr_ca_demo_l10n_ca', 'demo/demo.xml', {}, mode='update', noupdate=True)
        self.assertEqual(self.company.state_id, self.env.ref('base.state_ca_yt'))


@tagged('post_install', '-at_install')
class TestCanadianMainCompany(TransactionCase):
    """The main company is reloaded on the Canadian chart, then CA Company is archived.

    The chart loading itself is Odoo's (try_loading): mocked here, the end-to-end run covers it.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.main = cls.env.ref('base.main_company')
        # empty on a database without demo data (Odoo.sh builds): l10n_ca's demo company is not there
        cls.ca_company = cls.env.ref('base.demo_company_ca', raise_if_not_found=False) or cls.env['res.company']
        cls.usd = cls.env.ref('base.USD')
        cls.cad = cls.env.ref('base.CAD')
        cls.main.write({
            'country_id': cls.env.ref('base.ca').id,
            'state_id': cls.env.ref('base.state_us_5').id,  # California: Odoo's demo address
        })
        cls.env.cr.execute("UPDATE res_company SET chart_template = 'generic_coa' WHERE id = %s",
                           [cls.main.id])
        cls.env.invalidate_all()
        cls.pricelist = cls.env['product.pricelist'].create({
            'name': 'Main company USD', 'company_id': cls.main.id, 'currency_id': cls.usd.id})
        cls.user = cls.env['res.users'].create({
            'name': 'CA user', 'login': 'cap_ca_user',
            'company_id': cls.ca_company.id if cls.ca_company else cls.main.id,
            'company_ids': [(6, 0, (cls.main | cls.ca_company).ids)],
        })

    def _fake_load(self, template_code, company, install_demo=False, force_create=True):
        self.env.cr.execute('UPDATE res_company SET chart_template = %s, currency_id = %s WHERE id = %s',
                            [template_code, self.cad.id, company.id])
        self.env.transaction.invalidate_ormcache('stable')  # res.company currency is in a registry cache
        self.env.invalidate_all()

    def test_main_company_reloaded_on_the_canadian_chart_in_quebec(self):
        with patch.object(self.registry['account.chart.template'], 'try_loading', autospec=True,
                   side_effect=lambda chart, *a, **k: self._fake_load(*a, **k)) as try_loading:
            self.env['res.company']._cap_fr_ca_demo_l10n_ca_setup()
        try_loading.assert_called_once()
        _chart, template_code, company = try_loading.call_args.args
        self.assertEqual((template_code, company), (res_company.CHART, self.main))
        self.assertTrue(try_loading.call_args.kwargs.get('install_demo'))
        self.assertEqual(self.main.state_id, self.env.ref('base.state_ca_qc'))  # QC taxes
        self.assertEqual(self.main.chart_template, 'ca_2023')
        self.assertEqual(self.pricelist.currency_id, self.cad)

    def test_ca_company_archived_once_the_main_company_is_canadian(self):
        if not self.ca_company:
            self.skipTest("l10n_ca's demo company is not in this database")
        with patch.object(self.registry['account.chart.template'], 'try_loading', autospec=True,
                   side_effect=lambda chart, *a, **k: self._fake_load(*a, **k)):
            self.env['res.company']._cap_fr_ca_demo_l10n_ca_setup()
        self.assertFalse(self.ca_company.active)
        self.assertEqual(self.user.company_id, self.main)
        self.assertNotIn(self.ca_company, self.user.company_ids)

    def test_failed_reload_keeps_the_generic_chart_and_ca_company(self):
        # the expected warning is captured: logged during a test, Odoo.sh flags the build
        with patch.object(self.registry['account.chart.template'], 'try_loading', autospec=True, side_effect=ValueError('in use')), \
                self.assertLogs(res_company._logger, 'WARNING') as logs:
            self.env['res.company']._cap_fr_ca_demo_l10n_ca_setup()
        self.assertIn('stays on the generic chart', logs.output[0])
        self.assertEqual(self.main.chart_template, 'generic_coa')
        self.assertEqual(self.pricelist.currency_id, self.usd)
        if self.ca_company:
            self.assertTrue(self.ca_company.active)
            self.assertEqual(self.ca_company.state_id, self.env.ref('base.state_ca_qc'))

    def test_company_outside_canada_is_not_reloaded(self):
        self.main.country_id = self.env.ref('base.us')
        with patch.object(self.registry['account.chart.template'], 'try_loading', autospec=True) as try_loading:
            self.env['res.company']._cap_fr_ca_demo_l10n_ca_setup()
        try_loading.assert_not_called()
        if self.ca_company:
            self.assertTrue(self.ca_company.active)
