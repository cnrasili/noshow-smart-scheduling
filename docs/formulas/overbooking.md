# Overbooking Rule and Model-Evaluation Formulas

**Status:** The delivered rule is the threshold rule at the start of section 3. The cost rule R5-A and the airline rule R5-B are comparisons in the simulation. Sections 1 and 2 are standard formulas, **not** taken from the forecasting course. Section 3 adapts the airline overbooking approach to a clinic slot.

The key words MUST, MUST NOT, SHOULD and MAY are used as defined in RFC 2119.

Notation: $p_i$ = no-show probability of patient $i$ and $s_i = 1-p_i$ = show-up probability. $p_i$ comes from the trained model. The simulation screen can also take it from the rules of [`rules.md`](rules.md), for comparison.

## 1. No-show model (ml/)

The delivered model is a random forest. Its prediction is the mean, over its $T = 150$ trees, of the no-show share $\bar{y}_t(x_i)$ among the training appointments in the leaf that $x_i$ falls into:

$$p_i = \frac{1}{T}\sum_{t=1}^{T} \bar{y}_t(x_i)$$

Logistic regression, one of the comparison models:

$$p_i = \frac{1}{1+e^{-(\beta_0 + \beta^\top x_i)}}$$

Evaluation:

- **Brier score** (calibration and sharpness): $\frac{1}{n}\sum (p_i - y_i)^2$, with $y_i=1$ for a no-show.
- **AUC:** probability that a random no-show receives a higher $p$ than a random show; `sklearn.metrics.roc_auc_score`.
- **Calibration:** bin the predictions and compare mean $p$ with the observed no-show rate per bin; points should lie on the diagonal. Overbooking decisions use $p$ as a probability, so calibration matters more than AUC.

Course link: least-squares fitting in `forecast.md` section 6 is the linear analogue; logistic regression uses maximum likelihood.

## 2. Show-up count of a slot

A slot has capacity $C$ (default $C=1$ patient) and $k$ booked patients. The number of patients who show up is $S_k = \sum_{i=1}^{k} B_i$ with $B_i \sim \text{Bernoulli}(s_i)$, independent and with different $s_i$ (Poisson-binomial distribution).

$$E[S_k] = \sum_{i=1}^{k} s_i, \qquad P(S_k = 0) = \prod_{i=1}^{k} p_i$$

The full distribution is computed exactly by dynamic programming, adding one patient at a time:

$$P_{j}(m) = P_{j-1}(m)\,p_j + P_{j-1}(m-1)\,s_j, \qquad P_0(0) = 1$$

and the quantity used by rule R5-A is

$$q_k = P(S_k \ge C) = \sum_{m \ge C} P_k(m).$$

Independence is an assumption. It may not hold, for example, when patients of one family or one referral book together; see section 5.

## 3. Overbooking rule

**Delivered rule (threshold rule).** The booking service, the decided setting of the simulation and its experiments use one condition. A slot that already has $k \ge 1$ patients takes one more if and only if

$$\boxed{\;\min_{i \le k} p_i \;\ge\; \tau = 0.30 \quad\text{and}\quad k < k_{\max} = 2\;}$$

and the slot keeps three slot rules. Let the day have slots $1,\dots,T$ and let $O$ be the set of slots that already have an extra booking. Slot $t$ takes one more patient only if

1. $t$ is not the slot right before lunch,
2. neither neighbour has an extra booking: $t-1\notin O$ and $t+1\notin O$,
3. at most one of the last three slots gets one: if $t\ge T-2$, then $O\cap\{T-2,T-1,T\}=\emptyset$.

An empty slot always takes its first patient, and there is no daily limit. The code is `decide` and `SlotContext` in `overbooking-service/overbooking_service/rules.py`, and `threshold_rule` and `slot_rejection_reason` in `simulation/clinic_sim.py`; `simulation/parity_check.py` compares the two.

For one booked patient and $C=1$ this is the special case of the cost rule in section 3.3 with $\tau = r/(1+r)$: the threshold 0.30 corresponds to $r = 3/7 \approx 0.43$, so a patient above capacity weighs 0.43 times as much as an unused slot. For the predicted risks of all 110,521 appointments the two rules decide the same. Sections 3.1 to 3.8 give the background and the two comparison rules.

