import csv
import functools
import logging
import os
from collections import defaultdict

_logger = logging.getLogger(__name__)

LANG = 'fr_CA'
# Montréal time (America/Montreal is a deprecated alias); Odoo's demo users are on Europe/Brussels
TZ = 'America/Toronto'
DEMO_TZ = 'Europe/Brussels'


def _has_demo_data(env):
    return bool(env['ir.module.module'].search([('name', '=', 'base')]).demo)


# Time zone fields Odoo's demo data fills with Europe/Brussels (users, and apps installed later:
# planning puts the demo user back in Brussels, event and appointment demo records...)
TZ_FIELDS = [
    ('res.partner', 'tz'),
    ('res.company', 'tz'),
    ('resource.resource', 'tz'),
    ('hr.version', 'tz'),
    ('event.event', 'date_tz'),
    ('appointment.type', 'appointment_tz'),
]


def normalize_time_zones(env):
    """Move what Odoo's demo data put in Brussels time to Montréal time. Returns the number of
    records changed."""
    changed = 0
    for model, field in TZ_FIELDS:
        if model not in env or field not in env[model]._fields or not env[model]._fields[field].store:
            continue
        records = env[model].with_context(active_test=False).search([(field, '=', DEMO_TZ)])
        if records:
            records.write({field: TZ})
            changed += len(records)
    if changed:
        _logger.info('cap_fr_ca_demo: %d record(s) moved from %s to %s time', changed, DEMO_TZ, TZ)
    return changed


def _accounting_installed(env):
    return bool(env['ir.module.module'].search_count([
        ('name', '=', 'account'), ('state', 'in', ('installed', 'to install', 'to upgrade')),
    ]))


def move_company_to_quebec(company, city='Montréal'):
    """Québec address and Canadian dollars: when Accounting is installed afterwards, Odoo installs
    the Canadian localization (l10n_ca) and its chart, taxes and reports, which exist in French."""
    env = company.env
    cad = env.ref('base.CAD')
    cad.active = True
    company.write({
        'street': False, 'street2': False, 'zip': False, 'city': city,
        'state_id': env.ref('base.state_ca_qc').id,
        'country_id': env.ref('base.ca').id,
        'currency_id': cad.id,
    })
    # its default pricelist was created in the company's former currency
    if 'product.pricelist' in env:
        env['product.pricelist'].with_context(active_test=False).search([
            ('company_id', '=', company.id), ('currency_id', '!=', cad.id),
        ]).currency_id = cad


# Inventory's demo data renames the main company and adds a second one in Chicago, after the setup
# has run: names and address are put right every time the database loads.
DEMO_COMPANY_NAMES = {
    'base.main_company': (('YourCompany', 'My Company (San Francisco)'), 'My Company (Montréal)', 'Montréal'),
    'stock.res_company_1': (('My Company (Chicago)',), 'My Company (Québec)', 'Québec'),
}


def normalize_demo_companies(env):
    """Rename Odoo's demo companies after their Québec city, and move the US one (Chicago) to
    Québec while Accounting is not installed or the company has no chart of accounts. Returns the
    companies changed."""
    changed = env['res.company']
    accounting = _accounting_installed(env)
    for xmlid, (us_names, qc_name, city) in DEMO_COMPANY_NAMES.items():
        company = env.ref(xmlid, raise_if_not_found=False)
        if not company:
            continue
        # a company without a chart of accounts can still move (Chicago, when Inventory and
        # Accounting are installed together, gets none)
        has_chart = 'chart_template' in company._fields and company.chart_template
        if company.country_id.code == 'US' and (not accounting or not has_chart):
            move_company_to_quebec(company, city)
        if company.name in us_names and company.country_id.code == 'CA':
            company.name = qc_name
            changed |= company
    if changed:
        _logger.info('cap_fr_ca_demo: demo companies renamed: %s', ', '.join(changed.mapped('name')))
    return changed


DATASET = os.path.join(os.path.dirname(__file__), 'data', 'quebec_demo.csv')


@functools.cache
def _dataset():
    """Rows of data/quebec_demo.csv (built with tools/demo_dataset.py): model, xmlid, field,
    odoo_value (Odoo's English demo value; many2one as an xmlid), quebec_value."""
    if not os.path.exists(DATASET):
        return ()
    with open(DATASET, encoding='utf-8') as fh:
        return tuple(csv.DictReader(fh))


