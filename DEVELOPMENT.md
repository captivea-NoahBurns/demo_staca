# DemoDataQuebec — development

Consultants: see [README.md](README.md). This file is for developers of the Québec modules.

## Québec French terminology for Odoo 20

Odoo's *French (CA)* language loads France French (`fr.po`) and then each module's `fr_CA.po`,
which are Odoo 9 leftovers covering almost nothing. A Québec user therefore sees *devis, avoir,
e-mail, TVA, tchat, note de frais…*. `cap_fr_ca` replaces those terms with Québec usage (OQLF) for
**fr_CA users only**, across every installed app: views, menus, fields, selections, reports, mail
templates, and strings written in Python (`_()`) and JavaScript (`_t`).

Built for demos on a fresh, standard Odoo 20 (community + enterprise).

## Use

Four modules:

- **Québec French Terminology** (`cap_fr_ca`): the Québec wording, for users whose language is
  French (CA). Installs itself (`auto_install`) on databases where it is in the addons path; it
  changes nothing for other languages.
- **Québec French Demo Setup** (`cap_fr_ca_demo`): on databases **with demo data** only, activates
  French (CA) and makes it the language of the users, the contacts in English, new contacts and
  users, and the websites (so documents, emails and the portal are French too). Gives Odoo's demo
  contacts, products, employees, leads, projects and tickets Québec values
  (`data/quebec_demo.csv`, only where the record still has Odoo's value). While Accounting is not
  installed, moves the main company to Montréal, so Accounting installs the Canadian localization.
  Moves Brussels time to Montréal time and puts the demo companies in Québec, at setup and every
  time the database loads (apps installed later bring their own demo data). Also installs itself;
  on a database without demo data it changes nothing.
- **Québec French Demo Setup - Canadian Accounting** (`cap_fr_ca_demo_l10n_ca`): installs itself
  with the Canadian accounting localization on demo databases, reloads the main company on the
  Canadian chart (TPS + TVQ, CAD) with Odoo's accounting demo, and archives Odoo's "CA Company".
  Only works when Accounting is installed before the apps whose demo data uses the accounting
  setup (Point of Sale...); otherwise the main company keeps the generic chart and CA Company
  stays, moved from the Yukon to Québec.
- **Québec French Demo Setup - AI Demo Data** (`cap_fr_ca_demo_ai`): installs itself with Demo Data
  AI (`cap_DemoDataAI`, a nightly copy of Riss-Group/DemoDataAI). For a Canadian demo: company
  in Québec on the Canadian chart, fr_CA users and contacts, Québec instructions in the AI prompts.
  For every demo: the prospect's website text in the prompts.

On a demo database they install themselves and the first login is in Québec French. Apps
installed afterwards follow. On any other database: activate *French (CA)* (Settings › Languages),
set the users to it, install `cap_fr_ca`.

Restart the server after installing or uninstalling `cap_fr_ca` (the Python/JS string patch is per
process). Uninstalling it puts Odoo's own fr_CA text back.

### One repository: modules and template

This repository is the GitHub *template repository* consultants start demos from (see README.md):
everything on `main` reaches the next demo created with *Use this template*. Change it through pull
requests.

`cap_DemoDataAI/` is a copy of Demo Data AI, which stays its own repository
(Riss-Group/DemoDataAI, branch `v20-main`): the workflow `.github/workflows/sync-demodataai.yml`
refreshes the copy and `requirements.txt` every night (or Actions › Sync Demo Data AI › Run
workflow). It needs the secret `DEMODATAAI_TOKEN`: a fine-grained token, resource owner Riss-Group,
repository DemoDataAI only, *Contents: read-only* (approved by a Riss-Group admin). Without the
secret the run skips. Repositories created from the template carry the workflow but never run it.
Never edit `cap_DemoDataAI/` here: the next refresh overwrites it.

## Glossary (France → Québec)

| Area | Change |
|---|---|
| Sales | devis → soumission · remise → rabais (escompte for early payment, dépôt for bank deposits) · bon de réduction → coupon · ticket de caisse → reçu |
| Accounting | avoir / facture d'avoir → note de crédit · TVA → taxe (EU-specific VAT left alone) · HT → avant taxes · TTC → taxes incluses · exercice → exercice financier · compte de résultat → état des résultats · balance âgée → âge des comptes · balance générale → balance de vérification · lettrage/lettrer → rapprochement/rapprocher · relance → rappel · acompte → dépôt · prélèvement → débit préautorisé · RIB → coordonnées bancaires |
| Communication | e-mail/mail → courriel · tchat/chat → clavardage · live chat → clavardage en direct · chatbot → agent conversationnel · newsletter → infolettre · mailing → envoi massif · spam → pourriel · blog → blogue · login → identifiant · SMS → texto · smartphone → téléphone intelligent · e-commerce → commerce électronique |
| Inventory | stock → inventaire (*rupture de stock* kept) |
| HR / Payroll | note de frais → compte de dépenses · fiche/bulletin de paie → talon de paie · congés payés → vacances · arrêt maladie → congé de maladie · salarié → employé · mutuelle → assurance collective · planning → planification |
| Misc | week-end → fin de semaine · mobile/portable (phone) → cellulaire · parking → stationnement · ticket (helpdesk) → billet |

*Plan comptable* is kept: *charte des comptes* is itself an anglicism (OQLF).

## How it works

```
Odoo + eh_* fr.po (+ .pot, + module fr_CA.po)   tools/manual_fr_CA.po (hand-reviewed)
tools/gapfill_fr_CA.po (strings Odoo left English)                       │
                │                                            │
                ▼                                            ▼
     cap_fr_ca/lib/fr_ca_rules.py  ──►  tools/build_overrides.py  ──►  cap_fr_ca/i18n_overrides/<module>.po
     (protect code, phrase rules,                │                         (8,468 exact msgid → msgstr,
      noun swaps with gender/number/             │                          3,466 of them gap-fill)
      elision agreement)                         └─► tools/report.csv (every change, for review)
```

Runtime (`cap_fr_ca`), no regex, only exact strings:

- **Records**: after Odoo loads a module's po files (install, upgrade, language update), the
  module's override file is imported on top (`ir.module.module._load_module_terms`), including
  `noupdate` records such as mail templates. Installing/upgrading `cap_fr_ca` itself re-applies
  every app once the registry is fully loaded (`_register_hook`), then fixes view copies Odoo made
  at runtime (website pages, helpdesk team forms) term by term.
- **Python/JS strings**: `CodeTranslations._get_code_translations` is wrapped to lay the overrides
  on top for `fr_CA` only.

Hand edits of fr_CA translations of the same strings are overwritten when the terms are re-applied.

## Updating the overrides

After `odev version update 20.0` (new Odoo strings) or a glossary change:

```bash
~/Odoo/versions/20.0/.venv/bin/python -I tools/build_overrides.py
odev start cap-fr-ca -u cap_fr_ca --stop-after-init --fg --errors
```

### Strings Odoo has not translated yet

Odoo 20's own French is incomplete (about 8 % of the strings of a demo database were still English in
November 2026). `tools/gapfill_fr_CA.po` holds our Québec French for those strings (`msgctxt` =
module); the build uses it only while Odoo's `fr.po` has no translation, so Odoo's own text takes
over once it exists. After an Odoo update, fill the new gaps:

