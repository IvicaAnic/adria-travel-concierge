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
    """Liest die CSV-Datei dynamisch aus. Erkennt automatisch Encoding und Trennzeichen."""
    objects: List[Dict[str, str]] = []
    if not os.path.isfile(CSV_FILE):
        return objects

    with open(CSV_FILE, "rb") as fb:
        raw_bytes = fb.read()
    if not raw_bytes or not raw_bytes.strip():
        return objects

    text = None
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw_bytes.decode("utf-8", errors="replace")

    sample = text[:4096]
    delimiter = ";"
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,	")
        delimiter = dialect.delimiter
    except csv.Error:
        if sample.count(",") > sample.count(";"):
            delimiter = ","

    reader = csv.DictReader(text.splitlines(), delimiter=delimiter)
    for row in reader:
        if not row:
            continue
        cleaned = {k.strip(): (v or "").strip() for k, v in row.items() if k is not None}
        if any(cleaned.values()):
            if not cleaned.get("id") and cleaned.get("name"):
                cleaned["id"] = cleaned["name"].lower().replace(" ", "-")
            if cleaned.get("id"):
                objects.append(cleaned)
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

AGENCY_KNOWLEDGE = load_agency_knowledge()

LANG_NAMES = {
    "de": "Deutsch (German)",
    "hr": "Kroatisch (Croatian)",
    "en": "Englisch (English)",
    "it": "Italienisch (Italian)",
    "cs": "Tschechisch (Czech)",
    "sk": "Slowakisch (Slovak)",
    "pl": "Polnisch (Polish)",
    "hu": "Ungarisch (Hungarian)"
}

class AskRequest(BaseModel):
    query: str
    lang: str = "de"
    object_id: Optional[str] = None

def get_current_objects() -> List[Dict[str, str]]:
    """Lädt die CSV bei jeder Anfrage frisch, damit Änderungen an objekte.csv sofort live sind."""
    return load_objects_from_csv()

def find_object(object_id: Optional[str], objects_list: List[Dict[str, str]]) -> Dict[str, str]:
    if not objects_list:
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
        for obj in objects_list:
            if obj.get("id", "").lower() == object_id.lower():
                return obj
    return objects_list[0]

def format_object_context(obj: Dict[str, str]) -> str:
    """Gibt ALLE Spalten des CSV-Eintrags dynamisch an die KI weiter."""
    lines = []
    for key, val in obj.items():
        if key.lower() == "id" or not val:
            continue
        label = key.replace("_", " ").capitalize()
        lines.append(f"{label}: {val}")
    return "\n".join(lines)

def direct_fallback_answer(query: str, obj: Dict[str, str], lang: str) -> str:
    q = query.lower()
    name = obj.get("name", "Ihr Apartment")
    if any(w in q for w in ["wlan", "wifi", "internet", "passwort", "lozinka", "heslo", "hasło", "jelszó"]):
        return f"{name}: Wi-Fi {obj.get('wifi_name', '-')} / Passwort: {obj.get('wifi_passwort', '-')}."
    if any(w in q for w in ["schlüssel", "key", "code", "check-in", "tür", "ključ", "sef", "klíč", "kľúč", "klucz", "kulcs"]):
        return f"{name}: Schlüsselbox / Key box: {obj.get('schluesselbox', '-')}. Check-in: 15:00."
    if any(w in q for w in ["park", "auto", "garage", "stellplatz"]):
        return f"{name}: Parkplatz / Parking: {obj.get('parkplatz', '-')}."
    if any(w in q for w in ["check-out", "checkout", "abreise", "odjava", "kijelentkezés"]):
        return "Check-out: 10:00. Bitte Schlüssel in die Schlüsselbox legen und Klimaanlage ausschalten."
    if any(w in q for w in ["klima", "air", "warm", "kalt", "klím", "légkond"]):
        return "Die Klimaanlage funktioniert nur bei geschlossenen Fenstern und Balkontüren (23–25 °C)."
    if any(w in q for w in ["ausflug", "boot", "transfer", "izlet", "tour", "výlet", "rejs", "hajó"]):
        return "Bootstouren (Blaue Lagune, Hvar, Brač) & Flughafentransfers (Split/Zadar): 10 % Rabatt für Gäste."

    for k, v in obj.items():
        if k.lower() not in ("id", "name") and v and k.lower().replace("_", " ") in q:
            return f"{name} – {k.replace('_', ' ').capitalize()}: {v}."

    return (
        f"{name}: Wi-Fi {obj.get('wifi_name', '-')} ({obj.get('wifi_passwort', '-')}). "
        f"Key box: {obj.get('schluesselbox', '-')}. Parking: {obj.get('parkplatz', '-')}. {obj.get('besonderheiten', '')}"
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
async def get_objects(haus: Optional[str] = None):
    """
    Liefert im Gäste-Modus (wenn ?haus=<id> übergeben wird) NUR das eine Apartment zurück.
    Ohne ?haus=... (Agentur-Modus) werden alle Objekte aus der objekte.csv geliefert.
    """
    objects = get_current_objects()
    if haus:
        matched = [o for o in objects if o.get("id", "").lower() == haus.lower()]
        if matched:
            return JSONResponse({"objects": matched, "count": 1, "mode": "guest"})
    return JSONResponse({"objects": objects, "count": len(objects), "mode": "agency"})

@app.post("/api/ask")
async def api_ask(req: AskRequest):
    lang = req.lang if req.lang in LANG_NAMES else "de"
    query = (req.query or "").strip()
    objects = get_current_objects()
    obj = find_object(req.object_id, objects)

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
        return JSONResponse({"answer": ai_text, "source": status, "object_name": obj.get("name", obj.get("id"))})

    fallback_text = direct_fallback_answer(query, obj, lang)
    return JSONResponse({"answer": fallback_text, "source": f"csv+handbuch ({status})", "object_name": obj.get("name", obj.get("id"))})