### 3.1 Background: airline practice

An airline sells $N$ tickets for $C$ seats and accepts that some passengers do not show up. Three approaches exist:

1. **Expected-value cap.** Choose $N$ so that the expected number of arrivals equals capacity, $N \cdot p \le C$. With $p=0.95$ and $C=220$ this gives $N = 220/0.95 \approx 231.6$, so at most 231 tickets. It ignores the variance of arrivals.
2. **Cost balance.** Sell one more ticket as long as the expected cost of denied boarding is smaller than the expected cost of an empty seat. This is the critical-fractile (newsvendor / Littlewood-type) logic.
3. **Simulation and learning.** Monte Carlo simulation and models with passenger-level probabilities set the limit per flight, typically about 5–10 % above capacity.

Rule R5-A below is approach 2 applied to a slot, and rule R5-B is approach 1. Approach 3, our discrete-event simulation, compares both with the delivered rule.

### 3.2 Cost model

For a slot with $k$ bookings the expected cost is

$$\text{Cost}(k) = c_I\, E\big[(C - S_k)^+\big] + c_W\, E\big[(S_k - C)^+\big]$$

| Symbol | Meaning | Unit |
|---|---|---|
| $c_I$ | Cost of one unused unit of capacity (clinic room idle for one slot) | minutes (weight) |
| $c_W$ | Cost of one patient above capacity (waiting and overtime caused by an extra patient) | minutes (weight) |
| $r = c_W / c_I$ | Cost ratio, the only cost parameter the rule depends on | — |

Both costs SHOULD be expressed in the minute-based KPIs of `docs/kpi-definitions.md` so that the rule and the simulation use the same units.

### 3.3 Rule R5-A (cost-based, comparison)

Adding a patient $k+1$ with show-up probability $s_{k+1}$ changes the expected cost by

$$\Delta = s_{k+1}\Big[\,c_W\, P(S_k \ge C) \;-\; c_I\, P(S_k \le C-1)\Big].$$

A patient is added to the slot if and only if $\Delta < 0$, which simplifies to

$$\boxed{\;q_k = P(S_k \ge C) \;<\; \frac{c_I}{c_I + c_W} = \frac{1}{1+r}\;}$$

The candidate's own probability $s_{k+1}$ cancels out of the condition: it only scales the size of the gain or loss, not its sign. The decision therefore depends on the patients already in the slot.

This is the precise form of the airline statement "overbook while P(arrivals above capacity) × compensation cost is smaller than the empty-seat opportunity cost".

**Special case $C=1$, one booked patient (no-show probability $p$).** The rule reduces to a threshold on that patient's risk:

$$\text{overbook the slot} \iff p > \tau, \qquad \tau = \frac{c_W}{c_I + c_W} = \frac{r}{1+r}$$

Derivation check: with one patient the expected cost is $c_I p$; with a second patient (no-show probability $p_2$) it is $c_I p p_2 + c_W (1-p)(1-p_2)$; the second is smaller exactly when $p > \tau$.

### 3.4 Procedure of R5-A

For each slot, in order of booking:

1. Compute the show-up probabilities $s_i$ of the patients already booked.
2. Compute $q_k = P(S_k \ge C)$ with the dynamic programme of section 2.
3. If $q_k < 1/(1+r)$ **and** the caps of section 3.5 allow it, the slot MAY accept one more booking; otherwise it MUST NOT.
4. After a booking is added, repeat from step 1 for the same slot.

A slot with no booking is always open for its first patient.

### 3.5 Caps and safeguards (MUST)

The caps hold for every rule. They are decisions of the team and the advisor ([`decision-list.md`](../decision-list.md)).

