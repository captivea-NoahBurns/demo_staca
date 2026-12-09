import logging

from odoo import Command, api, models

_logger = logging.getLogger(__name__)

CHART = 'ca_2023'


class ResCompany(models.Model):
    _inherit = 'res.company'

    @api.model
    def _cap_fr_ca_demo_l10n_ca_setup(self):
        """Called by demo/demo.xml, once l10n_ca is installed on a demo database.

        Odoo's accounting demo puts the main company on the generic (US) chart; reload it on the
        Canadian chart, which gives a Québec company the TPS + TVQ taxes, CAD, and Odoo's
        accounting demo for that chart. The separate "CA Company" of l10n_ca's demo (a Longueuil
        address in the province of Yukon) is then redundant: archived. If the main company cannot
        be reloaded, CA Company stays, moved to Québec, as the company to demo Québec taxes with.
        """
        ca_company = self.env.ref('base.demo_company_ca', raise_if_not_found=False)
        quebec = self.env.ref('base.state_ca_qc')
        if ca_company and ca_company.state_id != quebec:
            ca_company.state_id = quebec
            _logger.info('cap_fr_ca_demo_l10n_ca: %s moved to Québec', ca_company.name)
        if self._cap_fr_ca_demo_load_canadian_chart() and ca_company and ca_company.active:
            self._cap_fr_ca_demo_archive_company(ca_company)
        return bool(ca_company)

    @api.model
    def _cap_fr_ca_demo_load_canadian_chart(self):
        """Reload the main company on the Canadian chart; True when it is on it."""
        company = self.env.ref('base.main_company')
        if company.chart_template == CHART:
            return True
        if company.chart_template != 'generic_coa' or company.country_id.code != 'CA':
            return False
        if company.state_id.country_id != company.country_id:
            company.state_id = self.env.ref('base.state_ca_qc')
        try:
            with self.env.cr.savepoint():
                # Deletes the company's journal entries and accounting setup, then loads the
                # Canadian ones and their demo. Fails when other apps' demo data already uses
                # them (e.g. Point of Sale payments): Accounting must be installed first.
                self.env['account.chart.template'].try_loading(CHART, company, install_demo=True)
        except Exception:
            _logger.warning('cap_fr_ca_demo_l10n_ca: %s stays on the generic chart (install '
                            'Accounting before the other apps)', company.name, exc_info=True)
            return False
        company.invalidate_recordset()
        pricelists = self.env['product.pricelist'].with_context(active_test=False).search([
            ('company_id', '=', company.id), ('currency_id', '!=', company.currency_id.id)])
        pricelists.currency_id = company.currency_id
        _logger.info('cap_fr_ca_demo_l10n_ca: %s on the Canadian chart', company.name)
        return True

    @api.model
    def _cap_fr_ca_demo_archive_company(self, company):
        main = self.env.ref('base.main_company')
        users = self.env['res.users'].with_context(active_test=False).search(
            [('company_ids', 'in', company.ids)])
        for user in users:
            values = {'company_ids': [Command.link(main.id), Command.unlink(company.id)]}
            if user.company_id == company:
                values['company_id'] = main.id
            user.write(values)
        company.active = False
        _logger.info('cap_fr_ca_demo_l10n_ca: %s archived', company.name)
