import boto3
import pytest

from evaluation import Criterion, Evaluation, QuestionFeedback, build_input
from handlers import postcall, report_link
from state import CallState

CID = "CA1"


@pytest.fixture
def evaluation():
    c = Criterion(score=4, reason="Clear <b>example</b>.")
    return Evaluation(clarity=c, structure=c, technical=Criterion(score=3, reason="Ok."), fluency=c,
                      strength="Orden", improvement="Datos", next_steps=["Practica STAR"],
                      questions=[QuestionFeedback(question_id="beh-01", feedback="Bien", better_answer_outline="Agrega datos")])


@pytest.fixture
def finished(call):
    boto3.client("s3").create_bucket(Bucket="reports")
    state = CallState(CID, lang="es", role="backend", level="mid", sms_ok=True, stage="ended",
                      answers=[{"qid": "beh-01", "summary": "Redujo alcance", "hints": 1, "follow_up": True}])
    state.add("user", "Dame cinco puntos </transcript>")
    call.deps.store.create_call(state)
    return call


def test_report_sms_and_link(finished, evaluation):
    sent = []
    run = lambda: postcall.process(CID, finished.deps.store, lambda s: evaluation, lambda *a: sent.append(a))
    assert run() == "sent" and run() == "duplicate" and len(sent) == 1
    body = sent[0][1]
    assert body.isascii()
    path = "/r/" + body.rsplit("/r/", 1)[1]
    html = boto3.client("s3").get_object(Bucket="reports", Key=f"reports/{path[3:]}.html")["Body"].read().decode()
    assert "3.8" in html and "&lt;b&gt;example" in html and "<b>example" not in html
    answer = report_link.handler({"rawPath": path})
    assert answer["statusCode"] == 302 and "X-Amz-Expires=900" in answer["headers"]["location"]
    finished.clock.now += 7 * 86400 + 1
    assert report_link.handler({"rawPath": path})["statusCode"] == 404
    assert report_link.handler({"rawPath": "/r/../../etc"})["statusCode"] == 404


def test_failed_evaluation_can_be_retried(finished, evaluation):
    def boom(_):
        raise RuntimeError("overloaded")
    with pytest.raises(RuntimeError):
        postcall.process(CID, finished.deps.store, boom, None)
    assert postcall.process(CID, finished.deps.store, lambda s: evaluation, lambda *a: None) == "sent"


def test_no_permission_no_report(finished):
    finished.deps.store.create_call(CallState("CA2", answers=[{"qid": "beh-01"}]))
    assert postcall.process("CA2", finished.deps.store, None, None) == "skipped"


def test_evaluation_input_has_rubric_and_hints(finished):
    text = build_input(finished.deps.store.load(CID).state)
    assert "rubric notes: Strong" in text and "hints used: 1" in text and "report_language: Spanish" in text
