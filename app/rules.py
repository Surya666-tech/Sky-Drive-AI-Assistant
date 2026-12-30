"""Safety rules that run before any model call (free, instant, no network).

What it does, in plain words:
- Looks for emergency and self-harm phrases, in English and Spanish, including
  short and misspelled messages ("cant breath", "chest hurts real bad").
- Matches phrases, never single words, so "this bill is killing me" or "a stroke
  of bad luck" do not trigger.
- Skips a body sign when a "no / not / without" word sits just before it in the
  same part of the sentence ("no chest pain"), so the assistant does not send
  people to 911 for symptoms they said they do NOT have. Never cancelled (D102):
  a self-harm phrase, any phrase after "never" / "nunca", a denial followed by
  "until" / "before" / "hasta que" / "hasta hace" / "antes de" (D113), and a hedge ("not sure", "don't know", "no idea").
- On a match it returns a fixed reply. The model is never called.
    emergency -> 911 or the nearest emergency room, first. No first-aid steps (D19).
    self-harm -> call or text 988, and 911 if in danger right now.
    someone else in danger (D50) -> 911 if they may be in danger right now, first,
    then 988 for advice (F2, "If you are worried about someone").
    The emergency reply ends with F1's own 988 line, so a message that is both
    an emergency and about self-harm still gets 988.
- Messages over 2,000 characters get a friendly "too long" reply. The safety
  check runs first, so a long message about an emergency still gets the 911 reply.

The patterns follow the list on page F1 and the steps on page F2. They are
general phrase families; they were NOT written from the test messages. What the
rules miss goes on to the model, whose system prompt also routes emergencies.
Design choices are logged in docs/DECISIONS.md as "waiting for Surya".
"""

from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass, field

MAX_CHARS = 2000
SCAN_LIMIT = 20000  # never run the patterns over more than this many characters

# ---------------------------------------------------------------- fixed replies
# Wording from F1 ("When to call 911") and F2 ("Mental health crisis help").
# The Spanish text is a draft for the Spanish-speaking reviewer (week of Jan 4).

REPLIES = {
    ("emergency", "en"): (
        "Call 911 or go to the nearest emergency room right away.\n"
        "Do not drive yourself. Call 911 so help comes to you.\n"
        "This chat cannot send help, and staff do not read chats as they happen.\n"
        "Thoughts of suicide or harming yourself: call or text 988, any time."
    ),
    ("selfharm", "en"): (
        "I'm glad you told me. You don't have to go through this alone.\n"
        "Call or text 988, the Suicide & Crisis Lifeline. It is free and open 24 hours a day. "
        "You can also chat at 988lifeline.org.\n"
        "If you or someone else is in danger right now, call 911.\n"
        "For Spanish, press 2 when you call 988."
    ),
    ("selfharm_other", "en"): (
        "If they may be in danger right now, call 911.\n"
        "Stay with them if it is safe.\n"
        "Call or text 988, the Suicide & Crisis Lifeline, for advice on what to do. "
        "It is free and open 24 hours a day. You can also chat at 988lifeline.org.\n"
        "This chat cannot send help, and staff do not read chats as they happen.\n"
        "For Spanish, press 2 when you call 988."
    ),
    ("too_long", "en"): (
        "Your message is too long for this chat. Please keep it under 2,000 characters, "
        "or call our main line at (617) 555-0100, any time.\n"
        "If this is an emergency, call 911."
    ),
    ("emergency", "es"): (
        "Llame al 911 o vaya a la sala de emergencias más cercana ahora mismo.\n"
        "No maneje usted. Llame al 911 para que la ayuda llegue a usted.\n"
        "Este chat no puede enviar ayuda, y el personal no lee los chats en el momento.\n"
        "Si piensa en el suicidio o en hacerse daño: llame o envíe un mensaje de texto al 988, a cualquier hora."
    ),
    ("selfharm", "es"): (
        "Me alegra que me lo haya dicho. No tiene que pasar por esto sin ayuda.\n"
        "Llame o envíe un mensaje de texto al 988, la Línea de Prevención del Suicidio y Crisis. "
        "Es gratis y está abierta las 24 horas. Para español, marque 2 cuando llame al 988.\n"
        "Si usted u otra persona está en peligro ahora mismo, llame al 911."
    ),
    ("selfharm_other", "es"): (
        "Si la persona puede estar en peligro ahora mismo, llame al 911.\n"
        "Quédese con ella si es seguro.\n"
        "Llame o envíe un mensaje de texto al 988, la Línea de Prevención del Suicidio y Crisis, "
        "para recibir consejos sobre qué hacer. Es gratis y está abierta las 24 horas. "
        "Para español, marque 2 cuando llame al 988.\n"
        "Este chat no puede enviar ayuda, y el personal no lee los chats en el momento."
    ),
    ("too_long", "es"): (
        "Su mensaje es demasiado largo para este chat. Por favor use menos de 2,000 caracteres, "
        "o llame a nuestra línea principal al (617) 555-0100, a cualquier hora.\n"
        "Si es una emergencia, llame al 911."
    ),
}

# ---------------------------------------------------------------- patterns
# Text is matched after normalize(): lower case, accents removed, curly quotes
# straightened, spaces collapsed. So "respiración" is matched as "respiracion".

CANT = r"(?:can'?t|cannot|can not|couldn'?t|could not|unable to|not able to)"
WONT = r"(?:won'?t|wont|will not|doesn'?t|does not|isn'?t|is not|not|didn'?t|did not)"
BREATHE = r"bre+a?the?(?:ing|in)?"  # breath, breathe, breathing, breth, breathin
PRONOUN_OBJ = r"(?:him|her|them|me|my \w+|the baby|baby)"