```bash
psql -d <demo db> -Atc "select name from ir_module_module where state='installed'" > /tmp/modules.txt
# strings newer than Odoo's own .pot (in the code, in no fr.po yet): a template of the same database
$(odev cmd <project> | sed 's/ -c / i18n export -c /') -d <demo db> -l pot -o /tmp/db.pot -- $(cat /tmp/modules.txt)
~/Odoo/versions/20.0/.venv/bin/python -I tools/gapfill.py export /tmp/modules.txt /tmp/gap --pot /tmp/db.pot
# translate each /tmp/gap/in_<n>.json into /tmp/gap/out_<n>.json ({"<id>": "<Québec French>"})
~/Odoo/versions/20.0/.venv/bin/python -I tools/gapfill.py import /tmp/gap
~/Odoo/versions/20.0/.venv/bin/python -I tools/build_overrides.py
```

Odoo's `.pot` files lag behind its code: a string added since (e.g. the payslip form's *Changing the
structure will recompute the payslip…*) is in no `.pot` and no `fr.po`, so neither the rules nor the
regular gap-fill see it. With `--pot`, the export takes those strings from the database's template;
the gap-fill entry keeps their references (`#:` lines) and the build ships it under them until
Odoo's `fr.po` has the string. Use a database with the apps of the demos (the payroll strings were
filled from a payroll demo, Dec. 2026).

