import logging

from odoo import api, models

from .. import hooks

_logger = logging.getLogger(__name__)


class ResLang(models.Model):
    _inherit = 'res.lang'

    @api.model
    def _cap_fr_ca_demo_setup(self):
        """Called by demo/demo.xml."""
        return hooks.setup_quebec_demo(self.env)

    def _register_hook(self):
        super()._register_hook()
        # Apps installed after the setup bring demo data back in Brussels time (planning puts the
        # demo user back in Brussels) or with US company names (inventory): every registry load (app
        # install, server start) puts them right. Only while the registry loads, never in the middle of a save, and only on
        # demo databases where this module is installed.
        if self.pool.ready:
            return
        Module = self.env['ir.module.module'].sudo()
        if (Module.search_count([('name', '=', 'cap_fr_ca_demo'), ('state', '=', 'installed')])
                and hooks._has_demo_data(self.env)):
            try:
                with self.env.cr.savepoint():
                    hooks.normalize_demo(self.sudo().env)
            except Exception:  # noqa: BLE001 never block the database from loading over demo data
                _logger.warning('cap_fr_ca_demo: demo data not normalized', exc_info=True)
