"""Past-data-only volatility and exponential fill-curve estimators."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable


class UnidentifiableFitError(ValueError):
    """The available fill observations do not identify a finite curve."""


def _exp_bound(value: float) -> float:
    if value > math.log(float.fromhex("0x1.fffffffffffffp+1023")):
        return math.inf
    if value < -745.0:
        return 0.0
    return math.exp(value)


@dataclass(frozen=True)
class Estimate:
    value: float
    standard_error: float
    lower_95: float
    upper_95: float
    observations: int


@dataclass(frozen=True)
class FillCurveEstimate:
    A: Estimate
    k: Estimate

    def rate(self, distance: float) -> float:
        return self.A.value * math.exp(-self.k.value * distance)


def estimate_sigma(returns: Iterable[float], dt: float) -> Estimate:
    """Estimate Brownian volatility from past equally spaced price returns."""
    values = list(returns)
    if dt <= 0:
        raise ValueError("dt must be positive")
    if len(values) < 2:
        raise ValueError("at least two past returns are needed")
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    sigma = math.sqrt(variance / dt)
    standard_error = sigma / math.sqrt(2.0 * (len(values) - 1))
    return Estimate(
        sigma,
        standard_error,
        max(0.0, sigma - 1.96 * standard_error),
        sigma + 1.96 * standard_error,
        len(values),
    )


def estimate_fill_curve(
    observations: Iterable[tuple[float, float, int]],
) -> FillCurveEstimate:
    """Poisson maximum-likelihood fit to (distance, exposure, fill-count) data."""
    data = list(observations)
    if len(data) < 2 or len({distance for distance, _, _ in data}) < 2:
        raise UnidentifiableFitError(
            "fill fit needs exposure at two distinct distances"
        )
    if any(
        distance < 0 or exposure <= 0 or count < 0
        for distance, exposure, count in data
    ):
        raise ValueError("distances/counts must be nonnegative and exposure positive")
    total_exposure = sum(exposure for _, exposure, _ in data)
    total_count = sum(count for _, _, count in data)
    if total_count == 0:
        raise UnidentifiableFitError("fill fit needs at least one observed fill")

    # log(lambda)=log(A)-k*distance is a two-parameter Poisson regression.
    beta0 = math.log(total_count / total_exposure)
    beta1 = -1.0

    def log_likelihood(intercept: float, slope: float) -> float:
        value = 0.0
        for distance, exposure, count in data:
            eta = intercept + slope * distance
            if eta > 50 or not math.isfinite(eta):
                return -math.inf
            rate = exposure * math.exp(max(-700.0, eta))
            value += count * eta - rate
        return value

    for _ in range(100):
        g0 = g1 = i00 = i01 = i11 = 0.0
        for distance, exposure, count in data:
            x = distance
            eta = beta0 + beta1 * x
            if eta > 50 or not math.isfinite(eta):
                raise UnidentifiableFitError("fill-fit parameters diverged")
            mu = exposure * math.exp(max(-700.0, eta))
            g0 += (count - mu)
            g1 += (count - mu) * x
            i00 += mu
            i01 += mu * x
            i11 += mu * x * x
        determinant = i00 * i11 - i01 * i01
        if not math.isfinite(determinant) or determinant <= 1e-20:
            raise UnidentifiableFitError("fill-fit information matrix is singular")
        d0 = (i11 * g0 - i01 * g1) / determinant
        d1 = (i00 * g1 - i01 * g0) / determinant
        scale = 1.0
        old_likelihood = log_likelihood(beta0, beta1)
        while scale > 1e-8:
            next0 = beta0 + scale * d0
            next1 = min(-1e-8, beta1 + scale * d1)
            if (
                math.isfinite(next0)
                and math.isfinite(next1)
                and abs(next1) <= 25
                and log_likelihood(next0, next1) >= old_likelihood
            ):
                break
            scale /= 2.0
        if scale <= 1e-8:
            break
        beta0, beta1 = next0, next1
        if beta1 <= -24.9:
            raise UnidentifiableFitError(
                "fill-fit decay is unbounded for the observed data"
            )
        if max(abs(scale * d0), abs(scale * d1)) < 1e-9:
            break

    # Recompute observed information at the maximum for approximate 95% CIs.
    i00 = i01 = i11 = 0.0
    for distance, exposure, _ in data:
        x = distance
        eta = beta0 + beta1 * x
        if eta > 50 or not math.isfinite(eta):
            raise UnidentifiableFitError("fill-fit parameters diverged")
        mu = exposure * math.exp(max(-700.0, eta))
        i00 += mu
        i01 += mu * x
        i11 += mu * x * x
    determinant = i00 * i11 - i01 * i01
    if not math.isfinite(determinant) or determinant <= 1e-20:
        raise UnidentifiableFitError("fill-fit information matrix is singular")
    var_log_a = i11 / determinant
    var_slope = i00 / determinant
    a = math.exp(beta0)
    k = -beta1
    se_log_a = math.sqrt(max(0.0, var_log_a))
    se_k = math.sqrt(max(0.0, var_slope))
    if k <= 1.96 * se_k:
        raise UnidentifiableFitError(
            "95% fill-decay interval includes zero; decay is not identified"
        )
    se_a = a * se_log_a
    if not math.isfinite(se_a):
        se_a = math.inf
    a_estimate = Estimate(
        a,
        se_a,
        _exp_bound(beta0 - 1.96 * se_log_a),
        _exp_bound(beta0 + 1.96 * se_log_a),
        len(data),
    )
    k_estimate = Estimate(
        k,
        se_k,
        max(0.0, k - 1.96 * se_k),
        k + 1.96 * se_k,
        len(data),
    )
    return FillCurveEstimate(a_estimate, k_estimate)
