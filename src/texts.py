"""Fixed phrases. They cost no LLM call and work when the LLM is down."""
GREETING = (
    "Hola, soy un entrevistador de inteligencia artificial de Código Guerrero. "
    "Proceso tu voz como texto para darte retroalimentación; no grabo audio. "
    "¿Continuamos? For English, say English."
)

T = {
    "es": {
        "consent": "Soy un entrevistador de inteligencia artificial de Código Guerrero. Proceso tu voz como texto para darte retroalimentación; no grabo audio. ¿Continuamos?",
        "consent_again": "Necesito un sí o un no. ¿Quieres continuar con la entrevista?",
        "no_consent": "Entendido, no continuamos. Gracias por llamar y mucho éxito.",
        "ask_lang_role": "Perfecto. ¿Prefieres español o inglés? ¿Y cuál es tu área: frontend, backend, o datos e inteligencia artificial?",
        "ask_role": "¿Cuál es tu área: frontend, backend, o datos e inteligencia artificial?",
        "default_role": "Tomaré backend como tu área.",
        "ask_level": "¿Y cuál es tu nivel: junior, mid o senior?",
        "default_level": "Tomaré nivel intermedio.",
        "intro": "Muy bien. Son tres preguntas. Puedes decir repite, más lento o pista en cualquier momento. Primera pregunta.",
        "next": "Gracias. Siguiente pregunta.",
        "filler": "Dame un segundo.",
        "still_there": "¿Sigues ahí?",
        "silence_bye": "Parece que se cortó. Terminamos por ahora. Llama de nuevo cuando quieras.",
        "bad_audio": "No te escuché bien. ¿Puedes repetirlo? También puedes marcar cero para oír de nuevo la pregunta, o nueve para terminar.",
        "slower": "Claro, voy más despacio.",
        "no_hint": "Te puedo dar una pista cuando estemos en una pregunta.",
        "hint": "Una pista:",
        "switched": "Listo, seguimos en español.",
        "summary": "Terminamos las preguntas. Tu punto fuerte fue completar la práctica. Para mejorar, usa ejemplos concretos con un resultado medible.",
        "permission": "¿Te envío el reporte completo por mensaje de texto a este número?",
        "permission_again": "¿Sí o no: te envío el reporte por mensaje de texto?",
        "bye_sms": "Listo, te llega en unos minutos. Gracias por practicar con Código Guerrero. ¡Mucho éxito!",
        "bye": "De acuerdo. Gracias por practicar con Código Guerrero. ¡Mucho éxito!",
        "deadline": "Llegamos al límite de tiempo de la llamada. Gracias por practicar con Código Guerrero. ¡Mucho éxito!",
    },
    "en": {
        "consent": "I'm an AI interviewer from Código Guerrero. I process your voice as text to give you feedback; I don't record audio. Shall I continue?",
        "consent_again": "I need a yes or a no. Do you want to continue with the interview?",
        "no_consent": "Understood, we won't continue. Thanks for calling, and good luck.",
        "ask_lang_role": "Great. Do you prefer Spanish or English? And what is your area: frontend, backend, or data and AI?",
        "ask_role": "What is your area: frontend, backend, or data and AI?",
        "default_role": "I'll go with backend as your area.",
        "ask_level": "And what is your level: junior, mid or senior?",
        "default_level": "I'll go with mid level.",
        "intro": "Great. There are three questions. You can say repeat, slower or hint at any time. First question.",
        "next": "Thank you. Next question.",
        "filler": "Give me a second.",
        "still_there": "Are you still there?",
        "silence_bye": "It seems we lost you, so let's stop here. Call again any time.",
        "bad_audio": "I didn't hear you well. Can you say that again? You can also press zero to hear the question again, or nine to end.",
        "slower": "Sure, I'll slow down.",
        "no_hint": "I can give you a hint once we are in a question.",
        "hint": "Here is a hint:",
        "switched": "Sure, let's continue in English.",
        "summary": "That was the last question. Your strength was completing the practice. To improve, use concrete examples with a measurable result.",
        "permission": "Shall I send the full report by text message to this number?",
        "permission_again": "Yes or no: shall I send the report by text message?",
        "bye_sms": "Done, you will get it in a few minutes. Thanks for practicing with Código Guerrero. Good luck!",
        "bye": "All right. Thanks for practicing with Código Guerrero. Good luck!",
        "deadline": "We reached the time limit of the call. Thanks for practicing with Código Guerrero. Good luck!",
    },
}

CLOSED = ("La línea está cerrada por hoy. Gracias por llamar.", "The line is closed for today. Thank you for calling.")
LIMIT = ("Ya usaste tus llamadas de hoy. Llama de nuevo mañana.", "You have used your calls for today. Please call again tomorrow.")