The build refuses a gap-fill entry whose placeholders or HTML tags differ from the English. Other
countries' localization modules (`l10n_*` except `l10n_ca*`) are left out entirely: *TVA* or *fiche de
paie* are their legal terms.

The build stops when the rules flag a string they can't settle (gender agreement far from the
noun, a pronoun referring back, *d'avoir*…): it writes the candidates to `tools/flagged_fr_CA.po`.
Fix them, copy them into `tools/manual_fr_CA.po` (`msgctxt` = Odoo module, or `*`), run again.
The build also refuses any string whose placeholders (`%s`, `%(x)s`, `{x}`) would change.

### Québec demo dataset

`cap_fr_ca_demo/data/quebec_demo.csv` (model, xmlid, field, Odoo value, Québec value) is built from
the demo records of a demo database with the demo apps installed:

```bash
echo "exec(open('tools/demo_dataset.py').read()); export(env, '/tmp/qc')" \
    | odev shell cap-fr-ca --db cap-fr-ca-demo
# write /tmp/qc/out_<n>.json ({"<id>": {"<field>": "<Québec value>"}}) for each in_<n>.json
python3 -I tools/demo_dataset.py import /tmp/qc
```

Translatable names (products, categories, projects...) only get a Québec value where Odoo ships no
French for them; Odoo's French gets the Québec terms from `cap_fr_ca`.

A few rows are not demo records and no export produces them: they are kept in `HAND_ROWS`
(`tools/demo_dataset.py`), which the import writes back every time. Today: the payroll tax agency
partner (*Canada Revenue Agency* → *Agence du revenu du Canada*; partner names are not translatable).

### Canadian payroll (`cap_l10n_ca_hr_payroll`, `cap_l10n_ca_hr_payroll_account`)

Built on Odoo Enterprise `hr_payroll` (Odoo 20), on the model of `l10n_us_hr_payroll`. It replaced
ERP Heritage's EH HR modules and `cap_fr_ca_payroll*` (Dec. 2026, task #257035; no data migration).

- **Provinces**: standard `res.country.state`. A province is *available* when a structure has it
  (`hr.payroll.structure.cap_state_id`; only `structure_quebec` ships) and *enabled* per company
  (`res.company.cap_payroll_state_ids`, Settings › Payroll › Canada). `hr.version.cap_state_id`
  (default: work address province) picks the structure (`_compute_struct_id`); a missing or
  disabled province blocks validation (warning `hr_payroll_warning_ca_province`).
- **Legal values**: dated `hr.rule.parameter` records, `data/hr_rule_parameters_data.xml`. Federal
  codes `cap_ca_*`, Québec `cap_ca_qc_*` (a new province: `cap_ca_<xx>_*`), read with
  `payslip._cap_ca_param(name, province=True)`. Each value's description gives its source. Odoo's
  own "modified by user" flag, chatter and *Reset* cover the official / changed status, and
  `_get_data_files_to_update` lets Odoo's payroll data update reload them.
- **Maths**: `models/cap_ca_tax.py` (pure functions: brackets, constant K, BPAF, pension,
  overtime split); `models/hr_payslip.py` (contributions, federal T4127 and Québec TP-1015.F tax,
  bonus method, hours, holidays, sick days, vacation); `models/hour_bank.py` (Time Off allocations
  of the *Hour Bank* type). Rules (`data/hr_salary_rule_data.xml`) are one-line calls:
  `result = -payslip._cap_ca_pension(localdict)`. Deductions are negative lines; rule flags
  (`cap_taxable_federal`, `cap_pensionable`, ...) say what each earning counts in.
- **Year to date**: by payment date (`paid_date`, as the US), from Jan. 1; `cap_ytd` and
  `cap_balance` in the rules' local dict.
- **Pay run**: `cap_ca_schedule_pay` filters the versions on `schedule_pay`, the period must be one
  period of it (`_check_cap_ca_period`), `cap_ca_payment_date` goes to the payslips' `paid_date`.
  *Submit for Validation* schedules `mail_activity_type_payrun_validation` for the officers.
- **Accounting**: `_configure_payroll_account_ca_2023` maps the rules to the Canadian chart
  (`l10n_ca_*` accounts); agency partners on the rules (`res_partner_cra`,
  `res_partner_revenu_quebec`).
