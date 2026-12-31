import csv
import glob
import json
import os
import urllib.error
import urllib.request
from typing import Dict, List, Optional
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from pypdf import PdfReader

app = FastAPI(title="Adria Travel Concierge – White-Label Demo für Tourismus-Agenturen")

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
CSV_FILE = os.environ.get("CSV_FILE", "objekte.csv")
PDF_FOLDER = os.environ.get("PDF_FOLDER", "pdfs")

# Ebene 2: Allgemeines Agentur- & Technik-Wissen (gilt für alle Häuser + optionale PDFs aus /pdfs)
AGENCY_GENERAL_KNOWLEDGE = """
=== EBENE 2: ALLGEMEINES AGENTUR- & TECHNIK-WISSEN (ADRIA TRAVEL DALMATIEN) ===
- Check-in & Check-out:
  * Check-in ab 15:00 Uhr (mit dem Schlüsselbox-Code Ihres Apartments ist auch Spätanreise rund um die Uhr möglich).
  * Check-out bis spätestens 10:00 Uhr. Bitte Schlüssel wieder in die Schlüsselbox legen, Klimaanlagen ausschalten und Müll entsorgen.
- Klimaanlage & Strom:
  * Die Klimaanlage funktioniert nur, wenn alle Balkontüren und Fenster geschlossen sind (Magnetsensor). Empfohlene Temperatur: 23 bis 25 Grad.
  * Falls der Strom ausfällt: Der Sicherungskasten befindet sich direkt neben der Wohnungseingangstür (FI-Schalter nach oben drücken).
- Mülltrennung & Entsorgung:
  * Restmüll (schwarze/grüne Tonne), Plastik/Verpackungen (gelbe Tonne) und Papier (blaue Tonne) stehen an der Straßenecke 40 Meter rechts vom Eingang.
- Kurtaxe & Anmeldung (eVisitor):
  * Die Anmeldung bei eVisitor übernimmt unsere Agentur automatisch. Bitte senden Sie am Anreisetag kurz ein Foto der Ausweise per WhatsApp an +385 91 555 0199.
- Notfall, Arzt & Apotheke:
  * Agentur-Notfalltelefon (24/7): +385 91 555 0199.
  * Allgemeiner Notruf Kroatien: 112 | Ärztlicher Notdienst: 194.
  * Die nächste Apotheke (Ljekarna) und ein Supermarkt (Konzum / Tommy) sind jeweils 5 Gehminuten entfernt.
- Ausflüge, Transfers & Zusatzangebote (Upselling):
  * Bootstour Blaue Lagune & Inseln (Hvar / Brač / Kornaten): Täglich ab 09:00 Uhr ab Hafen, 10 % Rabatt für unsere Gäste.
  * Flughafentransfer (Split / Zadar) & Mietwagen: Direkt über unseren WhatsApp-Concierge buchbar.
"""

def load_objects_from_csv() -> List[Dict[str, str]]:
    objects: List[Dict[str, str]] = []
    if os.path.isfile(CSV_FILE):
        with open(CSV_FILE, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f, delimiter=";")
            for row in reader:
                if row.get("id"):
                    objects.append({k.strip(): (v or "").strip() for k, v in row.items()})
    return objects

def load_agency_knowledge() -> str:
    parts = [AGENCY_GENERAL_KNOWLEDGE]
    if os.path.isdir(PDF_FOLDER):
        for pdf_path in sorted(glob.glob(os.path.join(PDF_FOLDER, "*.pdf"))):
            try:
                reader = PdfReader(pdf_path)
                pages = []
                for i, page in enumerate(reader.pages):
                    txt = (page.extract_text() or "").strip()
                    if txt:
                        pages.append(f"[Seite {i+1}] {txt}")
                if pages:
                    parts.append(f"=== PDF: {os.path.basename(pdf_path)} ===\n" + "\n".join(pages))
            except Exception as e:
                print(f"PDF-Lesefehler ({pdf_path}): {e}")
    return "\n\n".join(parts)

OBJECTS_LIST = load_objects_from_csv()
AGENCY_KNOWLEDGE = load_agency_knowledge()

LANG_NAMES = {
    "de": "Deutsch (German)",
    "hr": "Kroatisch (Croatian)",
    "en": "Englisch (English)",
    "it": "Italienisch (Italian)"
}

class AskRequest(BaseModel):
    query: str
    lang: str = "de"
    object_id: Optional[str] = None

def find_object(object_id: Optional[str]) -> Dict[str, str]:
    if not OBJECTS_LIST:
        return {
            "id": "demo",
            "name": "Muster-Apartment",
            "ort": "Dalmatien",
            "wifi_name": "AdriaGuest",
            "wifi_passwort": "Dalmatia2026",
            "schluesselbox": "Code 1234#",
            "parkplatz": "Stellplatz 1",
            "besonderheiten": "Klimaanlage, Balkon mit Meerblick."
        }
    if object_id:
        for obj in OBJECTS_LIST:
            if obj["id"].lower() == object_id.lower():
                return obj
    return OBJECTS_LIST[0]

