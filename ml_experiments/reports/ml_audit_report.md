# CareerGuard AI — Complete ML Model Audit Report

**Audit Date**: 2026-12-08  
**Runtime Environment**: `CareerGuard-AI/backend/.venv` (`Python 3.13.7`, `scikit-learn 1.6.1`, `joblib 1.6.0`, `numpy 2.5.5`) — **zero `InconsistentVersionWarning`**.  
**Model Artifact Integrity**: `final_svm_model.pkl` (`SHA256: D80E9E807A0665E1FA87866F1041F4EE0F6510F6DCCAA4BBB4579EA57C89537F`) and `decision_threshold.pkl` (`SHA256: 64181D162C406EBA62853D72288DCD39218B1C5C9E78829529C2B6A8B926ADBA`) verified unchanged before and after every phase.

---

## 0. Project File & Asset Inventory

| Asset | Location | Status |
|---|---|---|
| Exported ML pipeline | `CareerGuard-AI/ml_models/final_svm_model.pkl` (`2,591,761` bytes) | Present, unchanged |
| Exported threshold | `CareerGuard-AI/ml_models/decision_threshold.pkl` (`21` bytes) | Present, unchanged |
| Model metadata | `CareerGuard-AI/ml_models/model_metadata.json` (`6,073` bytes) | Present |
| Original Colab notebook | `CareerGuard-AI/ml/Copy_of_CareerGuard_AI_ML_Training_ipyn.ipynb` (`78` cells) | Present |
| Original labeled dataset | Session scratch `scratch/fake_job_postings.csv` (`50,061,601` bytes; fetched from notebook Hugging Face URL) | Available (excluded from repo by `*.csv` in `.gitignore`) |
| Production code & services | `ml_service.py`, `rules_service.py`, `explanation_service.py`, `analysis_service.py` | Inspected, unmodified |

---

## Phase 1 — Baseline Verification (`baseline_metrics.json`)

- **Pipeline**: `TfidfVectorizer(max_features=50000, min_df=1, ngram_range=(1, 2), stop_words="english", sublinear_tf=True)` + `LinearSVC(C=5, class_weight="balanced", random_state=42)`
- **Threshold**: `-0.07895962919957555` (`raw_score >= threshold` -> class `1` / `fake`, else class `0` / `legitimate`)
- **Feature Order (13 columns)**: `title`, `company_profile`, `description`, `requirements`, `benefits`, `department`, `industry`, `function`, `employment_type`, `required_education`, `required_experience`, `salary_range`, `location` (`company_name`, `contact_email`, `contact_phone`, `posting_url` excluded from ML text).
- **Duplicate-Aware Split (`StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)`, native `scikit-learn 1.6.1`)**:
  - Total: `17,880` (`17,014` genuine, `866` fraudulent; `17,588` unique `combined_text`)
  - Train: `14,299` (`13,607` genuine, `692` fraudulent)
  - Held-Out Test: `3,581` (`3,407` genuine, `174` fraudulent), cross-split overlap = `0`
- **Verified Official Held-Out Test Metrics (`n = 3,581`)**:
  - Confusion Matrix (`[[TN, FP], [FN, TP]]`): **`[[3397, 10], [23, 151]]`**
  - Accuracy: **`0.990785`** (`99.08%`)
  - Fraud (`1`) Precision / Recall / F1: **`0.937888`** / **`0.867816`** / **`0.901493`**
  - Genuine (`0`) Precision / Recall / F1: **`0.993275`** / **`0.997065`** / **`0.995166`**
  - Macro F1 / Weighted F1: **`0.948329`** / **`0.990615`**
  - PR-AUC (`average_precision_score` on `decision_function`): **`0.949013`** (`0.948948` trapezoidal)

![Confusion Matrices](confusion_matrix.png)

---

## Phase 2 — False Negative & False Positive Investigation

Detailed row-level exports are in [`false_negatives.csv`](false_negatives.csv) and [`false_positives.csv`](false_positives.csv).