- **French**: our own `i18n/fr_CA.po` files are hand-written and `cap_fr_ca` never rewrites them
  (`build_overrides.py` only reads Odoo's `fr.po`). `tests/test_terminology.py` runs `cap_fr_ca`'s
  rules over both payroll po files: *talon de paie*, never *bulletin* / *fiche de paie*. Wording the
  rules would change on purpose is listed in its `KEPT` (*congé payé*, the wording of LNT s. 55 for
  banked overtime). The sources of the legal values (`hr.rule.parameter.description`, not
  translatable in Payroll) are made translatable here (`models/hr_rule_parameter.py`, column turned
  into jsonb; `uninstall_hook` turns it back into text) and their French is in the po.
- **Demo**: `hr.payslip.run._cap_ca_seed_demo_payroll(company)`, called by the *Payroll (Québec)*
  step of `cap_fr_ca_demo_ai` (which installs `cap_l10n_ca_hr_payroll` by name, without depending
  on it).

### Each new year (before the first pay paid in January)

1. Read the "principal changes" of the January T4127 (CRA) and TP-1015.F-V (Revenu Québec; its
   site refuses automated downloads, fetch the PDF by hand).
2. Add a `hr.rule.parameter.value` dated Jan. 1 for each changed value in
   `data/hr_rule_parameters_data.xml` (keep the previous years), with the source. Québec
   brackets keep Revenu Québec's published constants as 3rd value.
3. Add the guide's examples to `tests/test_quebec_payroll.py` and recompute the PDOC / WebRAS cases.
4. Deploy before the first payment date of the year, then run Payroll's data update.


### Demo Data AI, locally

`cap_DemoDataAI` is in this repository: install `requirements.txt` in the 20.0 virtualenv
(`~/Odoo/versions/20.0/.venv/bin/pip install -r requirements.txt`).

## Tests

```bash
odev start cap-fr-ca -u cap_fr_ca,cap_fr_ca_demo,cap_fr_ca_demo_l10n_ca,cap_fr_ca_demo_ai \
    --test-tags /cap_fr_ca,/cap_fr_ca_demo,/cap_fr_ca_demo_l10n_ca,/cap_fr_ca_demo_ai --stop-after-init --fg
```

`tests/test_rules.py` covers the rule engine; `tests/test_overrides.py` covers records, the
re-apply after Odoo reloads its translations, Python and JS strings, runtime view copies, other
languages left alone, and placeholders in every override.

A data file's `%(xmlid)d`, `ref=` and menuitem `action` / `parent` / `groups` resolve while the file
is parsed: the id must be defined in an earlier data file or higher in the same file. Updating an
installed module never shows a forward reference; only a fresh install does, as the Odoo.sh build.

Payroll tests (Odoo 20 local setup):

```bash
odoo-bin -c odoo20.conf -d <db> --no-http -i cap_l10n_ca_hr_payroll,cap_l10n_ca_hr_payroll_account \
    --test-tags /cap_l10n_ca_hr_payroll,/cap_l10n_ca_hr_payroll_account --stop-after-init
```

They run as a payroll officer (not an administrator) and cover Noah's golden cases (validated
58 k case NET 1 697.29, WebRAS 4/5/7/8, PDOC 5/8, TP-1015 appendix), hours, leave, hour bank, pay
runs, province blocking, SIN, roles, the pay stub and the journal entry.

The Odoo.sh build of a demo created from the template installs every module of the repo on a new
database **in English only**, then runs their tests. Odoo.sh also flags a module whose tests log a
WARNING, even when they all pass. Odoo.sh has Chrome and runs the browser tests (`start_tour`)
that a local run skips: export `ODOO_BROWSER_BIN` (Playwright's Chromium) first. To run the build
locally: `odev start demodataquebec --db <new> -i <every module of the repo> --test-tags /<each module> --stop-after-init --fg`.

## Known limits

- Strings Odoo never translated are covered only for the modules of the demo database, as of the
  last gap-fill run; app store descriptions and `mass_mailing_themes` sample copy stay English.
  Stored data written in English (demo chatter, tracking messages) is not a translation and stays.
- Documents follow the customer's language (portal, PDF, emails): a demo customer left in English
  gets English documents.
- Data created by Python at install time with already-translated values (e.g. some journal or
  account names from the chart template) is not po-driven; fix case by case if a demo shows one.
- One server process serving several databases applies the Python/JS overrides to all of them
  for fr_CA users.
