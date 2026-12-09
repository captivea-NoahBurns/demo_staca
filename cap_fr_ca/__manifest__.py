{
    'name': 'Québec French Terminology',
    'version': '20.0.1.0.7',
    'category': 'Hidden/Tools',
    'summary': 'Québec French (fr_CA) wording instead of France French: soumission, note de crédit, courriel…',
    'description': """
Québec French terminology for Odoo
==================================

Odoo's French (Canada) language falls back on France French for almost every string. This module
replaces the France-only terms with the Québec ones (OQLF) for users whose language is
French (CA), across every installed app: views, menus, fields, reports, email templates and the
messages written in Python and JavaScript.

Examples: devis → soumission, avoir → note de crédit, e-mail → courriel, TVA → taxe,
note de frais → compte de dépenses, tchat → clavardage, newsletter → infolettre,
stock → inventaire, remise → rabais, fiche de paie → talon de paie, week-end → fin de semaine.

Apps installed after this module get the Québec wording too. Uninstalling it restores Odoo's text.

Installs itself on new databases where it is in the addons path. It only changes what
French (CA) users see.
""",
    'author': 'Captivea',
    'website': 'https://www.captivea.com',
    'license': 'LGPL-3',
    'depends': ['base'],
    'data': [],
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'auto_install': True,
    'installable': True,
    'application': False,
}