### False Negatives (`23` missed fraudulent postings)
- **Missing fields**: `20/23` (`87.0%`) lack `company_profile`, `17/23` (`73.9%`) lack `salary_range`, and average `5.57` optional fields are missing (`1` has `<40` words in `description`).
- **Rule interaction**: `22/23` trigger **zero non-company rules** (`1` triggers `VAGUE_DESCRIPTION(low)`). Why? In `fake_job_postings.csv`, emails, phone numbers, and URLs are anonymized to `#EMAIL_...#`, `#PHONE_...#`, and `#URL_...#`, so `RulesService` cannot inspect email domains or URL hosts on raw dataset rows, and the dataset has no `company_name` column.
- **Borderline margin clustering**: Several missed scams sit just below `-0.07896`, including `job_id=4940` (`-0.1169`), `5563` (`-0.1540`), `5452` (`-0.1760`), `6986` (`-0.2296`), and `2015` (`-0.2584`).
- **Contributing text signals**: Corporate/technical scams (`job_id=6376` *HES Manager*, `6986` *Oil/Gas Technical Manager*, `7371` *Front-End Developer*, `8723` *BI Project Manager*, `2445` *Technical Lead*) contain genuine-weighted terms like `software`, `client`, `provides`, `technical support`, `experience`, `web`, and `developer` that outweigh sparse fraud signals. Very sparse postings (`job_id=11038` *Migration Center*, 5 words, score `-0.8780`) lack enough TF-IDF signal to cross the decision boundary.

### False Positives (`10` genuine postings flagged as fraud)
- **Missing fields**: **`10/10` (`100%`) lack `company_profile`**, `8/10` (`80%`) lack `salary_range`, averaging `5.60` missing optional fields.
- **Contributing text signals**: Back-office and clerical roles (`job_id=25` *Customer Service*, `4084` *Accounting Assistant*, `15135` *Payroll Processor*, `11538` *HR Administrator*, `8344` *Writing Job*, `3988` *Part-Time Sales Referral*) combine blank `company_profile` with positively weighted EMSCAD tokens (`data entry`, `accounting`, `clerk`, `customer service`, `administrative`, `email`, `au`, `nsw sydney`, `ca los angeles`).
- **Threshold shift impact**: `job_id=1200` (*Casual/Part-Time Position*, score `-0.0218`) would have been classified `legitimate` under the default `0.0` SVM margin and became a false positive only under `-0.07896`.

---

## Phase 3 — Rule Engine Evaluation (`rule_engine_comparison.csv`)

> **Important Schema Caveat**: `fake_job_postings.csv` has `company_profile` but **no** `company_name`, `contact_email`, `contact_phone`, or `posting_url` columns, and replaces links/emails with `#URL_...#`/`#EMAIL_...#`. Calling `RulesService` directly on CSV rows triggers `MISSING_COMPANY_INFO(medium)` on **100% of rows**. Both raw and `MISSING_COMPANY_INFO`-excluded metrics are reported below. Rule triggers are warning heuristics, not ground-truth labels.

| Mode (`n = 3,581`) | TN | FP | FN | TP | Accuracy | Fraud Prec | Fraud Recall | Fraud F1 | PR-AUC |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ML-only (`LinearSVC @ -0.07896`) | 3397 | 10 | 23 | 151 | **0.9908** | **0.9379** | **0.8678** | **0.9015** | **0.9490** |
| Rule-only (any flag incl. `MISSING_COMPANY_INFO`) | 0 | 3407 | 0 | 174 | 0.0486 | 0.0486 | 1.0000 | 0.0927 | N/A |
| Rule-only (any flag excl. `MISSING_COMPANY_INFO`) | 3070 | 337 | 160 | 14 | 0.8612 | 0.0399 | 0.0805 | 0.0533 | N/A |
| Rule-only (`>=1 HIGH` or `>=2 MEDIUM`, excl. `MISSING_COMPANY_INFO`) | 3391 | 16 | 171 | 3 | 0.9478 | 0.1579 | 0.0172 | 0.0311 | N/A |
| Combined Risk `>= MEDIUM` (raw `RulesService`) | 3342 | 65 | 10 | 164 | 0.9791 | 0.7162 | 0.9425 | 0.8139 | N/A |
| Combined Risk `>= MEDIUM` (excl. `MISSING_COMPANY_INFO`) | 3374 | 33 | 23 | 151 | 0.9844 | 0.8207 | 0.8678 | 0.8436 | N/A |
| Combined Risk `== HIGH` (excl. `MISSING_COMPANY_INFO`) | 3407 | 0 | 57 | 117 | 0.9841 | 1.0000 | 0.6724 | 0.8041 | N/A |

