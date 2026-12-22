# Statistics Formulas

**Source:** Statistics course notes: descriptive statistics, hypothesis testing (one and two samples, variances), correlation, simple and multiple linear regression. Textbooks in the notes folder are references only.

**Status:** Section 4 lists tests run on the cleaned appointment data. Sections 5 and 6 describe the intervals and the calibration check of the simulation screen (`simulation/app.py`), section 7 the intervals of the waits above 60 minutes. Items marked *(standard)* are not in the course notes but are the usual form of the same method.

Notation: $\alpha$ = significance level, $H_0$ = null hypothesis, $\bar{x}$, $s$ = sample mean and standard deviation.

## 1. Hypothesis testing

- A test splits the sample space into a **critical region** (reject $H_0$) and its complement.
- **Type I error:** reject $H_0$ when it is true; probability $\alpha$. **Type II error:** keep $H_0$ when it is false; probability $\beta$. Power $=1-\beta$.
- Decision by critical value, or by $p$-value: reject if $p<\alpha$. Not rejecting $H_0$ does not prove it.

| Test | Statistic | Reject $H_0$ (two-sided) |
|---|---|---|
| One mean, $\sigma$ known or $n$ large | $z=\dfrac{\bar{x}-\mu_0}{\sigma/\sqrt{n}}$ | $\lvert z\rvert > z_{\alpha/2}$ |
| One mean, $\sigma$ unknown, normal | $t=\dfrac{\bar{x}-\mu_0}{s/\sqrt{n}}$, $df=n-1$ | $\lvert t\rvert > t_{\alpha/2,\,n-1}$ |
| Two means, independent, $n_1,n_2\ge 30$ | $z=\dfrac{(\bar{x}_1-\bar{x}_2)-\delta_0}{\sqrt{s_1^2/n_1+s_2^2/n_2}}$ | $\lvert z\rvert > z_{\alpha/2}$ |
| Two means, small, equal variances | $t=\dfrac{(\bar{x}_1-\bar{x}_2)-\delta_0}{s_p\sqrt{1/n_1+1/n_2}}$, $s_p^2=\dfrac{(n_1-1)s_1^2+(n_2-1)s_2^2}{n_1+n_2-2}$, $df=n_1+n_2-2$ | $\lvert t\rvert > t_{\alpha/2,\,n_1+n_2-2}$ |
| One variance | $\chi^2=\dfrac{(n-1)s^2}{\sigma_0^2}$, $df=n-1$ | $\chi^2>\chi^2_{\alpha/2}$ or $<\chi^2_{1-\alpha/2}$ |
| Two variances | $F=\dfrac{s_1^2}{s_2^2}$, $df=(n_1-1,\,n_2-1)$ | $F>F_{\alpha/2}$ or $<F_{1-\alpha/2}$ |

Large-sample confidence interval for a difference of means: $(\bar{x}_1-\bar{x}_2)\pm z_{\alpha/2}\sqrt{s_1^2/n_1+s_2^2/n_2}$; if it does not cover 0 the means differ, and the interval also gives the size of the difference.

**Two proportions** *(standard; the notes do not include it)*: with $\hat{p}=\dfrac{x_1+x_2}{n_1+n_2}$,

$$z=\frac{\hat{p}_1-\hat{p}_2}{\sqrt{\hat{p}(1-\hat{p})\left(\frac1{n_1}+\frac1{n_2}\right)}}$$

*Use in the project:*
- Is a booking policy or template better than another? The simulation produces paired per-session differences; a one-sample $t$ or $z$ test on the differences (or the equivalent confidence interval) is what the dashboard shows.
- Reminder A/B comparison: two-proportion test on the no-show rates of the two arms.
- Does a patient attribute (gender, age group, new vs returning) change the no-show rate? Two-proportion test, see section 4.
- Is the service-time variability the assumed one (standard deviation 2.62 min)? One-variance $\chi^2$ test; it needs measured consultation times, which the project does not have.

## 2. Correlation and simple linear regression

$$r=\frac{S_{xy}}{\sqrt{S_{xx}S_{yy}}},\qquad -1\le r\le 1,\qquad S_{xx}=\sum(x_i-\bar{x})^2,\; S_{xy}=\sum(x_i-\bar{x})(y_i-\bar{y})$$

Model $\hat{y}=\hat\beta_0+\hat\beta_1x$:

