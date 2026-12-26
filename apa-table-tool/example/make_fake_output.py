#!/usr/bin/env python3
"""Write made-up model output in the print format of R's glmmTMB and fixest summary().
All numbers are invented: no real customers, no real data and no fitted model. The topic is a fictional cafe chain."""
import math, os

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "r_output")
SIGNIF = "---\nSignif. codes:  0 '***' 0.001 '**' 0.01 '*' 0.05 '.' 0.1 ' ' 1\n"


def p_of(z):
    return math.erfc(abs(z) / math.sqrt(2))


def stars(p):
    return "***" if p < .001 else "**" if p < .01 else "*" if p < .05 else "." if p < .1 else ""


def coef_lines(terms):
    w = max(len(t[0]) for t in terms) + 1
    out = [" " * w + f"{'Estimate':>17} {'Std. Error':>17} {'z value':>9} {'Pr(>|z|)':>11}"]
    for name, b, se in terms:
        z = b / se
        p = p_of(z)
        ps = "< 2.22e-16" if p < 2.22e-16 else f"{p:.5g}"
        out.append(f"{name:<{w}}{b:17.12f} {se:17.12f} {z:9.5f} {ps:>11} {stars(p)}")
    return "\n".join(out)


def glmmtmb(family, formula, n, ll, disp, terms):
    k = len(terms) + 1
    fit = [-2 * ll + 2 * k, -2 * ll + k * math.log(n), ll, -2 * ll]
    return (f" Family: {family}  ( log )\nFormula:          {formula}\nData: fake_customers\n\n"
            f"      AIC       BIC    logLik -2*log(L)  df.resid \n"
            f"{fit[0]:9.1f} {fit[1]:9.1f} {fit[2]:9.1f} {fit[3]:9.1f} {n - k:9d} \n\n\n"
            f"Dispersion {'estimate' if family == 'Gamma' else 'parameter'} for {family} family "
            f"({'sigma^2' if family == 'Gamma' else ''}): {disp} \n\nConditional model:\n" + coef_lines(terms) + "\n" + SIGNIF)


def fixest(dep, n, ll, bic, r2, cor, terms):
    return (f"Poisson estimation, Dep. Var.: {dep}\nObservations: {n}\nFixed-effects: store: 8\n"
            f"Standard-errors: Clustered (store) \n" + coef_lines(terms) + "\n" + SIGNIF +
            f"Log-Likelihood: {ll}   Adj. Pseudo R2: {r2}\n           BIC: {bic}     Squared Cor.: {cor}\n")


SPEND = [
    [("(Intercept)", 5.812345678901, .084512345678), ("age", .004812345678, .002112345678), ("app_user", .213456789012, .048123456789),
     ("segmentfamily", .305678901234, .061234567890), ("segmentstudent", -.187654321098, .058765432109), ("weekend_share", .091234567890, .072345678901)],
    [("(Intercept)", 5.698765432109, .091234567890), ("age", .004398765432, .002245678901), ("app_user", .108765432109, .069876543210),
     ("segmentfamily", .281234567890, .073456789012), ("segmentstudent", -.254321098765, .071234567890), ("weekend_share", .088765432109, .072198765432),
     ("app_user:segmentfamily", .052345678901, .118765432109), ("app_user:segmentstudent", .243210987654, .112345678901)]]
VISITS = [("age", -.001234567890, .001876543210), ("app_user", .176543210987, .036543210987), ("segmentfamily", -.069876543210, .035654321098),
          ("segmentstudent", .298765432109, .047654321098), ("weekend_share", -.112345678901, .084567890123)]

if __name__ == "__main__":
    os.makedirs(HERE, exist_ok=True)
    f = "monthly_spend ~ age + app_user "
    with open(os.path.join(HERE, "01_spend_gamma.txt"), "w") as h:
        h.write(glmmtmb("Gamma", f + "+ segment + weekend_share", 800, -4312.4, "0.412", SPEND[0]))
        h.write(glmmtmb("Gamma", f + "* segment + weekend_share", 800, -4308.9, "0.408", SPEND[1]))
    with open(os.path.join(HERE, "02_visits_poisson.txt"), "w") as h:
        h.write(fixest("monthly_visits", 800, "-1,874.6", "3,836.1", "0.084213", "0.176542", VISITS))
