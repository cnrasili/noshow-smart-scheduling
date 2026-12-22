# Probability Formulas

**Source:** Probability course notes (weeks 1–11: probability rules, distributions, expectation, sampling distributions and confidence intervals). The formulas of the statistics course (hypothesis testing, regression) are in `statistics.md`. The three textbooks in the notes folder (Miller & Freund, two Schaum's outlines) are used only as references.

**Status:** Section 6 lists the checks against the calculations used in the project. Its values belong to the decided setting (`docs/decisions.json`).

Notation: $\theta$ = probability of success in a Bernoulli trial, $\bar{X}$ = sample mean, $S^2$ = sample variance.

## 1. Sampling and the central limit theorem

For a random sample $X_1,\dots,X_n$ (independent, identically distributed) with mean $\mu$ and variance $\sigma^2$:

$$\bar{X}=\frac1n\sum X_i,\qquad S^2=\frac{\sum (X_i-\bar{X})^2}{n-1},\qquad E[\bar{X}]=\mu,\qquad Var(\bar{X})=\frac{\sigma^2}{n}$$

Central limit theorem: $Z=\dfrac{\bar{X}-\mu}{\sigma/\sqrt{n}}$ is approximately standard normal for large $n$.

*Use:* the replications of the simulation are a random sample of sessions; averages over replications are normally distributed.

## 2. Confidence intervals

Mean, $\sigma$ known (or $n$ large):

$$\bar{x} \pm z_{\alpha/2}\frac{\sigma}{\sqrt n}$$

Mean, $\sigma$ unknown, normal population ($n$ small):

$$\bar{x} \pm t_{\alpha/2,\,n-1}\frac{s}{\sqrt n}$$

Variance of a normal population:

$$\frac{(n-1)s^2}{\chi^2_{\alpha/2,\,n-1}} < \sigma^2 < \frac{(n-1)s^2}{\chi^2_{1-\alpha/2,\,n-1}}$$

Common values: $z_{0.05}=1.645$, $z_{0.025}=1.96$, $z_{0.005}=2.576$.

Sample size for a margin of error $E$ (mean): $\;n \ge \left(\dfrac{z_{\alpha/2}\,\sigma}{E}\right)^2$.

*Use:* every "mean ± CI" of the generated results (`simulation/experiments.py`) and of the simulation reports (`clinic_sim.py`, dashboard, templates) is $\bar{x} \pm 1.96\,s/\sqrt{n}$. The main experiment has $n = 2000$ sessions, the other experiments 500 to 1000 and the reports 1000; for such $n$, $t \approx z$. For paired differences between policies, the same formula is applied to the per-session differences. The rule effect on the simulation screen (`rule_effect`) uses the $t$ formula with $n = 500$ paired days.

**Number of passes in the replication test** (`replication_plan` in `simulation/app.py`). One pass runs all appointments of the 27 days once, without and with the rule. Passes differ only in their random numbers, so the mean difference of a KPI varies from pass to pass by the simulation noise, with standard deviation $s_{sim}$. The number of passes $R$ follows from the sample-size formula above. Its margin $E$ is a share $\gamma$ of the data uncertainty $h_{data}$, the half width of the interval over the 27 days (`statistics.md`, section 5):

$$R=\left\lceil\left(\frac{t_{\alpha/2,\,k_0-1}\;s_{sim}}{\gamma\,h_{data}}\right)^2\right\rceil$$

The plan has two stages. First $k_0 = 5$ pilot passes estimate $s_{sim}$ and $h_{data}$, which is why $t$ with $k_0-1$ degrees of freedom takes the place of $z$. Then the test runs the largest $R$ of the three primary KPIs (patients seen, mean wait, idle time), at least $k_0$ passes; the pilot passes count. $\gamma$ is 5, 10 or 20 %, and the Bonferroni option divides $\alpha$ by 3. After the $R$ passes, with $s_{sim}$ taken from all of them, the remaining noise must meet the criterion (`replication_result`)

$$h_{MC}=t_{\alpha/2,\,R-1}\frac{s_{sim}}{\sqrt{R}}\;\le\;\gamma\,h_{data}$$

Five passes measure $s_{sim}$ only roughly. The test therefore calculates $R$ again from all passes it has run, with their number in place of $k_0$ (`next_pass_count`): after the planned passes, or after 200 when the plan asks for more. The new $R$ is larger than the number of passes run exactly when the criterion is not met. The test then adds the missing passes, at least 10 at a time, and calculates again. It ends when the criterion is met, at the latest after 1000 passes. Added passes lower only the noise of the simulation. The variation between the days, which $h_{data}$ measures, stays, so more passes do not make a difference significant.

With the screen's defaults ($\gamma = 10\,\%$, $\alpha = 0.05$, Bonferroni) the pilot asks for 14 passes, both for the mean wait and for the idle time; the patients seen need 4. After 14 passes the criterion is met. The other rows of the test, such as the longest wait and the waits above 60 minutes, do not change the number of passes.

## 3. Probability rules

$$P(A\cup B)=P(A)+P(B)-P(A\cap B),\qquad P(B\mid A)=\frac{P(A\cap B)}{P(A)},\qquad P(A\cap B)=P(A)\,P(B\mid A)$$

Independent events: $P(A\cap B)=P(A)P(B)$.

Total probability and Bayes' theorem, for a partition $A_1,\dots,A_k$:

$$P(B)=\sum_j P(B\mid A_j)P(A_j),\qquad P(A_i\mid B)=\frac{P(B\mid A_i)P(A_i)}{\sum_j P(B\mid A_j)P(A_j)}$$

*Use:* the slot model assumes that patients' attendances are independent events. Bayes' theorem is the basis for updating a patient's no-show risk when new information arrives.

## 4. Distributions

| Distribution | Probability function | Mean / variance | Use in the project |
|---|---|---|---|
| Bernoulli($\theta$) | $\theta^x(1-\theta)^{1-x}$, $x\in\{0,1\}$ | $\theta$ / $\theta(1-\theta)$ | One patient shows up ($\theta = 1-p_i$) |
| Binomial($n,\theta$) | $\binom{n}{x}\theta^x(1-\theta)^{n-x}$ | $n\theta$ / $n\theta(1-\theta)$ | Shows among $n$ patients with the same risk; airline model |
| Poisson($\lambda$) | $\dfrac{\lambda^x e^{-\lambda}}{x!}$ | $\lambda$ / $\lambda$ | Arrival counts; approximation of rare events |
| Geometric($\theta$) | $\theta(1-\theta)^{x-1}$ | $1/\theta$ / $(1-\theta)/\theta^2$ | Number of bookings until the first no-show |
| Exponential($\lambda$) | $\lambda e^{-\lambda x}$, $x>0$ | $1/\lambda$ / $1/\lambda^2$ | Service times with high variability (CV = 1) |
| Normal($\mu,\sigma^2$) | $\dfrac{1}{\sigma\sqrt{2\pi}}e^{-(x-\mu)^2/2\sigma^2}$ | $\mu$ / $\sigma^2$ | Attendance count at session level; arrival offset |
| Normal($\mu,\sigma^2$) truncated to $[A,B]$, not in the course notes | $\dfrac{1}{\sigma Z}\,\phi\!\left(\dfrac{x-\mu}{\sigma}\right)$, $A\le x\le B$, with $a=\dfrac{A-\mu}{\sigma}$, $b=\dfrac{B-\mu}{\sigma}$, $Z=\Phi(b)-\Phi(a)$ | $m=\mu+\sigma\dfrac{\phi(a)-\phi(b)}{Z}$ / $\sigma^2\left[1+\dfrac{a\phi(a)-b\phi(b)}{Z}-\left(\dfrac{\phi(a)-\phi(b)}{Z}\right)^2\right]$ | Service times in the simulation (`service_draws`) with $A=5$, $B=15$ and $\sigma=4.64$ min; `normal_location` solves $m=10.7$ min for $\mu=12.14$ min, and the drawn times have a standard deviation of 2.62 min |

Normal approximation to the binomial, with continuity correction:

$$P(X\le x)\approx \Phi\!\left(\frac{x+0.5-n\theta}{\sqrt{n\theta(1-\theta)}}\right)$$

It is reasonable when $n\theta$ and $n(1-\theta)$ are both at least about 5–10.

The attendance count of one slot with different risks $p_1,\dots,p_k$ is **not** binomial but Poisson-binomial; it is computed exactly in `overbooking.md`, section 2, and reduces to the binomial when all $p_i$ are equal.

## 5. Expectation, variance and covariance

$$E[aX+bY]=aE[X]+bE[Y],\qquad Var(aX+b)=a^2Var(X)$$

$$Cov(X,Y)=E[XY]-E[X]E[Y],\qquad \rho=\frac{Cov(X,Y)}{\sigma_X\sigma_Y},\qquad Var(X+Y)=Var(X)+Var(Y)+2\,Cov(X,Y)$$

*Use:* if patients' attendance is positively correlated (families, shared transport), the variance of the show-up count is larger than under independence, so the slot probabilities $q_k$ of the overbooking rule are too optimistic.

## 6. Checks against the project's calculations

| Calculation in the project | Check | Result |
|---|---|---|
| Poisson-binomial dynamic programme (`overbooking.md` §2, `clinic_sim.cost_rule`) | Equal risks must give the binomial distribution | Matches (difference $<10^{-15}$) |
| Smoothing $\hat{s}=\dfrac{s+k\bar{s}}{n+k}$ (`rules.md`) | Posterior mean of a Beta–Binomial model with prior $\text{Beta}(k\bar{s},\,k(1-\bar{s}))$: $\dfrac{s+a}{n+a+b}$ with $a+b=k$ | Identical; $k$ is the prior's pseudo-count and can be read as "equivalent number of prior appointments" |
| CIs in simulation outputs | $\bar{x}\pm1.96\,s/\sqrt{n}$, $n=500$ to $2000$ | Valid by the CLT; $t_{0.025,499}=1.965$ and $t_{0.025,1999}=1.961$ |
| Number of replications | $n\ge(z\sigma/E)^2$. For the paired waiting-time difference of the decided rule $s=3.57$ min (main experiment) | $E$ is 10 % of the difference, 0.39 min: 326 sessions are needed. The main experiment has 2,000, which give ±0.16 min. Section 7 of [`experiment-results.md`](../experiment-results.md) checks every experiment this way. The replication test of section 2 also covers the differences between the days |
| Service-time distribution | Course distribution is the exponential (CV = 1); the simulation uses a normal distribution truncated to 5–15 min with mean 10.7 min (the drawn times have a CV of 0.24) | **Sensitive:** with exponential service times of mean 10.7 min and no bounds, the fixed-interval waiting rises from 1.4 to 8.7 min and overtime from 2.2 to 12.7 min; the extra patients seen by overbooking stay +3.13, but the extra waiting rises from +3.9 to +6.4 min. The mean and the standard deviation before the truncation come from a survey ([`decision-list.md`](../decision-list.md), section 7); they were not measured in a local clinic |

## 7. Not covered by the course notes

Confidence interval for a proportion (Wald or Wilson interval for show rates of small groups), the Beta–Binomial model itself, the Poisson-binomial and the truncated normal distribution, the cluster-robust standard error (`statistics.md`, section 5) and bootstrap intervals (used for the AUC) are not in the course notes. They are standard, but a reference should be cited in the report; the Miller & Freund textbook in the notes folder covers inference on proportions.
