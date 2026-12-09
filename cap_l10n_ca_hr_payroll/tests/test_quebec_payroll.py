from datetime import date, timedelta

from odoo.tests import tagged

from odoo.addons.cap_l10n_ca_hr_payroll.models import cap_ca_tax as tax

from .common import SUNDAY, CaPayrollCase

JANUARY = date(2026, 1, 4)
FEDERAL_IN_QUEBEC = 0.14 * (1 - 0.165)  # lowest federal rate less the Québec abatement


@tagged('post_install', '-at_install', 'cap_ca_payroll')
class TestQuebecPayroll(CaPayrollCase):
    """Golden values of the Québec payroll, checked against CRA PDOC and Revenu Québec WebRAS
    (2026), paid bi-weekly unless said otherwise."""

    def _delta(self, after, before, code):
        return round(after.get(code, 0.0) - before.get(code, 0.0), 2)

    def test_salaried_employee_matches_the_validated_quebec_case(self):
        lines = self._lines(self._slip())
        self.assertEqual(
            {code: lines[code] for code in ('GROSS', 'FED_TAX', 'PROV_TAX', 'QPP', 'QPP2', 'EI', 'QPIP', 'NET')},
            {'GROSS': 2230.77, 'FED_TAX': 160.11, 'PROV_TAX': 202.72, 'QPP': 132.06, 'QPP2': 0.0,
             'EI': 29.0, 'QPIP': 9.59, 'NET': 1697.29})
        self.assertEqual((lines['QPP_ER'], lines['EI_ER'], lines['QPIP_ER']), (132.06, 40.6, 13.43))

    def test_qpp_is_rounded_once_like_webras(self):
        # WebRAS case 7: 0.0630 x (4,833.33 - 3,500 / 12) = 286.12
        lines = self._pay(58000 / 12, 'monthly')
        self.assertEqual((lines['QPP'], lines['QPIP'], lines['PROV_TAX']), (286.12, 20.78, 439.22))

    def test_quebec_tax_in_the_highest_bracket_matches_webras(self):
        lines = self._pay(150000 / 26)
        self.assertEqual((lines['PROV_TAX'], lines['QPP'], lines['QPIP']), (952.16, 354.98, 24.81))
        self.assertEqual(self._pay(250000 / 26)['PROV_TAX'], 1932.64)

    def test_bonus_matches_webras_and_pdoc(self):
        lines = self._pay(58000 / 26, inputs={'BONUS': 2000.0})
        self.assertEqual((lines['PROV_TAX'], lines['QPIP']), (578.92, 18.19))  # WebRAS case 8
        self.assertEqual((lines['FED_TAX'], lines['QPP'], lines['EI']), (423.76, 258.06, 55.0))  # PDOC case 8

    def test_high_income_with_a_full_claim_matches_pdoc(self):
        self.assertEqual(self._pay(250000 / 26, cap_federal_claim=16452)['FED_TAX'], 1698.0)  # PDOC case 5

    def test_quebec_tax_matches_the_example_of_the_guide(self):
        """TP-1015.F-V appendix 1: 4,000 $ every two weeks, 200 $ RRSP, 21,830 $ of credits."""
        lines = self._pay(4000.0, inputs={'RRSP': 200.0}, cap_provincial_claim=21830.0)
        self.assertEqual((lines['BASIC'], lines['QPP'], lines['PROV_TAX']), (4000.0, 243.52, 482.01))

    def test_quebec_small_lump_sum_flat_rate(self):
        self.assertEqual(self._pay(12000 / 26)['PROV_TAX'], 0.0)
        self.assertEqual(self._pay(12000 / 26, inputs={'BONUS': 500.0})['PROV_TAX'], 35.0)

    def test_deductions_before_and_after_tax(self):
        before = self._lines(self._slip())
        rrsp = self._lines(self._slip({'RRSP': 100.0}))
        self.assertAlmostEqual(self._delta(rrsp, before, 'FED_TAX'), -100 * FEDERAL_IN_QUEBEC, delta=0.02)
        self.assertAlmostEqual(self._delta(rrsp, before, 'PROV_TAX'), -(1660.04 * 0.19 + 939.96 * 0.14) / 26, delta=0.02)
        self.assertEqual((self._delta(rrsp, before, 'QPP'), self._delta(rrsp, before, 'EI')), (0.0, 0.0))
        union = self._lines(self._slip({'UNION': 50.0}))
        self.assertAlmostEqual(self._delta(union, before, 'FED_TAX'), -50 * FEDERAL_IN_QUEBEC, delta=0.02)
        self.assertEqual(self._delta(union, before, 'PROV_TAX'), 0.0)
        after_tax = self._lines(self._slip({'GARNISH': 200.0, 'ADVANCE': 50.0}))
        self.assertEqual(self._delta(after_tax, before, 'FED_TAX'), 0.0)
        self.assertEqual(self._delta(after_tax, before, 'NET'), -250.0)

    def test_quebec_only_benefit_raises_the_quebec_tax_only(self):
        before = self._lines(self._slip())
        after = self._lines(self._slip({'TAXBEN': 100.0}))
        self.assertEqual(after['GROSS'], before['GROSS'])  # not paid in cash
        self.assertAlmostEqual(self._delta(after, before, 'PROV_TAX'), 19.0, delta=0.5)
        self.assertEqual(self._delta(after, before, 'QPP'), 6.3)
        self.assertEqual(self._delta(after, before, 'EI'), 0.0)

    # -- year to date -----------------------------------------------------------------------
    def test_bonus_does_not_trigger_qpp2(self):
        lines = self._lines(self._slip({'BONUS': 1000.0}))
        self.assertEqual((lines['GROSS'], lines['QPP2'], lines['QPP'], lines['EI']), (3230.77, 0.0, 195.06, 42.0))

    def test_contributions_stop_at_the_maximums_of_the_year(self):
        self._pay(74000.0)
        self._slip(date_from=JANUARY, validate=True)  # pays the year's QPP (4,479.30) and EI (895.70)
        self.version.sudo().wage = 6346.15
        lines = self._lines(self._slip())
        self.assertEqual((lines['QPP'], lines['EI'], lines['QPIP'], lines['QPP2']), (0.0, 0.0, 27.29, 229.85))
        self.assertEqual(lines['QPP_ER'], lines['QPP2'])

    def test_tax_credits_keep_the_maximums_once_reached(self):
        self.version.sudo().wage = 90000.0
        self._slip(date_from=JANUARY, validate=True)  # pays the year's QPP, QPP2 and EI
        lines = self._pay(5200.0)
        self.assertEqual((lines['QPP'], lines['QPP2'], lines['EI']), (0.0, 0.0, 0.0))
        # T4127 K2Q: the credits of the yearly maximums (QPP base 3,768.30, EI 895.70, QPIP 442.90),
        # not of the nothing withheld: (0.26 x 135,200 - 10,241 - 0.14 x (16,452 + 5,106.90) - 210.14)
        # x (1 - 16.5 %) / 26
        self.assertEqual(lines['FED_TAX'], 696.35)

    def test_premiums_round_half_cents_up(self):
        lines = self._pay(1125.0)
        self.assertEqual((lines['EI'], lines['EI_ER']), (14.63, 20.48))  # 1,125 x 1.30 % = 14.625

    def test_the_pay_that_reaches_the_maximum_pays_what_is_left(self):
        self.version.sudo().wage = 70000.0
        self._slip(date_from=JANUARY, validate=True)  # QPP 4,401.52
        self.version.sudo().wage = 6346.15
        self.assertEqual(self._lines(self._slip())['QPP'], 77.78)

    def test_only_validated_payslips_of_the_year_count(self):
        self.version.sudo().wage = 70000.0
        self._slip(date_from=JANUARY)  # draft
        self._slip(date_from=JANUARY + timedelta(days=14), validate=True).action_payslip_cancel()
        self.version.sudo().wage = 6346.15
        lines = self._lines(self._slip())
        self.assertEqual((lines['QPP'], lines['EI']), (391.33, 82.5))

    # -- pure maths -------------------------------------------------------------------------
    def test_federal_personal_amount_decreases_for_high_incomes(self):
        brackets = self.env['hr.rule.parameter']._get_parameter_from_code('cap_ca_federal_brackets', date(2026, 6, 1))
        self.assertEqual(tax.federal_personal_amount(brackets, 16452, 14829, 181440), 16452)
        self.assertEqual(tax.federal_personal_amount(brackets, 16452, 14829, 258482), 14829)
        self.assertEqual(tax.federal_personal_amount(brackets, 16452, 14829, 220000), 15639.68)
        self.assertEqual(tax.rate_and_constant(brackets, 60000.0)[1], 3804)

    def test_quebec_highest_bracket_uses_the_published_constant(self):
        brackets = self.env['hr.rule.parameter']._get_parameter_from_code('cap_ca_qc_brackets', date(2026, 6, 1))
        self.assertEqual(tax.rate_and_constant(brackets, 150000.0), (0.2575, 10465.0))

    def test_split_overtime_by_day(self):
        days = {SUNDAY + timedelta(days=i): 9.0 for i in range(1, 6)}  # 45 h in one week
        split = tax.split_overtime_by_day(days, 40.0)
        self.assertEqual(sum(ot for _reg, ot in split.values()), 5.0)