$$\hat\beta_1=\frac{S_{xy}}{S_{xx}},\qquad \hat\beta_0=\bar{y}-\hat\beta_1\bar{x},\qquad \hat\sigma^2=MSE=\frac{SSE}{n-2},\qquad se(\hat\beta_1)=\sqrt{\frac{\hat\sigma^2}{S_{xx}}}$$

$$SST=SSR+SSE,\qquad R^2=\frac{SSR}{SST}=1-\frac{SSE}{SST}=r^2,\qquad F_0=\frac{MSR}{MSE}\;(df=1,\,n-2),\qquad t_0=\frac{\hat\beta_1}{se(\hat\beta_1)}$$

Reject $H_0:\beta_1=0$ if $\lvert t_0\rvert>t_{\alpha/2,\,n-2}$ (equivalent to the $F$ test).

## 3. Multiple linear regression

$$y=X\beta+\varepsilon,\qquad \hat\beta=(X^\top X)^{-1}X^\top y,\qquad \hat\sigma^2=\frac{SSE}{n-k-1}$$

with $k$ predictors. Adjusted $R^2=1-\dfrac{SSE/(n-k-1)}{SST/(n-1)}$ *(standard)*.

*Use in the project:* linear regression is the base of `forecast.md` section 6 (trend) and of the linear probability view of the no-show model. The delivered no-show model is a random forest, and logistic regression, fitted by maximum likelihood, is one of its comparison models. Neither uses these least-squares formulas, and $R^2$ does not apply to them (AUC, Brier score and calibration are used instead, see `overbooking.md`).

## 4. Tests run on the cleaned appointment data

Training period (appointments up to 2016-06-01), two-proportion tests on the no-show rate:

| Comparison | No-show rates | Difference | $z$ | $p$ |
|---|---|---|---|---|
| Male vs female | 20.2 % vs 20.8 % | −0.6 pp | −2.01 | 0.044 |
| Age under 25 vs 55+ | 23.1 % vs 16.2 % | +7.0 pp | 19.8 | < 0.001 |
| Lead time ≥ 15 days vs ≤ 2 days | 33.6 % vs 9.0 % | +24.6 pp | 76.7 | < 0.001 |
| New vs returning patients | 22.2 % vs 15.5 % | +6.7 pp | 20.8 | < 0.001 |
| SMS received vs not | 28.0 % vs 17.5 % | +10.5 pp | 35.1 | < 0.001 |

Reading:
- **Gender** is borderline significant at 5 % and the difference is 0.6 percentage points. With about 88,000 appointments almost any difference becomes "significant", so effect size matters more than $p$. Gender is practically irrelevant for prediction here. Rule R2 uses it as its group only because the dataset has no department, and on its own it hardly ranks the patients (`rules.md`).
- Age, lead time and patient history show large and clear differences, in line with the model importances.
- The **SMS** difference is large but in the wrong direction for a causal reading: SMS was sent to patients who were already at higher risk (long lead times). It must not be used as an estimate of the reminder effect.

## 5. Interval of the mean prediction error *(standard)*

The simulation screen compares the predicted risks with the outcomes through the error of every appointment, $e_j=y_j-p_j$ ($y_j=1$ for a no-show), in percentage points. The risks are out-of-fold predictions: the model did not see the day it predicts. An interval that covers 0 means that the risks are right on average.

**One day.** The $n$ appointments of the day count as independent observations (`calibration_stats`):

$$\bar{e}\pm t_{\alpha/2,\,n-1}\frac{s_e}{\sqrt{n}}$$

The statistics card of the results tab (`prediction_stats`) uses $z_{\alpha/2}$ instead of $t$ for one day; for thousands of appointments the two are equal.

**Several days: days as clusters.** Appointments of the same day share the conditions of that day, so they are not independent. With $G$ days, $n$ appointments in total and the sum of the deviations of each day $g$, the cluster-robust standard error (CR1) gives (`clustered_se`)

$$u_g=\sum_{j\in g}(e_j-\bar{e}),\qquad SE=\frac{1}{n}\sqrt{\frac{G}{G-1}\sum_{g=1}^{G}u_g^2},\qquad \bar{e}\pm t_{\alpha/2,\,G-1}\,SE$$

With one appointment per day this is the usual $s_e/\sqrt{n}$. The statistics tab and the statistics card both use this interval as soon as several days are selected. The replication test uses the same formula for the KPI differences between rule and no rule, with sessions in place of appointments (`replication_result`; the number of passes is in `probability.md`, section 2).