| Cap | Value | Rationale |
|---|---|---|
| Maximum bookings per slot, $k_{\max}$ | 2 | Prevents queues from compounding |
| Slot right before lunch | No extra booking | Approved by the advisor on 16 December 2026 |
| Neighbouring slots | No two neighbouring slots with an extra booking | Approved by the advisor on 16 December 2026; gives a queue time to clear |
| Three slots in a row with a total risk above 75 % | At least one without an extra booking | Approved by the advisor on 16 December 2026; the row above already ensures it, so the code has no separate check |
| Last three slots of the day | At most one with an extra booking | Approved by the advisor on 16 December 2026 |
| Overbooked slots per day | No limit | Advisor's answer of 9 December 2026 |
| Minimum quality of $p$ | $p$ comes from a calibrated model ([`calibration-check.md`](../calibration-check.md)) | An uncalibrated $p$ makes the threshold and $q_k$ meaningless |

If the booking service cannot be reached, the web backend falls back to a single booking per slot.

### 3.6 Baseline rule R5-B (expected-value cap)

The airline baseline for comparison in the simulation: keep adding patients while the expected number of arrivals stays within capacity,

$$\text{add patient } k+1 \iff \sum_{i=1}^{k} s_i < C.$$

It needs no costs but ignores the variability of $S_k$. With $C=1$ the sum of one booked patient is always below 1, so the rule accepts a second patient in every slot, whatever the risk of the first. It sees about as many patients as the threshold 0.20 and has the longest mean wait of the compared rules ([`experiment-results.md`](../experiment-results.md), section 1).

### 3.7 Worked examples ($C=1$)

| Case | Inputs | Result |
|---|---|---|
| $r = 1$ ($\tau = 0.5$), patient with $p = 0.60$ | $q_1 = 0.40 < 0.50$ | Overbook |
| $r = 1$, patient with $p = 0.30$ | $q_1 = 0.70 \ge 0.50$ | Do not overbook |
| $r = 0.5$ ($\tau = 1/3$), patient with $p = 0.40$ | $q_1 = 0.60$, limit $1/1.5 = 0.667$ | Overbook |
| $r = 1$, two patients with $p = 0.60$ each | $q_2 = 1 - 0.36 = 0.64 \ge 0.50$ | No third booking (also blocked by $k_{\max}=2$) |
| R5-B, $s_1 = 0.4$ | $\sum s = 0.4 < 1$ | Add a second patient |
| R5-B, $s_1 = 0.4$, $s_2 = 0.4$ | $\sum s = 0.8 < 1$ | Add a third (blocked by $k_{\max}$) |

### 3.8 Choice of the parameters

The discrete-event simulation compares thresholds from 0.15 to 0.50 and R5-A with $r = 0.5$ and $r = 1$ against fixed-interval booking ([`experiment-results.md`](../experiment-results.md), sections 1 and 2). The team decided on the threshold 0.30. Every rule is judged by the simulated KPIs and the waiting limits (mean wait below 15 minutes, no patient above 60 minutes), not by the formula's own expected cost.

## 4. KPIs (see `docs/kpi-definitions.md`)

$$\text{Utilization} = \frac{\text{clinic-room busy time}}{\text{planned session length}}$$

Waiting time $=$ consultation start $-\max(\text{appointment time}, \text{arrival time})$. Idle time and overtime as defined there.

For the simulation comparison (fixed-interval vs. overbooked) report the mean and a confidence interval over $R$ independent replications:

$$\bar{x} \pm t_{\alpha/2,R-1}\frac{s}{\sqrt{R}}$$

The replication test of the simulation screen also takes the differences between the days into account; see `statistics.md`, section 5, and `probability.md`, section 2.

Course link: forecast-accuracy measures (MAD, MAPE) from `forecast.md` section 2 apply when comparing predicted and observed daily no-show counts.

## 5. Settled Questions

| # | Question | Answer |
|---|---|---|
| 1 | Capacity of a slot $C$ and slot length | One patient per slot of 12 minutes |
| 2 | Cost ratio $r = c_W/c_I$ | Not a parameter of the delivered rule; $r = 0.5$ and $r = 1$ are compared with it |
| 3 | $k_{\max}$ and a limit per session or day | 2 patients per slot, no limit on the number of extra bookings |
| 4 | Independence of patients' attendance | Assumed, not tested. The experiments draw single appointments at random, so they cannot show a dependence between patients; this is a limitation |
| 5 | Linearity of the waiting cost | Matters only for R5-A, which counts every extra patient as $c_W$. The delivered rule is judged by the simulated waiting times |
