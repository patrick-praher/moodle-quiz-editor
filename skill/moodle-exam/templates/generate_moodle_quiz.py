"""Moodle-Test <Klasse> — <Thema> (<Datum>).

Quellen: <Pfad zum Unterrichtsmaterial / zur analogen Prüfung>

Aufruf:
    python3 generate_moodle_quiz.py
    python3 ~/.claude-pabs/skills/moodle-exam/scripts/validate_moodle_xml.py moodle_quiz.xml
Bearbeiten (Texte, Punkte, Antworten) im Browser, XML wird beim Speichern neu erzeugt:
    uvx --from git+https://github.com/patrick-praher/moodle-quiz-editor mqedit
"""
import os
import sys

sys.path.insert(0, os.path.expanduser("~/.claude-pabs/skills/moodle-exam/scripts"))
import moodle_xml  # noqa: E402
from moodle_xml import *  # noqa: E402,F403

moodle_xml.IMAGE_DIR = os.path.dirname(os.path.abspath(__file__))

CAT = "$course$/Thema_20260101"


# ── Berechnete Lösungen (nur wenn nötig; Ergebnis wird unten als Variable verwendet) ──

def hosts(prefix):
    return 2 ** (32 - prefix) - 2


HOSTS_26 = hosts(26)


# ── Fragen ────────────────────────────────────────────────────────────────────

def q_thema():
    qs = []
    qs.append(category(CAT, "<p>Kurzbeschreibung der Kategorie</p>"))

    qs.append(multichoice(
        "TH-1: Einfachauswahl",
        "<p>Welches Transportprotokoll verwendet QUIC als Unterbau?</p>",
        [(100, "UDP"),
         (0, "TCP", "QUIC ersetzt TCP, läuft aber über UDP."),
         (0, "SCTP", "SCTP wird im Web praktisch nicht verwendet.")],
        points=1,
        feedback="<p>QUIC läuft über UDP, Port 443.</p>"))

    qs.append(multichoice(
        "TH-2: Mehrfachauswahl",
        "<p>Welche Aussagen sind richtig? (Mehrere Antworten möglich)</p>",
        [(frac_split(2), "Richtige Aussage A"),
         (frac_split(2), "Richtige Aussage B"),
         (-50, "Falsche Aussage C", "Warum C falsch ist"),
         (-50, "Falsche Aussage D", "Warum D falsch ist")],
        single=False,
        points=2,
        feedback="<p>Musterlösung / Erklärung</p>"))

    qs.append(numerical(
        "TH-3: Zahl berechnen",
        "<p>Wie viele Hosts sind in einem /26-Netz nutzbar?</p>",
        HOSTS_26,
        tol=0,
        points=1,
        feedback="<p>2<sup>6</sup> − 2 = 62</p>"))

    qs.append(truefalse(
        "TH-4: Richtig/Falsch",
        "<p>HTTP/3 läuft über QUIC.</p>",
        True,
        points=1,
        feedback="<p>Richtig, HTTP/3 verwendet QUIC als Transportprotokoll.</p>"))

    qs.append(shortanswer(
        "TH-5: Begriff",
        "<p>Wie heißt das Protokoll, das IP-Adressen in MAC-Adressen auflöst?</p>",
        [(100, "ARP"),
         (100, "Address Resolution Protocol")],
        points=1))

    qs.append(matching(
        "TH-6: Zuordnung",
        "<p>Ordne jeder HTTP-Version ihren Transport zu.</p>",
        [("HTTP/1.1", "TCP"),
         ("HTTP/2", "TCP + TLS"),
         ("HTTP/3", "QUIC über UDP")],
        distractors=["SCTP"],
        points=1.5))

    qs.append(cloze(
        "TH-7: Lückentext",
        f"<p>QUIC läuft über {cz_short('UDP')} auf Port {cz_num(443)} "
        f"und verschlüsselt mit {cz_mc(['TLS 1.2', 'TLS 1.3', 'IPsec'], 'TLS 1.3')}.</p>",
        feedback="<p>UDP, 443, TLS 1.3</p>"))

    qs.append(essay(
        "TH-8: Erklären",
        "<p>Erkläre, warum QUIC auf UDP statt auf TCP aufbaut.</p>",
        points=2,
        lines=6,
        graderinfo="<ul><li>1 P: TCP steckt im Kernel und in Middleboxes, Änderungen dauern Jahre</li>"
                   "<li>1 P: UDP kommt überall durch, QUIC läuft im User Space</li></ul>"))
    return qs


if __name__ == "__main__":
    os.chdir(moodle_xml.IMAGE_DIR)
    write_quiz("moodle_quiz.xml", q_thema(), title="Test <Klasse> — <Thema>")