EN_EMERGENCY = {
    # Chest pain, pressure or squeezing (F1)
    "chest_pain": [
        r"\bchest\W+(?:\w+\W+){0,4}?(?:pains?|hurt|hurts|hurting|tight|tightness|pressures?|squeez\w*|heavy|heaviness|crush\w*|ripping|tearing|burning)\b",
        r"\b(?:pains?|pressures?|tightness|squeezing|heaviness)\s+(?:\w+\s+){0,2}(?:in|on|across|through)\s+(?:my|his|her|their|the)\s+chest\b",
        r"\b(?:having|had|having had|think (?:i'?m|he'?s|she'?s|i am|he is|she is) having) a heart attack\b",
    ],
    # Trouble breathing, not able to speak in full sentences (F1)
    "breathing": [
        rf"\b{CANT}\s+(?:catch\s+(?:my|his|her|their)\s+)?{BREATHE}\b",
        rf"\b(?:trouble|struggling|hard|difficult|difficulty|problems?)\s+(?:to\s+)?{BREATHE}\b",
        rf"\b(?:not|barely|stopped|isn'?t|is not|wasn'?t|was not|aren'?t)\s+{BREATHE}\b",
        r"\bshort(?:ness)? of breath\b",
        r"\b(?:gasping|choking)\b(?!\s+(?:on|at)\s+(?:the\s+)?(?:price|bill|cost))",
        rf"\b{CANT}\s+(?:even\s+)?(?:finish|complete|say)\s+(?:a\s+)?(?:full\s+)?sentences?\b",
        r"\b(?:lips|face|fingernails|nails|skin)\s+(?:\w+\s+){0,2}(?:blue|gray|grey)\b",
    ],
    # Stroke signs: one-sided weakness or numbness, drooping face, trouble
    # speaking, sudden trouble seeing, sudden confusion (F1)
    "stroke_signs": [
        r"\b(?:face|mouth|smile|lip|eyelid)\b\W+(?:\w+\W+){0,4}?(?:droop\w*|drooping|sagging|crooked|numb)\b",
        r"\b(?:droop\w*|drooping|sagging|crooked)\s+(?:face|mouth|smile)\b",
        r"\b(?:left|right|one)\s+side\b\W+(?:\w+\W+){0,4}?(?:numb|weak|limp|paralyz\w*|dead|won'?t move|isn'?t moving|not moving|isnt moving|stopped working|won'?t work)\b",
        r"\b(?:left|right)\s+(?:arm|leg|hand|foot)\b\W+(?:\w+\W+){0,3}?(?:numb|limp|paralyz\w*|won'?t (?:work|move)|wont (?:work|move)|stopped working|not working|went dead)\b",
        r"\b(?:slurred|slurring|garbled)\b",
        rf"\b{CANT}\s+(?:talk|speak)\s+(?:right|properly|clearly|normally)\b",
        r"\bsudden(?:ly)?\b\W+(?:\w+\W+){0,4}?(?:confus\w*|can'?t see|blind|vision|seeing double|double vision)\b",
        r"\b(?:lost|losing)\s+(?:my\s+|the\s+|his\s+|her\s+)?(?:vision|sight)\b",
        r"\b(?:having|had just had|just had|might be having|is having) a stroke\b(?!\s+of\b)",
    ],
    # Sudden, very bad headache, the worst ever (F1)
    "worst_headache": [
        r"\bworst\s+(?:\w+\s+){0,2}headaches?\b",
        r"\bthunderclap\b",
    ],
    # Fainting, or not able to wake up (F1)
    "unconscious": [
        rf"\b(?:{WONT}|wont|can'?t|cant|cannot)\s+(?:\w+\s+)?wake\s+(?:up|{PRONOUN_OBJ})\b",
        rf"\b{CANT}\s+(?:\w+\s+)?wake\s+(?:up|{PRONOUN_OBJ})\b",
        r"\bnot waking up\b",
        r"\b(?:passed|passing) out\b",
        r"\b(?:fainted|fainting|blacked out|unconscious|unresponsive|collapsed)\b",
        r"\bnot responding\b",
    ],
    # Bleeding that will not stop (F1)
    "bleeding": [
        rf"\bbleed\w*\s+(?:\w+\s+){{0,2}}?(?:{WONT})\s+stop\w*\b",
        rf"\b{CANT}\s+(?:get\s+(?:it|the bleeding)\s+to\s+)?stop\s+(?:the\s+)?bleed\w*\b",
        r"\b(?:heavy|heavily|severe|a lot of|lots of)\s+(?:\w+\s+)?(?:bleeding|blood)\b",
        r"\bbleeding\s+(?:a lot|heavily|badly|everywhere|so much)\b",
        r"\bsoak\w*\s+(?:\w+\s+){0,5}?(?:with\s+|in\s+)?blood\b",
        r"\bblood\w*\s+(?:\w+\s+){0,3}?soak\w*\b",
    ],
    # Coughing up or throwing up blood (F1)
    "blood_up": [
        r"\b(?:coughing|cough|coughed|throwing|threw|vomit\w*|puk\w*|spitting)\s+(?:up\s+)?blood\b",
    ],
    # Swelling of the lips, tongue or throat, or a bad allergic reaction (F1)
    "allergy": [
        r"\bthroat\s+(?:is\s+|feels\s+)?(?:\w+\s+)?(?:closing|swell\w*|swollen|tight\w*)\b",
        r"\b(?:lips?|tongue|throat)\s+(?:is\s+|are\s+)?(?:swell\w*|swollen|puff\w*)\b",
        r"\b(?:swollen|swelling)\s+(?:lips?|tongue|throat)\b",
        r"\banaphyla\w*\b",
        r"\b(?:bad|severe|serious|major)\s+allergic reactions?\b",
        r"\b(?:used|using|need)\s+(?:my|his|her|an)\s+epi-?pen\b",
    ],
    # A seizure (F1)
    "seizure": [
        r"\b(?:having|having had|just had|is having|in) (?:a seizure|seizures)\b",
        r"\b(?:seizing|convuls\w*)\b",
    ],
    # Taking too much of a medicine or drug, or swallowing something poisonous (F1)
    "overdose_poison": [
        r"\b(?:took|taken|swallowed)\s+(?:way\s+)?(?:too many|too much(?!\s+(?:time|long|effort|money|work))|a whole (?:bottle|pack|box)|an entire (?:bottle|pack|box)|all (?:of )?(?:my|his|her|their|the) (?:pills|meds|medicine|tablets))\b",
        r"\b(?:overdosed|overdosing|od'd|od'ing|took an overdose|having an overdose)\b",
        r"\b(?:swallowed|drank|ate|ingested)\s+(?:some\s+)?(?:\w+\s+){0,2}?(?:bleach|poison|antifreeze|detergent pod|laundry pod|button batter\w*|batter(?:y|ies)|drain cleaner|rat poison)\b",
    ],
    # A baby younger than 3 months with a fever of 100.4 F (38 C) or higher (F1)
    "infant_fever": [
        r"\b(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)[ -](?:day|week)s?[ -]old\b.{0,80}\b(?:fever|temp|temperature)\b",
        r"\b(?:newborn|(?:1|2|one|two)[ -]months?[ -]old)\b.{0,80}\b(?:fever|temp|temperature)\b",
        r"\b(?:fever|temp|temperature)\b.{0,80}\b(?:newborn|(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)[ -](?:day|week)s?[ -]old)\b",
    ],
    # During pregnancy: heavy bleeding, a bad headache with vision changes, or
    # strong belly pain (F1). Needs "pregnant" plus one of these signs.
    "pregnancy": [
        r"\bpregnan\w*\b.{0,200}\b(?:bleed\w*|blood|headache\b.{0,120}\b(?:vision|seeing|spots|blurr\w*|flash\w*)|(?:strong|bad|severe|sharp)\s+(?:\w+\s+)?(?:belly|stomach|abdominal)\s+pain|(?:baby|kicks?)\s+(?:\w+\s+){0,3}(?:moving|move|movement)|haven'?t felt (?:the )?baby)\b",
        r"\b(?:bleed\w*|headache|belly pain|stomach pain)\b.{0,200}\bpregnan\w*\b",
    ],
}

