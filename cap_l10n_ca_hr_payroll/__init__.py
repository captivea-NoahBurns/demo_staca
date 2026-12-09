from odoo.tools import sql

from . import controllers
from . import models


def uninstall_hook(env):
    """Give Payroll's rule parameter descriptions their plain text column back: this module made
    them translatable (jsonb), and Payroll alone would read the jsonb as raw text."""
    column = sql.table_columns(env.cr, 'hr_rule_parameter').get('description')
    if column and column['udt_name'] == 'jsonb':
        sql.convert_column_translatable(env.cr, 'hr_rule_parameter', 'description', 'text')
