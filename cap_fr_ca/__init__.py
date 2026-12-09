from . import overrides
from . import models
from .overrides import LANG, clear_code_caches


def post_init_hook(env):
    """Apply the Québec terms to every app already installed, once the registry is complete."""
    env['ir.module.module']._cap_fr_ca_request_apply_all()


def uninstall_hook(env):
    """Put Odoo's own fr_CA text back (fr.po + fr_CA.po of every module)."""
    env['ir.config_parameter'].sudo().set_bool('cap_fr_ca.apply_all_pending', False)
    if LANG in dict(env['res.lang'].get_installed()):
        modules = env['ir.module.module'].search([('state', '=', 'installed'), ('name', '!=', 'cap_fr_ca')])
        modules._update_translations(LANG, overwrite=True)
    clear_code_caches()
    env.transaction.invalidate_ormcache('default')  # web translation hashes