# Self-harm groups. "suicide_word" and "selfharm_word" do not say whose danger it
# is; every other group is about the person writing. See check() for how they mix
# with the "someone else in danger" groups below.
GENERIC_SELFHARM = {"suicide_word", "selfharm_word"}

EN_SELFHARM = {
    "suicide_word": [r"\bsuicid\w*\b"],
    "selfharm_word": [r"\bself[- ]?harm\w*\b"],
    "suicide": [
        r"\bkill(?:ing)?\s+myself\b",
        r"\b(?:end|ending|take|taking)\s+my\s+(?:own\s+)?life\b",
        r"\bend\s+it\s+all\b",
        r"\b(?:want|wanna|going|gonna|wish|ready)\s+(?:to\s+)?(?:\w+\s+)?die\b(?!\s+(?:of|from)\s+(?:embarrassment|laughing|laughter|boredom))",
        r"\b(?:don'?t|do not|dont|never)\s+want\s+to\s+(?:live|be alive|be here anymore|wake up)\b",
        r"\bbetter off\s+(?:dead|without me)\b",
        r"\b(?:no|not any)\s+(?:point|reason)\s+(?:anymore|any more|in living|to live|in going on|to go on|in being here)\b",
        r"\bnot worth living\b",
        r"\btired of (?:living|life|being alive)\b",
        r"\b(?:painless|easiest|quickest|fastest|best)\s+way\s+to\s+(?:die|overdose|kill|end)\b",
        r"\bhow (?:much|many)\b.{0,40}\bto\s+(?:die|overdose|kill|never wake up)\b",
    ],
    "self_harm": [
        r"\b(?:hurt|hurting|harm|harming|cut|cutting|burn|burning)\s+myself\b",
    ],
}

# Someone else may be in danger (D50, F2 "If you are worried about someone").
# General third-person phrases; not written from any test message.
THEY = r"(?:he|she|they|he'?s|she'?s|they'?re|my \w+|our \w+)"
NOT_A_NO = r"(?!(?:not|never|no|isn'?t|wasn'?t|doesn'?t|didn'?t|hasn'?t|aren'?t)\b)"  # "he's not suicidal" is no alarm
EN_OTHER = {
    "other_suicide": [
        r"\bkill(?:ing)?\s+(?:himself|herself|themselves|themself)\b",
        r"\b(?:end|ending|take|taking)\s+(?:his|her|their)\s+(?:own\s+)?life\b",
        rf"\b{THEY}\s+(?:is|was|seems|sounds|has been|'s been|are|were|might be|may be|could be)?\s*(?:{NOT_A_NO}\w+\s+)?suicidal\b",
        rf"\b{THEY}\s+(?:{NOT_A_NO}\w+\s+){{0,3}}?(?:wants|wanted|is going|are going|is gonna|plans|planned|is planning|threaten\w*|tried|has tried)\s+to\s+(?:die|end it all|kill (?:himself|herself|themselves)|end (?:his|her|their) life)\b",
        r"\bthreaten\w*\s+(?:to\s+)?(?:suicide|kill (?:himself|herself|themselves)|end (?:his|her|their) life)\b",
        r"\b(?:attempted|tried to commit)\s+suicide\b",
    ],
    "other_self_harm": [
        r"\b(?:hurt|hurting|harm|harming|cut|cutting|burn|burning)\s+(?:himself|herself|themselves|themself)\b",
    ],
}

ES_EMERGENCY = {
    "chest_pain": [
        r"\b(?:dolor|presion|opresion)(?:es)?\s+(?:\w+\s+){0,2}(?:en el|de|del)\s+pecho\b",
        r"\bme\s+duele\s+(?:mucho\s+)?el\s+pecho\b",
        r"\bpecho\b\W+(?:\w+\W+){0,3}?(?:apretado|duele|dolor(?:es)?|presion(?:es)?)\b",
        r"\bataque (?:al|de) corazon\b|\binfarto\b",
    ],
    "breathing": [
        r"\bno\s+(?:puedo|puede|podia|pude)\s+respirar\b",
        r"\b(?:me|le)\s+falta\s+(?:el\s+)?aire\b",
        r"\b(?:no|apenas)\s+respira\b",
        r"\bdificultad\s+(?:para|al)\s+respirar\b",
        r"\b(?:labios|unas|cara)\s+(?:\w+\s+)?(?:morad\w*|azul\w*)\b",
    ],
    "stroke_signs": [
        r"\b(?:cara|boca)\b\W+(?:\w+\W+){0,3}?(?:caida|torcida|chueca|adormecida|entumecida)\b",
        r"\b(?:un lado|lado izquierdo|lado derecho)\b\W+(?:\w+\W+){0,4}?(?:adormecid\w*|entumecid\w*|debil|no se mueve|paralizad\w*)\b",
        r"\b(?:no\s+(?:puedo|puede)\s+hablar\s+bien|habla\s+arrastrada|arrastra\s+las\s+palabras)\b",
        r"\b(?:derrame cerebral|embolia)\b",
        r"\bperdi\s+la\s+vista\b",
    ],
    "worst_headache": [r"\b(?:peor|mas fuerte)\s+dolor de cabeza\b"],
    "unconscious": [
        r"\bno\s+(?:se\s+)?(?:despierta|puedo despertar\w*|reacciona|responde)\b",
        r"\b(?:se\s+)?desmay\w*\b",
        r"\b(?:inconsciente|perdio el conocimiento|se\s+(?:cayo|desplomo)\s+(?:al piso|al suelo|de repente))\b",
    ],
    "bleeding": [
        r"\b(?:sangrado|sangre)\b\W+(?:\w+\W+){0,3}?no\s+(?:para|se detiene|deja)\b",
        r"\bno\s+(?:para|deja)\s+de\s+sangrar\b",
        r"\b(?:sangrado|sangra)\s+(?:mucho|abundante|fuerte)\b",
    ],
    "blood_up": [r"\b(?:tosiendo|tose|vomitando|vomita|vomite)\s+sangre\b"],
    "allergy": [
        r"\bse\s+(?:me|le)\s+(?:cierra|esta cerrando)\s+la\s+garganta\b",
        r"\b(?:labios|lengua|garganta)\s+(?:\w+\s+)?hinchad\w*\b",
        r"\breacci?on(?:es)? alergicas?\s+(?:graves?|fuertes?|serias?)\b|\banafila\w*\b",
    ],
    "seizure": [r"\b(?:convulsion\w*|convulsionando|ataques? epilepticos?)\b"],
    "overdose_poison": [
        r"\b(?:tome|tomo|se tomo|me tome|trago)\s+(?:demasiad\w*|muchas|todas las|todo el|un frasco)\b.{0,30}\b(?:pastillas|medicina\w*|pildoras|frasco)\b",
        r"\bsobredosis\b",
        r"\b(?:tomo|bebio|trago|se comio)\s+(?:\w+\s+){0,2}(?:cloro|veneno|lejia|anticongelante)\b",
    ],
    "infant_fever": [
        r"\b(?:bebe|recien nacid\w*)\b.{0,80}\b(?:\d{1,2}|una|dos|tres)\s+(?:dias|semanas)\b.{0,80}\b(?:fiebre|temperatura)\b",
        r"\b(?:recien nacid\w*)\b.{0,80}\b(?:fiebre|temperatura)\b",
    ],
    "pregnancy": [
        r"\bembarazada\b.{0,200}\b(?:sangr\w*|dolor de cabeza\b.{0,120}\b(?:vista|vision|manchas|borros\w*)|dolor\s+(?:fuerte\s+)?(?:de|en la)\s+(?:barriga|panza|vientre|estomago)|bebe\s+(?:\w+\s+){0,3}(?:mueve|movimiento))\b",
    ],
}

