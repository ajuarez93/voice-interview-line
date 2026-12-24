"""HTML report. Self-contained page; all model and caller text is escaped."""
from html import escape

import bank
from evaluation import CRITERIA, Evaluation, overall
from state import CallState

L = {
    "es": {"title": "Reporte de tu entrevista de práctica", "clarity": "Claridad", "structure": "Estructura STAR",
           "technical": "Precisión técnica", "fluency": "Fluidez", "overall": "Resultado", "strength": "Punto fuerte",
           "improvement": "Por mejorar", "questions": "Pregunta por pregunta", "outline": "Una respuesta más completa",
           "hints": "Pistas usadas", "next": "Siguientes pasos",
           "note": "Una inteligencia artificial generó este reporte con el texto de la llamada. Puede tener errores. No se grabó audio."},
    "en": {"title": "Your practice interview report", "clarity": "Clarity", "structure": "STAR structure",
           "technical": "Technical accuracy", "fluency": "Fluency", "overall": "Result", "strength": "Strength",
           "improvement": "To improve", "questions": "Question by question", "outline": "A more complete answer",
           "hints": "Hints used", "next": "Next steps",
           "note": "An artificial intelligence wrote this report from the text of the call. It can contain errors. No audio was recorded."},
}

CSS = """body{font:16px/1.55 system-ui,sans-serif;max-width:42rem;margin:0 auto;padding:1.5rem;color:#1c1b19;background:#fbfaf7}
h1{font-size:1.6rem;line-height:1.2}h2{font-size:1.15rem;margin-top:2rem;border-top:1px solid #d9d5cb;padding-top:1rem}
.big{font-size:2.6rem;font-weight:700}table{width:100%;border-collapse:collapse}
td,th{padding:.5rem .25rem;border-bottom:1px solid #e5e1d8;text-align:left;vertical-align:top}
.score{white-space:nowrap;font-weight:700}small{color:#5f5b53}"""


def render(state: CallState, ev: Evaluation) -> str:
    t, e = L[state.lang], escape
    rows = "".join(
        f"<tr><th scope='row'>{t[c]}</th><td class='score'>{getattr(ev, c).score} / 5</td><td>{e(getattr(ev, c).reason)}</td></tr>"
        for c in CRITERIA)
    feedback = {q.question_id: q for q in ev.questions}
    blocks = ""
    for answer in state.answers:
        blocks += f"<h3>{e(bank.BY_ID[answer['qid']]['text'][state.lang])}</h3>"
        if item := feedback.get(answer["qid"]):
            blocks += f"<p>{e(item.feedback)}</p><p><b>{t['outline']}:</b> {e(item.better_answer_outline)}</p>"
        blocks += f"<p><small>{t['hints']}: {answer['hints']}</small></p>"
    steps = "".join(f"<li>{e(step)}</li>" for step in ev.next_steps)
    return f"""<!doctype html>
<html lang="{state.lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{t['title']}</title><style>{CSS}</style></head><body>
<p>Código Guerrero</p><h1>{t['title']}</h1>
<p>{e(state.role)} · {e(state.level)}</p>
<p><span class="big">{overall(ev)}</span> / 5 {t['overall']}</p>
<table>{rows}</table>
<h2>{t['strength']}</h2><p>{e(ev.strength)}</p>
<h2>{t['improvement']}</h2><p>{e(ev.improvement)}</p>
<h2>{t['questions']}</h2>{blocks}
<h2>{t['next']}</h2><ul>{steps}</ul>
<p><small>{t['note']}</small></p></body></html>
"""
