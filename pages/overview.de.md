# Patientenkohorten-Engine

Diese Lösung findet in klinischen Notizen die Patienten, auf die eine Frage zu ihren Arzneimitteln zutrifft, und zeigt die Worte in der Notiz, die das belegen.

## Was sie beantwortet

Welche Patienten nehmen ein Arzneimittel zusammen mit einem anderen, das mit ihm wechselwirkt? Das Beispiel ist Warfarin, ein Blutverdünner, zusammen mit einem entzündungshemmenden Schmerzmittel (einem NSAR wie Ibuprofen oder Naproxen). Sie wählen das Arzneimittel und die wechselwirkenden Arzneimittel. Die App zeigt dann, wie viele Patienten nach jedem Schritt übrig bleiben, wer zur Kohorte gehört und zu jedem Patienten die Notizen, die ihn dorthin bringen, mit den markierten Belegen im Text.

## Welche Daten sie liest

Sie liest klinische Notizen, jede mit Patient, Datum und Text. Die Arzneimittel und Befunde wurden vorher aus den Notizen herausgelesen; zu jedem ist bekannt, in welcher Notiz und an welcher Stelle es steht. Bei den Beispieldaten sind die Notizen erfunden: Es kommt kein echter Patient darin vor.

## Mit eigenen Daten

Die App liest drei Tabellen. Laden Sie sie im Datenkatalog aus einer Datei oder verwenden Sie eine Quelle, die Ihr Administrator angebunden hat, und wählen Sie sie dann auf der Seite der App unter **Daten**.

- **Notizen:** eine Zeile je Notiz, mit je einer Kennung der Notiz und des Patienten, dem Text der Notiz, Geschlecht und Geburtsdatum des Patienten und, falls vorhanden, dem Datum der Notiz. Sie kommen meist aus Ihrem Krankenhausinformationssystem: Entlassbriefe und Verlaufsnotizen.
- **Arzneimittel:** eine Zeile je Angabe zu einem Arzneimittel, das eine Notiz nennt (das Mittel wie geschrieben und dazu Dosis, Häufigkeit, Art der Einnahme oder Grund), mit der Notiz, aus der sie stammt, dem Datum und einem Arzneimittelcode.
- **Befunde:** eine Zeile je Symptom, Eingriff, Erkrankung oder Untersuchung, die eine Notiz nennt, mit der Notiz, aus der sie stammt, und dem Datum.

Arzneimittel und Befunde liest ein Schritt zur Textauswertung, den Ihre Organisation betreibt, aus den Notizen, oder sie stammen aus codierten Daten, die ihre Notiz nennen. Diese App liest sie nicht selbst aus Ihren Notizen. Fehlt eine Spalte oder lässt sich ein Wert nicht lesen, hält die App vor der Ausführung an und nennt die Spalte. Heißen Ihre Spalten anders oder steht ein Datum oder eine Zahl als Text darin, bitten Sie den Agenten, die App auf Ihren Tabellen auszuführen: Er schlägt vor, welche Spalte welche ist und wie sie geschrieben ist, und Sie bestätigen das, bevor etwas läuft.

## Grenzen

- Ein Treffer hängt von den Arzneimittelnamen in den Notizen ab und davon, wie sie erkannt wurden. Ein ungewöhnlich geschriebenes Arzneimittel kann übersehen werden, und ein Handelsname gilt nur dann als sein Wirkstoff, wenn er als dieser erkannt wurde.
- Das Beispiel ist klein, und seine Notizen sind sauberer als echte. Es zeigt, wie die Antwort aussieht, nicht wie viele Patienten ein echter Bestand enthält.
- Die Kohorte ist eine Liste von Patienten, die man sich ansieht, und eine Person liest die Notizen dahinter. Sie ist keine Diagnose.
- Die Ergebnisse dienen der Forschung und der Auswertung, nicht klinischen Entscheidungen.
