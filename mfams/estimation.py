"""Past-sample parameter estimates and approximate confidence intervals."""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import mean, stdev


@dataclass(frozen=True)
class FillObservation:
    distance: float
    exposure: float
    fills: int


@dataclass(frozen=True)
class Estimate:
    value: float
    standard_error: float
    ci95: tuple[float, float]


@dataclass(frozen=True)
class FillCurveFit:
    A: Estimate
    k: Estimate
    poisson_pseudo_r_squared: float
    observations: int
    converged: bool


def estimate_sigma(returns: list[float], dt: float) -> Estimate:
    """Estimate Brownian volatility from completed returns over interval dt."""
    if dt <= 0 or len(returns) < 2:
        raise ValueError("positive dt and at least two past returns are required")
    center = mean(returns)
    sample_sd = stdev(returns)
    sigma = sample_sd / math.sqrt(dt)
    standard_error = sigma / math.sqrt(2 * (len(returns) - 1))
    return Estimate(sigma, standard_error, (max(0.0, sigma - 1.96 * standard_error),
                                               sigma + 1.96 * standard_error))


def fit_fill_curve(observations: list[FillObservation]) -> FillCurveFit:
    """Fit count/exposure = A*exp(-k*distance) by Poisson maximum likelihood.

    The logarithm of A and -k are fitted directly to Poisson counts with exposure
    as an offset; zero-count observations are retained rather than discarded.
    """
    valid = [item for item in observations if item.exposure > 0 and item.distance >= 0 and item.fills >= 0]
    if len(valid) < 3 or len({round(item.distance, 10) for item in valid}) < 2:
        raise ValueError("need at least three observations at two or more distances")
    if sum(item.fills for item in valid) == 0:
        raise ValueError("cannot estimate a fill curve with no fills")

    # beta = (log(A), -k); initialize from total rate and iterate Newton steps.
    beta0 = math.log(sum(item.fills for item in valid) / sum(item.exposure for item in valid))
    beta = [beta0, -0.5]
    converged = False
    information = [[0.0, 0.0], [0.0, 0.0]]
    for _ in range(100):
        gradient = [0.0, 0.0]
        information = [[0.0, 0.0], [0.0, 0.0]]
        for item in valid:
            x = (1.0, item.distance)
            rate = math.exp(max(-40.0, min(40.0, beta[0] + beta[1] * item.distance)))
            expected = item.exposure * rate
            for row in range(2):
                gradient[row] += (item.fills - expected) * x[row]
                for col in range(2):
                    information[row][col] += expected * x[row] * x[col]
        determinant = information[0][0] * information[1][1] - information[0][1] ** 2
        if determinant <= 1e-14:
            raise ValueError("fill distances do not identify both curve parameters")
        step = [
            (information[1][1] * gradient[0] - information[0][1] * gradient[1]) / determinant,
            (information[0][0] * gradient[1] - information[0][1] * gradient[0]) / determinant,
        ]
        step = [max(-2.0, min(2.0, value)) for value in step]
        beta = [beta[index] + step[index] for index in range(2)]
        if max(abs(value) for value in step) < 1e-8:
            converged = True
            break

    determinant = information[0][0] * information[1][1] - information[0][1] ** 2
    cov00 = information[1][1] / determinant
    cov11 = information[0][0] / determinant
    A = math.exp(beta[0])
    k = -beta[1]
    se_a = A * math.sqrt(cov00)
    se_k = math.sqrt(cov11)
    A_est = Estimate(A, se_a, (max(0.0, A - 1.96 * se_a), A + 1.96 * se_a))
    k_est = Estimate(k, se_k, (max(0.0, k - 1.96 * se_k), k + 1.96 * se_k))

    null_rate = sum(item.fills for item in valid) / sum(item.exposure for item in valid)
    null_deviance = 0.0
    model_deviance = 0.0
    for item in valid:
        null_mean = item.exposure * null_rate
        model_mean = item.exposure * math.exp(
            max(-40.0, min(40.0, beta[0] + beta[1] * item.distance))
        )
        if item.fills:
            null_deviance += 2 * (
                item.fills * math.log(item.fills / null_mean) - (item.fills - null_mean)
            )
            model_deviance += 2 * (
                item.fills * math.log(item.fills / model_mean) - (item.fills - model_mean)
            )
        else:
            null_deviance += 2 * null_mean
            model_deviance += 2 * model_mean
    pseudo_r_squared = 1 - model_deviance / null_deviance if null_deviance else float("nan")
    return FillCurveFit(A_est, k_est, pseudo_r_squared, len(valid), converged)