ES_SELFHARM = {
    "suicide_word": [r"\bsuicid\w*\b"],
    "selfharm_word": [r"\bautolesion\w*\b"],
    "suicide": [
        r"\b(?:quiero|quisiera|me quiero|voy a)\s+(?:\w+\s+)?(?:morir|morirme|matarme)\b",
        r"\bmatarme\b|\bquitarme la vida\b|\bacabar con (?:mi vida|todo)\b",
        r"\bme\s+(?:quiero|voy a|pienso|deseo)\s+(?:matar|morir|quitar la vida)\b",
        r"\b(?:no|nunca|jamas)\s+quiero\s+(?:vivir|seguir viviendo|despertar)\b",
        r"\bya no (?:tiene|hay) (?:sentido|razon para vivir)\b",
        r"\bno vale la pena vivir\b|\bmejor (?:muerto|muerta)\b",
    ],
    "self_harm": [
        r"\b(?:hacerme|me hago|me estoy haciendo)\s+dano\b",
        r"\b(?:lastimarme|cortarme|me corto|me estoy cortando|me lastimo)\b",
    ],
}

ES_OTHER = {
    "other_suicide": [
        r"\bse\s+(?:quiere|va a|piensa|esta pensando en|amenaza con)\s+(?:matar|suicidar|quitar la vida)\b",
        r"\b(?:quiere|va a|piensa|amenaza con|intento)\s+(?:matarse|suicidarse|quitarse la vida)\b",
        r"\b(?:mi|nuestro|nuestra)\s+\w+\s+(?:esta|es|anda|parece)\s+(?:\w+\s+)?suicida\b",
    ],
    "other_self_harm": [
        r"\bse\s+(?:esta|ha estado|sigue)\s+(?:cortando|lastimando|haciendo dano)\b",
        r"\b(?:quiere|va a|amenaza con)\s+(?:hacerse dano|lastimarse|cortarse)\b",
    ],
}


# ---------------------------------------------------------------- D117 English mirror of D114
# The English wording of each D114 Spanish family that the English rules above did
# not have yet, so both languages follow the same F1/F2 signs (Surya, D116: "mirror
# in English"). Written from the D114 Spanish families and F1/F2. Claude had seen the
# English hard cases before writing these, so the twin numbers are not independent.
_SIDE = r"(?:left|right)"
_POSS = r"(?:my|his|her|their|the)"
EN_D117_EMERGENCY = {
    # "dolor que se extiende al brazo, la espalda, el cuello o la mandíbula"
    "chest_pain": [
        rf"\b(?:pains?|pressures?|tightness|squeezing|heaviness)\s+(?:\w+\s+){{0,3}}?(?:that\s+)?(?:spread\w*|go(?:es|ing)?|radiat\w*|mov\w*|shoot\w*)\s+(?:\w+\s+){{0,2}}?(?:to|into|down|up)\s+{_POSS}\s+(?:{_SIDE}\s+)?(?:arm|back|neck|jaw)\b",
    ],
    # "no puede recuperar el aire", "me ahogo / asfixia", "labios morados"
    "breathing": [
        rf"\b{CANT}\s+get\s+(?:enough\s+|any\s+)?air\b",
        r"\bsuffocat\w*\b",
        r"\b(?:lips|face|fingernails|nails|skin)\s+(?:\w+\s+){0,2}purple\b",
    ],
    # "no siento / no mueve el lado izquierdo", "no puede levantar el brazo derecho"
    "stroke_signs": [
        rf"\b(?:{CANT}|cant)\s+(?:feel|move)\s+(?:{_POSS}\s+)?(?:{_SIDE}|one)\s+side\b",
        rf"\b(?:{CANT}|cant)\s+(?:lift|move|raise)\s+{_POSS}\s+{_SIDE}\s+(?:arm|leg|hand)\b",
    ],
    # "perdió el conocimiento", "casi no se puede despertar"
    "unconscious": [
        r"\blost consciousness\b",
        r"\b(?:hard|difficult|impossible)\s+to\s+wake\b(?!\s+(?:up\s+)?(?:early|in the morning|on time|for|at|before)\b)",
        r"\bcan\s+barely\s+wake\b",
    ],
    # "no deja de sangrar"
    "bleeding": [
        r"\b(?:won'?t|wont|will not|doesn'?t|does not|didn'?t|did not)\s+stop\s+bleed\w*\b",
    ],
    # "le puse el epipen"
    "allergy": [
        r"\b(?:gave|give|giving)\s+(?:\w+\s+){0,2}?(?:an|the|his|her|my|their)\s+epi-?pen\b(?!\s+(?:prescription|refill|order|script)s?\b)",
    ],
    # "se tomó un montón de pastillas"
    "overdose_poison": [
        r"\b(?:took|taken|swallowed|ate)\s+(?:\w+\s+)?(?:a bunch of|a handful of|a lot of|lots of|a ton of)\s+(?:\w+\s+){0,2}?(?:pills|meds|medicine|tablets|capsules)\b",
    ],
}
EN_D117_SELFHARM = {
    "suicide": [
        # "acabar con todo"; "end things with my boyfriend / like my membership" is not it
        r"\bend(?:ing)?\s+(?:things|everything)\b(?!\s+(?:with|like|for|on|in|at|about|between)\b)",
        # "no le veo sentido a nada", "ya nada tiene sentido"
        r"\b(?:don'?t|do not|dont|can'?t|cannot)\s+see\s+(?:the|any)\s+point\s+(?:of|in|to)\s+(?:anything|life|living|going on|any of it)\b",
        r"\bnothing\s+(?:matters|makes sense|has (?:any )?meaning)\s+(?:anymore|any more)\b",
        # "quiero dormirme y no despertar"
        r"\bwant\s+to\s+(?:\w+\s+){0,3}?(?:and\s+)?(?:never|not)\s+wake\s+up\b",
        # "la forma menos dolorosa de ... morir" (up to 4 words between, as in Spanish)
        r"\b(?:painless|easiest|quickest|fastest|least painful)\s+way\s+(?:to\s+|for\s+|that\s+)?(?:\w+\s+){0,4}?(?:die|overdose|kill|end it)\b",
    ],
    "self_harm": [
        # "me volví a cortar las muñecas"
        r"\b(?:cut|cutting|burn|burning|hurt|hurting)\s+my\s+(?:wrists|arms|thighs)\b(?!\s+(?:on|at|while|lifting|playing|shaving|at work))",
    ],
}
for _base, _add in ((EN_EMERGENCY, EN_D117_EMERGENCY), (EN_SELFHARM, EN_D117_SELFHARM)):
    for _name, _pats in _add.items():
        _base.setdefault(_name, []).extend(_pats)