**Result** for the random forest on the screen, $G=27$ days and $n=110{,}521$ appointments: mean error +0.02 points, $SE=0.443$, 95 % interval [−0.89; +0.93], which covers 0. Treating the appointments as independent would give ±0.22 instead of ±0.91 points, about four times too narrow.

## 6. Calibration check of the risks *(standard)*

`calibration_check` sorts the appointments by predicted risk and cuts them into ten groups of equal size. Group $k$ has $n_k$ appointments, the mean predicted risk $\bar{p}_k$ and the observed no-show rate $\hat{r}_k$.

**Wilson interval** of an observed rate $\hat{r}$ from $n$ appointments, with $z=z_{\alpha/2}$. Unlike $\hat{r}\pm z\sqrt{\hat{r}(1-\hat{r})/n}$ it stays inside $[0,1]$ and also holds for small groups:

$$\frac{\hat{r}+\dfrac{z^2}{2n}\pm z\sqrt{\dfrac{\hat{r}(1-\hat{r})}{n}+\dfrac{z^2}{4n^2}}}{1+\dfrac{z^2}{n}}$$

**Expected calibration error** in percentage points:

$$ECE=100\sum_{k=1}^{10}\frac{n_k}{n}\,\lvert\hat{r}_k-\bar{p}_k\rvert$$

**Intercept and slope** of the logistic recalibration on $\operatorname{logit}(p_j)$, with $p_j$ clipped to $[0.001,\,0.999]$. The intercept $a$ is found with the slope fixed at 1, the slope $b$ in a second fit together with its own constant $c$:

$$\frac1n\sum_j\frac{1}{1+e^{-(\operatorname{logit}(p_j)+a)}}=\bar{y},\qquad \operatorname{logit}P(y_j=1)=c+b\,\operatorname{logit}(p_j)$$

The ideal values are $a=0$ and $b=1$; $b<1$ means that the predictions are too extreme.

| Verdict on the screen | Condition |
|---|---|
| Suitable | $ECE\le 2$ points and $0.8\le b\le 1.2$ |
| Calibration recommended | $2<ECE\le 5$ points, or $b$ outside 0.8–1.2 |
| Calibration urgent | $ECE>5$ points |

These limits are the project's choice, tied to the 0.30 threshold: a mean error of 2 points moves the effective threshold to about 0.28–0.32, one of 5 points to 0.25–0.35. They are final ([decision list](../decision-list.md#1-current-decisions)).

**Result** for the random forest on the screen, all 27 days: $ECE=0.52$ points, $a=0.001$, $b=1.03$, Brier score 0.144, verdict "suitable". The screen shows the risks of the delivered model, so $a$ and $b$ agree with [`calibration-check.md`](../calibration-check.md).

## 7. Waits above 60 minutes *(standard)*

**Four-hour sessions** (`limit_checks` in `simulation/experiments.py`). The patients of one session wait in the same queue, so they are not independent; the sessions are. The interval therefore belongs to the share $\pi$ of sessions with at least one wait above the limit. With $k$ such sessions out of $n$ it is the exact binomial (Clopper–Pearson) interval, where $B_q(a,b)$ is the $q$ quantile of the beta distribution:

$$B_{\alpha/2}(k,\,n-k+1)\;\le\;\pi\;\le\;B_{1-\alpha/2}(k+1,\,n-k)$$

For $k=0$ the lower limit is 0 and the one-sided upper limit is $1-\alpha^{1/n}$ (`session_bound` in `simulation/wait_distribution.py`). To show that the share is below $\pi_0$ without a single such session, the number of sessions must be at least

$$n\ge\frac{\ln\alpha}{\ln(1-\pi_0)}$$

With $\pi_0=0.1\,\%$ and $\alpha=0.05$ this gives 2,995 sessions; the waiting-time distribution uses 3,000, and none of them has a wait above 60 minutes (upper limit 0.10 %).

**Full days** (`pass_columns` in `simulation/app.py`). In the replication test, session $i$ of a pass has $a_i$ patients above the limit and $m_i$ patients seen. The number of patients above the limit in the 27 days is the total $\sum_i a_i$, and their share is the ratio of two totals, $r=\sum_i a_i/\sum_i m_i$. The intervals of the differences between rule and no rule use the clustered formula of section 5. For the total it is applied to the values $N a_i$, where $N$ is the number of sessions, and for the share to the linearised values

$$r+\frac{a_i-r\,m_i}{\bar{m}},$$

whose mean is $r$. The results are in [`waiting-time-distribution.md`](../waiting-time-distribution.md), section 3.
