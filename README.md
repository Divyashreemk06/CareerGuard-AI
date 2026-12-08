# CareerGuard AI – AI-Based Fake Job and Internship Detection System

A web application that helps students and job seekers screen job and internship postings using a scikit-learn text classification pipeline (`TfidfVectorizer` + `LinearSVC`), deterministic red-flag heuristics, and optional AI-generated plain-language explanations.

## Project Structure
```
CareerGuard-AI/
├── frontend/            # React 19 + Vite SPA
├── backend/             # Python FastAPI REST API (/api/v1)
├── ml/                  # Original Colab training notebook (Copy_of_CareerGuard_AI_ML_Training_ipyn.ipynb)
├── ml_models/           # final_svm_model.pkl, decision_threshold.pkl, model_metadata.json
├── supabase/            # Database schema and storage setup
├── voice-assistant/     # Pipecat Gemini Live voice assistant service
├── PROJECT_SPEC.md
├── API_CONTRACT.md
├── DATABASE_SCHEMA.md
└── README.md
```

## Status
Implemented full-stack application:
- **Authentication & Storage**: Supabase Auth, PostgreSQL persistence, and private `user-resumes` storage bucket.
- **Fraud Detection**: Pre-trained `TfidfVectorizer` + `LinearSVC` pipeline (`ml_models/final_svm_model.pkl`) evaluated against saved threshold `-0.07895962919957555` (`ml_models/decision_threshold.pkl`), combined with deterministic red-flag rules.
- **ML Risk Score Transparency**: Backend and frontend expose `ml_risk_score` (preserving `fake_probability` for backward compatibility) with `is_calibrated_probability: false` to clarify it is an uncalibrated SVM decision-margin score.
- **Supporting Features**: Analysis history, feedback, suspicious posting reports, user/admin dashboards, resume skill extraction, Gemini explanations, help chatbot, and voice assistant routes.

## Verified ML Model & Evaluation Evidence
Active model metadata is stored in [`ml_models/model_metadata.json`](ml_models/model_metadata.json) and exposed via `GET /api/v1/model/info`.

### Dataset & Duplicate-Aware Split
- **Dataset**: `fake_job_postings.csv` (`victor/real-or-fake-fake-jobposting-prediction`)
- **Total records**: `17,880` (`17,014` genuine, `866` fraudulent; `0` exact duplicate rows; `292` duplicate combined-text records; `17,588` unique combined-text records)
- **Split strategy**: First split of `StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)`
- **Training split**: `14,299` records (`13,607` genuine, `692` fraudulent)
- **Test split**: `3,581` records (`3,407` genuine, `174` fraudulent), with `0` duplicate combined texts across train and test

### Model Configuration & Input Order
- **Pipeline**: `TfidfVectorizer(max_features=50000, min_df=1, ngram_range=(1, 2), stop_words="english", sublinear_tf=True)` + `LinearSVC(C=5, class_weight="balanced", random_state=42)`
- **Decision threshold**: `-0.07895962919957555` (selected on 5-fold `StratifiedGroupKFold` out-of-fold training predictions maximizing F1)
- **13-field input order**: `title`, `company_profile`, `description`, `requirements`, `benefits`, `department`, `industry`, `function`, `employment_type`, `required_education`, `required_experience`, `salary_range`, `location`

### Final Exported Model Evaluation (`ml_models/final_svm_model.pkl`)
Evaluated on the exact reconstructed duplicate-aware held-out test split (`3,581` records: `3,407` genuine, `174` fraudulent; split reconstruction verified by identically reproducing notebook Cell 28 and Cell 46 outputs):
- **Confusion Matrix (`[[TN, FP], [FN, TP]]`)**: `[[3397, 10], [23, 151]]` (`10` false positives, `23` false negatives)
- **Accuracy**: `0.9907846970120078`
- **Fraud (class 1) Precision / Recall / F1**: `0.9378881988` / `0.8678160920` / `0.9014925373`
- **Genuine (class 0) Precision / Recall / F1**: `0.9932748538` / `0.9970648665` / `0.9951662516`
- **Macro F1**: `0.9483293945`
- **Weighted F1**: `0.9906146665`
- **PR-AUC (`average_precision_score(y_test, decision_function(X_test))`)**: `0.9490133598` (trapezoidal `auc(recall, precision)` = `0.9489478782`)

#### Comparison with Earlier Cell 46 Experiment
Notebook Cell 46 evaluated an earlier model (`max_features=30000, min_df=2, C=2`) on the same `3,581`-sample test set at `-0.07895962919957555`, yielding confusion matrix `[[3393, 14], [21, 153]]`, accuracy `0.9902261938006144`, fraud precision/recall/F1 `0.9162 / 0.8793 / 0.8974`, and macro F1 `0.9461` (`pr_auc` not recorded). Compared with that earlier experiment, the final exported `C=5, max_features=50000, min_df=1` model reduces false positives (`10` vs `14`) and improves accuracy, fraud precision, fraud F1, macro F1, and weighted F1, with slightly lower fraud recall (`23` vs `21` false negatives).

### Recorded Limitations
- Training date (`trained_at`) is not recorded in [`ml/Copy_of_CareerGuard_AI_ML_Training_ipyn.ipynb`](ml/Copy_of_CareerGuard_AI_ML_Training_ipyn.ipynb) and remains `null`; `sklearn.__version__` was not explicitly printed during training/export (`Cell 0` `pip` output lists `scikit-learn 1.6.1`).
- Local evaluation of `final_svm_model.pkl` runs under `scikit-learn 1.9.1` on estimators serialized in `1.6.1`, and required reconstructing the `1.6.1` `StratifiedGroupKFold` split (pre-1.8 PR #32540 shuffle semantics) because `1.9.1`'s `StratifiedGroupKFold` yields a different split (`14,304 / 3,576`) that leaks Colab training samples.
- Earlier random-split and cross-validation experiments are excluded from final test metrics.
- `LinearSVC` produces uncalibrated decision margins (`is_calibrated_probability: false`).

## Running Locally

### Backend (`CareerGuard-AI/backend`)
1. Configure `backend/.env` from `backend/.env.example`.
2. Activate the Python virtual environment and run:
   - API server: `uvicorn app.main:app --reload`
   - Tests: `pytest app/tests -v`

### Frontend (`CareerGuard-AI/frontend`)
1. Configure `frontend/.env.local` from `frontend/.env.example`.
2. Run inside `frontend/`:
   - Dev server: `npm run dev`
   - Tests: `npm test -- --run`
   - Production build: `npm run build`