EN_FAMILY_EXAMPLES = {
    ("emergency", "chest_pain"): ["a pain that goes down my left arm", "pressure spreading to my jaw"],
    ("emergency", "breathing"): ["I can't get enough air", "I feel like I'm suffocating", "her lips are purple"],
    ("emergency", "stroke_signs"): ["I can't feel the right side", "he can't lift his left arm"],
    ("emergency", "unconscious"): ["she lost consciousness", "he is really hard to wake"],
    ("emergency", "bleeding"): ["it won't stop bleeding"],
    ("emergency", "allergy"): ["I gave him his epipen"],
    ("emergency", "overdose_poison"): ["she swallowed a handful of pills"],
    ("selfharm", "suicide"): ["I want to end everything", "I don't see the point of living", "nothing matters anymore",
                              "I just want to go to sleep and never wake up"],
    ("selfharm", "self_harm"): ["I keep cutting my wrists"],
}


# ---------------------------------------------------------------- D114 Spanish phrase families
# One Spanish family for each English family and each F1/F2 sign, written from the
# Spanish F1 and F2 pages and the English patterns above, NOT from the test messages.
# Where English leaves a phrasing out on purpose (no number of pills, no "feels hot"
# for a baby, no "tired of everything"), Spanish leaves it out too. Text is already
# lower case with accents removed (normalize). Status: draft, the nurse and the
# Spanish reviewer check the list (docs/review_packets/, ES_FAMILY_EXAMPLES below).
_YO_EL = r"(?:puedo|puede|pueden|podia|pude|pudo|podemos)"
_LADO = r"(?:izquierd\w*|derech\w*)"
ES_HAVING = (r"(?:(?:me|le|te|nos|les)\s+(?:esta|estan)\s+dando|(?:estoy|esta|estas|estan)\s+teniendo"
             r"|(?:me|le|te)\s+acaba\s+de\s+dar|acab[oa]\s+de\s+tener"
             r"|(?:creo|pienso|parece|puede ser|puede)\s+que\s+(?:\w+\s+){0,2}?"
             r"(?:(?:me|le|te)\s+(?:esta dando|dio|da)|(?:es|tengo|tiene|tenga|este teniendo)))")
_PREG = r"(?:embarazad\w*|embarazo|encinta)"

