"""Rules that read short caller phrases without the LLM: consent, profile and voice commands."""
import re
import unicodedata


def norm(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9' ]+", " ", text).split())


_ENGLISH = r"(english|ingles|inglis|inglish)"
_SPANISH = r"(spanish|espanol|espaniol|castellano)"
_SWITCH = r"(switch|change|speak|talk|continue|go|let's|lets|can we|could we|cambia\w*|habla\w*|pasa\w*|sigue|sigamos|podemos|prefiero|quiero|mejor|i'd like|prefer)"
_NOT_A_NO = re.compile(r"\b(no (hay )?(problema?|problem|worries)|why not|por que no|como no)\b")
_NO = re.compile(r"\b(no|nope|nah|nel|don't|do not|not now|negativo|paso)\b")
_YES = re.compile(r"\b(si|yes|yeah|yep|yup|sure|ok|okay|claro|dale|va|vale|sale|adelante|continua\w*|continue|go ahead|of course|por supuesto|de acuerdo|perfecto|simon|bueno|absolutely)\b")


def language_mentioned(text: str) -> str:
    t = norm(text)
    english, spanish = re.search(rf"\b{_ENGLISH}\b", t), re.search(rf"\b{_SPANISH}\b", t)
    if english and spanish:  # "not English, Spanish": the last one wins
        return "en" if english.start() > spanish.start() else "es"
    return "en" if english else "es" if spanish else ""


def language_switch(text: str) -> str:
    """'es'/'en' when the phrase is a request to switch; '' for an answer that only names a language."""
    t = norm(text)
    lang, words = language_mentioned(text), len(t.split())
    if not lang:
        return ""
    short = words <= 3 or re.fullmatch(rf"(please |por favor )?(in|en|to|a) \w+( please| por favor)?", t)
    asks = words <= 10 and re.search(rf"\b{_SWITCH}\b.*\b(in|en|to|tu|a|al)\b (el )?({_ENGLISH}|{_SPANISH})\b", t)
    return lang if short or asks else ""


def yes_no(text: str) -> bool | None:
    t = norm(text)
    if _NOT_A_NO.search(t):
        return True
    if _NO.search(t):
        return False
    return True if _YES.search(t) else None


def role(text: str) -> str:
    t = norm(text)
    if re.search(r"\b(front ?end|front|react|web ui|angular|vue)\b", t):
        return "frontend"
    if re.search(r"\b(back ?end|back|bakend|servidor\w*|server|apis?)\b", t):
        return "backend"
    if re.search(r"\b(data|datos|dato|ai|ia|a i|i a|machine learning|ml|inteligencia artificial|artificial intelligence)\b", t):
        return "data-ai"
    return ""


def level(text: str) -> str:
    t = norm(text)
    if re.search(r"\b(semi ?senior|semi|mid\w*|medio|intermedi\w*|middle)\b", t):
        return "mid"
    if re.search(r"\b(senior|sr|avanzado|experto|lead)\b", t):
        return "senior"
    if re.search(r"\b(junior|jr|yunior|principiante|trainee|entry|beginner)\b", t):
        return "junior"
    return ""


_COMMANDS = {
    "repeat": r"(repeat|repite\w*|repetir|repita\w*|say (that|it) again|otra vez|again please|come again|como dijiste|what did you say)",
    "slower": r"(slower|slow down|mas (lento|despacio)|despacio|more slowly)",
    "hint": r"(hint|pista|una ayuda|give me a clue|clue)",
    "end": r"(end (the )?(call|interview)|hang up|goodbye|adios|cuelga|colgar|termina\w* (la )?(llamada|entrevista)|finish the interview)",
}


def command(text: str) -> str:
    """Voice command in a short phrase. Long phrases are answers, even if they contain the word."""
    t = norm(text)
    if len(t.split()) > 8:
        return ""
    return next((name for name, rx in _COMMANDS.items() if re.search(rf"\b{rx}\b", t)), "")