**Takeaway**: On the anonymized 2012–2014 EMSCAD dataset, Indian/messaging rules rarely fire (`14/174` fraud rows), whereas in live usage (Phase 6) with real `company_name`, `contact_email`, `posting_url`, and unmasked UPI/WhatsApp/Telegram text, rules are indispensable.

---

## Phase 4 — Threshold Experiments (`threshold_comparison.csv`, OOF Validation Only)

Computed via **5-fold `StratifiedGroupKFold` OOF predictions on `X_train` (`14,299` samples)** — held-out `X_test` was never used to select thresholds.

| Threshold Label | Threshold | TN | FP | FN | TP | Precision | Recall | F1 | FPR | FNR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Sweep `-0.30` | -0.3000 | 13525 | 82 | 95 | 597 | 0.8792 | 0.8627 | 0.8709 | 0.0060 | 0.1373 |
| OOF F1-Optimal (`C=5`) | **-0.1649** | 13561 | 46 | 116 | 576 | 0.9260 | **0.8324** | **0.8767** | 0.0034 | 0.1676 |
| Sweep `-0.15` | -0.1500 | 13563 | 44 | 121 | 571 | 0.9285 | 0.8251 | 0.8738 | 0.0032 | 0.1749 |
| **Current Deployed** | **-0.07896** | **13572** | **35** | **131** | **561** | **0.9413** | **0.8107** | **0.8711** | **0.0026** | **0.1893** |
| Default SVM Margin | 0.0000 | 13582 | 25 | 145 | 547 | 0.9563 | 0.7905 | 0.8655 | 0.0018 | 0.2095 |
| Sweep `+0.15` | +0.1500 | 13589 | 18 | 170 | 522 | 0.9667 | 0.7543 | 0.8474 | 0.0013 | 0.2457 |

The `C=5, max_features=50000` pipeline peaks at **`-0.16491461`** on OOF F1 (`0.8767` vs `0.8711`), gaining `+2.17%` recall (`15` fewer OOF false negatives) at a cost of `11` extra OOF false positives (`Precision 0.9260` vs `0.9413`). Current `-0.07896` remains within `0.0056` F1 of the OOF peak while keeping FPR very low (`0.26%`).

---

## Phase 5 — Alternative Model Comparison (`model_comparison.csv`, Same Split `n = 3,581`)

| Model | TN | FP | FN | TP | Accuracy | Fraud Prec | Fraud Recall | Fraud F1 | Macro F1 | PR-AUC |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Exported `LinearSVC (C=5, th=-0.07896)`** | **3397** | **10** | **23** | **151** | **0.9908** | **0.9379** | **0.8678** | **0.9015** | **0.9483** | **0.9490** |
| `LinearSVC (C=5, th=0.0)` | 3398 | 9 | 25 | 149 | 0.9905 | 0.9430 | 0.8563 | 0.8976 | 0.9463 | 0.9490 |
| `SGDClassifier (log_loss, balanced, alpha=1e-5)` | 3391 | 16 | 17 | 157 | 0.9908 | 0.9075 | 0.9023 | 0.9049 | 0.9500 | 0.9484 |
| `LogisticRegression (C=5, balanced, th=0.5)` | 3381 | 26 | 18 | 156 | 0.9877 | 0.8571 | 0.8966 | 0.8764 | 0.9350 | 0.9436 |
| `LogisticRegression (C=1, balanced, th=0.5)` | 3366 | 41 | 13 | 161 | 0.9849 | 0.7970 | 0.9253 | 0.8564 | 0.9242 | 0.9388 |
| `ComplementNB (alpha=0.5)` | 3299 | 108 | 70 | 104 | 0.9503 | 0.4906 | 0.5977 | 0.5389 | 0.7563 | 0.6595 |