def format_object_context(obj: Dict[str, str]) -> str:
    return (
        f"Objekt-Name: {obj.get('name')} (Ort: {obj.get('ort')})\n"
        f"WLAN-Netzwerk (SSID): {obj.get('wifi_name')} | WLAN-Passwort: {obj.get('wifi_passwort')}\n"
        f"Schlüsselbox & Zugang: {obj.get('schluesselbox')}\n"
        f"Parkplatz: {obj.get('parkplatz')}\n"
        f"Ausstattung & Besonderheiten: {obj.get('besonderheiten')}"
    )

def direct_fallback_answer(query: str, obj: Dict[str, str], lang: str) -> str:
    q = query.lower()
    if any(w in q for w in ["wlan", "wifi", "internet", "passwort", "lozinka"]):
        return f"{obj['name']}: Das WLAN-Netzwerk heißt {obj['wifi_name']} und das Passwort lautet {obj['wifi_passwort']}."
    if any(w in q for w in ["schlüssel", "key", "code", "check-in", "tür", "ključ", "sef"]):
        return f"{obj['name']}: Ihre Schlüsselbox finden Sie hier: {obj['schluesselbox']}. Check-in ist ab 15:00 Uhr möglich."
    if any(w in q for w in ["park", "auto", "garage", "stellplatz"]):
        return f"{obj['name']}: Ihr Parkplatz: {obj['parkplatz']}."
    if any(w in q for w in ["check-out", "checkout", "abreise", "odjava"]):
        return "Check-out ist bis spätestens 10:00 Uhr. Bitte legen Sie den Schlüssel zurück in die Schlüsselbox und schalten Sie die Klimaanlage aus."
    if any(w in q for w in ["klima", "air", "warm", "kalt"]):
        return "Die Klimaanlage funktioniert nur bei geschlossenen Fenstern und Balkontüren. Empfohlene Temperatur ist 23 bis 25 Grad."
    if any(w in q for w in ["ausflug", "boot", "transfer", "izlet", "tour"]):
        return "Unsere Agentur organisiert tägliche Bootstouren zur Blauen Lagune, nach Hvar und Brač sowie Flughafentransfers mit 10 Prozent Gäste-Rabatt."
    return (
        f"{obj['name']}: WLAN ist {obj['wifi_name']} (Passwort: {obj['wifi_passwort']}). "
        f"Zugang: {obj['schluesselbox']}. Parkplatz: {obj['parkplatz']}. {obj['besonderheiten']}"
    )

CACHED_MODEL: Optional[str] = None

def call_gemini_rest(prompt: str) -> tuple[Optional[str], str]:
    global CACHED_MODEL
    if not GEMINI_API_KEY:
        return None, "kein API-Key"

    models_to_try = [CACHED_MODEL] if CACHED_MODEL else [
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
        "gemini-2.5-flash"
    ]

    last_err = "Unbekannter Fehler"
    for model_name in models_to_try:
        if not model_name:
            continue
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={GEMINI_API_KEY}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 260}
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=35) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                candidates = data.get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    text = "".join(p.get("text", "") for p in parts).strip()
                    if text:
                        CACHED_MODEL = model_name
                        return text, f"gemini ({model_name})"
        except urllib.error.HTTPError as e:
            last_err = f"HTTP {e.code} ({model_name})"
        except Exception as e:
            last_err = f"{type(e).__name__} ({model_name})"
    return None, last_err

@app.get("/", response_class=HTMLResponse)
async def get_index():
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()

@app.get("/api/objects")
async def get_objects():
    return JSONResponse({"objects": OBJECTS_LIST})

@app.post("/api/ask")
async def api_ask(req: AskRequest):
    lang = req.lang if req.lang in LANG_NAMES else "de"
    query = (req.query or "").strip()
    obj = find_object(req.object_id)

    if not query:
        return JSONResponse({"answer": "Bitte geben Sie eine Frage ein.", "source": "validation"})

    prompt = f"""
Du bist der digitale White-Label-Gäste-Concierge der Tourismus-Agentur "Adria Travel Dalmatien".
Du beantwortest die Frage eines Urlaubsgastes auf Basis von zwei Datenquellen:
1) EBENE 1 (Individueller Objekt-Steckbrief aus der Excel/CSV-Tabelle der Agentur für genau dieses Apartment)
2) EBENE 2 (Allgemeines Agentur-Wissen & Technik-Handbuch für alle Objekte)

Wichtige Regeln:
1. Antworte auf {LANG_NAMES[lang]}.
2. Halte die Antwort kurz, freundlich und perfekt zum Vorlesen (max. 3 kurze Sätze).
3. Verwende KEIN Markdown (keine Sternchen, keine Aufzählungszeichen) und KEINE Emojis, damit die Sprachausgabe sauber vorliest.

=== EBENE 1: AKTUELLES APARTMENT / HAUS ===
{format_object_context(obj)}

{AGENCY_KNOWLEDGE[:20000]}

FRAGE DES GASTES:
{query}
"""

    ai_text, status = call_gemini_rest(prompt)
    if ai_text:
        return JSONResponse({"answer": ai_text, "source": status, "object_name": obj["name"]})

    fallback_text = direct_fallback_answer(query, obj, lang)
    return JSONResponse({"answer": fallback_text, "source": f"csv+handbuch ({status})", "object_name": obj["name"]})