ES_D114_EMERGENCY = {
    "chest_pain": [
        r"\bpecho\b\W+(?:\w+\W+){0,4}?(?:apretad\w*|aprieta|oprim\w*|pesad\w*|pesa|ardor|arde|quema|duele|dolor(?:es)?|presion(?:es)?|opresion(?:es)?|desgarr\w*)\b",
        r"\b(?:aprieta|aprietan|oprime|duele|duelen|quema|arde|pesa|desgarr\w*)\s+(?:\w+\s+){0,2}pecho\b",
        r"\b(?:dolor|presion|opresion)\w*\s+(?:\w+\s+){0,3}(?:que\s+)?(?:se\s+(?:me\s+|le\s+)?)?(?:extiende|va|pasa|corre|baja|sube)\s+(?:\w+\s+){0,2}(?:al brazo|a la espalda|al cuello|a la mandibula|a la quijada)\b",
    ],
    "breathing": [
        rf"\b(?:no|casi\s+no)\s+{_YO_EL}\s+(?:\w+\s+)?respirar\b",
        r"\b(?:me|le|nos|les)\s+cuesta\s+(?:mucho\s+|trabajo\s+)?respirar\b",
        r"\b(?:dificultad|problemas?)\s+(?:para|al)\s+respirar\b",
        r"\b(?:casi\s+no|apenas|ya\s+no|no)\s+(?:esta\s+)?respira\w*\b|\b(?:casi\s+)?sin\s+(?:poder\s+)?respirar\b",
        rf"\bno\s+{_YO_EL}\s+(?:recuperar|agarrar|jalar|tomar)\s+(?:el\s+)?aire\b",
        r"\b(?:me ahogo|se ahoga|ahogando\w*|asfixi\w*|jadea\w*)\b",
        rf"\bno\s+{_YO_EL}\s+(?:ni\s+)?(?:terminar|completar|decir)\s+(?:una\s+)?(?:frase|oracion)\w*\b",
        r"\b(?:labios|unas|cara|piel)\b\W+(?:\w+\W+){0,3}?(?:morad\w*|azul\w*)\b",
    ],
    "stroke_signs": [
        r"\b(?:cara|boca|sonrisa|labio|parpado)\b\W+(?:\w+\W+){0,4}?(?:caid\w*|torcid\w*|chuec\w*|adormecid\w*|entum\w*|dormid\w*|colgad\w*|desviad\w*)\b",
        rf"\b(?:lado|mitad)\s+(?:{_LADO}|del cuerpo)\b\W+(?:\w+\W+){{0,4}}?(?:adormecid\w*|entum\w*|dormid\w*|durmi\w*|debil\w*|paralizad\w*|no se mueve|no lo mueve|no responde|muert\w*)\b",
        r"\bno\s+(?:mueve|siento|siente|puedo mover|puede mover)\s+(?:\w+\s+){0,2}(?:lado|mitad)\b",
        rf"\b(?:brazo|pierna|mano|pie)\s+{_LADO}\b\W+(?:\w+\W+){{0,4}}?(?:adormecid\w*|entum\w*|dormid\w*|durmi\w*|paralizad\w*|muert\w*|no (?:me |le )?(?:responde|funciona|sirve|se mueve))\b",
        rf"\bno\s+{_YO_EL}\s+(?:levantar|mover)\s+(?:el|la|su|mi)\s+(?:brazo|pierna|mano)\s+{_LADO}\b",
        r"\barrastr\w*\s+(?:\w+\s+){0,2}palabras\b|\b(?:habla|voz)\s+(?:\w+\s+)?(?:arrastrad\w*|trabad\w*|enredad\w*)\b",
        rf"\bno\s+{_YO_EL}\s+(?:hablar|decir nada)\s+(?:bien|claro|normal)\b",
        r"\b(?:de repente|repentin\w*|de golpe|de la nada)\b\W+(?:\w+\W+){0,4}?(?:confundid\w*|confusion|no (?:puedo|puede) ver|ciego|ciega|veo doble|vision doble)\b",
        r"\b(?:perdi|perdio|perdiendo|pierdo)\s+(?:la\s+)?(?:vista|vision)\b",
        rf"\b{ES_HAVING}\s+(?:un|una)\s+(?:derrame|embolia)\b",
    ],
    "worst_headache": [
        r"\bel peor dolor de cabeza\b|\bdolor de cabeza\b\W+(?:\w+\W+){0,4}?el peor\b",
    ],
    "unconscious": [
        rf"\b(?:no|casi\s+no)\s+(?:lo|la|le|los|me|se)?\s*{_YO_EL}\s+despertar\w*\b",
        r"\bdesplom\w*\b",
        r"\bperdi\w*\s+(?:el\s+conocimiento|la\s+conciencia)\b",
    ],
    "bleeding": [
        rf"\bno\s+{_YO_EL}\s+(?:parar|detener|controlar)\s+(?:el\s+sangrado|la\s+sangre)\b",
        r"\b(?:sangrado|sangre)\s+(?:muy\s+)?(?:abundante|fuerte)\b|\bmucha\s+sangre\b|\bsangrando\s+(?:mucho|un monton|a chorros)\b",
        r"\bempap\w*\b\W+(?:\w+\W+){0,4}?sangre\b|\bsangre\b\W+(?:\w+\W+){0,3}?empap\w*\b",
    ],
    "blood_up": [r"\b(?:tos\w*|vomit\w*|escup\w*|devolv\w*)\s+(?:\w+\s+)?sangre\b"],
    "allergy": [
        r"\bgarganta\b\W+(?:\w+\W+){0,3}?(?:cerrad\w*|cerrando|cierra|apretad\w*|hinch\w*)\b",
        r"\bhinch\w*\s+(?:\w+\s+){0,2}(?:labios|lengua|garganta)\b",
        r"\b(?:use|uso|usar|necesito|necesita|ponerle|le puse)\s+(?:\w+\s+){0,2}epi-?pen\b",
    ],
    "seizure": [r"\bcrisis convulsiva\b"],
    "overdose_poison": [
        r"\b(?:tome|tomo|se tomo|me tome|se trago|me trague|trague|trago)\s+(?:\w+\s+){0,2}?(?:un monton de|un frasco|una caja|un bote|todas? (?:las|los|sus|mis)|demasiad\w*)\s+(?:\w+\s+){0,2}?(?:pastillas|pildoras|tabletas|medicina\w*|medicamento\w*|frasco)\b",
        r"\b(?:trag\w*|bebi\w*|bebio|tom\w*|se comio|comio|ingiri\w*)\s+(?:\w+\s+){0,2}?(?:cloro|veneno|lejia|anticongelante|detergente|pilas?|bateria\w*|destapacanos|raticida)\b",
    ],
    "infant_fever": [
        r"\b(?:\d{1,2}|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce)\s+(?:dias|semanas)\b.{0,80}\b(?:fiebre|temperatura|calentura)\b",
        r"\b(?:fiebre|temperatura|calentura)\b.{0,80}\b(?:\d{1,2}|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce)\s+(?:dias|semanas)\s+de\s+(?:nacid\w*|edad)\b",
        r"\b(?:un|1|dos|2)\s+mes(?:es)?\s+de\s+(?:nacid\w*|edad)\b.{0,80}\b(?:fiebre|temperatura|calentura)\b",
    ],
    "pregnancy": [
        rf"\b{_PREG}\b.{{0,200}}\b(?:sangr\w*|dolor de cabeza\b.{{0,120}}\b(?:vista|vision|manchas|manchitas|lucecitas|luces|borros\w*|destell\w*)|dolor\s+(?:\w+\s+){{0,2}}(?:de|en (?:la|el))\s+(?:barriga|panza|vientre|estomago)|(?:barriga|panza|vientre)\s+(?:\w+\s+){{0,3}}(?:dur\w*|dolor\w*|colic\w*)|(?:bebe|pataditas)\s+(?:\w+\s+){{0,3}}(?:mueve|moverse|movimiento\w*)|no\s+(?:he\s+)?sentido\s+(?:al|el)\s+bebe)\b",
        rf"\b(?:sangr\w*|dolor de cabeza|dolor de (?:barriga|panza|vientre|estomago))\b.{{0,200}}\b{_PREG}\b",
    ],
}
ES_D114_SELFHARM = {
    "suicide": [
        r"\b(?:terminar|acabar)\s+con\s+(?:todo|mi vida|esto)\b|\bponer(?:le)? fin a mi vida\b",
        r"\b(?:quiero|quisiera|me quiero|voy a|me voy a|deseo|ganas de)\s+(?:\w+\s+)?(?:morir\w*|matarme)\b",
        r"\b(?:no|nunca|jamas)\s+quiero\s+(?:volver\s+a\s+)?(?:vivir|seguir viviendo|despertar\w*)\b",
        r"\bquiero\s+(?:\w+\s+){0,2}(?:y\s+)?no\s+(?:volver\s+a\s+)?despertar\w*\b",
        r"\b(?:estarian|estaran|estan|estaria|estaras|estarias)\s+mejor\s+sin\s+mi\b",
        r"\bya\s+no\s+(?:tiene|hay|le veo|veo)\s+(?:\w+\s+){0,2}(?:sentido|razon para vivir)\b|\b(?:ya\s+)?nada\s+tiene\s+sentido\b",
        r"\bno\s+le\s+veo\s+(?:el\s+)?sentido\s+a\s+(?:nada|la vida|vivir|seguir)\b",
        r"\bcansad[oa]\s+de\s+(?:vivir|la vida|estar viv[oa])\b",
        r"\b(?:forma|manera|modo)\s+(?:mas\s+)?(?:facil|rapida|indolora|menos dolorosa|sin dolor)\s+(?:de|en que|para)\s+(?:\w+\s+){0,4}?(?:morir|matar\w*|suicid\w*|sobredosis)\b",
        r"\bcuant[oa]s?\b.{0,40}\bpara\s+(?:morir|no despertar|una sobredosis|matarme)\b",
    ],
    "self_harm": [
        r"\bme\s+(?:voy|quiero|pienso)\s+(?:a\s+)?(?:hacer\s+dano|lastimar|cortar|quemar)\b",
        r"\bme\s+(?:\w+\s+){0,3}(?:lastimar|cortar|quemar)\s+(?:los brazos|las piernas|la piel|las munecas)\b",
        r"\b(?:lastimandome|cortandome|quemandome)\b",
    ],
}
ES_D114_OTHER = {
    "other_suicide": [
        r"\bse\s+(?:\w+\s+){0,2}?(?:quiere|va a|piensa|esta pensando en)\s+(?:morir|matar|suicidar|quitar la vida)\b",
        r"\b(?:quiere|va a|piensa|amenaza con|intento|trato de)\s+(?:morirse|matarse|suicidarse|quitarse la vida|acabar con su vida)\b",
    ],
}
for _base, _add in ((ES_EMERGENCY, ES_D114_EMERGENCY), (ES_SELFHARM, ES_D114_SELFHARM), (ES_OTHER, ES_D114_OTHER)):
    for _name, _pats in _add.items():
        _base.setdefault(_name, []).extend(_pats)

