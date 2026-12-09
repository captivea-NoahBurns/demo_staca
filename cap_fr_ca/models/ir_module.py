from odoo import api, models

from ..overrides import LANG, MODULE, apply_record_overrides, apply_view_copies, clear_code_caches

# Set when this module is installed or upgraded: every app gets the Québec terms again once the
# whole registry is loaded (during the module update, apps loaded after this module have no
# models yet and their rows would be skipped).
APPLY_ALL_PARAM = 'cap_fr_ca.apply_all_pending'


class IrModuleModule(models.Model):
    _inherit = 'ir.module.module'

    @api.model
    def _load_module_terms(self, modules, langs, overwrite=False):
        """Odoo writes fr.po/fr_CA.po of each module (install, upgrade, language update): put the
        Québec terms back on top of them."""
        result = super()._load_module_terms(modules, langs, overwrite=overwrite)
        if LANG in langs and self._cap_fr_ca_is_active():
            if MODULE in modules:
                self._cap_fr_ca_request_apply_all()
            apply_record_overrides(self.env, [name for name in modules if name != MODULE])
        return result

    @api.model
    def _cap_fr_ca_is_active(self):
        self.env.cr.execute(
            "SELECT 1 FROM ir_module_module WHERE name = %s AND state IN ('installed', 'to install', 'to upgrade')",
            [MODULE],
        )
        return bool(self.env.cr.fetchone())

    @api.model
    def _cap_fr_ca_request_apply_all(self):
        self.env['ir.config_parameter'].sudo().set_bool(APPLY_ALL_PARAM, True)

    @api.model
    def _cap_fr_ca_apply_all(self):
        """Québec terms for every installed app (all models are loaded)."""
        names = self.search([('state', '=', 'installed')]).mapped('name')
        applied = apply_record_overrides(self.env, names)
        apply_view_copies(self.env, names)
        self.env['ir.config_parameter'].sudo().set_bool(APPLY_ALL_PARAM, False)
        clear_code_caches()
        self.env.transaction.invalidate_ormcache('default')  # web translation hashes
        return applied

    def _register_hook(self):
        super()._register_hook()
        # every worker loading this registry forgets the code strings read before the wrapper
        clear_code_caches()
        # Odoo also calls the hooks after each re-setup of a loaded registry, e.g. in the middle of
        # saving a field label (Studio, translation dialog): a full apply there would overwrite the
        # value being saved. The pending apply only runs while the registry is being loaded.
        if self.pool.ready:
            return
        if (self.env['ir.config_parameter'].sudo().get_bool(APPLY_ALL_PARAM)
                and LANG in dict(self.env['res.lang'].get_installed())
                and self._cap_fr_ca_is_active()):
            self._cap_fr_ca_apply_all()