def apply_quebec_dataset(env, rows=None):
    """Give Odoo's demo records Québec names, addresses and contact details.

    A value is only written while the record still has Odoo's value, so what someone changed
    stays, and running it again changes nothing. Translatable fields (product names, categories,
    projects...) get a fr_CA translation while they have none; other fields are rewritten.
    Product variants are applied to their template. Returns the number of records changed."""
    rows = _dataset() if rows is None else rows
    by_xmlid = defaultdict(list)
    for row in rows:
        by_xmlid[row['xmlid']].append(row)
    if not by_xmlid:
        return 0
    env.cr.execute(
        "SELECT module || '.' || name, model, res_id FROM ir_model_data WHERE (module, name) IN %s",
        [tuple(tuple(xmlid.split('.', 1)) for xmlid in by_xmlid)],
    )
    records = defaultdict(dict)  # model: {res_id: rows}
    for xmlid, model, res_id in env.cr.fetchall():
        if model in env:
            records[model][res_id] = by_xmlid[xmlid]

    changed = 0
    for model, rows_by_id in records.items():
        for record in env[model].with_context(active_test=False).browse(list(rows_by_id)).exists():
            target = record.product_tmpl_id if model == 'product.product' else record
            values, translations = {}, {}
            for row in rows_by_id[record.id]:
                field = target._fields.get(row['field'])
                if not field:
                    continue
                if field.type == 'many2one':
                    current = target[field.name]
                    current = current.get_external_id().get(current.id, '') if current else ''
                    new = env.ref(row['quebec_value'], raise_if_not_found=False)
                    if current == row['odoo_value'] and new:
                        values[field.name] = new.id
                elif field.translate:
                    if (target.with_context(lang='en_US')[field.name] == row['odoo_value']
                            and target.with_context(lang=LANG)[field.name] == row['odoo_value']):
                        translations[field.name] = row['quebec_value']  # no fr_CA text yet
                elif (target[field.name] or '') == row['odoo_value']:
                    values[field.name] = row['quebec_value']
            if model == 'hr.employee':
                # the legal name (printed on the pay stub) is a copy of the name made at creation
                name_row = next((row for row in rows_by_id[record.id] if row['field'] == 'name'), None)
                if name_row and target.sudo().legal_name == name_row['odoo_value']:
                    values['legal_name'] = name_row['quebec_value']
            if not (values or translations):
                continue
            if values.get('country_id') and target._name == 'res.partner' and target.vat:
                values['vat'] = False  # a US tax number does not pass Canada's check
            try:
                with env.cr.savepoint():
                    target.write(values)
                    for fname, text in translations.items():
                        target.update_field_translations(fname, {LANG: text})
            except Exception:  # noqa: BLE001 one demo record must not stop the others (or a registry load)
                _logger.warning('cap_fr_ca_demo: %s %s kept its demo values', model, record.id, exc_info=True)
                continue
            changed += 1
    if changed:
        _logger.info('cap_fr_ca_demo: %d demo record(s) given Québec values', changed)
    return changed


def normalize_demo(env):
    """What Odoo's demo data of apps installed later brings: Brussels time, US company names,
    and their demo records."""
    normalize_time_zones(env)
    normalize_demo_companies(env)
    apply_quebec_dataset(env)


def apply_quebec_defaults(env):
    """Québec French and Montréal time for the database: fr_CA activated, the default language and
    time zone of new contacts and users, contacts in English switched to fr_CA, websites in fr_CA.
    Returns the contacts switched to fr_CA. Used on demo databases (setup_quebec_demo) and by the
    AI demo data bridge (cap_fr_ca_demo_ai), whose databases have no Odoo demo data."""
    if LANG not in dict(env['res.lang'].get_installed()):
        env['res.lang']._activate_lang(LANG)
        modules = env['ir.module.module'].search([('state', 'in', ('installed', 'to install', 'to upgrade'))])
        modules._update_translations(LANG)  # cap_fr_ca lays the Québec terms over them
    lang = env['res.lang']._lang_get(LANG)

    # new contacts and users, and websites created later (website reads this default)
    env['ir.default'].set('res.partner', 'lang', LANG)

    # time zone of users created later; the superuser's time zone is the default of what modules
    # create at install (company and employee time zones...)
    env['ir.default'].set('res.partner', 'tz', TZ)
    user_partners = env['res.users'].with_context(active_test=False).search([]).partner_id
    user_partners.filtered(lambda p: not p.tz).write({'tz': TZ})
    normalize_time_zones(env)

    # users are partners: their language is their partner's
    partners = env['res.partner'].with_context(active_test=False).search([('lang', 'in', (False, 'en_US'))])
    partners.write({'lang': LANG})

    # base defines a bare 'website' model too: only the Website app has languages
    if 'website' in env and 'language_ids' in env['website']._fields:
        for website in env['website'].search([]):
            website.write({'language_ids': [(4, lang.id)], 'default_lang_id': lang.id})
    return partners


def setup_quebec_demo(env):
    """Put a demo database in Québec French, its demo records and its main company in Québec (the
    company while Accounting is not installed). Returns False when the database has no demo data
    (a real database: nothing is changed)."""
    if not _has_demo_data(env):
        _logger.info('cap_fr_ca_demo: no demo data in this database, languages left as they are')
        return False

    partners = apply_quebec_defaults(env)

    # Québec contacts before any app's demo data uses them (quotations get Québec taxes)
    apply_quebec_dataset(env)

    # The chart of accounts follows the company's country when Accounting is installed and cannot
    # be switched afterwards: move the demo company only while Accounting is not there yet.
    if _accounting_installed(env):
        _logger.info('cap_fr_ca_demo: Accounting already installed, company address left as it is')
    else:
        move_company_to_quebec(env.ref('base.main_company'))
    normalize_demo_companies(env)

    _logger.info('cap_fr_ca_demo: demo database set to %s (%d contacts)', LANG, len(partners))
    return True


def uninstall_hook(env):
    """Stop defaulting new contacts to fr_CA and Montréal time; values already set stay."""
    env['ir.default'].search([
        ('field_id.model', '=', 'res.partner'), ('field_id.name', 'in', ('lang', 'tz')),
    ]).unlink()
