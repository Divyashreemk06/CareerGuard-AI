# CareerGuard AI — Final ML Audit Recommendations

Based on Phases 1–6 evidence in [`ml_audit_report.md`](ml_audit_report.md) and [`baseline_metrics.json`](baseline_metrics.json), no production model or threshold files were modified automatically.

---

### 1. Is the current model reliable enough for the project demonstration?
**Yes — as a combined ML + Rule Engine system (`POST /api/v1/analyses`), with honest presentation caveats.**
- On the official duplicate-aware EMSCAD held-out test set (`n = 3,581`), the exported `TfidfVectorizer + LinearSVC` model achieves **99.08% accuracy (`0.9908`), Fraud F1 = `0.9015`, Fraud Precision = `93.79%`, Fraud Recall = `86.78%`, Macro F1 = `0.9483`, and PR-AUC = `0.9490`**.
- On the 25-case real-world demonstration suite, ML + deterministic rules achieve **8/8 (100%) fraud escalation to `HIGH` risk** across modern UPI, equipment check, Aadhaar/OTP, Telegram/WhatsApp, guaranteed-internship, and impersonation scams, plus **9/10 `LOW` risk** on genuine postings and **100% validation accuracy (`422`)** on invalid inputs.
- Always present CareerGuard AI as a **decision-support screening tool**, not a guarantee of authenticity or fraud.

### 2. Does the model need retraining?
- **Not before tomorrow's presentation** — do not retrain without collecting verified, non-leaking modern scam samples.
- **Post-presentation / v2 roadmap**: Yes, once sufficient real-world / localized (India-focused UPI, WhatsApp/Telegram, Aadhaar/PAN, internship fee) labeled examples are curated (via admin-verified user reports/feedback), periodic retraining would allow the TF-IDF + classifier layer itself to recognize modern scam vocabulary directly rather than relying solely on heuristic rules.

### 3. Should the decision threshold change?
- **Keep `-0.07895962919957555` unchanged for now.**
- On 5-fold OOF validation (`X_train`, `n = 14,299`), `-0.07896` achieves **`0.8711` F1** (`94.13%` precision, `81.07%` recall, `0.26%` FPR).
- Although the `C=5` pipeline's OOF F1 peak is `-0.1649` (`0.8767` F1, `+2.17%` OOF recall), lowering the threshold increases false positives (`35 -> 46` on OOF) for a small `0.0056` F1 gain. Keeping `-0.07896` preserves high precision while `RulesService` handles modern scam escalation.

### 4. Are the rules complementing the ML model?
**Yes — critically.**
- Because `LinearSVC` was trained on 2012–2014 EMSCAD text (which lacked modern Indian payment/messaging scams and excluded `company_name`, `contact_email`, and `posting_url`), ML alone missed **8/8** demonstration scam postings (`0.2541–0.4920`), while deterministic rules caught **8/8** and escalated all 8 to `HIGH` risk.
- Conversely, on the historical EMSCAD test set (where domains/URLs are masked), ML alone drives `0.9490` PR-AUC and `0.9015` F1 while rules alone have low precision (`0.04–0.16`). The two layers are genuinely complementary.

### 5. Which improvements offer measurable benefits?
1. **Fix `RulesService._NEGATION_PREFIX_RE` word window (High-impact, low-risk)**: Expanding `(?:\s+\w+){0,3}` to `{0,6}` (or clause-aware negation) directly eliminates the `TC-22` false positive on `"never pay any application or registration fee"` without affecting true scam detection.
2. **Encourage optional fields (`company_profile`, `requirements`, `salary_range`)**: `87%` of held-out False Negatives and `100%` of held-out False Positives lacked `company_profile`. The collapsible optional-fields UI already aligns with the 13 training columns; prompting users to paste full `company_profile` and `requirements` improves ML margin separation.
3. **Calibration / Probability Upgrade in v2 (`SGDClassifier(loss="log_loss")` or `CalibratedClassifierCV`)**: `SGDClassifier(loss="log_loss")` matched `LinearSVC` accuracy (`0.9908`) with higher Fraud F1 (`0.9049`, `90.23%` recall) and native calibrated probabilities. Retaining `LinearSVC` today avoids re-exporting artifacts, while `log_loss` / calibrated linear models are a strong v2 candidate.
4. **Input quality notice / lexical density check**: Flagging meaningless symbol strings (`TC-19`) with a low-information warning or validation rule prevents uninformative gibberish from returning `low` risk quietly.

### 6. Which model/configuration should be retained?
**Retain the current exported `TfidfVectorizer(max_features=50000, min_df=1, ngram_range=(1, 2), stop_words="english", sublinear_tf=True) + LinearSVC(C=5, class_weight="balanced", random_state=42)` (`final_svm_model.pkl`) with threshold `-0.07895962919957555` (`decision_threshold.pkl`) and deterministic `RulesService`, running in the Python `3.13.7` + `scikit-learn==1.6.1` runtime (`CareerGuard-AI/backend/.venv`).**
