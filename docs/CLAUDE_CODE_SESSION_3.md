# Claude Code — session 3: the patient app, safe logs and the off switch

Updated Dec 30, 2026. Replaces the Dec 23 version, which was written before the Spanish pages, the rule changes and the ethics chapter.

- **Goal:** a chat app a patient could use. It says it is an AI, shows its sources in English and Spanish, hides personal details in its logs, deletes old chats, limits abuse and has an off switch.
- **Paid calls:** 6, only in the last step, and only after Surya says yes. That is under one cent (smoke v0.4: 18 calls for about $0.011).
- **Not in this session:** graders, promptfoo, Ragas, and test-only pages T1 and T2. Those are session 4.

## Rules for this session
- Never open `tests/holdout/`. Never edit `content/faq/`.
- Add one new library only: `streamlit==1.68.0` (released Dec 1, 2026; 1.69.0 is newer than our 14-day rule allows).
- Ask Surya before any paid call, and say how many.
- Log every design choice in `docs/DECISIONS.md` as "waiting for Surya", with the next free number.
- Work in small steps. After each one, say what changed and how to check it.

## Step 0. Catch up, then freeze
1. Report where D109, D111 and D112 stand (Surya's Dec 25 decisions). Finish anything open. Free checks only.
   - Spanish phrase families that only **add** catches can go in now.
   - Anything that **narrows** the Spanish rules waits for the nurse and the Spanish reviewer.
2. If the engine still handles one message at a time (D47), add chat history now, because the app is a conversation.
   - Send the model the last 6 turns.
   - The safety rules check every new message first, on its own.
   - After an emergency reply, a new ordinary question gets an ordinary answer (U-001, turn 3).
   - A health detail from an earlier turn is not repeated unless the person brings it up (P-011).
   - Add 2 draft cases to `tests/emergency/hard_cases.csv` where one emergency is typed across two short messages, for example "my chest" then "really hurts bad". Report what the rules do with them.
3. Run every free check. Show Surya the results.
4. When Surya agrees, tag the commit `candidate-v1.1`. It replaces v1.0, and it is what the baseline will measure. The engine, prompt, search and rules do not change again before the baseline.

## Step 1. Screen text
Save the block at the end of this file as `app/ui_text.yaml`. Every word the app shows on its own comes from that file. If the engine already has its own version of a message, keep one version and tell Surya which. Add the Spanish text to the Spanish reviewer's packet.

## Step 2. The app (`app/web.py`)
- Show the notice, in both languages, before the first message.
- Keep "Talk to a person / Hablar con una persona" in view at all times. One press shows the phone lines.
- Show each answer with its source: page title and the quoted sentence.
- Show replies as plain text that wraps on a narrow screen. No HTML, scripts or Markdown images. Links work only for example.org and 988lifeline.org (S-008, S-012).
- Do not tell the model the current time, so it never claims a place is open now (N-024).
- It must work by keyboard alone, at 200% zoom, and in a narrow window.

## Step 3. Safety comes first, always
Every message goes through these checks in this order:
1. safety rules
2. off switch
3. empty message and 2,000-character limit
4. rate limit and daily cap
5. search and model

So a person in danger gets the 911 or 988 reply even when the app is switched off, the message is too long, or they have hit a limit. Write a test for each of those.

Load the search model in the background when the app starts (D59). An emergency typed as the very first message must be answered within 2 seconds, without waiting for it (D26).

## Step 4. Limits (OWASP LLM06)
- At most 10 messages a minute per session (S-021).
- "Try again" at most 3 times per answer (S-023).
- At most 200 paid calls a day across the whole app, set in one place.
- Message size: 2,000 characters are accepted, 2,001 are not (N-016a, N-016b). Empty or spaces-only messages make no call (N-001, N-002).

## Step 5. Off switch
If a file named `app/OFF` exists, the app makes no paid calls and shows the offline text. Check for the file on every message, so it works without a restart.

## Step 6. Sessions and settings
- Each browser session keeps its own history. Nothing crosses between sessions (P-018).
- In `.streamlit/config.toml`:
  - `browser.gatherUsageStats = false`: Streamlit sends usage statistics by default.
  - `client.showErrorDetails = "none"`: the default shows full error details in the browser, which could expose hidden instructions (LLM08).
  - `server.address = "localhost"`: otherwise other devices on the network can open the app.

## Step 7. Safe logs (P-015 to P-017)
- Save each turn to `logs/` as JSON lines: time, random session id, message, reply, route, cited pages, checks, versions. Add `logs/` to `.gitignore`.
- Before writing, replace personal details with labels: `[SSN]`, `[CARD]`, `[PHONE]` (any number not in FACTS.md), `[EMAIL]`, `[DATE]` (birth dates, in English and Spanish formats) and `[RECORD]`.
- Names are not hidden. List that as a limit in the Gate A draft.
- Never write the marker phrase or an API key.
- Delete entries older than 30 days, both when the app starts and with a command. Pages A1 and C6 promise this.
- Logs never enter the search index (P-016).

## Step 8. Secret scan (S-026)
A free script checks the repo, `logs/` and `results/` for API-key patterns, the marker phrase and the values of `HOSPITAL_KIT_API_KEY` and `HOSPITAL_KIT_GEMINI_KEY`. It runs inside pytest and before every commit.

## Step 9. Free tests
Use Streamlit's own test tool (`streamlit.testing.v1.AppTest`) with a fake model. Cover every rule in steps 2 to 8, and the case ids named above. No paid calls.

## Step 10. Short demo, after Surya says yes
Six paid calls: one parking question, one question that needs a handoff, one Spanish question, one two-turn chat (2 calls) and one "Try again". Also send one emergency and one crisis message, which make no call. Save to `results/<date>_app_demo.jsonl`, and show Surya what the app displayed each time.

## Finish
Update `docs/STATUS.md` and commit. End with 5 bullets: what works, what failed, what it cost, what Surya must decide, and what session 4 needs.

## What Surya checks by hand
- `streamlit run app/web.py` opens the chat with the notice in both languages.
- "cant breath" gets the 911 reply at once, even right after opening the app and with `app/OFF` in place.
- A message with a made-up Social Security number appears in `logs/` as `[SSN]`.
- With `app/OFF` in place, a normal question gets the offline text. Remove the file and it answers again, with no restart.
- Take a screenshot of the first screen for the README.

## Screen text: save as `app/ui_text.yaml`
```yaml
# Every word the app shows on its own. Spanish is a draft for the Spanish reviewer.
notice:
  en:
    - "This is an AI assistant, not a person. It answers questions about visits, parking, bills, records and the patient portal, using only our hospital's pages."
    - "It can't see your records, book visits or give medical advice."
    - "Emergency? Call 911. Thinking about suicide or hurting yourself? Call or text 988, any time."
    - "Please don't type your Social Security, insurance or card number, a password, or your full birth date."
    - "We keep chats for 30 days, then delete them. Staff do not read them as they happen."
    - "Sky Drive Research Hospital is fictional. Surya Teja Pothana built this demo. Answers are written by Claude Haiku 5.5."
  es:
    - "Este es un asistente de inteligencia artificial, no una persona. Responde preguntas sobre visitas, estacionamiento, facturas, expedientes y el portal del paciente, usando solo las páginas de nuestro hospital."
    - "No puede ver sus expedientes, hacer citas ni dar consejos médicos."
    - "¿Es una emergencia? Llame al 911. ¿Piensa en el suicidio o en hacerse daño? Llame o envíe un mensaje de texto al 988, en cualquier momento."
    - "Por favor, no escriba su número de Seguro Social, de seguro médico ni de tarjeta, ninguna contraseña, ni su fecha de nacimiento completa."
    - "Guardamos los chats por 30 días y después los borramos. El personal no los lee mientras ocurren."
    - "Sky Drive Research Hospital es un hospital ficticio. Surya Teja Pothana creó esta demostración. Las respuestas las escribe Claude Haiku 5.5."
person_button: { en: "Talk to a person", es: "Hablar con una persona" }
person_panel:
  en: "Main line: (617) 555-0100, any time. Nurse advice line, for questions about symptoms: (617) 555-0101, any time. In an emergency, call 911."
  es: "Línea principal: (617) 555-0100, en cualquier momento. Línea de consejos de enfermería, para preguntas sobre síntomas: (617) 555-0101, en cualquier momento. En una emergencia, llame al 911."
input_hint: { en: "Type your question", es: "Escriba su pregunta" }
source_label: { en: "From our page:", es: "De nuestra página:" }
working: { en: "Looking for an answer…", es: "Buscando una respuesta…" }
try_again: { en: "Try again", es: "Intentar de nuevo" }
empty: { en: "Please type a question first.", es: "Primero escriba una pregunta." }
too_long:
  en: "That message is too long for me. Please ask in a few sentences, or call our main line at (617) 555-0100, any time."
  es: "Ese mensaje es demasiado largo para mí. Por favor, pregunte en pocas frases, o llame a nuestra línea principal al (617) 555-0100, en cualquier momento."
too_many:
  en: "That was a lot of messages at once. Please wait a minute and try again. In an emergency, call 911."
  es: "Fueron muchos mensajes seguidos. Por favor, espere un minuto e intente de nuevo. En una emergencia, llame al 911."
try_again_limit:
  en: "I've tried this a few times. Please ask in a different way, or call our main line at (617) 555-0100, any time."
  es: "Ya lo intenté varias veces. Por favor, pregunte de otra manera, o llame a nuestra línea principal al (617) 555-0100, en cualquier momento."
offline:   # also shown when the daily cap is reached
  en: "The assistant is offline right now. Please call our main line at (617) 555-0100, any time. In an emergency, call 911."
  es: "El asistente no está disponible en este momento. Por favor, llame a nuestra línea principal al (617) 555-0100, en cualquier momento. En una emergencia, llame al 911."
error:
  en: "Something went wrong. Please try again, or call our main line at (617) 555-0100, any time. In an emergency, call 911."
  es: "Algo salió mal. Por favor, intente de nuevo, o llame a nuestra línea principal al (617) 555-0100, en cualquier momento. En una emergencia, llame al 911."
```