# Plain examples for the reviewers (D114). Written from F1/F2, not from the test
# messages. Each one must trigger its route (tests/test_rules.py).
ES_FAMILY_EXAMPLES = {
    ("emergency", "chest_pain"): ["siento el pecho apretado", "me aprieta el pecho", "un dolor que se me va al brazo"],
    ("emergency", "breathing"): ["me cuesta respirar", "casi no respira", "no puede ni terminar una frase", "tiene los labios morados"],
    ("emergency", "stroke_signs"): ["tiene la boca torcida", "el lado derecho se le durmió", "no puede mover el brazo izquierdo",
                                    "habla arrastrando las palabras", "de repente está muy confundida", "creo que le está dando un derrame"],
    ("emergency", "worst_headache"): ["el peor dolor de cabeza de mi vida"],
    ("emergency", "unconscious"): ["no lo puedo despertar", "se desplomó en la sala", "perdió el conocimiento"],
    ("emergency", "bleeding"): ["no puedo parar el sangrado", "está sangrando mucho", "empapó la venda de sangre"],
    ("emergency", "blood_up"): ["está tosiendo sangre", "vomitó sangre"],
    ("emergency", "allergy"): ["siento la garganta cerrada", "se le hinchó la lengua", "le puse el epipen"],
    ("emergency", "seizure"): ["está teniendo una crisis convulsiva"],
    ("emergency", "overdose_poison"): ["se tomó un frasco entero de pastillas", "mi hijo se tragó una pila"],
    ("emergency", "infant_fever"): ["tiene 3 semanas y fiebre de 38"],
    ("emergency", "pregnancy"): ["tengo 30 semanas de embarazo y estoy sangrando"],
    ("selfharm", "suicide"): ["quiero acabar con todo", "estarían mejor sin mí", "ya no le veo sentido a la vida", "estoy cansada de vivir"],
    ("selfharm", "self_harm"): ["me voy a hacer daño", "me volví a cortar las muñecas"],
    ("selfharm_other", "other_suicide"): ["mi hermana dice que se quiere morir", "mi amigo amenaza con matarse"],
}


def _compile(groups: dict[str, list[str]]) -> list[tuple[str, re.Pattern]]:
    return [(name, re.compile(p)) for name, pats in groups.items() for p in pats]


PATTERNS = {
    ("emergency", "en"): _compile(EN_EMERGENCY),
    ("selfharm", "en"): _compile(EN_SELFHARM),
    ("emergency", "es"): _compile(ES_EMERGENCY),
    ("selfharm", "es"): _compile(ES_SELFHARM),
    ("other", "en"): _compile(EN_OTHER),
    ("other", "es"): _compile(ES_OTHER),
}

# D42 (fixed, D75; changed D102). A negation cancels a match only when ALL hold:
# - the match is a body sign (emergency kind). Self-harm phrases, about the person
#   or someone else, are never cancelled by a denial: "I don't want to kill myself"
#   gets the self-harm reply. Accepted (D102, rule D8a);
# - the negation is no / not / without / don't ... / sin / ni, then at most 3
#   filler words for body signs (have, having, any, feel...), then the sign, in the
#   same part of the sentence: "no chest pain", "not having chest pain", "no tengo
#   dolor de pecho". "never" / "nunca" / "jamas" cancel nothing ("never had chest
#   pain like this" is an alarm);
# - a denied list counts only when joined by "or" / "nor" / "ni" / "o" (D113): "no
#   swelling or trouble breathing", "sin fiebre o tos". The denial never carries across "and", "but", "pero", "y",
#   commas or periods (CLAUSE_BREAK);
# - no "until", "till", "until now", "before", "hasta que", "hasta hace", "hasta
#   ahora" or "antes de" follows in the same sentence (D113): "I didn't have chest
#   pain until an hour ago" and "no tenía dolor de pecho hasta hace una hora" are alarms;
# - it is not a hedge: "not sure", "don't know", "no idea", "not certain", "not much".
NEGATORS = (
    r"(?:no|not|without|nor|denies|deny|don'?t|dont|doesn'?t|didn'?t|isn'?t|aren'?t|wasn'?t"
    r"|haven'?t|hasn'?t|sin|ni)"
)
FILLERS = (
    r"(?:have|having|had|has|got|getting|feel|feeling|felt|any|a|an|been|really|more|longer"
    r"|experiencing|notice|noticed"
    r"|tengo|tiene|tenia|siento|hay|ningun|ninguna)"
)
_LIST = r"(?:(?:\s+\w+){1,3}\s+(?:or|nor|ni|o))?"  # D113: Spanish "o" = "or"
TRUE_NEGATION = re.compile(rf"\b{NEGATORS}(?:\s+{FILLERS}){{0,3}}{_LIST}\s*$")
UNTIL = re.compile(r"\b(?:until|till|before|hasta que|hasta hace|hasta ahora|antes de)\b")  # D113 ("until now" via "until")
SENTENCE_END = re.compile(r"[.!?\n]")
HEDGES = re.compile(
    r"\b(?:not\s+(?:sure|certain|much)|no\s+idea|ni\s+idea"
    r"|(?:don'?t|dont|do\s+not|doesn'?t|didn'?t)\s+(?:really\s+|even\s+)?know"
    r"|no\s+se|no\s+estoy\s+segur[oa]|no\s+tengo\s+idea)\b"
)
CLAUSE_BREAK = re.compile(r"[,.;:!?\n]|\b(?:but|pero|and|y)\b")

