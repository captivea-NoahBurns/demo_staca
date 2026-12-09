#!/usr/bin/env python3
"""Québec dataset for Odoo's demo records: export them for writing, import the Québec values.

    Export (inside an Odoo shell, on a database with demo data and the demo apps installed):
        odev shell cap-fr-ca --db cap-fr-ca-demo <<'EOF'
        exec(open('<repo>/tools/demo_dataset.py').read()); export(env, '/tmp/qc')
        EOF
        Writes /tmp/qc/in_<n>.json: one item per demo record ({id, model, xmlid, values}), values
        being the fields to localize with their current (Odoo) value; many2one as xmlids.

    Import (plain Python):
        python3 -I tools/demo_dataset.py import /tmp/qc
        Reads in_<n>.json + out_<n>.json ({"<id>": {"<field>": "<Québec value>", ...}}) and writes
        cap_fr_ca_demo/data/quebec_demo.csv (model, xmlid, field, odoo_value, quebec_value),
        read by cap_fr_ca_demo.hooks.apply_quebec_dataset.

Demo records are found in the demo files of the installed modules (manifest 'demo' key), so data
records (product category "All", the main warehouse...) are left to Odoo's own translations.
"""

import csv
import glob
import json
import os
import sys
from xml.etree import ElementTree

HERE = os.path.dirname(os.path.abspath(__file__)) if '__file__' in globals() else None
CSV_FIELDS = ['model', 'xmlid', 'field', 'odoo_value', 'quebec_value']

# Fields localized per model. Translatable names get a fr_CA translation; the others are rewritten.
FIELDS = {
    'res.partner': ['name', 'street', 'street2', 'city', 'zip', 'state_id', 'country_id', 'phone',
                    'email', 'website', 'function'],
    'hr.employee': ['name', 'job_title', 'work_email', 'work_phone', 'mobile_phone'],
    'hr.department': ['name'],
    'hr.job': ['name'],
    'crm.lead': ['name', 'partner_name', 'contact_name', 'email_from', 'phone', 'function', 'street',
                 'city', 'zip', 'state_id', 'country_id'],
    'crm.team': ['name'],
    'product.template': ['name'],
    'product.product': ['name'],  # applied to its template
    'product.category': ['name'],
    'pos.category': ['name'],
    'product.public.category': ['name'],
    'project.project': ['name'],
    'project.task': ['name'],
    'helpdesk.team': ['name'],
    'helpdesk.ticket': ['name', 'partner_name'],
    'planning.role': ['name'],
    'stock.warehouse': ['name'],
    'mrp.workcenter': ['name'],
}
# Records of these xmlids keep their values (OdooBot, the company's own partner: set elsewhere).
SKIP = {'base.partner_root', 'base.main_partner', 'base.public_partner',
        # demo companies' own partners: cap_fr_ca_demo names those companies
        'base.partner_demo_company_ca', 'stock.res_partner_company_1'}
# A contact of a company shares its address (Odoo syncs it): only the company's is localized.
ADDRESS = {'street', 'street2', 'city', 'zip', 'state_id', 'country_id'}


def _demo_xmlids(env):
    """{xmlid} of the records declared in the demo files of the installed modules."""
    from odoo.modules.module import get_manifest, get_module_path  # noqa: PLC0415 (Odoo shell only)
    result = set()
    for module in env['ir.module.module'].search([('state', '=', 'installed')]).mapped('name'):
        manifest = get_manifest(module)
        path = get_module_path(module)
        if not manifest or not path:
            continue
        for name in manifest.get('demo', []):
            file = os.path.join(path, name)
            if file.endswith('.xml') and os.path.exists(file):
                for record in ElementTree.parse(file).iter('record'):
                    xmlid = record.get('id')
                    if xmlid:
                        result.add(xmlid if '.' in xmlid else f'{module}.{xmlid}')
            elif file.endswith('.csv') and os.path.exists(file):
                with open(file, encoding='utf-8') as fh:
                    for row in csv.DictReader(fh):
                        xmlid = row.get('id')
                        if xmlid:
                            result.add(xmlid if '.' in xmlid else f'{module}.{xmlid}')
    return result


