"""Canadian payroll maths (CRA T4127, Revenu Québec TP-1015.F), without any Odoo dependency.

Tax brackets are the rule parameter values ``[(up_to, rate_percent[, constant_k]), ...]``,
``up_to`` being 0 for the highest bracket and ``constant_k`` the constant published in the
tables of the year (computed from the thresholds when missing or 0).
"""
import math
from collections import defaultdict


def _sorted_brackets(brackets):
    return sorted(brackets, key=lambda b: b[0] or float('inf'))


def bracket_tax(brackets, income):
    """Exact yearly tax of the brackets on ``income``."""
    tax, lower = 0.0, 0.0
    for bracket in _sorted_brackets(brackets):
        if income <= lower:
            break
        upper = bracket[0] or float('inf')
        tax += (min(income, upper) - lower) * bracket[1] / 100.0
        lower = upper
    return tax


def lowest_rate(brackets):
    """Lowest rate, as a fraction: the rate of the personal credits."""
    return _sorted_brackets(brackets)[0][1] / 100.0


def bracket_of(brackets, income):
    ordered = _sorted_brackets(brackets)
    return next((b for b in ordered if not b[0] or income <= b[0]), ordered[-1])


def marginal_rate(brackets, income):
    """Rate of the bracket of ``income`` (T of the Revenu Québec formulas), as a fraction."""
    return bracket_of(brackets, income)[1] / 100.0


def rate_and_constant(brackets, income):
    """(R, K) of the bracket of ``income``: its yearly tax is R x income - K.

    K is the published constant when the bracket has one, else the one of its thresholds rounded
    to the dollar like the published tables (Revenu Québec publishes 10,465 $ for the highest
    2026 bracket where its thresholds give 10,465.54 $).
    """
    bracket = bracket_of(brackets, income)
    rate = bracket[1] / 100.0
    published = bracket[2] if len(bracket) > 2 else 0.0
    if published:
        return rate, published
    return rate, math.floor(rate * income - bracket_tax(brackets, income) + 0.5)


def table_tax(brackets, income):
    """Yearly tax as the CRA and Revenu Québec tables give it (R x A - K, K to the dollar)."""
    rate, constant = rate_and_constant(brackets, income)
    return rate * income - constant


def federal_personal_amount(brackets, amount_max, amount_min, net_income):
    """Federal basic personal amount (BPAF, CRA T4127 chapter 2): the maximum up to the start of
    the second highest bracket, the minimum from the start of the highest one, reduced in
    proportion in between."""
    ordered = _sorted_brackets(brackets)
    if len(ordered) < 4 or not amount_min:
        return amount_max
    start, end = ordered[-3][0], ordered[-2][0]
    if net_income <= start:
        return amount_max
    if net_income >= end:
        return amount_min
    return round(amount_max - (net_income - start) * ((amount_max - amount_min) / (end - start)), 2)


def pension_amount(earnings, rate, base_rate, exemption, periods, split=True):
    """QPP / CPP base and first additional contribution of one pay, before the yearly maximum:
    (earnings - exemption / periods) x rate.

    With ``split`` (CPP, CRA PDOC), the base and the first additional parts are each rounded to
    the cent. Without it (QPP, TP-1015.F and WebRAS), the contribution is rounded once: 286.12
    where PDOC gives 286.13.
    """
    pensionable = max(earnings - exemption / periods, 0.0) if periods else 0.0
    if not split:
        return round(pensionable * rate / 100.0 + 1e-9, 2)
    return round(pensionable * base_rate / 100.0 + 1e-9, 2) \
        + round(pensionable * (rate - base_rate) / 100.0 + 1e-9, 2)


def split_overtime_by_day(hours_by_day, weekly_threshold):
    """``{day: (regular, overtime)}``: in each week (Monday to Sunday), the hours past
    ``weekly_threshold``, counted day after day, are overtime."""
    result, worked = {}, defaultdict(float)
    for day in sorted(hours_by_day):
        week = day.isocalendar()[:2]
        hours = hours_by_day[day]
        regular = max(min(hours, weekly_threshold - worked[week]), 0.0)
        worked[week] += hours
        result[day] = (regular, hours - regular)
    return result
