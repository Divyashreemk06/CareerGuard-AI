import json
import logging
import math
from pathlib import Path
from typing import Any

import joblib

from app.core.exceptions import ModelUnavailableError
from app.schemas.common import MlLabel
from app.schemas.health import ModelInfoResponse

logger = logging.getLogger(__name__)

MODEL_INPUT_FIELDS: tuple[str, ...] = (
    "title",
    "company_profile",
    "description",
    "requirements",
    "benefits",
    "department",
    "industry",
    "function",
    "employment_type",
    "required_education",
    "required_experience",
    "salary_range",
    "location",
)


class MLService:
    """Loads and runs the pre-trained Linear SVM + TF-IDF scikit-learn pipeline.

    Classification compares the pipeline's raw ``decision_function()`` score directly
    against the saved raw decision threshold (class ``1`` = ``fake``, class ``0`` =
    ``legitimate``). Because ``LinearSVC`` is uncalibrated, the ``[0, 1]`` score
    returned alongside ``MlLabel`` for the API ``fake_probability`` field is a
    threshold-centered monotonic logistic scaling of ``(raw_score - threshold)``,
    not a statistically calibrated posterior probability.
    """

    def __init__(
        self,
        model_path: Path,
        threshold_path: Path,
        metadata_path: Path | None = None,
    ) -> None:
        self._model_path = model_path
        self._threshold_path = threshold_path
        self._metadata_path = metadata_path
        self._model: Any = None
        self._threshold: float | None = None
        self._metadata: dict[str, Any] | None = None
        self._load_error: str | None = None

    @property
    def is_loaded(self) -> bool:
        return (
            self._model is not None
            and self._threshold is not None
            and self._metadata is not None
        )

    @property
    def load_error(self) -> str | None:
        return self._load_error

    @property
    def decision_threshold(self) -> float:
        if self._threshold is None:
            raise ModelUnavailableError("ML decision threshold is not loaded.")
        return self._threshold

    @property
    def model_version(self) -> str:
        if not self._metadata:
            raise ModelUnavailableError("ML model metadata is not loaded.")
        return str(self._metadata["model_version"])

    def _build_default_metadata(self, model: Any, threshold: float) -> dict[str, Any]:
        step_names = (
            " + ".join(type(step).__name__ for _, step in getattr(model, "steps", []))
            or type(model).__name__
        )
        return {
            "model_version": "final-svm-tfidf-v1",
            "algorithm": step_names,
            "trained_at": None,
            "dataset_name": None,
            "dataset_source": None,
            "classes": ["legitimate", "fake"],
            "input_fields": list(MODEL_INPUT_FIELDS),
            "input_format": " + ".join(MODEL_INPUT_FIELDS),
            "decision_threshold": threshold,
            "is_calibrated_probability": False,
            "dataset_summary": None,
            "evaluation_split": None,
            "training_config": None,
            "metrics": None,
            "limitations": [
                "model_metadata.json is unavailable; dataset, evaluation metrics, training date, and training environment details are not loaded.",
            ],
            "notes": (
                f"Uncalibrated LinearSVC decision_function() evaluated against saved raw "
                f"threshold ({threshold:.6f}); class 1 = fake, class 0 = legitimate. "
                f"API ml_risk_score / fake_probability is a threshold-centered monotonic logistic score, "
                f"not a calibrated probability."
            ),
        }

    def load(self) -> bool:
        """Load the serialized Pipeline and raw decision threshold once at startup."""
        self._model = None
        self._threshold = None
        self._metadata = None
        self._load_error = None

        if not self._model_path.exists():
            self._load_error = f"Model file not found at {self._model_path}"
            logger.warning("ML model unavailable: %s", self._load_error)
            return False

        if not self._threshold_path.exists():
            self._load_error = f"Decision threshold file not found at {self._threshold_path}"
            logger.warning("ML decision threshold unavailable: %s", self._load_error)
            return False

        try:
            model = joblib.load(self._model_path)
            if not hasattr(model, "decision_function"):
                raise ValueError("Loaded pipeline must expose decision_function().")

            raw_threshold = joblib.load(self._threshold_path)
            threshold = float(raw_threshold)
            if not math.isfinite(threshold):
                raise ValueError("Loaded decision threshold is not a finite number.")

            if self._metadata_path is not None and self._metadata_path.exists():
                with self._metadata_path.open("r", encoding="utf-8") as fh:
                    metadata = json.load(fh)
                if not isinstance(metadata, dict):
                    raise ValueError("model_metadata.json must contain a JSON object.")
                required_keys = (
                    "model_version",
                    "algorithm",
                    "classes",
                    "input_format",
                )
                missing = [key for key in required_keys if key not in metadata]
                if missing:
                    raise ValueError(
                        f"model_metadata.json missing required keys: {', '.join(missing)}"
                    )
                if not isinstance(metadata["classes"], list) or not metadata["classes"]:
                    raise ValueError("model_metadata.json 'classes' must be a non-empty list.")
                for text_key in ("model_version", "algorithm", "input_format"):
                    if not isinstance(metadata[text_key], str) or not metadata[text_key].strip():
                        raise ValueError(
                            f"model_metadata.json '{text_key}' must be a non-empty string."
                        )
            else:
                metadata = self._build_default_metadata(model, threshold)

            self._model = model
            self._threshold = threshold
            self._metadata = metadata
            logger.info(
                "Loaded ML model version=%s algorithm=%s threshold=%.6f",
                metadata["model_version"],
                metadata["algorithm"],
                threshold,
            )
            return True
        except Exception as exc:
            self._model = None
            self._threshold = None
            self._metadata = None
            self._load_error = f"Failed to load ML artifacts: {exc}"
            logger.exception("Failed to load ML model artifacts.")
            return False

    def get_model_info(self) -> ModelInfoResponse:
        """Return public model metadata or raise 503 MODEL_UNAVAILABLE."""
        if not self.is_loaded or self._metadata is None:
            raise ModelUnavailableError("ML model or threshold is not loaded.")

        raw_trained_at = self._metadata.get("trained_at")
        raw_input_fields = self._metadata.get("input_fields")
        raw_limitations = self._metadata.get("limitations")
        raw_threshold = self._metadata.get("decision_threshold")
        raw_calibrated = self._metadata.get("is_calibrated_probability")

        return ModelInfoResponse(
            model_version=str(self._metadata["model_version"]),
            algorithm=str(self._metadata["algorithm"]),
            trained_at=str(raw_trained_at) if raw_trained_at is not None else None,
            dataset_name=self._metadata.get("dataset_name"),
            dataset_source=self._metadata.get("dataset_source"),
            classes=[str(c) for c in self._metadata["classes"]],
            input_fields=(
                [str(field) for field in raw_input_fields]
                if isinstance(raw_input_fields, list)
                else None
            ),
            input_format=self._metadata.get("input_format"),
            decision_threshold=(
                float(raw_threshold)
                if raw_threshold is not None
                else (float(self._threshold) if self._threshold is not None else None)
            ),
            is_calibrated_probability=(
                bool(raw_calibrated) if raw_calibrated is not None else False
            ),
            dataset_summary=self._metadata.get("dataset_summary"),
            evaluation_split=self._metadata.get("evaluation_split"),
            training_config=self._metadata.get("training_config"),
            metrics=self._metadata.get("metrics"),
            limitations=(
                [str(item) for item in raw_limitations]
                if isinstance(raw_limitations, list)
                else None
            ),
            notes=self._metadata.get("notes"),
        )

    @staticmethod
    def build_input_text(
        *,
        job_title: str = "",
        company_profile: str | None = None,
        description: str = "",
        requirements: str | None = None,
        benefits: str | None = None,
        department: str | None = None,
        industry: str | None = None,
        function: str | None = None,
        employment_type: str | None = None,
        required_education: str | None = None,
        required_experience: str | None = None,
        salary_text: str | None = None,
        location: str | None = None,
        company_name: str | None = None,
    ) -> str:
        """Assemble combined model input text in the exact 13-column training order.

        Order:
        1. title (job_title)
        2. company_profile
        3. description
        4. requirements
        5. benefits
        6. department
        7. industry
        8. function
        9. employment_type
        10. required_education
        11. required_experience
        12. salary_range (salary_text)
        13. location

        `company_name` is intentionally excluded from the ML input (it is used only by
        rules, UI, explanations, and DB persistence) and is never substituted for
        `company_profile`. Missing/whitespace values are omitted cleanly and raw HTML
        tokens are preserved as in training.
        """
        del company_name
        raw_fields = (
            job_title,
            company_profile,
            description,
            requirements,
            benefits,
            department,
            industry,
            function,
            employment_type,
            required_education,
            required_experience,
            salary_text,
            location,
        )
        parts: list[str] = []
        for value in raw_fields:
            if value is None:
                continue
            cleaned = str(value).strip()
            if cleaned:
                parts.append(cleaned)
        return " ".join(parts)

    def _resolve_fake_sign(self) -> float:
        """Verify binary class ordering so positive scores consistently align with class 'fake'."""
        classes = getattr(self._model, "classes_", None)
        if classes is None or len(classes) != 2:
            return 1.0

        normalized = [str(c).strip().lower() for c in classes]
        if normalized == ["0", "1"] or normalized == ["legitimate", "fake"]:
            return 1.0
        if normalized == ["1", "0"] or normalized == ["fake", "legitimate"]:
            return -1.0
        raise ModelUnavailableError(
            f"Unsupported binary class labels on ML model: {list(classes)!r}"
        )

    def decision_score(self, text: str) -> float:
        """Return the raw LinearSVC decision_function() score oriented toward class 1 (fake)."""
        if not self.is_loaded or self._model is None:
            raise ModelUnavailableError("ML model is not loaded.")

        raw_decision = self._model.decision_function([text])
        score = (
            float(raw_decision[0])
            if hasattr(raw_decision, "__len__")
            else float(raw_decision)
        )
        return score * self._resolve_fake_sign()

    @staticmethod
    def _scale_margin_to_unit_interval(raw_score: float, threshold: float) -> float:
        """Map raw margin relative to threshold onto [0, 1] for API schema compatibility.

        This is an uncalibrated logistic-scaled risk score centered at the decision
        threshold (margin = 0 -> 0.5000), NOT a calibrated probability.
        """
        margin = raw_score - threshold
        scaled = 1.0 / (1.0 + math.exp(-max(min(margin, 60.0), -60.0)))
        return round(min(max(scaled, 0.0), 1.0), 4)

    def predict(self, text: str) -> tuple[MlLabel, float]:
        """Classify text using raw decision_function() >= saved threshold.

        Returns ``(MlLabel, unit_risk_score)`` where ``unit_risk_score`` preserves the
        ``MlResultSchema.fake_probability`` contract field in ``[0.0, 1.0]``.
        """
        if not self.is_loaded or self._model is None or self._threshold is None:
            raise ModelUnavailableError("ML model is not loaded.")

        raw_score = self.decision_score(text)
        label = MlLabel.FAKE if raw_score >= self._threshold else MlLabel.LEGITIMATE
        unit_score = self._scale_margin_to_unit_interval(raw_score, self._threshold)
        return label, unit_score