def _value(record, field):
    value = record.with_context(lang='en_US')[field]
    if record._fields[field].type == 'many2one':
        return value.get_external_id().get(value.id, '') if value else ''
    return value or ''


def export(env, out_dir, chunks=8):
    demo = _demo_xmlids(env)
    items = []
    for model, fields in FIELDS.items():
        if model not in env:
            continue
        fields = [f for f in fields if f in env[model]._fields]
        data = env['ir.model.data'].search([('model', '=', model)])
        templates = set()
        for imd in data:
            xmlid = f'{imd.module}.{imd.name}'
            if xmlid not in demo or xmlid in SKIP:
                continue
            record = env[model].browse(imd.res_id).exists()
            if not record:
                continue
            if model == 'product.product':
                if record.product_tmpl_id in templates or \
                        record.product_tmpl_id.get_external_id().get(record.product_tmpl_id.id, '') in demo:
                    continue  # the template is exported itself, or already through a variant
                templates.add(record.product_tmpl_id)
            values = {f: _value(record, f) for f in fields
                      if not (model == 'res.partner' and record.parent_id and f in ADDRESS)}
            values = {f: v for f, v in values.items() if v}
            if values:
                items.append({'model': model, 'xmlid': xmlid, 'values': values})
    for index, item in enumerate(items):
        item['id'] = index
    os.makedirs(out_dir, exist_ok=True)
    size = -(-len(items) // chunks)
    for n in range(chunks):
        chunk = items[n * size:(n + 1) * size]
        if chunk:
            with open(os.path.join(out_dir, f'in_{n}.json'), 'w', encoding='utf-8') as fh:
                json.dump(chunk, fh, ensure_ascii=False, indent=1)
    print(f'{len(items)} demo record(s) -> {out_dir}/in_*.json')


# Rows no demo export produces: records of our own modules, shipped as data rather than demo.
HAND_ROWS = [
    # tax agency partner of the payroll journal entries (partner names are not translatable)
    ['res.partner', 'cap_l10n_ca_hr_payroll_account.res_partner_cra', 'name', 'Canada Revenue Agency',
     'Agence du revenu du Canada'],
]


def import_(in_dir, target):
    rows = [list(row) for row in HAND_ROWS]
    for in_path in sorted(glob.glob(os.path.join(in_dir, 'in_*.json'))):
        out_path = in_path.replace('in_', 'out_')
        if not os.path.exists(out_path):
            print(f'missing {out_path}')
            return 1
        with open(in_path, encoding='utf-8') as fh:
            source = {str(i['id']): i for i in json.load(fh)}
        with open(out_path, encoding='utf-8') as fh:
            result = json.load(fh)
        for key, values in result.items():
            item = source.get(key)
            if not item or not isinstance(values, dict):
                continue
            if item['xmlid'] in SKIP:
                continue
            # moved to Canada without a province in Odoo's data: Québec, or its taxes don't apply
            if values.get('country_id') == 'base.ca' and 'state_id' in FIELDS[item['model']] \
                    and not values.get('state_id'):
                values = dict(values, state_id='base.state_ca_qc')
            for field, quebec in values.items():
                odoo = item['values'].get(field, '')
                if field in FIELDS[item['model']] and isinstance(quebec, str) and quebec.strip() \
                        and quebec != odoo:
                    rows.append([item['model'], item['xmlid'], field, odoo, quebec.strip()])
    rows.sort()
    with open(target, 'w', encoding='utf-8', newline='') as fh:
        writer = csv.writer(fh, lineterminator='\n')
        writer.writerow(CSV_FIELDS)
        writer.writerows(rows)
    print(f'{len(rows)} value(s) -> {target}')
    return 0


if __name__ == '__main__' and 'env' not in globals():  # not when exec'd in an Odoo shell
    if len(sys.argv) != 3 or sys.argv[1] != 'import':
        sys.exit(__doc__)
    sys.exit(import_(sys.argv[2], os.path.join(HERE, '..', 'cap_fr_ca_demo', 'data', 'quebec_demo.csv')))
