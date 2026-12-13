"""Second routing stage: TF-IDF character n-grams and logistic regression."""

from functools import lru_cache
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline, make_pipeline

TRAIN_FILE = Path(__file__).with_name("data") / "intents_train.tsv"


def load_examples() -> tuple[list[str], list[str]]:
    rows = [
        line.split("\t", 1)
        for line in TRAIN_FILE.read_text("utf-8").splitlines() if line
    ]
    return [text for _, text in rows], [label for label, _ in rows]


def build_model() -> Pipeline:
    # Character n-grams tolerate Russian inflection and typos.
    return make_pipeline(
        TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True),
        LogisticRegression(C=10, max_iter=1000, class_weight="balanced"),
    )


@lru_cache(maxsize=1)
def _model() -> Pipeline:
    return build_model().fit(*load_examples())


def predict(text: str) -> tuple[str, float]:
    model = _model()
    probabilities = model.predict_proba([text])[0]
    best = probabilities.argmax()
    return str(model.classes_[best]), float(probabilities[best])