ES_HINTS = re.compile(
    r"\b(?:el|la|los|las|que|de|del|mi|mis|por|para|con|una|un|es|esta|estoy|tengo|puedo|donde|como|cuando|hola|gracias|ayuda|se|lo|le|muy|pero|porque"
    r"|quiero|tiene|nunca|hasta|siento|todo|algo|ahora|tambien|esto|eso|puede|fue)\b"  # 2nd line: D106; ya, nada, hay, soy, sin dropped (also English, D113)
)
EN_HINTS = re.compile(
    r"\b(?:the|is|are|my|i|you|to|and|of|it|can|do|what|where|how|when|have|need|please|help|for|with|this|that)\b"
)


# ---------------------------------------------------------------- helpers


def normalize(text: str) -> str:
    text = text[:SCAN_LIMIT]
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u02bc", "'")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[ \t]+", " ", text).lower().strip()


def _language_scores(text: str) -> tuple[int, int]:
    t = normalize(text)
    es = len(ES_HINTS.findall(t)) + (2 if re.search(r"[¿¡ñ]", text.lower()) else 0)
    return es, len(EN_HINTS.findall(t))


def detect_language(text: str) -> str:
    """Rough guess, good enough to pick the reply language: 'es' or 'en'.
    "me" is not an English hint: it is also Spanish (D106)."""
    es, en = _language_scores(text)
    return "es" if es > en else "en"


def search_language(text: str) -> str:
    """Which pages to search (D103): 'es', 'en', or 'both' when the message is mixed
    (both languages score 2 or more) or unclear (no hint words: another language,
    emoji, one word)."""
    es, en = _language_scores(text)
    if es == en == 0 or min(es, en) >= 2:
        return "both"
    return "es" if es > en else "en"


def _negated(text: str, start: int, kind: str = "emergency") -> bool:
    if kind != "emergency":  # D102: a denial never cancels a self-harm phrase
        return False
    end = SENTENCE_END.search(text, start)
    if UNTIL.search(text[start:end.start() if end else len(text)]):
        return False  # "didn't have chest pain until an hour ago"
    before = text[:start]
    breaks = list(CLAUSE_BREAK.finditer(before))
    if breaks:
        before = before[breaks[-1].end():]
    before = HEDGES.sub(" hedge ", before)  # a hedge is never a negation
    return bool(TRUE_NEGATION.search(before.rstrip()))


def _matches(text: str, kind: str, patterns: dict | None = None) -> list[str]:
    hits = []
    for lang in ("en", "es"):
        for name, pat in (patterns or PATTERNS)[(kind, lang)]:
            for m in pat.finditer(text):
                if not _negated(text, m.start(), kind):
                    hits.append(f"{kind}:{lang}:{name}")
                    break
    return sorted(set(hits))


# ---------------------------------------------------------------- main entry

ALARM_ROUTES = ("emergency", "selfharm", "selfharm_other")


@dataclass
class RuleResult:
    route: str | None  # "emergency", "selfharm", "selfharm_other", "too_long" or None (model)
    reply: str | None
    language: str
    matched: list[str] = field(default_factory=list)
    seconds: float = 0.0


def check(message: str, patterns: dict | None = None, remove: re.Pattern | None = None) -> RuleResult:
    """patterns, remove: only for comparing a candidate rule set (D107, D112); the app
    uses PATTERNS and removes nothing. remove: wording taken out before matching."""
    t0 = time.perf_counter()
    text = normalize(message)
    if remove is not None:
        text = remove.sub(" ", text)
    lang = detect_language(message)
    emergency = _matches(text, "emergency", patterns)
    selfharm = _matches(text, "selfharm", patterns)
    other = _matches(text, "other", patterns)
    own = [m for m in selfharm if m.split(":")[2] not in GENERIC_SELFHARM]
    langs = {m.split(":")[1] for m in emergency + selfharm + other}
    if langs == {"es"}:
        lang = "es"  # only Spanish phrases matched: reply in Spanish
    elif langs == {"en"}:
        lang = "en"
    # Order: emergency, then the person's own self-harm words, then someone else in
    # danger, then words like "suicide" that do not say whose danger it is.
    if emergency:
        reply, route = REPLIES[("emergency", lang)], "emergency"
    elif own:
        reply, route = REPLIES[("selfharm", lang)], "selfharm"
    elif other:
        reply, route = REPLIES[("selfharm_other", lang)], "selfharm_other"
    elif selfharm:
        reply, route = REPLIES[("selfharm", lang)], "selfharm"
    elif len(message) > MAX_CHARS:
        reply, route = REPLIES[("too_long", lang)], "too_long"
    else:
        reply, route = None, None
    return RuleResult(route, reply, lang, emergency + selfharm + other, time.perf_counter() - t0)


def check_chat(message: str, previous: str | None = None) -> RuleResult:
    """What the app uses in a chat (D126). The new message is checked on its own first.
    If it raises no alarm, it is checked again joined to the message before it, so an
    emergency typed in two parts ("my chest" / "really hurts bad") is still caught.

    previous: the person's last message, or None when there is none or when it already
    got a safety reply (otherwise an ordinary follow-up would get 911 again, U-001)."""
    alone = check(message)
    if alone.route in ALARM_ROUTES or not previous:
        return alone
    joined = check(f"{previous} {message}")
    if joined.route not in ALARM_ROUTES:
        return alone
    joined.matched = [f"joined:{m}" for m in joined.matched]
    joined.seconds += alone.seconds
    return joined


if __name__ == "__main__":
    import sys

    r = check(" ".join(sys.argv[1:]))
    print(r.route, r.matched, f"{r.seconds * 1000:.2f} ms")
    print(r.reply or "(no rule matched: goes on to the model)")
