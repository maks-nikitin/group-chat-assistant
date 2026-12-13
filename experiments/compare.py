"""Compare the baseline and hybrid routers: before/after phrases and cross-validation."""

from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.metrics import classification_report

from chat_assistant import ml
from chat_assistant.contracts import Request, RequestPolicy
from chat_assistant.hybrid import HybridRouter
from chat_assistant.router import Router

PHRASES = [
    "привет", "какая погода в Гродно?", "какая погода в Гродно завтра?",
    "что там на улице в Минске, холодно?", "сколько стоит доллар", "курс доллара к рублю",
    "переведи на английский: доброе утро", "расскажи про Купалу",
    "помоги решить уравнение x^2=4", "кто написал Войну и мир?", "посоветуй фильм",
    "когда сдавать курсовую?", "что такое эмбеддинги", "напиши поздравление для @ivan_petrov",
]


def show(router: Router, text: str) -> str:
    decision = router.decide(Request(text, policy=RequestPolicy(allow_external=True)))
    return decision.operation or decision.reason_code


if __name__ == "__main__":
    print(f"{'сообщение':45} {'было':24} стало")
    for phrase in PHRASES:
        print(f"{phrase:45} {show(Router(), phrase):24} {show(HybridRouter(), phrase)}")
    texts, labels = ml.load_examples()
    folds = StratifiedKFold(5, shuffle=True, random_state=0)
    predicted = cross_val_predict(ml.build_model(), texts, labels, cv=folds)
    print(f"\nПерекрёстная проверка классификатора, {len(texts)} примеров")
    print(classification_report(labels, predicted, digits=2))