The exported `LinearSVC` achieves the **highest PR-AUC (`0.9490`)** and **highest Fraud Precision (`93.79%`)** among all tested models, while `SGDClassifier(log_loss)` offers slightly higher Fraud F1 (`0.9049`) with `6` fewer FNs and `6` more FPs.

---

## Phase 6 — Real-World 25-Case Application Demonstration

Executed end-to-end through `POST /api/v1/analyses` (`FastAPI TestClient`, real `MLService`, `RulesService`, `compute_risk_level`, `ExplanationService`).

### Summary by Category
- **Validation Errors (`2` cases: `TC-16` empty description, `TC-17` missing description)**: Both cleanly rejected with HTTP `422 VALIDATION_ERROR` (`~7–8 ms`).
- **Noise Edge Case (`1` case: `TC-19` symbols/gibberish)**: HTTP `201`, ML `legitimate` (`0.3367`), `VAGUE_DESCRIPTION(low)`, final risk `low` (expected behavior since `MLService` does not filter non-lexical text).
- **Borderline Cases (`4` cases: `TC-12` startup missing company, `TC-13` high-pay senior, `TC-14` unpaid academic intern, `TC-15` minimal details)**: All `4/4` scored `legitimate` (`0.2492–0.3721`) and `low` final risk; `TC-12` correctly surfaced `MISSING_COMPANY_INFO(medium)`.
- **18 Clear Labelled Demonstration Cases (`10` genuine + `8` fraudulent)**:
  - **ML-only (`MlLabel`)**: `TN=10, FP=0, FN=8, TP=0` -> **55.56% demo accuracy** (`0%` fraud recall on modern Indian/UPI/Telegram scams absent from 2012–2014 EMSCAD training data).
  - **Combined System (`ML + Rules`, `MEDIUM/HIGH` = Fraud Alert)**: **`TN=9, FP=1, FN=0, TP=8`** -> **94.44% demo accuracy**, **88.89% precision**, **100.00% fraud recall**, **94.12% F1**! All `8/8` scams (`TC-06..11, 20, 23`) escalated cleanly to **`HIGH` risk**.
  - **Duplicate Consistency (`TC-21` == `TC-01`)**: Identical ML score (`0.2819`), `none` flags, and `low` risk (`13.25 ms`).
  - **HTML Preservation (`TC-24`)**: Processed `<p>`, `<br>`, `&amp;`, `&nbsp;` cleanly without error (`0.2137`, `low`).

### Bug Discovered in Real-World Testing
- **`TC-22` False Positive Escalation (`RulesService._NEGATION_PREFIX_RE`)**:
  - Input: `"Candidates never pay any application or registration fee; never share personal OTPs externally."`
  - Actual: `UPFRONT_FEE_REQUESTED(high)` triggered on `"registration fee"`, escalating a genuine payroll role to **`MEDIUM` risk**.
  - Root cause: Between `"never"` and `"registration fee"` are 4 words (`pay any application or`), whereas `_NEGATION_PREFIX_RE` in `rules_service.py` line 53 only checks `{0,3}` words (`(?:\s+\w+){0,3}\s+`).

---

## Key Limitations
1. **Training domain drift**: `fake_job_postings.csv` (EMSCAD, ~2012–2014, US/global English) lacks modern Indian scam patterns (UPI/GPay/PhonePe/Paytm fees, Aadhaar/PAN/OTP theft, WhatsApp/Telegram task scams), causing `LinearSVC` alone to score `0.25–0.49` on those scams and rely heavily on `RulesService`.
2. **Missing optional fields hurt ML precision & recall**: Both FNs (`87%`) and FPs (`100%`) disproportionately lack `company_profile` and `salary_range`.
3. **Rule engine false-positive edge (`TC-22`)**: Negation lookbehind window `{0,3}` misses negated fee phrases separated by 4–6 words.
4. **No gibberish/entropy guard**: Meaningless symbol strings of `>=30` chars (`TC-19`) pass schema validation and score `low` risk (`0.3367`).
