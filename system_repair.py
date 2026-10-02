"""
System Repair Assistant  v1.7
=============================
Created by Hans Tandt

One-click Windows maintenance suite with a GUI. Steps (each selectable):

    1. dism /online /cleanup-image /analyzecomponentstore
    2. dism /online /cleanup-image /startcomponentcleanup   (only if step 1 recommends it)
    3. DISM /online /cleanup-image /restorehealth
    4. sfc /scannow                                         (off by default — slow)
    5. chkdsk C: /scan                                      (off by default — slow; online, no reboot)
    6. Reset Windows Update components                      (off by default — opt-in repair)
    7. Fix the blank / slow search box                      (off by default — opt-in repair)
    8. ipconfig /flushdns
    9. Delete temp files (%TEMP% + Windows\\Temp)
   10. Remove leftover empty Windows folders                (tw-*.tmp + empty dirs in Windows\\Temp)
   11. Diagnostics: SetupDiag results + CBS.log summary     (read-only)

Live per-step and overall progress (spinner next to the running step, green
check when done), a summary of what was found / repaired (or "100% clean"),
a report file saved to the Desktop, and a reboot prompt.

Requirements : Windows 10/11, Python 3.9+ (tkinter included in standard install)
Run          : must be run as Administrator (the script self-elevates)
Build to EXE : double-click build.bat  (or:
               py -m PyInstaller --onefile --noconsole --uac-admin --icon wrench.ico system_repair.py)

Changelog
---------
1.7  A turning wrench animation next to the step list: idle (muted grey,
     still) until Start is pressed, spins in amber for the whole run, then
     parks at angle 0 in green (or amber if issues were found) when it
     finishes. Pure vector shape drawn on a Canvas and rotated by hand each
     frame (no PIL/image dependency, keeps the single-file build) — same
     technique as the existing per-step spinner, just a bigger, recognizable
     wrench instead of a plain arc. Shape redesigned mid-session against a
     real open-end-spanner reference photo: a procedurally generated "C"-ring
     open jaw + slim tapered handle + hang-hole, replacing an earlier
     unrecognizable blocky version.
1.6  Two fixes reported after real-world use:
     * The reboot prompt appeared after EVERY run, even when nothing that
       ran actually needed one. build_summary() now returns a separate
       needs_reboot flag (True only for a WU Reset that actually applied, or
       when a servicing reboot was already pending) instead of reusing the
       "issues found" flag. ask_reboot() branches on it: a real Yes/No
       "reboot now?" dialog only when needs_reboot is True; otherwise a
       plain informational dialog with no reboot question at all.
     * The search-box fix (v1.4) left SearchHost cold: killing it and
       waiting for Windows to lazily relaunch it on the next manual search
       meant that very first search showed placeholder grey icons for a few
       seconds (fine on the second open, once SearchHost was warm). New
       `_prewarm_search()` opens Search once itself (simulated Win+S) right
       after restarting the process, waits ~3s for icons/results to load,
       then closes it (simulated Esc) — so the FIRST time the user opens
       Search themselves, it's already warm. Best-effort and silent-safe:
       any failure is caught and logged, never affects the fix's own result.
1.5  Multi-language interface (English default; Nederlands / Français /
     Deutsch). Language picker in the header; an Info button opens a plain-
     language "what this app does" panel. Everything the user operates and
     reads to understand the app — header, step names, labels, buttons, all
     dialogs, the Info panel, the final result headline and reboot prompt —
     is translated and switches live. The detailed results log stays in
     English on purpose: it is interleaved with Windows' own DISM/SFC/CHKDSK
     output, which prints in the OS language and can't be translated by us,
     so a half-translated log would read worse. Language is locked during a
     run. (build_summary output stays English — it feeds the report and the
     clean/issues detection.)
1.4  New step: "Fix the blank / slow search box" (opt-in). Targets the
     Windows 11 symptom where the search pane shows a blank white box for
     15-20 s before results appear — root cause is the pane waiting on web
     content (Bing suggestions + Search Highlights) via Edge WebView2. The
     step turns that web content off with the documented policy values
     (DisableSearchBoxSuggestions, ConnectedSearchUseWeb, EnableDynamicContent
     InWSB, IsDynamicSearchBoxEnabled, BingSearchEnabled), records each
     previous value for undo, and restarts SearchHost — applies instantly,
     no reboot. (The old 2019 ResetWindowsSearchBox.ps1 does NOT fix this
     symptom; it only helps a permanently-dead search box.)
1.3  Four new steps, based on Microsoft's documented update-repair ladder:
     * WU Reset (opt-in): stops bits/wuauserv/cryptsvc, renames
       SoftwareDistribution (aggressive mode: also catroot2) to reversible
       .bak-<timestamp> backups, restarts the services. Skipped safely when
       a servicing reboot is pending. Ticking it asks standard vs aggressive.
     * Flush DNS (on): ipconfig /flushdns.
     * Temp-file cleanup (on): deletes contents of %TEMP% and Windows\\Temp,
       skipping locked files and this app's own PyInstaller unpack folder;
       reports files deleted / MB freed / items skipped.
     * Diagnostics (on, read-only): reads SetupDiag's auto-generated failed-
       upgrade results and scans the tail of CBS.log for "cannot repair"
       entries; findings land in the log, summary and report.
1.2  Per-step status indicator: turning circle next to the running step,
     green text + check mark when a step finishes. SFC and CHKDSK are now
     OFF by default; ticking them pops a "this takes much longer" notice.
     New step (on by default): remove leftover empty Windows folders —
     tw-*.tmp provisioning leftovers in System32\\config\\systemprofile\\
     AppData\\Local and empty subfolders of C:\\Windows\\Temp. Deletion is
     rmdir-only (a folder with any content in it cannot be removed), so the
     step is intrinsically safe.
1.1  Step checkboxes; component store cleanup step (conditional on analyze
     result); chkdsk C: /scan; report file on Desktop; percent parsing for
     chkdsk/SFC wording (percent / pour cent / procent).
1.0  Dark theme, wrench logo, fixed button-bar clipping, version/author footer.
"""

import ctypes
import fnmatch
import math
import os
import queue
import re
import stat
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

try:
    import winreg                      # Windows-only; guarded so the module
except ImportError:                    # still imports on Linux for testing
    winreg = None

APP_NAME    = "System Repair Assistant"
APP_VERSION = "1.22"
APP_AUTHOR  = "Hans Tandt"

# ------------------------------- theme -------------------------------------
BG      = "#1b1d23"   # window background
PANEL   = "#242730"   # panels / cards
PANEL2  = "#2a2e39"   # slightly lighter panel — used to set the wrench box apart
FIELD   = "#12141a"   # log background
FG      = "#e8e9ec"   # main text
MUTED   = "#9aa0ab"   # secondary text
ACCENT  = "#f0a020"   # amber (matches the wrench)
GOOD    = "#3ecf7a"
TROUGH  = "#31343f"
DISABLED = "#6d727d"  # greyed-out step text while running

# ----------------------------------------------------------------------------
# Translations (EN default, plus NL / FR / DE).
#
# Only the app's own interface is translated: header, step names, labels,
# buttons, every dialog and the Info panel. The detailed results log stays in
# English on purpose — it is interleaved with Windows' own DISM/SFC/CHKDSK
# output, which prints in the operating-system language and is outside our
# control, so a half-translated log would read worse, not better.
#
# tr(key, lang, **fmt) returns the string for `lang`, falling back to English,
# then to the key itself. Placeholders use str.format (e.g. {name}, {n}).
# ----------------------------------------------------------------------------

LANGUAGES = [("English", "en"), ("Nederlands", "nl"),
             ("Français", "fr"), ("Deutsch", "de")]

TR = {
    # -- header / chrome ----------------------------------------------------
    "header_title": {
        "en": "Windows System Repair", "nl": "Windows Systeemherstel",
        "fr": "Réparation du système Windows", "de": "Windows-Systemreparatur"},
    "ready": {
        "en": "Ready — choose your steps and press Start.",
        "nl": "Klaar — kies uw stappen en druk op Start.",
        "fr": "Prêt — choisissez vos étapes et appuyez sur Démarrer.",
        "de": "Bereit — wählen Sie Ihre Schritte und klicken Sie auf Start."},
    "lang_label": {"en": "Language", "nl": "Taal", "fr": "Langue", "de": "Sprache"},
    "steps_hdr": {
        "en": "STEPS TO RUN", "nl": "UIT TE VOEREN STAPPEN",
        "fr": "ÉTAPES À EXÉCUTER", "de": "AUSZUFÜHRENDE SCHRITTE"},
    "btn_select_all": {
        "en": "Select all", "nl": "Alles selecteren",
        "fr": "Tout sélectionner", "de": "Alle auswählen"},
    "btn_deselect_all": {
        "en": "Select none", "nl": "Alles deselecteren",
        "fr": "Tout désélectionner", "de": "Alle abwählen"},
    "btn_recommended": {
        "en": "Recommended defaults", "nl": "Aanbevolen standaard",
        "fr": "Valeurs recommandées", "de": "Empfohlene Standardwerte"},
    "current_hdr": {
        "en": "CURRENT STEP", "nl": "HUIDIGE STAP",
        "fr": "ÉTAPE ACTUELLE", "de": "AKTUELLER SCHRITT"},
    "overall_hdr": {"en": "OVERALL", "nl": "TOTAAL", "fr": "GLOBAL", "de": "GESAMT"},
    "btn_start": {
        "en": "▶  Start repair", "nl": "▶  Reparatie starten",
        "fr": "▶  Démarrer la réparation", "de": "▶  Reparatur starten"},
    "btn_again": {
        "en": "▶  Run again", "nl": "▶  Opnieuw uitvoeren",
        "fr": "▶  Relancer", "de": "▶  Erneut ausführen"},
    "btn_quit": {"en": "Quit", "nl": "Afsluiten", "fr": "Quitter", "de": "Beenden"},
    "btn_info": {"en": "ℹ  Info", "nl": "ℹ  Info",
                 "fr": "ℹ  Infos", "de": "ℹ  Info"},
    "btn_debloat": {"en": "🛡  Debloat", "nl": "🛡  Debloat",
                    "fr": "🛡  Anti-bloatware", "de": "🛡  Debloat"},
    "footer_by": {"en": "created by", "nl": "gemaakt door",
                  "fr": "créé par", "de": "erstellt von"},
    "status_step": {
        "en": "Step {n}/{total} — {name}", "nl": "Stap {n}/{total} — {name}",
        "fr": "Étape {n}/{total} — {name}", "de": "Schritt {n}/{total} — {name}"},
    "all_done": {
        "en": "All steps completed.", "nl": "Alle stappen voltooid.",
        "fr": "Toutes les étapes sont terminées.", "de": "Alle Schritte abgeschlossen."},
    "select_one": {
        "en": "Select at least one step to run.",
        "nl": "Selecteer minstens één stap om uit te voeren.",
        "fr": "Sélectionnez au moins une étape à exécuter.",
        "de": "Wählen Sie mindestens einen Schritt aus."},
    "report_saved": {
        "en": "Report saved to: {path}", "nl": "Rapport opgeslagen in: {path}",
        "fr": "Rapport enregistré dans : {path}", "de": "Bericht gespeichert unter: {path}"},
    "report_error": {
        "en": "Could not save report: {err}", "nl": "Kon rapport niet opslaan: {err}",
        "fr": "Impossible d'enregistrer le rapport : {err}",
        "de": "Bericht konnte nicht gespeichert werden: {err}"},
    "postponed": {
        "en": "Reboot postponed — remember to restart later.",
        "nl": "Herstart uitgesteld — vergeet niet later te herstarten.",
        "fr": "Redémarrage reporté — pensez à redémarrer plus tard.",
        "de": "Neustart verschoben — denken Sie daran, später neu zu starten."},
    # -- reboot dialog ------------------------------------------------------
    "reboot_title": {
        "en": "Repair finished", "nl": "Reparatie voltooid",
        "fr": "Réparation terminée", "de": "Reparatur abgeschlossen"},
    "result_clean": {
        "en": "The system is clean — no errors were found.",
        "nl": "Het systeem is schoon — er zijn geen fouten gevonden.",
        "fr": "Le système est sain — aucune erreur détectée.",
        "de": "Das System ist sauber — es wurden keine Fehler gefunden."},
    "result_issues": {
        "en": "Some issues were found and/or repaired.",
        "nl": "Er zijn problemen gevonden en/of hersteld.",
        "fr": "Des problèmes ont été trouvés et/ou réparés.",
        "de": "Es wurden Probleme gefunden und/oder behoben."},
    "reboot_report": {
        "en": "\n\nA report was saved to:\n{path}",
        "nl": "\n\nEr is een rapport opgeslagen in:\n{path}",
        "fr": "\n\nUn rapport a été enregistré dans :\n{path}",
        "de": "\n\nEin Bericht wurde gespeichert unter:\n{path}"},
    "reboot_q": {
        "en": "\n\nDo you want to reboot the PC NOW?\n(Choose 'No' to reboot later yourself.)",
        "nl": "\n\nWilt u de pc NU opnieuw opstarten?\n(Kies 'Nee' om later zelf te herstarten.)",
        "fr": "\n\nVoulez-vous redémarrer le PC MAINTENANT ?\n(Choisissez « Non » pour redémarrer vous-même plus tard.)",
        "de": "\n\nMöchten Sie den PC JETZT neu starten?\n(Wählen Sie „Nein“, um später selbst neu zu starten.)"},
    "no_reboot_needed": {
        "en": "\n\nNo reboot is needed for what you ran — everything is already applied.",
        "nl": "\n\nEr is geen herstart nodig voor wat u hebt uitgevoerd — alles is al toegepast.",
        "fr": "\n\nAucun redémarrage n'est nécessaire pour ce que vous avez exécuté — tout est déjà appliqué.",
        "de": "\n\nFür die ausgeführten Schritte ist kein Neustart nötig — alles wurde bereits angewendet."},
    # -- Open Report / Copy Summary buttons (next to Quit) -------------------
    "btn_open_report": {
        "en": "Open Report", "nl": "Rapport openen",
        "fr": "Ouvrir le rapport", "de": "Bericht öffnen"},
    "btn_copy_summary": {
        "en": "Copy Summary", "nl": "Samenvatting kopiëren",
        "fr": "Copier le résumé", "de": "Zusammenfassung kopieren"},
    "btn_copied_flash": {
        "en": "✓ Copied", "nl": "✓ Gekopieerd", "fr": "✓ Copié", "de": "✓ Kopiert"},
    "open_report_error": {
        "en": "Could not open the report: {err}",
        "nl": "Kon het rapport niet openen: {err}",
        "fr": "Impossible d'ouvrir le rapport : {err}",
        "de": "Bericht konnte nicht geöffnet werden: {err}"},
    "debloat_apply_error": {
        "en": "Could not change that setting: {err}",
        "nl": "Kon die instelling niet wijzigen: {err}",
        "fr": "Impossible de modifier ce réglage : {err}",
        "de": "Diese Einstellung konnte nicht geändert werden: {err}"},
    # -- slow-step warning --------------------------------------------------
    "slow_warn": {
        "en": ("Heads-up: \"{name}\" can take MUCH longer than the other steps.\n\n"
               "Its duration grows with the size (and speed) of the hard drive — "
               "from several minutes up to an hour or more on large or slow drives."),
        "nl": ("Let op: \"{name}\" kan VEEL langer duren dan de andere stappen.\n\n"
               "De duur hangt af van de grootte (en snelheid) van de harde schijf — "
               "van enkele minuten tot een uur of meer op grote of trage schijven."),
        "fr": ("Attention : « {name} » peut prendre BEAUCOUP plus de temps que les autres étapes.\n\n"
               "Sa durée dépend de la taille (et de la vitesse) du disque dur — "
               "de quelques minutes à une heure ou plus sur les disques grands ou lents."),
        "de": ("Hinweis: „{name}“ kann VIEL länger dauern als die anderen Schritte.\n\n"
               "Die Dauer hängt von der Größe (und Geschwindigkeit) der Festplatte ab — "
               "von einigen Minuten bis zu einer Stunde oder mehr bei großen oder langsamen Laufwerken.")},
    # -- Windows Update reset confirm (Yes/No/Cancel) -----------------------
    "wu_confirm": {
        "en": ("Reset the Windows Update components?\n\n"
               "This stops the update services, renames the Windows Update data folders "
               "(reversible — backups get a .bak-<timestamp> suffix) and restarts the "
               "services. Microsoft recommends it only when updates still fail after "
               "DISM + SFC. Reboot afterwards, then retry Windows Update.\n\n"
               "Also use AGGRESSIVE mode (renames catroot2 as well)?\n"
               "Microsoft advises aggressive only if a standard reset already failed once.\n\n"
               "Yes = aggressive reset      No = standard reset      Cancel = don't run this step"),
        "nl": ("De Windows Update-onderdelen resetten?\n\n"
               "Dit stopt de update-services, hernoemt de Windows Update-datamappen "
               "(omkeerbaar — back-ups krijgen een achtervoegsel .bak-<tijdstip>) en start de "
               "services opnieuw. Microsoft raadt dit alleen aan als updates blijven mislukken na "
               "DISM + SFC. Start daarna opnieuw op en probeer Windows Update opnieuw.\n\n"
               "Ook de AGRESSIEVE modus gebruiken (hernoemt ook catroot2)?\n"
               "Microsoft adviseert agressief alleen als een standaardreset al één keer is mislukt.\n\n"
               "Ja = agressieve reset      Nee = standaardreset      Annuleren = deze stap niet uitvoeren"),
        "fr": ("Réinitialiser les composants de Windows Update ?\n\n"
               "Cela arrête les services de mise à jour, renomme les dossiers de données de "
               "Windows Update (réversible — les sauvegardes reçoivent un suffixe .bak-<horodatage>) "
               "et redémarre les services. Microsoft ne le recommande que si les mises à jour "
               "échouent encore après DISM + SFC. Redémarrez ensuite, puis réessayez Windows Update.\n\n"
               "Utiliser aussi le mode AGRESSIF (renomme également catroot2) ?\n"
               "Microsoft ne conseille l'agressif que si une réinitialisation standard a déjà échoué.\n\n"
               "Oui = réinit. agressive      Non = réinit. standard      Annuler = ne pas exécuter cette étape"),
        "de": ("Die Windows Update-Komponenten zurücksetzen?\n\n"
               "Dies stoppt die Update-Dienste, benennt die Windows Update-Datenordner um "
               "(umkehrbar — Sicherungen erhalten das Suffix .bak-<Zeitstempel>) und startet die "
               "Dienste neu. Microsoft empfiehlt dies nur, wenn Updates nach DISM + SFC weiterhin "
               "fehlschlagen. Starten Sie danach neu und versuchen Sie Windows Update erneut.\n\n"
               "Auch den AGGRESSIVEN Modus verwenden (benennt auch catroot2 um)?\n"
               "Microsoft rät zu aggressiv nur, wenn ein Standard-Reset bereits einmal fehlgeschlagen ist.\n\n"
               "Ja = aggressiver Reset      Nein = Standard-Reset      Abbrechen = diesen Schritt nicht ausführen")},
    # -- search-fix confirm -------------------------------------------------
    "search_confirm": {
        "en": ("Fix the blank / slow search box.\n\n"
               "Two different things can make your search pane hang: (1) Windows waiting on "
               "web content (Bing suggestions + Search Highlights) to load, showing a blank "
               "white box for 15-20 seconds; and (2) cloud content search — Windows reaching "
               "out to OneDrive/SharePoint/Microsoft 365 (and your work account, if any) for "
               "extra results, which is especially slow for a while right after signing in, "
               "before your network/account connection is fully ready. This step turns BOTH "
               "off so the box opens instantly with your local results, then restarts both "
               "the Windows Search service and the search window (a UI-only restart wasn't "
               "always enough).\n\n"
               "Trade-off: Start-menu search will no longer show Bing/web results or cloud "
               "file results (most people prefer this). It's reversible — the previous "
               "settings are recorded in the report. Applies immediately — no reboot needed, "
               "though if it's still occasionally slow right after signing in, sign out and "
               "back in once to be sure.\n\n"
               "One more thing: right after applying this, the tool will briefly open and "
               "close the search box itself (about 3 seconds) to warm it up, so it's instant "
               "the very first time YOU open it. You may see it flash open — that's expected."),
        "nl": ("Het lege/trage zoekvak herstellen.\n\n"
               "Twee verschillende dingen kunnen ervoor zorgen dat uw zoekvenster blijft "
               "hangen: (1) Windows wacht op webinhoud (Bing-suggesties + Zoekhoogtepunten), "
               "waardoor het vak 15-20 seconden leeg en wit blijft; en (2) cloudinhoud "
               "zoeken — Windows benadert OneDrive/SharePoint/Microsoft 365 (en uw werkaccount, "
               "indien van toepassing) voor extra resultaten, wat vooral traag is kort na het "
               "aanmelden, voordat uw netwerk-/accountverbinding volledig gereed is. Deze stap "
               "schakelt BEIDE uit zodat het vak direct opent met uw lokale resultaten, en "
               "start vervolgens zowel de Windows Zoeken-service als het zoekvenster opnieuw "
               "op (alleen het venster herstarten bleek niet altijd genoeg).\n\n"
               "Nadeel: het startmenu toont geen Bing-/webresultaten of cloudbestandsresultaten "
               "meer (de meeste mensen verkiezen dit). Het is omkeerbaar — de vorige "
               "instellingen staan in het rapport. Werkt meteen — geen herstart nodig, maar "
               "als het kort na het aanmelden nog af en toe traag is, meld u dan één keer af "
               "en weer aan om zeker te zijn.\n\n"
               "Nog iets: meteen na het toepassen opent en sluit de tool zelf even kort het "
               "zoekvak (ongeveer 3 seconden) om het op te warmen, zodat het meteen goed werkt "
               "de allereerste keer dat U het opent. U kunt het kort zien opflitsen — dat is normaal."),
        "fr": ("Corriger la zone de recherche vide / lente.\n\n"
               "Deux choses différentes peuvent bloquer votre volet de recherche : (1) Windows "
               "attend le chargement de contenu web (suggestions Bing + Temps forts de la "
               "recherche), affichant une zone blanche vide pendant 15-20 secondes ; et (2) la "
               "recherche de contenu cloud — Windows contacte OneDrive/SharePoint/Microsoft 365 "
               "(et votre compte professionnel, le cas échéant) pour des résultats "
               "supplémentaires, ce qui est particulièrement lent pendant un moment juste après "
               "la connexion, avant que votre connexion réseau/compte ne soit pleinement prête. "
               "Cette étape désactive les DEUX afin que la zone s'ouvre instantanément avec vos "
               "résultats locaux, puis redémarre à la fois le service Recherche Windows et la "
               "fenêtre de recherche (redémarrer seulement la fenêtre ne suffisait pas toujours).\n\n"
               "Compromis : le menu Démarrer n'affichera plus les résultats Bing/web ni les "
               "résultats de fichiers cloud (la plupart des gens préfèrent cela). C'est "
               "réversible — les réglages précédents sont notés dans le rapport. S'applique "
               "immédiatement — sans redémarrage, mais si c'est encore parfois lent juste après "
               "la connexion, déconnectez-vous puis reconnectez-vous une fois pour être sûr.\n\n"
               "Autre détail : juste après l'application, l'outil ouvrira et refermera brièvement "
               "lui-même la zone de recherche (environ 3 secondes) pour la préchauffer, afin qu'elle "
               "soit instantanée la toute première fois que VOUS l'ouvrez. Vous pourriez la voir "
               "s'ouvrir un instant — c'est normal."),
        "de": ("Das leere / langsame Suchfeld beheben.\n\n"
               "Zwei unterschiedliche Ursachen können Ihr Suchfeld hängen lassen: (1) Windows "
               "wartet auf das Laden von Webinhalten (Bing-Vorschläge + Search Highlights), "
               "wodurch das Feld 15-20 Sekunden lang leer und weiß bleibt; und (2) "
               "Cloud-Inhaltssuche — Windows greift auf OneDrive/SharePoint/Microsoft 365 (und "
               "Ihr Arbeitskonto, falls vorhanden) für zusätzliche Ergebnisse zu, was besonders "
               "kurz nach der Anmeldung langsam ist, bevor Ihre Netzwerk-/Kontoverbindung "
               "vollständig bereit ist. Dieser Schritt schaltet BEIDES ab, sodass das Feld "
               "sofort mit Ihren lokalen Ergebnissen öffnet, und startet dann sowohl den "
               "Windows Search-Dienst als auch das Suchfenster neu (ein reiner "
               "Fenster-Neustart reichte nicht immer aus).\n\n"
               "Kompromiss: Die Startmenü-Suche zeigt keine Bing-/Web-Ergebnisse oder "
               "Cloud-Dateiergebnisse mehr (die meisten bevorzugen das). Es ist umkehrbar — die "
               "vorherigen Einstellungen stehen im Bericht. Wirkt sofort — kein Neustart nötig, "
               "aber falls es kurz nach der Anmeldung noch gelegentlich langsam ist, melden Sie "
               "sich einmal ab und wieder an, um sicherzugehen.\n\n"
               "Noch etwas: Direkt nach der Anwendung öffnet und schließt das Tool das Suchfeld "
               "kurz selbst (etwa 3 Sekunden), um es aufzuwärmen, damit es beim allerersten Mal, "
               "wenn SIE es öffnen, sofort funktioniert. Es kann kurz aufblitzen — das ist normal.")},
    # -- Defender quick-scan confirm -----------------------------------------
    "defender_confirm": {
        "en": ("Run a Windows Defender quick scan?\n\n"
               "This runs MpCmdRun.exe -Scan -ScanType 1, checking the locations malware "
               "commonly hides in (not a full disk scan). Usually takes a few minutes, "
               "longer on slower drives.\n\n"
               "If Windows Defender is disabled (for example, a third-party antivirus is "
               "active), this step is skipped automatically with a note in the log — it "
               "will not be reported as an error.\n\n"
               "This tool only runs the scan; if a threat is found, act on it through "
               "Windows Security as usual."),
        "nl": ("Een snelle Windows Defender-scan uitvoeren?\n\n"
               "Dit voert MpCmdRun.exe -Scan -ScanType 1 uit en controleert de plekken "
               "waar malware zich vaak verstopt (geen volledige schijfscan). Duurt "
               "meestal enkele minuten, langer op tragere schijven.\n\n"
               "Als Windows Defender is uitgeschakeld (bijvoorbeeld omdat een antivirus "
               "van een andere leverancier actief is), wordt deze stap automatisch "
               "overgeslagen met een opmerking in het logboek — dit wordt niet gemeld "
               "als fout.\n\n"
               "Deze tool voert alleen de scan uit; als er een bedreiging wordt "
               "gevonden, onderneemt u actie via Windows Beveiliging zoals gebruikelijk."),
        "fr": ("Exécuter une analyse rapide Windows Defender ?\n\n"
               "Cela exécute MpCmdRun.exe -Scan -ScanType 1, qui vérifie les emplacements "
               "où les logiciels malveillants se cachent habituellement (pas une analyse "
               "complète du disque). Prend généralement quelques minutes, plus longtemps "
               "sur des disques plus lents.\n\n"
               "Si Windows Defender est désactivé (par exemple parce qu'un autre "
               "antivirus est actif), cette étape est automatiquement ignorée avec une "
               "note dans le journal — cela ne sera pas signalé comme une erreur.\n\n"
               "Cet outil se contente de lancer l'analyse ; si une menace est détectée, "
               "agissez via Sécurité Windows comme d'habitude."),
        "de": ("Eine Windows Defender-Schnellsuche ausführen?\n\n"
               "Dies führt MpCmdRun.exe -Scan -ScanType 1 aus und prüft die Orte, an "
               "denen sich Schadsoftware häufig versteckt (kein vollständiger "
               "Laufwerksscan). Dauert meist einige Minuten, bei langsameren Laufwerken "
               "länger.\n\n"
               "Wenn Windows Defender deaktiviert ist (z. B. weil ein Antivirenprogramm "
               "eines Drittanbieters aktiv ist), wird dieser Schritt automatisch mit "
               "einem Hinweis im Protokoll übersprungen — dies wird nicht als Fehler "
               "gemeldet.\n\n"
               "Dieses Tool führt nur den Scan aus; wird eine Bedrohung gefunden, "
               "reagieren Sie wie gewohnt über Windows-Sicherheit.")},
    # -- Info panel ---------------------------------------------------------
    "info_title": {
        "en": "About this app", "nl": "Over deze app",
        "fr": "À propos de cette application", "de": "Über diese App"},
    "info_body": {
        "en": (
            "WHAT THIS APP DOES — in plain words\n\n"
            "Over time, Windows collects small errors and clutter, especially after updates "
            "that don't install correctly. Normally you would have to open a black command "
            "window and type several repair commands by hand. This app does all of that for "
            "you with one click, in the correct order.\n\n"
            "WHAT IT CAN DO\n"
            "• Check and repair Windows' core system files (DISM and SFC).\n"
            "• Check your hard disk for errors (CHKDSK).\n"
            "• Repair Windows Update when updates keep failing.\n"
            "• Fix the search box when it stays blank or is slow to open.\n"
            "• Run a Windows Defender quick scan.\n"
            "• Delete temporary files and empty leftover folders to free up space.\n"
            "• Clear the network (DNS) cache.\n"
            "• Read Windows' own logs and explain what went wrong.\n"
            "• Flag newly-appeared auto-starting background services/tasks (Startup Watch).\n\n"
            "BLOATWARE PREVENTION\n"
            "The 🛡 Debloat button (top right) opens a separate panel of Windows settings that "
            "ship ON by default and can lead to unwanted software being installed without "
            "asking — a device you plug in downloading a companion app, or Windows silently "
            "installing promoted Store apps. Each one is a reversible on/off switch you control "
            "yourself; nothing there runs automatically.\n\n"
            "IS IT SAFE?\n"
            "Yes. The app only uses actions Microsoft itself recommends. It never deletes your "
            "personal files. Where it changes a setting, the change is reversible and written "
            "to the report.\n\n"
            "HOW TO USE IT\n"
            "1. Choose which steps to run — hover any step for a short explanation, or use "
            "\"Select all\", \"Select none\", or \"Recommended defaults\" above the list.\n"
            "2. Press Start.\n"
            "3. Watch the progress — the header shows exactly which step is running and how "
            "far along it is.\n"
            "4. When it finishes you get a summary, a report saved to your Desktop, and "
            "\"Open Report\"/\"Copy Summary\" buttons appear next to Quit.\n"
            "5. If needed, the app offers to restart your PC.\n\n"
            "The steps switched off by default (SFC, CHKDSK, Windows Update reset, Search fix, "
            "Defender quick scan) are optional — switch them on only when you need them. SFC "
            "and CHKDSK can take much longer on large disks."),
        "nl": (
            "WAT DEZE APP DOET — in eenvoudige woorden\n\n"
            "Na verloop van tijd verzamelt Windows kleine fouten en rommel, vooral na updates "
            "die niet goed installeren. Normaal zou u een zwart opdrachtvenster moeten openen en "
            "verschillende reparatieopdrachten met de hand moeten typen. Deze app doet dat allemaal "
            "voor u met één klik, in de juiste volgorde.\n\n"
            "WAT ZE KAN DOEN\n"
            "• De kernsysteembestanden van Windows controleren en herstellen (DISM en SFC).\n"
            "• Uw harde schijf op fouten controleren (CHKDSK).\n"
            "• Windows Update herstellen wanneer updates blijven mislukken.\n"
            "• Het zoekvak herstellen wanneer het leeg blijft of traag opent.\n"
            "• Een snelle Windows Defender-scan uitvoeren.\n"
            "• Tijdelijke bestanden en lege restmappen verwijderen om ruimte vrij te maken.\n"
            "• De netwerkcache (DNS) wissen.\n"
            "• De logboeken van Windows lezen en uitleggen wat er misging.\n"
            "• Nieuw verschenen auto-startende services/taken melden (Opstartbewaking).\n\n"
            "BLOATWARE-PREVENTIE\n"
            "De knop 🛡 Debloat (rechtsboven) opent een apart paneel met Windows-instellingen "
            "die standaard AAN staan en kunnen leiden tot ongewenste software die wordt "
            "geïnstalleerd zonder het te vragen — een apparaat dat u aansluit downloadt een "
            "bijbehorende app, of Windows installeert stilletjes gepromote Store-apps. Elke "
            "instelling is een omkeerbare aan/uit-schakelaar die u zelf bedient; niets daar "
            "gebeurt automatisch.\n\n"
            "IS ZE VEILIG?\n"
            "Ja. De app gebruikt alleen acties die Microsoft zelf aanbeveelt. Ze verwijdert nooit uw "
            "persoonlijke bestanden. Waar ze een instelling wijzigt, is de wijziging omkeerbaar en "
            "wordt ze in het rapport genoteerd.\n\n"
            "HOE GEBRUIKT U ZE\n"
            "1. Kies welke stappen u wilt uitvoeren — houd de muis boven een stap voor een korte "
            "uitleg, of gebruik \"Alles selecteren\", \"Alles deselecteren\" of \"Aanbevolen "
            "standaard\" boven de lijst.\n"
            "2. Druk op Start.\n"
            "3. Volg de voortgang — de kop toont precies welke stap loopt en hoever die is.\n"
            "4. Zodra het klaar is, krijgt u een overzicht, een rapport op uw bureaublad, en "
            "verschijnen de knoppen \"Rapport openen\"/\"Samenvatting kopiëren\" naast Afsluiten.\n"
            "5. Indien nodig biedt de app aan om uw pc opnieuw op te starten.\n\n"
            "De stappen die standaard uitstaan (SFC, CHKDSK, Windows Update-reset, Zoekfix, "
            "Defender snelle scan) zijn optioneel — zet ze alleen aan als u ze nodig hebt. SFC "
            "en CHKDSK kunnen veel langer duren op grote schijven."),
        "fr": (
            "CE QUE FAIT CETTE APPLICATION — en mots simples\n\n"
            "Avec le temps, Windows accumule de petites erreurs et de l'encombrement, surtout après "
            "des mises à jour qui s'installent mal. Normalement, vous devriez ouvrir une fenêtre de "
            "commande noire et taper plusieurs commandes de réparation à la main. Cette application "
            "fait tout cela pour vous en un clic, dans le bon ordre.\n\n"
            "CE QU'ELLE PEUT FAIRE\n"
            "• Vérifier et réparer les fichiers système essentiels de Windows (DISM et SFC).\n"
            "• Vérifier les erreurs de votre disque dur (CHKDSK).\n"
            "• Réparer Windows Update lorsque les mises à jour échouent sans cesse.\n"
            "• Corriger la zone de recherche quand elle reste vide ou lente à ouvrir.\n"
            "• Lancer une analyse rapide Windows Defender.\n"
            "• Supprimer les fichiers temporaires et les dossiers vides pour libérer de l'espace.\n"
            "• Vider le cache réseau (DNS).\n"
            "• Lire les journaux de Windows et expliquer ce qui s'est mal passé.\n"
            "• Signaler les nouveaux services/tâches à démarrage automatique (Surveillance "
            "démarrage).\n\n"
            "PRÉVENTION DES BLOATWARES\n"
            "Le bouton 🛡 Debloat (en haut à droite) ouvre un panneau séparé de paramètres "
            "Windows activés par défaut qui peuvent entraîner l'installation de logiciels "
            "indésirables sans demander votre avis — un appareil branché qui télécharge une "
            "application associée, ou Windows qui installe silencieusement des applis "
            "promues du Store. Chaque paramètre est un interrupteur réversible que vous "
            "contrôlez vous-même ; rien ne s'y exécute automatiquement.\n\n"
            "EST-ELLE SÛRE ?\n"
            "Oui. L'application n'utilise que des actions recommandées par Microsoft lui-même. Elle "
            "ne supprime jamais vos fichiers personnels. Lorsqu'elle modifie un réglage, la "
            "modification est réversible et notée dans le rapport.\n\n"
            "COMMENT L'UTILISER\n"
            "1. Choisissez les étapes à exécuter — survolez une étape pour une courte explication, "
            "ou utilisez « Tout sélectionner », « Tout désélectionner » ou « Valeurs recommandées » "
            "au-dessus de la liste.\n"
            "2. Appuyez sur Démarrer.\n"
            "3. Suivez la progression — l'en-tête indique exactement quelle étape est en cours et "
            "son avancement.\n"
            "4. Une fois terminé, vous obtenez un résumé, un rapport enregistré sur votre Bureau, "
            "et les boutons « Ouvrir le rapport »/« Copier le résumé » apparaissent à côté de "
            "Quitter.\n"
            "5. Si nécessaire, l'application propose de redémarrer votre PC.\n\n"
            "Les étapes désactivées par défaut (SFC, CHKDSK, réinit. de Windows Update, réparation de "
            "la recherche, analyse rapide Defender) sont facultatives — activez-les seulement au "
            "besoin. SFC et CHKDSK peuvent prendre beaucoup plus de temps sur les grands disques."),
        "de": (
            "WAS DIESE APP TUT — in einfachen Worten\n\n"
            "Mit der Zeit sammelt Windows kleine Fehler und Ballast an, besonders nach Updates, die "
            "nicht richtig installiert werden. Normalerweise müssten Sie ein schwarzes Befehlsfenster "
            "öffnen und mehrere Reparaturbefehle von Hand eingeben. Diese App erledigt all das für "
            "Sie mit einem Klick, in der richtigen Reihenfolge.\n\n"
            "WAS SIE KANN\n"
            "• Die zentralen Systemdateien von Windows prüfen und reparieren (DISM und SFC).\n"
            "• Ihre Festplatte auf Fehler prüfen (CHKDSK).\n"
            "• Windows Update reparieren, wenn Updates immer wieder fehlschlagen.\n"
            "• Das Suchfeld beheben, wenn es leer bleibt oder langsam öffnet.\n"
            "• Eine Windows Defender-Schnellsuche ausführen.\n"
            "• Temporäre Dateien und leere Restordner löschen, um Platz freizugeben.\n"
            "• Den Netzwerk-Cache (DNS) leeren.\n"
            "• Die Windows-Protokolle lesen und erklären, was schiefgelaufen ist.\n"
            "• Neu aufgetauchte automatisch startende Dienste/Aufgaben melden (Start-Überwachung).\n\n"
            "BLOATWARE-PRÄVENTION\n"
            "Die Schaltfläche 🛡 Debloat (oben rechts) öffnet ein separates Panel mit "
            "Windows-Einstellungen, die standardmäßig AKTIVIERT sind und dazu führen können, "
            "dass unerwünschte Software ohne Nachfrage installiert wird — ein angeschlossenes "
            "Gerät lädt eine zugehörige App herunter, oder Windows installiert still beworbene "
            "Store-Apps. Jede Einstellung ist ein umkehrbarer Schalter, den Sie selbst "
            "steuern; nichts läuft dort automatisch ab.\n\n"
            "IST SIE SICHER?\n"
            "Ja. Die App verwendet nur Aktionen, die Microsoft selbst empfiehlt. Sie löscht niemals "
            "Ihre persönlichen Dateien. Wo sie eine Einstellung ändert, ist die Änderung umkehrbar "
            "und wird im Bericht festgehalten.\n\n"
            "SO VERWENDEN SIE SIE\n"
            "1. Wählen Sie die auszuführenden Schritte — fahren Sie mit der Maus über einen Schritt "
            "für eine kurze Erklärung, oder nutzen Sie „Alle auswählen“, „Alle abwählen“ oder "
            "„Empfohlene Standardwerte“ über der Liste.\n"
            "2. Klicken Sie auf Start.\n"
            "3. Verfolgen Sie den Fortschritt — die Kopfzeile zeigt genau, welcher Schritt läuft und "
            "wie weit er ist.\n"
            "4. Am Ende erhalten Sie eine Zusammenfassung, einen auf Ihrem Desktop gespeicherten "
            "Bericht, und die Schaltflächen „Bericht öffnen“/„Zusammenfassung kopieren“ erscheinen "
            "neben Beenden.\n"
            "5. Bei Bedarf bietet die App an, Ihren PC neu zu starten.\n\n"
            "Die standardmäßig ausgeschalteten Schritte (SFC, CHKDSK, Windows Update-Reset, "
            "Suchreparatur, Defender-Schnellsuche) sind optional — schalten Sie sie nur bei Bedarf "
            "ein. SFC und CHKDSK können auf großen Festplatten viel länger dauern.")},
    # -- Bloatware Prevention panel ------------------------------------------
    "debloat_title": {
        "en": "Bloatware Prevention", "nl": "Bloatware-preventie",
        "fr": "Prévention des bloatwares", "de": "Bloatware-Prävention"},
    "debloat_intro": {
        "en": ("These are Windows settings that ship ON by default and can lead to unwanted "
               "software being installed without asking — silently, or triggered just by "
               "plugging in a device. Toggling one off here applies immediately (no restart "
               "needed) and is fully reversible; toggle it back on any time.\n\n"
               "Items marked ✓ SAFE are well-documented Microsoft policies with no functional "
               "downside — you lose nothing except unwanted software. The rest are privacy, "
               "bandwidth, or ad/suggestion preferences, not safety issues — left for you to decide."),
        "nl": ("Dit zijn Windows-instellingen die standaard AAN staan en kunnen leiden tot "
               "ongewenste software die wordt geïnstalleerd zonder het te vragen — stilletjes, "
               "of gewoon doordat u een apparaat aansluit. Een instelling hier uitschakelen "
               "werkt meteen (geen herstart nodig) en is volledig omkeerbaar; zet het gerust "
               "later weer aan.\n\n"
               "Items met ✓ VEILIG zijn goed gedocumenteerde Microsoft-beleidsregels zonder "
               "functioneel nadeel — u verliest niets behalve ongewenste software. De rest zijn "
               "voorkeuren voor privacy, bandbreedte of advertenties/suggesties, geen "
               "veiligheidskwestie — aan u om te beslissen."),
        "fr": ("Ce sont des paramètres Windows activés par défaut qui peuvent entraîner "
               "l'installation de logiciels indésirables sans demander votre avis — "
               "silencieusement, ou simplement en branchant un appareil. Désactiver un élément "
               "ici s'applique immédiatement (aucun redémarrage requis) et est entièrement "
               "réversible ; réactivez-le à tout moment si besoin.\n\n"
               "Les éléments marqués ✓ SÛR sont des politiques Microsoft bien documentées, sans "
               "inconvénient fonctionnel — vous ne perdez rien à part des logiciels "
               "indésirables. Les autres sont des préférences de confidentialité, de bande "
               "passante ou de publicité/suggestions, pas des questions de sécurité — à vous "
               "de décider."),
        "de": ("Dies sind Windows-Einstellungen, die standardmäßig AKTIVIERT sind und dazu "
               "führen können, dass unerwünschte Software installiert wird, ohne zu fragen — "
               "im Stillen oder einfach durch das Anschließen eines Geräts. Das Ausschalten "
               "eines Punkts hier wirkt sofort (kein Neustart nötig) und ist vollständig "
               "umkehrbar; schalten Sie es jederzeit wieder ein.\n\n"
               "Mit ✓ SICHER markierte Punkte sind gut dokumentierte Microsoft-Richtlinien ohne "
               "funktionalen Nachteil — Sie verlieren nichts außer unerwünschter Software. Der "
               "Rest sind Datenschutz-, Bandbreiten- oder Werbe-/Vorschlagseinstellungen, keine "
               "Sicherheitsfrage — Ihre Entscheidung.")},
    "debloat_safe_badge": {
        "en": "✓ SAFE", "nl": "✓ VEILIG", "fr": "✓ SÛR", "de": "✓ SICHER"},
    "debloat_optional_badge": {
        "en": "Optional", "nl": "Optioneel", "fr": "Facultatif", "de": "Optional"},
    "debloat_status_blocked": {
        "en": "● Blocked", "nl": "● Geblokkeerd", "fr": "● Bloqué", "de": "● Blockiert"},
    "debloat_status_default": {
        "en": "○ Windows default", "nl": "○ Windows-standaard",
        "fr": "○ Par défaut (Windows)", "de": "○ Windows-Standard"},
    "btn_apply_safe": {
        "en": "Apply all SAFE settings", "nl": "Alle VEILIGE instellingen toepassen",
        "fr": "Appliquer tous les réglages SÛRS", "de": "Alle SICHEREN Einstellungen anwenden"},
    "btn_restore_defaults": {
        "en": "Restore all to Windows defaults", "nl": "Alles terugzetten naar Windows-standaard",
        "fr": "Tout restaurer aux valeurs par défaut", "de": "Alles auf Windows-Standard zurücksetzen"},
    "name_device_metadata": {
        "en": "Block auto-install of manufacturer apps for devices",
        "nl": "Automatisch installeren van fabrikant-apps blokkeren",
        "fr": "Bloquer l'installation auto. des applis fabricant",
        "de": "Automatische Installation von Hersteller-Apps blockieren"},
    "desc_device_metadata": {
        "en": ("When you plug in new hardware (a monitor, printer, etc.), Windows can silently "
               "download and install the manufacturer's companion app — this is exactly how "
               "some hardware makers have bundled ad-supported software onto people's PCs "
               "without them ever choosing to install anything. Turning this off only affects "
               "devices plugged in AFTER the change — basic driver installation itself still "
               "works normally."),
        "nl": ("Wanneer u nieuwe hardware aansluit (een monitor, printer, enz.), kan Windows "
               "stilletjes de bijbehorende app van de fabrikant downloaden en installeren — "
               "zo hebben sommige hardwarefabrikanten ad-supported software op pc's gezet "
               "zonder dat gebruikers ooit iets kozen te installeren. Dit uitschakelen heeft "
               "alleen effect op apparaten die NA de wijziging worden aangesloten — gewone "
               "stuurprogramma-installatie blijft normaal werken."),
        "fr": ("Lorsque vous branchez un nouveau matériel (un écran, une imprimante, etc.), "
               "Windows peut télécharger et installer silencieusement l'application du "
               "fabricant — c'est exactement ainsi que certains fabricants ont intégré des "
               "logiciels publicitaires sur les PC sans que personne ne choisisse jamais rien "
               "d'installer. Désactiver ceci n'affecte que les appareils branchés APRÈS le "
               "changement — l'installation normale des pilotes continue de fonctionner."),
        "de": ("Wenn Sie neue Hardware anschließen (Monitor, Drucker usw.), kann Windows still "
               "die zugehörige App des Herstellers herunterladen und installieren — genau so "
               "haben manche Hersteller werbefinanzierte Software auf PCs gebracht, ohne dass "
               "irgendjemand je etwas zu installieren wählte. Das Ausschalten betrifft nur "
               "Geräte, die NACH der Änderung angeschlossen werden — die normale "
               "Treiberinstallation funktioniert weiterhin.")},
    "name_consumer_features": {
        "en": "Block auto-install of suggested/promotional apps",
        "nl": "Automatisch installeren van voorgestelde/promotionele apps blokkeren",
        "fr": "Bloquer l'installation auto. des applis suggérées/promotionnelles",
        "de": "Automatische Installation vorgeschlagener/Werbe-Apps blockieren"},
    "desc_consumer_features": {
        "en": "Windows can automatically install Microsoft-promoted apps and show suggestions "
              "or ads, especially after updates or on a new sign-in. This is the official "
              "Microsoft policy that turns all of that off in one go.",
        "nl": "Windows kan automatisch door Microsoft gepromote apps installeren en "
              "suggesties/advertenties tonen, vooral na updates of bij een nieuwe aanmelding. "
              "Dit is het officiële Microsoft-beleid dat dit allemaal in één keer uitschakelt.",
        "fr": "Windows peut installer automatiquement des applications promues par Microsoft "
              "et afficher des suggestions ou publicités, surtout après des mises à jour ou "
              "lors d'une nouvelle connexion. C'est la politique officielle de Microsoft qui "
              "désactive tout cela en une fois.",
        "de": "Windows kann automatisch von Microsoft beworbene Apps installieren und "
              "Vorschläge oder Werbung anzeigen, besonders nach Updates oder bei einer neuen "
              "Anmeldung. Dies ist die offizielle Microsoft-Richtlinie, die das alles auf "
              "einmal abschaltet."},
    "name_silent_apps": {
        "en": "Block silent installation of bundled apps (Candy Crush, etc.)",
        "nl": "Stille installatie van gebundelde apps blokkeren (Candy Crush, enz.)",
        "fr": "Bloquer l'installation silencieuse d'applis groupées (Candy Crush, etc.)",
        "de": "Stille Installation gebündelter Apps blockieren (Candy Crush usw.)"},
    "desc_silent_apps": {
        "en": "A separate, specific setting Windows uses to silently install promoted apps "
              "like Candy Crush, Disney+, or Spotify onto your Start menu without asking. "
              "Turns that off specifically.",
        "nl": "Een aparte, specifieke instelling die Windows gebruikt om gepromote apps zoals "
              "Candy Crush, Disney+ of Spotify stilletjes op uw startmenu te zetten zonder het "
              "te vragen. Schakelt dat specifiek uit.",
        "fr": "Un réglage distinct et spécifique que Windows utilise pour installer "
              "silencieusement des applis promues comme Candy Crush, Disney+ ou Spotify sur "
              "votre menu Démarrer sans demander. Désactive spécifiquement cela.",
        "de": "Eine separate, spezifische Einstellung, mit der Windows beworbene Apps wie "
              "Candy Crush, Disney+ oder Spotify still auf Ihr Startmenü setzt, ohne zu "
              "fragen. Schaltet genau das ab."},
    "name_tips_suggestions": {
        "en": "Turn off tips & suggestions notifications",
        "nl": "Meldingen met tips en suggesties uitschakelen",
        "fr": "Désactiver les notifications d'astuces et suggestions",
        "de": "Tipps- und Vorschlags-Benachrichtigungen deaktivieren"},
    "desc_tips_suggestions": {
        "en": "Windows occasionally shows popup notifications with \"tips\" that are often "
              "just app suggestions or promotions. Not a software install by itself — a "
              "personal preference, not a safety issue, which is why it isn't pre-checked.",
        "nl": "Windows toont af en toe pop-upmeldingen met \"tips\" die vaak gewoon "
              "app-suggesties of promoties zijn. Op zich geen software-installatie — een "
              "persoonlijke voorkeur, geen veiligheidskwestie, daarom niet vooraf aangevinkt.",
        "fr": "Windows affiche parfois des notifications avec des « astuces » qui sont souvent "
              "de simples suggestions d'applis ou promotions. Ce n'est pas en soi une "
              "installation de logiciel — une préférence personnelle, pas une question de "
              "sécurité, d'où l'absence de coche par défaut.",
        "de": "Windows zeigt gelegentlich Pop-up-Benachrichtigungen mit „Tipps“, die oft "
              "einfach App-Vorschläge oder Werbung sind. An sich keine Software-Installation — "
              "eine persönliche Vorliebe, keine Sicherheitsfrage, daher nicht vorab angehakt."},
    "name_start_suggestions": {
        "en": "Turn off Start menu suggestions pane",
        "nl": "Suggestiepaneel in het startmenu uitschakelen",
        "fr": "Désactiver le volet de suggestions du menu Démarrer",
        "de": "Vorschlagsbereich im Startmenü deaktivieren"},
    "desc_start_suggestions": {
        "en": "Shows \"recommended\"/suggested content in the Start menu, sometimes including "
              "promotional app tiles. Cosmetic personal preference, not a safety issue, which "
              "is why it isn't pre-checked.",
        "nl": "Toont \"aanbevolen\"/voorgestelde inhoud in het startmenu, soms met "
              "promotionele app-tegels. Cosmetische persoonlijke voorkeur, geen "
              "veiligheidskwestie, daarom niet vooraf aangevinkt.",
        "fr": "Affiche du contenu « recommandé »/suggéré dans le menu Démarrer, parfois avec "
              "des tuiles d'applis promotionnelles. Préférence esthétique personnelle, pas une "
              "question de sécurité, d'où l'absence de coche par défaut.",
        "de": "Zeigt „empfohlene“/vorgeschlagene Inhalte im Startmenü, manchmal mit "
              "Werbe-App-Kacheln. Kosmetische persönliche Vorliebe, keine Sicherheitsfrage, "
              "daher nicht vorab angehakt."},
    "name_delivery_optimization": {
        "en": "Turn off sharing Windows Update downloads with other PCs",
        "nl": "Delen van Windows Update-downloads met andere pc's uitschakelen",
        "fr": "Désactiver le partage des téléchargements Windows Update avec d'autres PC",
        "de": "Freigabe von Windows Update-Downloads mit anderen PCs deaktivieren"},
    "desc_delivery_optimization": {
        "en": "Windows can turn your PC into a source for OTHER computers downloading updates — "
              "possibly over the internet, not just your own network — using your upload "
              "bandwidth without asking. Same toggle as Settings > Windows Update > Delivery "
              "Optimization > \"Allow downloads from other PCs\". Trade-off: your own updates "
              "may download very slightly slower since they no longer pull from nearby peers.",
        "nl": "Windows kan van uw pc een bron maken waarvan ANDERE computers updates downloaden "
              "— mogelijk via internet, niet alleen uw eigen netwerk — en gebruikt daarvoor uw "
              "uploadbandbreedte zonder het te vragen. Dezelfde schakelaar als Instellingen > "
              "Windows Update > Levering optimaliseren > \"Downloads van andere pc's toestaan\". "
              "Nadeel: uw eigen updates downloaden mogelijk iets trager omdat ze niet meer van "
              "nabije peers komen.",
        "fr": "Windows peut transformer votre PC en source pour que D'AUTRES ordinateurs "
              "téléchargent des mises à jour — potentiellement via internet, pas seulement "
              "votre réseau — en utilisant votre bande passante montante sans le demander. "
              "Même interrupteur que Paramètres > Windows Update > Optimisation de la "
              "distribution > « Autoriser les téléchargements à partir d'autres PC ». "
              "Compromis : vos propres mises à jour peuvent se télécharger très légèrement "
              "plus lentement puisqu'elles ne proviennent plus de PC voisins.",
        "de": "Windows kann Ihren PC zu einer Quelle machen, von der ANDERE Computer Updates "
              "herunterladen — möglicherweise über das Internet, nicht nur Ihr eigenes Netzwerk "
              "— und dabei Ihre Upload-Bandbreite ungefragt nutzen. Derselbe Schalter wie "
              "Einstellungen > Windows Update > Übermittlungsoptimierung > „Downloads von "
              "anderen PCs zulassen“. Kompromiss: Ihre eigenen Updates werden eventuell minimal "
              "langsamer heruntergeladen, da sie nicht mehr von PCs in der Nähe stammen."},
    "name_diagtrack_telemetry": {
        "en": "Reduce Windows diagnostic data to the required minimum",
        "nl": "Windows-diagnosegegevens beperken tot het vereiste minimum",
        "fr": "Réduire les données de diagnostic Windows au minimum requis",
        "de": "Windows-Diagnosedaten auf das erforderliche Minimum reduzieren"},
    "desc_diagtrack_telemetry": {
        "en": "Sets Windows' diagnostic data collection to the minimum Microsoft allows "
              "(\"Required\" data only — basic security/device health) instead of the default "
              "\"Optional\" level, which also includes usage and app-interaction data. This is "
              "the same Group Policy control (\"Allow Telemetry\") IT departments use — unlike "
              "just flipping the Settings switch, this locks the choice so Windows can't "
              "quietly turn it back up later. Doesn't affect Windows Update, security features, "
              "or troubleshooting.",
        "nl": "Zet Windows' verzameling van diagnosegegevens op het minimum dat Microsoft "
              "toestaat (\"Vereiste\" gegevens — alleen basisbeveiliging/apparaatstatus) in "
              "plaats van het standaard \"Optionele\" niveau, dat ook gebruiks- en "
              "appinteractiegegevens omvat. Dit is dezelfde groepsbeleidsinstelling "
              "(\"AllowTelemetry\") die IT-afdelingen gebruiken — in tegenstelling tot gewoon de "
              "schakelaar in Instellingen omzetten, wordt deze keuze vergrendeld zodat Windows "
              "hem niet later stiekem weer hoger kan zetten. Heeft geen invloed op Windows "
              "Update, beveiligingsfuncties of probleemoplossing.",
        "fr": "Règle la collecte de données de diagnostic de Windows au minimum autorisé par "
              "Microsoft (données « Requises » uniquement — sécurité de base/état de "
              "l'appareil) au lieu du niveau « Facultatif » par défaut, qui inclut aussi les "
              "données d'utilisation et d'interaction avec les applis. C'est le même contrôle "
              "de stratégie de groupe (« AllowTelemetry ») utilisé par les services "
              "informatiques — contrairement à simplement basculer l'interrupteur dans les "
              "Paramètres, ceci verrouille le choix pour que Windows ne puisse pas le "
              "réaugmenter discrètement. N'affecte ni Windows Update, ni les fonctions de "
              "sécurité, ni le dépannage.",
        "de": "Stellt die Diagnosedatenerfassung von Windows auf das von Microsoft erlaubte "
              "Minimum ein (\"Erforderliche\" Daten — nur grundlegende Sicherheit/"
              "Gerätezustand) statt der Standardstufe \"Optional\", die auch Nutzungs- und "
              "App-Interaktionsdaten umfasst. Dies ist dieselbe Gruppenrichtlinie "
              "(\"AllowTelemetry\"), die IT-Abteilungen verwenden — anders als das bloße "
              "Umlegen des Schalters in den Einstellungen wird diese Wahl gesperrt, sodass "
              "Windows sie später nicht heimlich wieder hochsetzen kann. Betrifft weder "
              "Windows Update noch Sicherheitsfunktionen oder Problembehandlung."},
    # -- step names (keyed by step id) -------------------------------------
    "name_analyze": {
        "en": "DISM — Analyze component store",
        "nl": "DISM — Onderdelenarchief analyseren",
        "fr": "DISM — Analyser le magasin de composants",
        "de": "DISM — Komponentenspeicher analysieren"},
    "name_cleanup": {
        "en": "DISM — Component store cleanup (auto: only if recommended)",
        "nl": "DISM — Onderdelenarchief opschonen (auto: alleen indien aanbevolen)",
        "fr": "DISM — Nettoyage du magasin de composants (auto : seulement si recommandé)",
        "de": "DISM — Komponentenspeicher bereinigen (auto: nur wenn empfohlen)"},
    "name_restore": {
        "en": "DISM — Restore health", "nl": "DISM — Systeemkopie herstellen",
        "fr": "DISM — Restaurer l'intégrité", "de": "DISM — Zustand wiederherstellen"},
    "name_sfc": {
        "en": "SFC — System file check", "nl": "SFC — Systeembestandcontrole",
        "fr": "SFC — Vérification des fichiers système", "de": "SFC — Systemdateiprüfung"},
    "name_chkdsk": {
        "en": "CHKDSK — Online disk scan (C:)", "nl": "CHKDSK — Online schijfscan (C:)",
        "fr": "CHKDSK — Analyse du disque en ligne (C:)",
        "de": "CHKDSK — Online-Datenträgerprüfung (C:)"},
    "name_wureset": {
        "en": "WU Reset — Reset Windows Update components (fixes update errors)",
        "nl": "WU-reset — Windows Update-onderdelen resetten (lost updatefouten op)",
        "fr": "Réinit. WU — Réinitialiser les composants de Windows Update (corrige les erreurs de mise à jour)",
        "de": "WU-Reset — Windows Update-Komponenten zurücksetzen (behebt Updatefehler)"},
    "name_search": {
        "en": "Search Fix — Repair the blank / slow search box (no reboot)",
        "nl": "Zoekfix — Het lege/trage zoekvak herstellen (geen herstart)",
        "fr": "Réparer la recherche — Corriger la zone de recherche vide/lente (sans redémarrage)",
        "de": "Suche reparieren — Leeres/langsames Suchfeld beheben (kein Neustart)"},
    "name_flushdns": {
        "en": "Network — Flush DNS resolver cache", "nl": "Netwerk — DNS-cache wissen",
        "fr": "Réseau — Vider le cache DNS", "de": "Netzwerk — DNS-Cache leeren"},
    "name_tempfiles": {
        "en": "Cleanup — Delete temp files (%TEMP% + Windows\\Temp)",
        "nl": "Opschonen — Tijdelijke bestanden verwijderen (%TEMP% + Windows\\Temp)",
        "fr": "Nettoyage — Supprimer les fichiers temporaires (%TEMP% + Windows\\Temp)",
        "de": "Bereinigen — Temporäre Dateien löschen (%TEMP% + Windows\\Temp)"},
    "name_emptydirs": {
        "en": "Cleanup — Remove leftover empty Windows folders",
        "nl": "Opschonen — Lege restmappen van Windows verwijderen",
        "fr": "Nettoyage — Supprimer les dossiers vides résiduels de Windows",
        "de": "Bereinigen — Übrig gebliebene leere Windows-Ordner entfernen"},
    "name_defender": {
        "en": "Defender — Quick Scan", "nl": "Defender — Snelle scan",
        "fr": "Defender — Analyse rapide", "de": "Defender — Schnellsuche"},
    "name_startup_watch": {
        "en": "Startup Watch — Detect new auto-starting items (read-only)",
        "nl": "Opstartbewaking — Nieuwe auto-startitems detecteren (alleen-lezen)",
        "fr": "Surveillance démarrage — Détecter les nouveaux éléments auto (lecture seule)",
        "de": "Start-Überwachung — Neue Autostart-Elemente erkennen (schreibgeschützt)"},
    "name_diag": {
        "en": "Diagnostics — SetupDiag + CBS.log summary (read-only)",
        "nl": "Diagnose — SetupDiag + CBS.log-overzicht (alleen-lezen)",
        "fr": "Diagnostic — Résumé SetupDiag + CBS.log (lecture seule)",
        "de": "Diagnose — SetupDiag + CBS.log-Zusammenfassung (schreibgeschützt)"},
    # -- step hover tooltips (keyed by step id) -----------------------------
    "tip_analyze": {
        "en": "Read-only scan of the component store for corruption. "
              "Fast (usually under a minute).",
        "nl": "Alleen-lezen scan van de componentopslag op beschadiging. "
              "Snel (meestal minder dan een minuut).",
        "fr": "Analyse en lecture seule du magasin de composants à la recherche de "
              "corruption. Rapide (généralement moins d'une minute).",
        "de": "Schreibgeschützter Scan des Komponentenspeichers auf Beschädigungen. "
              "Schnell (meist unter einer Minute)."},
    "tip_cleanup": {
        "en": "Removes superseded update files from the component store. Only runs "
              "if the Analyze step recommends it. A few minutes.",
        "nl": "Verwijdert overbodige updatebestanden uit de componentopslag. Wordt "
              "alleen uitgevoerd als de analysestap dit aanbeveelt. Enkele minuten.",
        "fr": "Supprime les fichiers de mise à jour obsolètes du magasin de composants. "
              "Ne s'exécute que si l'étape Analyser le recommande. Quelques minutes.",
        "de": "Entfernt überholte Updatedateien aus dem Komponentenspeicher. Läuft nur, "
              "wenn der Analyse-Schritt dies empfiehlt. Einige Minuten."},
    "tip_restore": {
        "en": "Repairs the component store via Windows Update. Can take 10-30 "
              "minutes; often stalls around 62% — that's normal.",
        "nl": "Herstelt de componentopslag via Windows Update. Kan 10-30 minuten "
              "duren; blijft vaak rond 62% hangen — dat is normaal.",
        "fr": "Répare le magasin de composants via Windows Update. Peut prendre 10 à "
              "30 minutes ; se bloque souvent autour de 62 % — c'est normal.",
        "de": "Repariert den Komponentenspeicher über Windows Update. Kann 10-30 "
              "Minuten dauern; bleibt oft bei 62 % stehen — das ist normal."},
    "tip_sfc": {
        "en": "Scans and repairs protected system files. Thorough but SLOW — can "
              "take 15-30+ minutes. Off by default for that reason.",
        "nl": "Scant en herstelt beveiligde systeembestanden. Grondig maar TRAAG — "
              "kan 15-30+ minuten duren. Daarom standaard uitgeschakeld.",
        "fr": "Analyse et répare les fichiers système protégés. Approfondi mais "
              "LENT — peut prendre 15 à 30 minutes ou plus. Désactivé par défaut "
              "pour cette raison.",
        "de": "Scannt und repariert geschützte Systemdateien. Gründlich, aber "
              "LANGSAM — kann 15-30+ Minuten dauern. Deshalb standardmäßig "
              "deaktiviert."},
    "tip_chkdsk": {
        "en": "Scans drive C: for filesystem errors without locking it or "
              "requiring a reboot. Can be slow on large/older drives — off by "
              "default.",
        "nl": "Scant schijf C: op bestandssysteemfouten zonder deze te vergrendelen "
              "of een herstart te vereisen. Kan traag zijn op grote/oudere schijven "
              "— standaard uitgeschakeld.",
        "fr": "Analyse le lecteur C: à la recherche d'erreurs de système de fichiers "
              "sans le verrouiller ni nécessiter de redémarrage. Peut être lent sur "
              "les disques volumineux/anciens — désactivé par défaut.",
        "de": "Scannt Laufwerk C: auf Dateisystemfehler, ohne es zu sperren oder "
              "einen Neustart zu erfordern. Kann bei großen/älteren Laufwerken "
              "langsam sein — standardmäßig deaktiviert."},
    "tip_wureset": {
        "en": "Last-resort fix for failed Windows Updates. Stops the update "
              "services, renames their data folders (a reversible backup), then "
              "restarts them. Ticking this asks Standard vs. Aggressive — use "
              "Aggressive only if Standard already failed. A reboot is "
              "recommended afterward.",
        "nl": "Laatste redmiddel voor mislukte Windows-updates. Stopt de "
              "updateservices, hernoemt hun datamappen (een omkeerbare back-up), "
              "en herstart ze daarna. Aanvinken vraagt Standaard vs. Agressief — "
              "gebruik Agressief alleen als Standaard al mislukt is. Nadien wordt "
              "een herstart aanbevolen.",
        "fr": "Solution de dernier recours pour les échecs de Windows Update. "
              "Arrête les services de mise à jour, renomme leurs dossiers de "
              "données (sauvegarde réversible), puis les redémarre. Cocher cette "
              "case demande Standard ou Agressif — n'utilisez Agressif que si "
              "Standard a déjà échoué. Un redémarrage est recommandé ensuite.",
        "de": "Letzter Ausweg bei fehlgeschlagenen Windows-Updates. Stoppt die "
              "Updatedienste, benennt deren Datenordner um (reversibles Backup) "
              "und startet sie dann neu. Beim Aktivieren wird Standard oder "
              "Aggressiv abgefragt — verwenden Sie Aggressiv nur, wenn Standard "
              "bereits fehlgeschlagen ist. Danach wird ein Neustart empfohlen."},
    "tip_search": {
        "en": "Fixes a blank/slow Start search box caused by web-content loading "
              "AND by cloud content search (OneDrive/SharePoint/work account) — the "
              "latter is the main cause of search being slow for a while right "
              "after signing in. Turns both off — Start search then shows local "
              "results only. Reversible, applies immediately, no reboot.",
        "nl": "Lost een leeg/traag zoekvak in Start op, veroorzaakt door zowel "
              "ladende webinhoud ALS cloudinhoud zoeken (OneDrive/SharePoint/"
              "werkaccount) — dat laatste is de hoofdoorzaak als zoeken kort na "
              "het aanmelden traag is. Schakelt beide uit — het zoekvak toont dan "
              "alleen lokale resultaten. Omkeerbaar, direct van toepassing, geen "
              "herstart nodig.",
        "fr": "Corrige une zone de recherche Démarrer vide/lente, causée à la fois "
              "par du contenu web ET par la recherche de contenu cloud (OneDrive/"
              "SharePoint/compte professionnel) — cette dernière étant la "
              "principale cause de lenteur juste après la connexion. Désactive "
              "les deux — la recherche n'affiche alors que les résultats locaux. "
              "Réversible, s'applique immédiatement, sans redémarrage.",
        "de": "Behebt ein leeres/langsames Suchfeld im Startmenü, verursacht sowohl "
              "durch ladende Webinhalte ALS AUCH durch Cloud-Inhaltssuche (OneDrive/"
              "SharePoint/Arbeitskonto) — Letzteres ist die Hauptursache, wenn die "
              "Suche kurz nach der Anmeldung langsam ist. Deaktiviert beides — die "
              "Suche zeigt dann nur lokale Ergebnisse. Reversibel, wirkt sofort, "
              "kein Neustart nötig."},
    "tip_flushdns": {
        "en": "Clears the DNS resolver cache. Instant and harmless.",
        "nl": "Wist de DNS-resolvercache. Onmiddellijk en onschadelijk.",
        "fr": "Vide le cache du résolveur DNS. Instantané et sans risque.",
        "de": "Leert den DNS-Auflösungs-Cache. Sofort und unbedenklich."},
    "tip_tempfiles": {
        "en": "Deletes files in %TEMP% and C:\\Windows\\Temp to free up space. "
              "Locked/in-use files are skipped. Usually quick.",
        "nl": "Verwijdert bestanden in %TEMP% en C:\\Windows\\Temp om ruimte vrij "
              "te maken. Vergrendelde/in gebruik zijnde bestanden worden "
              "overgeslagen. Meestal snel.",
        "fr": "Supprime les fichiers dans %TEMP% et C:\\Windows\\Temp pour libérer "
              "de l'espace. Les fichiers verrouillés/en cours d'utilisation sont "
              "ignorés. Généralement rapide.",
        "de": "Löscht Dateien in %TEMP% und C:\\Windows\\Temp, um Speicherplatz "
              "freizugeben. Gesperrte/verwendete Dateien werden übersprungen. "
              "Meist schnell."},
    "tip_emptydirs": {
        "en": "Removes known-safe leftover empty folders only — never touches "
              "files or non-empty folders. Fast.",
        "nl": "Verwijdert alleen bekend-veilige lege restmappen — raakt nooit "
              "bestanden of niet-lege mappen aan. Snel.",
        "fr": "Supprime uniquement les dossiers vides résiduels reconnus comme "
              "sûrs — ne touche jamais aux fichiers ni aux dossiers non vides. "
              "Rapide.",
        "de": "Entfernt nur bekannt sichere, übrig gebliebene leere Ordner — rührt "
              "nie Dateien oder nicht-leere Ordner an. Schnell."},
    "tip_defender": {
        "en": "Runs a Windows Defender quick scan (MpCmdRun.exe -Scan -ScanType 1) "
              "— checks common malware locations, not the whole disk. Usually a "
              "few minutes. Skipped gracefully if Defender is disabled or not "
              "installed.",
        "nl": "Voert een snelle Windows Defender-scan uit (MpCmdRun.exe -Scan "
              "-ScanType 1) — controleert veelvoorkomende malwarelocaties, niet de "
              "hele schijf. Meestal enkele minuten. Wordt netjes overgeslagen als "
              "Defender is uitgeschakeld of niet geïnstalleerd.",
        "fr": "Exécute une analyse rapide Windows Defender (MpCmdRun.exe -Scan "
              "-ScanType 1) — vérifie les emplacements courants des logiciels "
              "malveillants, pas tout le disque. Généralement quelques minutes. "
              "Ignoré proprement si Defender est désactivé ou non installé.",
        "de": "Führt eine Windows Defender-Schnellsuche aus (MpCmdRun.exe -Scan "
              "-ScanType 1) — prüft gängige Malware-Speicherorte, nicht die ganze "
              "Festplatte. Meist einige Minuten. Wird sauber übersprungen, wenn "
              "Defender deaktiviert oder nicht installiert ist."},
    "tip_startup_watch": {
        "en": "Scans auto-starting Windows Services and Scheduled Tasks — the two "
              "categories Windows' own startup-app notifications don't cover — and "
              "flags anything NEW since the last check. First run just records a "
              "baseline (nothing flagged yet). Read-only; usually 5-15 seconds, "
              "longer with many scheduled tasks.",
        "nl": "Scant auto-startende Windows-services en geplande taken — de twee "
              "categorieën die Windows' eigen opstart-app-meldingen niet dekken — en "
              "meldt alles wat NIEUW is sinds de vorige controle. Eerste keer wordt "
              "alleen een basislijn vastgelegd (nog niets gemeld). Alleen-lezen; "
              "meestal 5-15 seconden, langer bij veel geplande taken.",
        "fr": "Analyse les services Windows et tâches planifiées à démarrage "
              "automatique — les deux catégories que les notifications d'applis au "
              "démarrage de Windows ne couvrent pas — et signale tout ce qui est "
              "NOUVEAU depuis la dernière vérification. La première exécution ne "
              "fait qu'enregistrer une référence (rien n'est encore signalé). "
              "Lecture seule ; généralement 5 à 15 secondes, plus long avec "
              "beaucoup de tâches planifiées.",
        "de": "Scannt automatisch startende Windows-Dienste und geplante Aufgaben — "
              "die beiden Kategorien, die Windows' eigene Start-App-Benachrichtigungen "
              "nicht abdecken — und meldet alles NEUE seit der letzten Prüfung. Beim "
              "ersten Lauf wird nur eine Basislinie erfasst (noch nichts gemeldet). "
              "Schreibgeschützt; meist 5-15 Sekunden, länger bei vielen geplanten "
              "Aufgaben."},
    "tip_diag": {
        "en": "Read-only summary of SetupDiag results and recent CBS.log entries, "
              "if present. Makes no changes. Fast.",
        "nl": "Alleen-lezen samenvatting van SetupDiag-resultaten en recente "
              "CBS.log-vermeldingen, indien aanwezig. Brengt geen wijzigingen aan. "
              "Snel.",
        "fr": "Résumé en lecture seule des résultats SetupDiag et des entrées "
              "récentes de CBS.log, le cas échéant. N'apporte aucune "
              "modification. Rapide.",
        "de": "Schreibgeschützte Zusammenfassung der SetupDiag-Ergebnisse und "
              "aktueller CBS.log-Einträge, falls vorhanden. Nimmt keine "
              "Änderungen vor. Schnell."},
}


def tr(key, lang="en", **fmt):
    entry = TR.get(key, {})
    s = entry.get(lang) or entry.get("en") or key
    return s.format(**fmt) if fmt else s


# 32x32 wrench window icon (PNG, base64) — keeps the app a single file.
ICON_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAAEoklEQVR4nLVWTWhcVRT+zr0vM3mJ"
    "yUwqVLElM2kLxYog4r4p2k03uslg1UrqRgqVWozQriaDiy5sCwqCbpJpTVs7hVJxUfxBE9SV4kaK"
    "qC1miriwNjOTSef33fu5ePOmmSGT2Jl4NvfBO/d83z3nnu8ewf9kJAQAIIAA7OTnbDpwBhoARGA2"
    "O/bG4Emo+0S2u7wwOrLRHrWRw4OASwo2f27sudJc/GqxrH8pW/Xbysfxn5fm4jECkkxuHl4reCPt"
    "uZn4KXN5B83lHSzNjZFXdzKXjk+RkMCHbSR6vgPMQEsCZmk2/kY0qk8UCp4HwLphJfmCd3LkcPYM"
    "/4CSFAwJJQK7en9PKSEhkoDJZ7ZvUeA7pXvWEuDwgA6VyvaTkcPZM3xvV1hSsEz64PnzO3c1O6RX"
    "Apj204oVZ//woI5U66RAnGLZWrdfXliaib0kx25WAxK5dOw4rPf93x/sGQwO0BuB8b0AANF8XBQo"
    "IAGItRDPyNBAv7qQT8cOyrGb1Vx6dCo6qM+KyNb+SGlb4wCyKTpAogq5n1YRSM3zyZByPj8bOxBy"
    "1CvFsrXW0oNFtenbE3AGGjfAfGz0qXBI/1AzBLhKCwgqgQy5Cstl67khUeUqf40MLj6JhH8ZeytB"
    "zu99q2S3AGwIblN2RSAW4HLZegRNyFVKgA8lAYMktADsOgM/foS+Z15H/e5s7MXBsLpU80hjAAgo"
    "BOn3CEACIioa0Wq54H05HMsewDyspPwMdEWgHbzu0dYNRAnohkQpJXAcABaAAipVwtKeW8mXjm49"
    "euceCIj4mXpgAmuc3BoDiMBGhpRTWDGnhfKt1vKsCIdE5Ja15vpDh27/BDS0Q1aVqRMQCZmfhh5v"
    "tNqVOwucyEHJeuBFezY6ufjWmvGSUJgGV4N3JBDI61r/NgL/JglnHPA1Yn7BX8cXbLsEdyQQvGqF"
    "c489HO4L76t5fCKkUap6/I4GY+GwuuAZWq8TeApmvQGk3VqEKDMBLSmYQjp+LOzgZNiRR8Ihn6Ox"
    "BBRQ9wjPQpTA9ArekoHMBHTiCszSTPzUyIg+sVK0qHs0ImwEFN3cJGBkSKlewZsEgprn0rF9wwP6"
    "65WyrVtfSR1pLRMJcCAkqlzjmejk4hQz0EjAdgMOtCsh8SYIWgIRV/cpQMiWwAKCSgGw8jkJwQ1f"
    "broBBwAVvOm3M9tdgTxd88iQlr7lkpmzhNfnQGwrCTqOQBSfb2+prggEH8OAC+Fwv6uU59mp6OHs"
    "IRG+6mhByJH7mWioK8HhXsF9Ao0KRyb+zBPyV37ZvB1pTDLRyeylUsW+7GgWlQpw2ZBRuQWgORN0"
    "TSConwisqdX3j0wunmYSKphktryWvViu8NqQqxRAo5SgUqWQ/BQAML+wpsB0bcHUGqy5mdGpysWx"
    "ej4dr+dmYxVe28m7M7HzAMAJ6PVi/RdrEaJkQwVXteXx6KB+t1iyCPcJ+l3tFJftF1ucypGGttve"
    "RpoOUowU+M9sbLfryFckHiVRczR+N5bp659l309cgWl/1TaNQGCZDPRe7HH7q6VtIYdV92B2sUly"
    "k8Af2JiBZo9zZLutG4yEYLrhkwJ7UbxO9i+5MoQrWpyLMAAAAABJRU5ErkJggg=="
)

# ----------------------------------------------------------------------------
# Elevation: DISM, SFC and CHKDSK require an administrator console.
# ----------------------------------------------------------------------------

def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin() -> None:
    """Re-launch this script/exe with UAC elevation, then exit."""
    params = " ".join(f'"{a}"' for a in sys.argv[1:])
    if getattr(sys, "frozen", False):          # running as PyInstaller exe
        ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
    else:                                      # running as .py
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, f'"{os.path.abspath(__file__)}" {params}', None, 1
        )
    sys.exit(0)


# ----------------------------------------------------------------------------
# Built-in step: remove leftover empty Windows folders.
#
# Windows' provisioning tools (provtool.exe) are known to litter
# C:\Windows\System32\config\systemprofile\AppData\Local with hundreds of
# empty tw-*.tmp folders; C:\Windows\Temp collects empty leftovers too.
# Deletion uses os.rmdir only, which by design fails on any folder that
# still contains something — so this can never remove a file or a
# non-empty folder, no matter what.
# ----------------------------------------------------------------------------

def _remove_empty_tree(root: str) -> int:
    """Remove `root` and its subfolders bottom-up, but only those that are
    empty (os.rmdir refuses anything else). Returns how many were removed."""
    removed = 0
    for dirpath, _dirs, _files in os.walk(root, topdown=False):
        try:
            os.rmdir(dirpath)
            removed += 1
        except OSError:
            pass                      # not empty or in use — leave it alone
    return removed


def clean_empty_dirs(log, progress, profile_local=None, win_temp=None):
    """Scan the two known leftover locations and remove what is empty.
    `log` and `progress` are callbacks into the GUI queue.
    Returns (output_text, returncode) like the command steps do."""
    windir = os.environ.get("SystemRoot", r"C:\Windows")
    if profile_local is None:
        profile_local = os.path.join(windir, "System32", "config",
                                     "systemprofile", "AppData", "Local")
    if win_temp is None:
        win_temp = os.path.join(windir, "Temp")

    candidates = []
    if os.path.isdir(profile_local):
        try:
            for entry in os.scandir(profile_local):
                if entry.is_dir() and fnmatch.fnmatch(entry.name.lower(), "tw-*.tmp"):
                    candidates.append(entry.path)
        except OSError as exc:
            log(f"Cannot scan {profile_local}: {exc}")
    else:
        log(f"Folder not found (nothing to do): {profile_local}")

    if os.path.isdir(win_temp):
        try:
            for entry in os.scandir(win_temp):
                if entry.is_dir():
                    candidates.append(entry.path)
        except OSError as exc:
            log(f"Cannot scan {win_temp}: {exc}")

    log(f"Scanning {len(candidates)} candidate folder(s) in:")
    log(f"  {profile_local}  (tw-*.tmp leftovers)")
    log(f"  {win_temp}  (empty subfolders)")

    removed = kept = 0
    total = max(len(candidates), 1)
    for i, path in enumerate(candidates, 1):
        n = _remove_empty_tree(path)
        removed += n
        if os.path.exists(path):      # something inside wasn't empty/removable
            kept += 1
        elif n:
            log(f"Removed: {path}")
        progress(int(i * 100 / total))

    result = (f"Removed {removed} empty folder(s); "
              f"{kept} folder(s) kept (not empty or in use).")
    log(result)
    return result, 0


# ----------------------------------------------------------------------------
# Built-in step: reset Windows Update components (Microsoft's documented
# "if all else fails" repair, KB "additional-resources-for-windows-update").
# Standard mode renames SoftwareDistribution; aggressive mode also renames
# catroot2. Renames (not deletes) with a timestamp suffix — fully reversible.
# Never touches service security descriptors (sc sdset) — Microsoft warns
# against automating that.
# ----------------------------------------------------------------------------

WU_SERVICES = ["bits", "wuauserv", "cryptsvc"]


def _run_quiet(cmd, timeout=180):
    """Run a console command with no window; return (rc, combined output)."""
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        txt = (p.stdout + p.stderr).decode("utf-8", errors="ignore")
        return p.returncode, txt.replace("\x00", "").strip()
    except Exception as exc:
        return 1, str(exc)


def reset_windows_update(log, progress, aggressive=False, windir=None):
    if windir is None:
        windir = os.environ.get("SystemRoot", r"C:\Windows")
    mode = "AGGRESSIVE" if aggressive else "standard"
    log(f"Windows Update component reset — {mode} mode.")

    # A pending servicing operation means folders are in active use: bail out.
    if os.path.exists(os.path.join(windir, "WinSxS", "pending.xml")):
        log("A servicing operation is pending (WinSxS\\pending.xml exists).")
        log("Reboot the PC first, then run this step again.")
        return "SKIPPED_PENDING", 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    progress(5)
    for i, svc in enumerate(WU_SERVICES, 1):
        rc, _txt = _run_quiet(["net", "stop", svc, "/y"])
        log(f"net stop {svc}: " + ("OK" if rc == 0
                                   else f"exit {rc} (may already be stopped)"))
        progress(5 + 15 * i)

    renamed, failed = [], []

    def try_rename(path):
        if not os.path.exists(path):
            log(f"Not present (nothing to do): {path}")
            return
        target = f"{path}.bak-{stamp}"
        try:
            os.rename(path, target)
            renamed.append(target)
            log(f"Renamed: {path}  ->  {os.path.basename(target)}")
        except OSError as exc:
            failed.append(path)
            log(f"Could not rename {path}: {exc}")

    sd = os.path.join(windir, "SoftwareDistribution")
    try_rename(sd)
    if sd in failed:                  # locked whole: try the two key subfolders
        failed.remove(sd)
        for sub in ("DataStore", "Download"):
            try_rename(os.path.join(sd, sub))
    progress(70)

    if aggressive:
        try_rename(os.path.join(windir, "System32", "catroot2"))
    progress(80)

    for svc in reversed(WU_SERVICES):
        rc, _txt = _run_quiet(["net", "start", svc])
        log(f"net start {svc}: " + ("OK" if rc == 0 else f"exit {rc}"))
    progress(100)

    rc = 1 if (failed and not renamed) else 0
    out = (f"WU reset ({mode}): {len(renamed)} folder(s) renamed, "
           f"{len(failed)} could not be renamed. "
           f"Backups carry the suffix .bak-{stamp}. "
           "Reboot the PC, then retry Windows Update.")
    log(out)
    return out, rc


# ----------------------------------------------------------------------------
# Built-in step: delete temp files (%TEMP% + C:\Windows\Temp).
# Deletes what it can, skips locked files, and never touches the folder
# PyInstaller unpacked this very app into (sys._MEIPASS).
# ----------------------------------------------------------------------------

def _unlink_force(fp):
    """Delete a file, clearing the read-only attribute if needed.
    Raises OSError if the file is locked/in use."""
    try:
        os.unlink(fp)
    except PermissionError:
        os.chmod(fp, stat.S_IWRITE)
        os.unlink(fp)


def _delete_tree_contents(root):
    """Delete files bottom-up inside `root` (then the emptied folders).
    Returns (deleted_count, freed_bytes, skipped_count)."""
    deleted = freed = skipped = 0
    for dirpath, _dirs, filenames in os.walk(root, topdown=False):
        for name in filenames:
            fp = os.path.join(dirpath, name)
            try:
                size = os.path.getsize(fp)
                _unlink_force(fp)
                deleted += 1
                freed += size
            except OSError:
                skipped += 1
        try:
            os.rmdir(dirpath)
            deleted += 1
        except OSError:
            skipped += 1
    return deleted, freed, skipped


def clean_temp_files(log, progress, temp_dirs=None):
    if temp_dirs is None:
        temp_dirs = []
        user_tmp = os.environ.get("TEMP") or os.environ.get("TMP")
        if user_tmp:
            temp_dirs.append(user_tmp)
        temp_dirs.append(os.path.join(
            os.environ.get("SystemRoot", r"C:\Windows"), "Temp"))

    protect = set()
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        protect.add(os.path.normcase(os.path.abspath(sys._MEIPASS)))

    entries = []
    for d in temp_dirs:
        if os.path.isdir(d):
            try:
                entries.extend(os.scandir(d))
                log(f"Cleaning: {d}")
            except OSError as exc:
                log(f"Cannot scan {d}: {exc}")
        else:
            log(f"Folder not found: {d}")

    deleted = skipped = freed = 0
    total = max(len(entries), 1)
    for i, entry in enumerate(entries, 1):
        p = os.path.normcase(os.path.abspath(entry.path))
        try:
            if p in protect:
                skipped += 1
            elif entry.is_dir(follow_symlinks=False):
                d_del, d_freed, d_skip = _delete_tree_contents(entry.path)
                deleted += d_del
                freed += d_freed
                skipped += d_skip
            else:
                size = entry.stat(follow_symlinks=False).st_size
                _unlink_force(entry.path)
                deleted += 1
                freed += size
        except OSError:
            skipped += 1
        progress(int(i * 100 / total))

    out = (f"Deleted {deleted} temp item(s), freed {freed / 1048576:.1f} MB; "
           f"{skipped} item(s) skipped (in use or protected).")
    log(out)
    return out, 0


# ----------------------------------------------------------------------------
# Built-in step: diagnostics (read-only). Reads the SetupDiag results that
# Windows Setup writes automatically after a failed feature update, and scans
# the tail of CBS.log for files SFC could not repair. Fixes nothing itself —
# it makes the report explain WHY something failed.
# ----------------------------------------------------------------------------

def run_diagnostics(log, progress, windir=None):
    if windir is None:
        windir = os.environ.get("SystemRoot", r"C:\Windows")

    # --- SetupDiag: failed feature-update/upgrade attempts ------------------
    setupdiag = "none"
    sd_xml = os.path.join(windir, "Logs", "SetupDiag", "SetupDiagResults.xml")
    if os.path.isfile(sd_xml):
        when = datetime.fromtimestamp(os.path.getmtime(sd_xml)).strftime("%Y-%m-%d")
        setupdiag = f"failure recorded {when}"
        log(f"SetupDiag results found (written {when}): {sd_xml}")
        try:
            import xml.etree.ElementTree as ET
            shown = 0
            for el in ET.parse(sd_xml).getroot().iter():
                tag = el.tag.rsplit("}", 1)[-1]
                if tag in ("ProfileName", "FailureDetails", "FailureData",
                           "Remediation") and (el.text or "").strip():
                    for ln in el.text.strip().splitlines()[:3]:
                        log(f"  {tag}: {ln.strip()[:160]}")
                    shown += 1
                    if shown >= 6:
                        break
        except Exception as exc:
            log(f"  (could not parse the XML: {exc})")
    else:
        log("No SetupDiag results — no failed feature-update attempt recorded.")
    progress(40)

    # --- CBS.log: servicing log used by SFC and DISM ------------------------
    cannot = []
    cbs = os.path.join(windir, "Logs", "CBS", "CBS.log")
    if os.path.isfile(cbs):
        try:
            with open(cbs, "rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - 4 * 1024 * 1024))   # recent tail only
                text = f.read().decode("utf-8", errors="ignore")
            for line in text.splitlines():
                if "cannot repair member file" in line.lower():
                    frag = line.split("]", 2)[-1].strip()[:160]
                    if frag and frag not in cannot:
                        cannot.append(frag)
            log(f"CBS.log scanned (last 4 MB of {size / 1048576:.0f} MB).")
            if cannot:
                log(f"{len(cannot)} distinct file(s) SFC could not repair:")
                for c in cannot[:8]:
                    log("  " + c)
                if len(cannot) > 8:
                    log(f"  ... and {len(cannot) - 8} more")
            else:
                log("No 'cannot repair' entries in the scanned part of CBS.log.")
        except OSError as exc:
            log(f"Cannot read CBS.log: {exc}")
    else:
        log("CBS.log not found.")
    progress(100)

    out = f"DIAG: CBS unrepairable={len(cannot)}; SetupDiag={setupdiag}"
    log(out)
    return out, 0


# ----------------------------------------------------------------------------
# Built-in step: Windows Defender quick scan (MpCmdRun.exe -Scan -ScanType 1).
# MpCmdRun.exe isn't on PATH and its folder name changes with every platform
# update, so it's located dynamically: the newest version-numbered folder
# under ...\Windows Defender\Platform\, falling back to the older fixed
# Program Files path. If Defender itself is disabled (e.g. a third-party
# antivirus has taken over), MpCmdRun exits with 0x800106BA — treated as a
# graceful "not applicable" skip, not a failure, since there's nothing this
# tool can (or should) do about that choice.
# ----------------------------------------------------------------------------

DEFENDER_PLATFORM_ROOT = r"C:\ProgramData\Microsoft\Windows Defender\Platform"
DEFENDER_FALLBACK_EXE = r"C:\Program Files\Windows Defender\MpCmdRun.exe"
DEFENDER_DISABLED_RC = 0x800106BA   # "Windows Defender is turned off" (HRESULT)


def _is_defender_disabled_rc(rc):
    # Windows exit codes for HRESULT-style errors surface as a large unsigned
    # DWORD or as its signed 32-bit twin, depending on the platform/Python
    # build — accept either form.
    return rc in (DEFENDER_DISABLED_RC, DEFENDER_DISABLED_RC - (1 << 32))


def _find_mpcmdrun(platform_root=None, fallback=None):
    """Newest version folder under the Defender Platform directory (folders
    are named like '4.18.2211.5-0'); falls back to the older fixed install
    path. Both roots are injectable so this is testable without touching
    the real filesystem locations."""
    platform_root = platform_root or DEFENDER_PLATFORM_ROOT
    fallback = fallback or DEFENDER_FALLBACK_EXE

    def version_key(name):
        return tuple(int(p) if p.isdigit() else -1 for p in re.split(r"[.\-]", name))

    candidates = []
    if os.path.isdir(platform_root):
        try:
            for entry in os.scandir(platform_root):
                if entry.is_dir():
                    exe = os.path.join(entry.path, "MpCmdRun.exe")
                    if os.path.isfile(exe):
                        candidates.append((entry.name, exe))
        except OSError:
            pass
    if candidates:
        candidates.sort(key=lambda c: version_key(c[0]))
        return candidates[-1][1]           # highest version sorts last
    if os.path.isfile(fallback):
        return fallback
    return None


def run_defender_scan(log, progress, mpcmdrun_path=None,
                      platform_root=None, fallback=None, timeout=1800):
    exe = mpcmdrun_path or _find_mpcmdrun(platform_root, fallback)
    if not exe:
        log("MpCmdRun.exe not found under the Defender Platform folder or "
            "Program Files — Windows Defender may not be installed, or "
            "another antivirus has replaced it. Skipping (not applicable).")
        progress(100)
        return "NOT_FOUND", 0

    log(f"Using: {exe}")
    progress(5)
    rc, out = _run_quiet([exe, "-Scan", "-ScanType", "1"], timeout=timeout)
    progress(100)

    if _is_defender_disabled_rc(rc):
        log("Windows Defender is disabled (real-time protection is off, or "
            "another antivirus is active) — quick scan is not applicable. "
            "Skipping.")
        return "DISABLED", 0
    if rc == 0:
        log("Quick scan completed. If Defender flags a threat, act on it "
            "through Windows Security as usual — this tool only runs the scan.")
        return "Quick scan completed successfully.", 0

    log(f"MpCmdRun exited with code {rc}: {out}")
    return f"Quick scan finished with exit code {rc} — check the log.", rc


# ----------------------------------------------------------------------------
# Built-in step: fix the Windows 11 search box — two DISTINCT causes of a
# slow/hanging search pane, both fixed by the same set of policy DWORDs:
#
# 1. Web-suggestion augmentation (v1.4's original diagnosis): the search
#    pane loads Bing/web suggestions and "Search Highlights" (rotating daily
#    images) through Edge WebView2. When that web content is slow, the pane
#    shows a blank white rectangle for 15-20 seconds until it times out and
#    the LOCAL results finally render.
# 2. Cloud CONTENT search (v1.16 addition): a separate, later Windows
#    feature — Start/taskbar search also reaches out live to OneDrive/
#    SharePoint/Microsoft 365 (and Azure AD for a work/school account) to
#    fold cloud file results into local ones. That network round-trip is
#    what makes search intermittently slow or stalled, especially for a
#    while right after sign-in/startup, before the network/auth-token state
#    is ready — a report from actual use (Hans) that the original fix didn't
#    address, since it never touched the cloud-search keys at all.
#
# The fix for both is the same shape: flip the relevant policy DWORDs off,
# then restart SearchHost so it re-reads them (no reboot needed — SearchHost
# picks these up fresh on relaunch, same as the other settings here).
#
# NOTE: this is a different problem from the old 2019 ResetWindowsSearchBox.ps1,
# which only helps a permanently-dead search box (it clears the app cache and
# kills searchapp/searchui) — it does nothing for the blank/slow symptom and
# targets process names that changed on Windows 11 (now SearchHost.exe).
#
# Every change is a simple policy DWORD; the step records each previous value
# (shown in the log and saved in the report) so it is fully reversible.
# ----------------------------------------------------------------------------

# (hive, subkey, value_name, dword_data, human reason)
#
# v1.16: added the CLOUD-search keys (IsMSACloudSearchEnabled /
# IsAADCloudSearchEnabled / AllowCloudSearch / DisableWebSearch). The
# original v1.4 keys only cover "connected search" — Bing web-suggestion
# augmentation of typed queries. Cloud CONTENT search is a separate, later
# Windows feature: Start/taskbar search also reaches out live to OneDrive/
# SharePoint/Microsoft 365 (and, for a work/school account, Azure AD) to
# fold cloud file results into local results. That network round-trip is
# exactly what makes search hang intermittently and especially "for a while
# after sign-in/startup" (Hans's reported symptom) — right after logon,
# network/token state is often not ready yet, so the cloud lookup stalls or
# times out before local results ever render. The old key set never touched
# this at all, which is why it kept happening even with the "fix" applied.
SEARCH_FIX_KEYS = [
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\Explorer",
     "DisableSearchBoxSuggestions", 1, "no web suggestions in the search box"),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\Windows Search",
     "ConnectedSearchUseWeb", 0, "force offline search (no Bing lookups)"),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\Windows Search",
     "EnableDynamicContentInWSB", 0, "no Search Highlights dynamic content"),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\Windows Search",
     "DisableWebSearch", 1, "master switch: disable web search entirely"),
    ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\Windows Search",
     "AllowCloudSearch", 0, "force cloud content search off for every user on this PC"),
    ("HKCU", r"Software\Policies\Microsoft\Windows\Explorer",
     "DisableSearchBoxSuggestions", 1, "no web suggestions (this user)"),
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\SearchSettings",
     "IsDynamicSearchBoxEnabled", 0, "no Search Highlights (this user)"),
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\SearchSettings",
     "IsMSACloudSearchEnabled", 0, "no cloud search via Microsoft account (this user) "
                                   "— the likely cause of slow search after sign-in"),
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\SearchSettings",
     "IsAADCloudSearchEnabled", 0, "no cloud search via work/school account (this user) "
                                   "— same, for OneDrive for Business/SharePoint"),
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Search",
     "BingSearchEnabled", 0, "no Bing results in Start search (this user)"),
]


def _reg_hive(name):
    return winreg.HKEY_LOCAL_MACHINE if name == "HKLM" else winreg.HKEY_CURRENT_USER


# ----------------------------------------------------------------------------
# v1.17: Bloatware Prevention panel — Windows settings that ship ON by
# default and can lead to unwanted software being installed without asking
# (a device you plug in downloading a companion app, or Windows silently
# installing promoted Store apps). Researched and cross-verified against
# multiple independent sources (including Microsoft's own DeviceInstallation
# Policy CSP docs) before adding — see SESSION_NOTES.md v1.17 for sources.
#
# Each toggle owns a list of (hive, subkey, value_name, safe_dword) targets.
# "Apply" writes safe_dword to every target; "revert" DELETES the value
# entirely (not just flips it to some guessed "on" number) — for a Policy-
# backed key, the value simply not existing IS the real Windows default
# ("not configured"), which is more correct than assuming a specific number.
#
# "safe": True items are well-documented, reversible, and have no
# functional downside — just less unwanted software — so the panel
# pre-checks (greenlights) them. "safe": False items are adjacent
# (suggestions/ads, not literal software installs) and are left for the
# user to decide, per their own preference rather than a safety judgement.
# ----------------------------------------------------------------------------

BLOAT_TOGGLES = [
    {
        "id": "device_metadata",
        "safe": True,
        "keys": [
            ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\Device Metadata",
             "PreventDeviceMetadataFromNetwork", 1),
        ],
    },
    {
        "id": "consumer_features",
        "safe": True,
        "keys": [
            ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\CloudContent",
             "DisableWindowsConsumerFeatures", 1),
            ("HKCU", r"Software\Policies\Microsoft\Windows\CloudContent",
             "DisableWindowsConsumerFeatures", 1),
        ],
    },
    {
        "id": "silent_apps",
        "safe": True,
        "keys": [
            ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
             "SilentInstalledAppsEnabled", 0),
        ],
    },
    {
        "id": "tips_suggestions",
        "safe": False,
        "keys": [
            ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
             "SubscribedContent-338389Enabled", 0),
        ],
    },
    {
        "id": "start_suggestions",
        "safe": False,
        "keys": [
            ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
             "SystemPaneSuggestionsEnabled", 0),
        ],
    },
    {
        # v1.21: from a second video (5 "RAM-hogging" services). Researched
        # each of the 5 individually rather than porting the video's claims —
        # 3 of them (Windows Search indexer, Diagnostic Policy Service,
        # Memory Compression) were rejected as genuinely bad advice (the
        # first two break real Windows features with no clean upside; the
        # third is actively backwards — memory compression helps LOW-RAM
        # systems most, and the video tells 4-8GB users to disable it). Only
        # these two held up: both are legitimate, Microsoft-documented
        # policy controls, not the video's RAM-savings framing (which is
        # likely inflated for both — see SESSION_NOTES.md v1.21).
        "id": "delivery_optimization",
        "safe": False,   # real (small) trade-off: lose peer-to-peer update sharing
        "keys": [
            ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization",
             "DODownloadMode", 0),
        ],
    },
    {
        "id": "diagtrack_telemetry",
        "safe": False,   # a privacy choice, not a "no functional downside" fix
        "keys": [
            ("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\DataCollection",
             "AllowTelemetry", 1),
        ],
    },
]


def _bloat_toggle_applied(item, reg_hive_fn=_reg_hive):
    """True only if every registry target for this toggle currently matches
    its 'safe' DWORD (i.e. the recommended off-state is fully applied)."""
    if winreg is None:
        return False
    for hive_name, subkey, value_name, safe_value in item["keys"]:
        try:
            key = winreg.OpenKey(reg_hive_fn(hive_name), subkey, 0, winreg.KEY_READ)
            try:
                current, _t = winreg.QueryValueEx(key, value_name)
            finally:
                winreg.CloseKey(key)
        except OSError:
            current = None
        if current != safe_value:
            return False
    return True


def _apply_bloat_toggle(item, enable, reg_hive_fn=_reg_hive):
    """enable=True writes the safe DWORD to every target; enable=False
    deletes the value entirely (restoring the real Windows default — 'not
    configured' — rather than guessing what the original number was)."""
    for hive_name, subkey, value_name, safe_value in item["keys"]:
        hive = reg_hive_fn(hive_name)
        if enable:
            key = winreg.CreateKeyEx(hive, subkey, 0, winreg.KEY_SET_VALUE)
            try:
                winreg.SetValueEx(key, value_name, 0, winreg.REG_DWORD, safe_value)
            finally:
                winreg.CloseKey(key)
        else:
            try:
                key = winreg.OpenKey(hive, subkey, 0, winreg.KEY_SET_VALUE)
            except FileNotFoundError:
                continue  # key doesn't exist at all -> already at default
            try:
                try:
                    winreg.DeleteValue(key, value_name)
                except FileNotFoundError:
                    pass  # value already absent -> already at default
            finally:
                winreg.CloseKey(key)


def _prewarm_search(log, sleep_fn=None, keybd_event=None):
    """Best-effort only: opens Search once (simulated Win+S) and closes it
    (simulated Esc), so the FIRST time the user opens Search themselves after
    this fix it's already warm. Without this, killing SearchHost/SearchApp
    leaves the next (real) launch to cold-start from scratch, which can
    briefly show placeholder/grey icons before everything finishes loading —
    fine on the second open, once SearchHost is warm, but confusing on the
    very first. A failure here is caught and logged; it never affects the
    outcome of the fix itself (the registry changes are already applied)."""
    sleep_fn = sleep_fn or time.sleep
    if keybd_event is None:
        try:
            keybd_event = ctypes.windll.user32.keybd_event
        except AttributeError:
            log("(Search pre-warm skipped — not on Windows.)")
            return
    VK_LWIN, VK_S, VK_ESC, KEYUP = 0x5B, 0x53, 0x1B, 0x0002
    try:
        keybd_event(VK_LWIN, 0, 0, 0)
        keybd_event(VK_S, 0, 0, 0)
        keybd_event(VK_S, 0, KEYUP, 0)
        keybd_event(VK_LWIN, 0, KEYUP, 0)
        sleep_fn(3)                       # let icons/results load once
        keybd_event(VK_ESC, 0, 0, 0)
        keybd_event(VK_ESC, 0, KEYUP, 0)
        log("Search box pre-warmed (opened and closed once) so it opens "
            "instantly the next time you use it.")
    except Exception as exc:
        log(f"(Could not pre-warm the search box automatically: {exc}. Not a "
            "problem — just open Search once yourself; it will be instant "
            "from the second time onward.)")


def fix_search(log, progress, keys=None, restart=True, prewarm=True, sleep_fn=None):
    if winreg is None:
        log("winreg not available — this step is Windows-only.")
        return "winreg unavailable", 1
    if keys is None:
        keys = SEARCH_FIX_KEYS
    sleep_fn = sleep_fn or time.sleep

    log("Turning off the web content AND cloud content search that make the")
    log("search pane hang (including OneDrive/SharePoint/work-account cloud")
    log("search, a common cause of it being slow especially right after sign-in),")
    log("so it renders instantly from local results.")
    changed = 0
    total = len(keys)
    for i, (hive_name, subkey, value_name, data, why) in enumerate(keys, 1):
        try:
            key = winreg.CreateKeyEx(_reg_hive(hive_name), subkey, 0,
                                     winreg.KEY_READ | winreg.KEY_SET_VALUE)
            try:
                old, _t = winreg.QueryValueEx(key, value_name)
            except FileNotFoundError:
                old = None
            if old != data:
                winreg.SetValueEx(key, value_name, 0, winreg.REG_DWORD, data)
                changed += 1
                log(f"{hive_name}\\...\\{value_name} = {data} (was {old}) — {why}")
            else:
                log(f"{hive_name}\\...\\{value_name} already {data} — {why}")
            winreg.CloseKey(key)
        except OSError as exc:
            log(f"Could not set {hive_name}\\{subkey}\\{value_name}: {exc}")
        progress(int(i * 60 / total) if restart else int(i * 100 / total))

    if restart:
        # v1.20: restarting SearchHost.exe alone (below) only restarts the UI
        # shell — the actual search backend is the "Windows Search" (WSearch)
        # SERVICE, which can hold onto the old settings or simply be stuck
        # until it's restarted too. This was reported as still happening
        # (blank pane, clears up after a wait) even with the registry fix
        # applied — restarting the service is the standard, safe, Microsoft-
        # documented next step (net stop/start wsearch — no data loss, the
        # index just resumes) that a UI-only restart doesn't cover.
        log("Restarting the Windows Search service so it fully re-reads the "
            "new settings (not just the search window — the backend too)...")
        rc_stop, _t = _run_quiet(["net", "stop", "wsearch", "/y"], timeout=30)
        log("net stop wsearch: " + ("OK" if rc_stop == 0
                                    else f"exit {rc_stop} (may already be stopped)"))
        rc_start, _t = _run_quiet(["net", "start", "wsearch"], timeout=30)
        log("net start wsearch: " + ("OK" if rc_start == 0 else f"exit {rc_start}"))
        progress(75)
        sleep_fn(2)   # give the service a moment to initialize before the UI reconnects

        for proc in ("SearchHost.exe", "SearchApp.exe"):
            rc, _t = _run_quiet(["taskkill", "/f", "/im", proc])
            if rc == 0:
                log(f"Restarted {proc} — Windows relaunches it on the next search.")
        progress(90)
        if prewarm:
            _prewarm_search(log)
        progress(100)

    out = (f"Search fix applied: {changed} setting(s) changed (web suggestions, "
           "Search Highlights, AND cloud content search all turned off), then the "
           "Windows Search service AND the search window were both restarted so the "
           "backend and the UI both pick up the change — no reboot needed. If it's "
           "still occasionally slow right after signing in, sign out and back in "
           "once to be sure Windows has fully picked up the change everywhere. "
           "Previous values are in this report if you want to undo it.")
    log(out)
    return out, 0


# ----------------------------------------------------------------------------
# Built-in step: Startup Watch (v1.18) — read-only. Detects auto-starting
# Windows Services and Scheduled Tasks that Windows' own "startup app
# notifications" setting doesn't cover (that feature only watches the
# Startup folder / Run registry keys). Idea from a ThioJoe video Hans shared
# (and that creator's separate "Background App Notifier" tool, which Hans
# also pointed at — see SESSION_NOTES.md v1.18 for the licensing note: this
# is an independent re-implementation of the general approach, no code was
# copied). Keeps a small JSON baseline in %APPDATA% and only flags items
# that are NEW since the last run — same idea as build_summary's other
# read-only steps (Diagnostics), reusing all the existing log/summary/report
# plumbing instead of a separate window.
# ----------------------------------------------------------------------------

_ISO8601_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$")


def _iso8601_duration_to_seconds(value):
    """Parse a simple ISO-8601 duration ('PT3H', 'P1D', 'PT30M') into total
    seconds, or None if it's empty/unparseable. Task Scheduler XML only ever
    uses this small subset (no weeks/months/years), so a full ISO-8601
    parser isn't needed."""
    if not value:
        return None
    m = _ISO8601_DURATION_RE.match(value.strip())
    if not m:
        return None
    parts = {k: int(v) for k, v in m.groupdict(default="0").items()}
    total = parts["days"] * 86400 + parts["hours"] * 3600 + parts["minutes"] * 60 + parts["seconds"]
    return total if total > 0 else None


def _friendly_repeat_string(seconds):
    if seconds % 86400 == 0 and seconds >= 86400:
        n = seconds // 86400
        return f"repeats every {n} day{'s' if n != 1 else ''}"
    if seconds % 3600 == 0 and seconds >= 3600:
        n = seconds // 3600
        return f"repeats every {n} hour{'s' if n != 1 else ''}"
    n = max(1, seconds // 60)
    return f"repeats every {n} minute{'s' if n != 1 else ''}"


def get_autostart_services(hive=None, subkey=r"SYSTEM\CurrentControlSet\Services"):
    """Every Service registered with Start = 0 (Boot), 1 (System), or 2
    (Automatic, incl. delayed). `hive`/`subkey` are overridable so tests can
    point this at a scratch registry subtree instead of the real HKLM."""
    items = []
    if winreg is None:
        return items
    if hive is None:
        hive = winreg.HKEY_LOCAL_MACHINE
    try:
        root = winreg.OpenKey(hive, subkey)
    except OSError:
        return items
    try:
        count = winreg.QueryInfoKey(root)[0]
        for i in range(count):
            try:
                name = winreg.EnumKey(root, i)
            except OSError:
                continue
            try:
                svc = winreg.OpenKey(root, name)
            except OSError:
                continue
            try:
                start, _t = winreg.QueryValueEx(svc, "Start")
                if start not in (0, 1, 2):
                    continue
                display = name
                try:
                    raw_display, _t = winreg.QueryValueEx(svc, "DisplayName")
                    if raw_display and not raw_display.startswith("@"):
                        display = raw_display  # skip unresolved @dll,-123 resource refs
                except FileNotFoundError:
                    pass
                image = ""
                try:
                    image, _t = winreg.QueryValueEx(svc, "ImagePath")
                except FileNotFoundError:
                    pass
                identity = "svc:" + (os.path.normcase(image.strip('"')) if image else name.lower())
                items.append({"id": identity, "kind": "service", "name": display, "detail": image})
            except FileNotFoundError:
                pass
            finally:
                winreg.CloseKey(svc)
    finally:
        winreg.CloseKey(root)
    return items


_TASK_XML_NS = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"


def _task_xml_findall(el, path):
    return el.findall("/".join(_TASK_XML_NS + p for p in path.split("/")))


def _parse_task_autostart(task_xml):
    """Returns (reasons, enabled) — reasons is a list of human strings like
    'At logon' or 'repeats every 3 hours' if this task counts as auto-
    starting; empty list if it doesn't. Deliberately does NOT resolve
    COM-handler actions (a niche case) — only Exec actions get a path."""
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(task_xml)
    except ET.ParseError:
        return [], False

    settings_enabled = _task_xml_findall(root, "Settings/Enabled")
    if settings_enabled and settings_enabled[0].text == "false":
        return [], False

    reasons = []
    triggers = _task_xml_findall(root, "Triggers")
    trigger_els = list(triggers[0]) if triggers else []
    for trig in trigger_els:
        enabled_el = trig.find(_TASK_XML_NS + "Enabled")
        if enabled_el is not None and enabled_el.text == "false":
            continue

        tag = trig.tag.replace(_TASK_XML_NS, "")
        if tag == "BootTrigger":
            reasons.append("At boot")
        elif tag == "LogonTrigger":
            reasons.append("At logon")
        elif tag == "IdleTrigger":
            reasons.append("When idle")
        elif tag == "CalendarTrigger":
            interval_el = trig.find(f"{_TASK_XML_NS}ScheduleByDay/{_TASK_XML_NS}DaysInterval")
            if interval_el is not None and interval_el.text == "1":
                reasons.append("Daily")

        rep = trig.find(_TASK_XML_NS + "Repetition")
        if rep is not None:
            interval_el = rep.find(_TASK_XML_NS + "Interval")
            seconds = _iso8601_duration_to_seconds(interval_el.text if interval_el is not None else None)
            if seconds:
                reasons.append(_friendly_repeat_string(seconds))

    return reasons, True


def _fetch_task_autostart(name):
    """Runs in a worker thread — one `schtasks /query .../xml` subprocess
    call per task. I/O-bound (process spawn + wait), so threads give a real
    wall-clock win here despite the GIL: fetching ~100-300 tasks' XML one at
    a time took ~25s in testing on a normal Windows 11 install; a small
    thread pool cuts that to a few seconds."""
    rc, xml_out = _run_quiet(["schtasks", "/query", "/tn", name, "/xml", "ONE"], timeout=15)
    if rc != 0 or not xml_out:
        return None
    try:
        reasons, enabled = _parse_task_autostart(xml_out)
    except Exception:
        return None
    if not enabled or not reasons:
        return None
    return {"id": "task:" + name.lower(), "kind": "task", "name": name,
            "detail": ", ".join(reasons)}


def get_autostart_scheduled_tasks(log=None, max_workers=8):
    """Every enabled Scheduled Task with a boot/logon/idle/daily(-or-more-
    often) trigger. Uses the `schtasks` CLI (XML per task), never pywin32/
    COM, to keep this app dependency-free. Task names are listed once, then
    each task's XML is fetched concurrently (see _fetch_task_autostart)."""
    rc, out = _run_quiet(["schtasks", "/query", "/fo", "csv", "/nh"], timeout=30)
    if rc != 0 or not out:
        if log:
            log(f"Could not list scheduled tasks (exit {rc}).")
        return []

    import csv
    import io
    names = []
    for row in csv.reader(io.StringIO(out)):
        if row and row[0] and row[0] != "TaskName":
            names.append(row[0])

    if not names:
        return []

    from concurrent.futures import ThreadPoolExecutor
    items = []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        for result in pool.map(_fetch_task_autostart, names):
            if result is not None:
                items.append(result)
    return items


def _startup_baseline_path():
    appdata = os.environ.get("APPDATA") or os.path.dirname(os.path.abspath(sys.argv[0]))
    folder = os.path.join(appdata, "SystemRepairAssistant")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        pass
    return os.path.join(folder, "startup_baseline.json")


def _load_baseline(path):
    import json
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict) and "items" in data:
                return data["items"]
    except (OSError, ValueError):
        pass
    return {}


def _save_baseline(path, items):
    import json
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"items": items}, f, indent=2)
    except OSError:
        pass


def run_startup_watch(log, progress, baseline_path=None, services=None, tasks=None):
    if baseline_path is None:
        baseline_path = _startup_baseline_path()

    log("Scanning auto-starting Services and Scheduled Tasks (the two "
        "categories Windows' own startup-app notifications don't cover)...")
    if services is None:
        services = get_autostart_services()
    progress(35)
    if tasks is None:
        tasks = get_autostart_scheduled_tasks(log)
    progress(80)

    current = {item["id"]: item for item in services + tasks}
    baseline = _load_baseline(baseline_path)
    is_first_run = len(baseline) == 0
    new_items = [item for item_id, item in current.items() if item_id not in baseline]

    now = datetime.now().isoformat(timespec="seconds")
    merged = dict(baseline)
    for item_id, item in current.items():
        if item_id not in merged:
            merged[item_id] = {"name": item["name"], "kind": item["kind"], "first_seen": now}
    _save_baseline(baseline_path, merged)
    progress(95)

    if is_first_run:
        log(f"Baseline established: {len(services)} auto-start service(s), "
            f"{len(tasks)} auto-start scheduled task(s) recorded. Future runs "
            "will flag anything new since this point.")
        out = f"STARTUP_WATCH: baseline={len(current)}; new_services=0; new_tasks=0"
    else:
        new_services = [i for i in new_items if i["kind"] == "service"]
        new_tasks = [i for i in new_items if i["kind"] == "task"]
        for item in new_services:
            log(f"  NEW SERVICE: {item['name']}  ({item['detail']})")
        for item in new_tasks:
            log(f"  NEW SCHEDULED TASK: {item['name']}  [{item['detail']}]")
        if not new_items:
            log("No new auto-starting services or scheduled tasks since the last check.")
        out = (f"STARTUP_WATCH: baseline={len(current)}; "
               f"new_services={len(new_services)}; new_tasks={len(new_tasks)}")

    log(out)
    progress(100)
    return out, 0


# ----------------------------------------------------------------------------
# Step definitions
#   "default"  — checkbox state at startup
#   "slow"     — ticking it pops a duration warning
#   "func"     — Python step (no console command); called as func(log, progress)
# ----------------------------------------------------------------------------

STEPS = [
    {
        "id": "analyze",
        "name": "DISM — Analyze component store",
        "cmd": ["dism", "/online", "/cleanup-image", "/analyzecomponentstore"],
        "default": True,
    },
    {
        "id": "cleanup",
        "name": "DISM — Component store cleanup (auto: only if recommended)",
        "cmd": ["dism", "/online", "/cleanup-image", "/startcomponentcleanup"],
        "default": True,
    },
    {
        "id": "restore",
        "name": "DISM — Restore health",
        "cmd": ["DISM", "/online", "/cleanup-image", "/restorehealth"],
        "default": True,
    },
    {
        "id": "sfc",
        "name": "SFC — System file check",
        "cmd": ["sfc", "/scannow"],
        "default": False,
        "slow": True,
    },
    {
        "id": "chkdsk",
        "name": "CHKDSK — Online disk scan (C:)",
        "cmd": ["chkdsk", "C:", "/scan"],
        "default": False,
        "slow": True,
    },
    {
        "id": "wureset",
        "name": "WU Reset — Reset Windows Update components (fixes update errors)",
        "func": reset_windows_update,
        "default": False,
    },
    {
        "id": "search",
        "name": "Search Fix — Repair the blank / slow search box (no reboot)",
        "func": fix_search,
        "default": False,
    },
    {
        "id": "flushdns",
        "name": "Network — Flush DNS resolver cache",
        "cmd": ["ipconfig", "/flushdns"],
        "default": True,
    },
    {
        "id": "tempfiles",
        "name": "Cleanup — Delete temp files (%TEMP% + Windows\\Temp)",
        "func": clean_temp_files,
        "default": True,
    },
    {
        "id": "emptydirs",
        "name": "Cleanup — Remove leftover empty Windows folders",
        "func": clean_empty_dirs,
        "default": True,
    },
    {
        "id": "defender",
        "name": "Defender — Quick Scan",
        "func": run_defender_scan,
        "default": False,
    },
    {
        "id": "startup_watch",
        "name": "Startup Watch — Detect new auto-starting services/tasks (read-only)",
        "func": run_startup_watch,
        "default": True,
    },
    {
        "id": "diag",
        "name": "Diagnostics — SetupDiag + CBS.log summary (read-only)",
        "func": run_diagnostics,
        "default": True,
    },
]

# Percentage patterns.
#   DISM   : "[=== 20.0% ===]"
#   SFC    : "Verification 43% complete." (some builds: "43 percent")
#   CHKDSK : "35 percent complete."  (FR: "pour cent", NL: "procent")
PCT_RE      = re.compile(r"(\d{1,3})(?:[.,]\d)?\s*%")
PCT_WORD_RE = re.compile(r"(\d{1,3})\s+(?:percent|pour\s*cent|procent)", re.IGNORECASE)


def extract_pct(line: str):
    m = PCT_RE.search(line) or PCT_WORD_RE.search(line)
    return min(100, int(m.group(1))) if m else None


# Keyword tables (English / French / Dutch Windows) for the summary.
KW = {
    "cleanup_yes": ["cleanup recommended : yes", "nettoyage du magasin de composants recommandé : oui",
                    "opschonen van onderdelenarchief aanbevolen : ja"],
    "cleanup_no":  ["cleanup recommended : no", "recommandé : non", "aanbevolen : nee"],
    "dism_ok":     ["the restore operation completed successfully",
                    "no component store corruption detected",
                    "l’opération de restauration a réussi", "l'opération de restauration a réussi",
                    "aucune altération du magasin de composants",
                    "de herstelbewerking is voltooid", "geen beschadiging van het onderdelenarchief"],
    "dism_fixed":  ["the component store is repairable", "corruption was repaired",
                    "le magasin de composants est réparable", "endommagement du magasin de composants a été réparé",
                    "het onderdelenarchief kan worden hersteld", "beschadiging is hersteld"],
    "sfc_clean":   ["did not find any integrity violations",
                    "n’a détecté aucune violation d’intégrité", "n'a détecté aucune violation d'intégrité",
                    "heeft geen integriteitsschendingen gevonden"],
    "sfc_fixed":   ["found corrupt files and successfully repaired",
                    "a trouvé des fichiers endommagés et les a réparés",
                    "heeft beschadigde bestanden gevonden en hersteld"],
    "sfc_failed":  ["unable to fix some of them", "n’a pas pu réparer certains", "n'a pas pu réparer certains",
                    "kon sommige niet herstellen"],
    "chk_clean":   ["found no problems", "no further action is required",
                    "n’a détecté aucun problème", "n'a détecté aucun problème",
                    "aucune autre action n’est requise", "aucune autre action n'est requise",
                    "geen problemen gevonden", "geen verdere actie vereist"],
    "chk_errors":  ["errors were found", "errors found", "des erreurs ont été détectées",
                    "erreurs détectées", "fouten gevonden", "fouten aangetroffen"],
}


def contains_any(text: str, keys) -> bool:
    t = text.lower()
    return any(k in t for k in keys)


# ----------------------------------------------------------------------------
# Worker thread: runs the selected commands, streams progress via a queue.
# Messages: ("step", index, name), ("pct", step_pct), ("log", text, tag|None),
#           ("done_step", index), ("finished", summary)
# ----------------------------------------------------------------------------

def run_command_stream(cmd, on_line):
    """Run a console command, decode robustly (SFC emits UTF-16-ish output),
    feed each line to on_line, return (full_output, returncode)."""
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    buf = bytearray()
    output_parts = []
    while True:
        chunk = proc.stdout.read(64)
        if not chunk:
            break
        buf.extend(chunk)
        # Split on CR or LF so DISM's carriage-return progress updates are seen.
        while True:
            cut = -1
            for i, b in enumerate(buf):
                if b in (0x0D, 0x0A):
                    cut = i
                    break
            if cut < 0:
                break
            raw, buf = bytes(buf[:cut]), bytearray(buf[cut + 1:])
            line = raw.decode("utf-8", errors="ignore").replace("\x00", "").strip()
            if line:
                output_parts.append(line)
                on_line(line)
    if buf:
        line = bytes(buf).decode("utf-8", errors="ignore").replace("\x00", "").strip()
        if line:
            output_parts.append(line)
            on_line(line)
    proc.wait()
    return "\n".join(output_parts), proc.returncode


def worker(q, selected_steps):
    results = []
    analyze_output = None       # remembered so the cleanup step can decide

    for idx, step in enumerate(selected_steps):
        name = step.get("disp", step["name"])   # translated display name
        q.put(("step", idx, name))

        # -- conditional step: component store cleanup -------------------
        if step["id"] == "cleanup" and analyze_output is not None:
            if contains_any(analyze_output, KW["cleanup_no"]):
                q.put(("log", f"\n=== {name} ===\n"
                              "Skipped — the analysis says no cleanup is needed.\n", None))
                q.put(("pct", 100))
                results.append({"id": step["id"], "step": step["name"],
                                "output": "SKIPPED_NOT_NEEDED", "rc": 0})
                q.put(("done_step", idx))
                continue
            # recommended (or ambiguous): run it

        # -- Python-native step (no console command) ----------------------
        if "func" in step:
            q.put(("log", f"\n=== {name} ===\n", None))
            try:
                output, rc = step["func"](
                    lambda line: q.put(("log", line + "\n", None)),
                    lambda pct: q.put(("pct", pct)),
                )
            except Exception as exc:
                output, rc = f"Unexpected error: {exc}", 1
                q.put(("log", output + "\n", None))
            q.put(("pct", 100))
            results.append({"id": step["id"], "step": step["name"],
                            "output": output, "rc": rc})
            q.put(("done_step", idx))
            continue

        q.put(("log", f"\n=== {name} ===\n$ {' '.join(step['cmd'])}\n", None))
        last_pct = -1

        def on_line(line):
            nonlocal last_pct
            pct = extract_pct(line)
            if pct is not None and pct != last_pct:
                last_pct = pct
                q.put(("pct", pct))
            # Keep the log readable: skip the hundreds of bare progress lines.
            if pct is None or len(line) > 40:
                q.put(("log", line + "\n", None))

        try:
            output, rc = run_command_stream(step["cmd"], on_line)
        except FileNotFoundError:
            output, rc = "Command not found — is this a Windows system?", 1
        except Exception as exc:            # surface anything to the user
            output, rc = f"Unexpected error: {exc}", 1

        if step["id"] == "analyze":
            analyze_output = output

        q.put(("pct", 100))
        results.append({"id": step["id"], "step": step["name"],
                        "output": output, "rc": rc})
        q.put(("done_step", idx))

    summary_text, needs_reboot = build_summary(results)
    q.put(("finished", summary_text, needs_reboot))


def build_summary(results):
    """Returns (summary_text, needs_reboot). needs_reboot is deliberately NOT
    the same as "issues were found" — most repair steps here (DISM, SFC,
    CHKDSK, temp cleanup, diagnostics, the search fix) do not require a
    reboot to take effect. Only a Windows Update component reset that
    actually applied (or a servicing reboot that was already pending) sets
    it, matching Microsoft's own guidance that DISM/SFC/service-reset paths
    do not mandate a restart."""
    lines = ["SUMMARY OF FINDINGS", "=" * 40]
    all_clean = True
    needs_reboot = False

    for r in results:
        out, rc, name, sid = r["output"], r["rc"], r["step"], r["id"]

        if sid == "analyze":
            if contains_any(out, KW["cleanup_yes"]):
                lines.append("• Analyze: component store cleanup is RECOMMENDED.")
            elif contains_any(out, KW["cleanup_no"]):
                lines.append("• Analyze: component store is tidy, no cleanup needed.")
            else:
                lines.append(f"• Analyze: completed (exit code {rc}).")

        elif sid == "cleanup":
            if out == "SKIPPED_NOT_NEEDED":
                lines.append("• Cleanup: skipped — not needed.")
            elif rc == 0:
                lines.append("• Cleanup: component store cleaned up, disk space reclaimed.")
            else:
                lines.append(f"• Cleanup: finished with exit code {rc} — check the log.")
                all_clean = False

        elif sid == "restore":
            if contains_any(out, KW["dism_fixed"]):
                lines.append("• Restore health: corruption was FOUND and REPAIRED.")
                all_clean = False
            elif contains_any(out, KW["dism_ok"]) and rc == 0:
                lines.append("• Restore health: image is healthy, nothing to repair.")
            else:
                lines.append(f"• Restore health: finished with exit code {rc} — check the log.")
                all_clean = False

        elif sid == "sfc":
            if contains_any(out, KW["sfc_failed"]):
                lines.append("• SFC: corrupt files found, SOME COULD NOT BE FIXED (see CBS.log).")
                all_clean = False
            elif contains_any(out, KW["sfc_fixed"]):
                lines.append("• SFC: corrupt files were found and successfully repaired.")
                all_clean = False
            elif contains_any(out, KW["sfc_clean"]):
                lines.append("• SFC: no integrity violations found.")
            else:
                lines.append(f"• SFC: finished with exit code {rc} — check the log.")
                all_clean = False

        elif sid == "chkdsk":
            if contains_any(out, KW["chk_errors"]):
                lines.append("• CHKDSK: errors were found on the disk — run 'chkdsk C: /spotfix'.")
                all_clean = False
            elif contains_any(out, KW["chk_clean"]) or rc == 0:
                lines.append("• CHKDSK: file system is healthy, no problems found.")
            else:
                lines.append(f"• CHKDSK: finished with exit code {rc} — check the log.")
                all_clean = False

        elif sid == "wureset":
            if out == "SKIPPED_PENDING":
                lines.append("• WU Reset: skipped — a servicing reboot is pending; "
                             "restart the PC first, then run it again.")
                all_clean = False
                needs_reboot = True        # a reboot is already pending regardless of us
            elif rc == 0:
                mode = "AGGRESSIVE" if "AGGRESSIVE" in out else "standard"
                lines.append(f"• WU Reset: components reset ({mode}, reversible backups kept) "
                             "— reboot, then retry Windows Update.")
                all_clean = False
                needs_reboot = True         # Microsoft: reboot before retrying the update
            else:
                lines.append(f"• WU Reset: finished with exit code {rc} — check the log.")
                all_clean = False

        elif sid == "search":
            m = re.search(r"(\d+) setting\(s\) changed", out)
            if rc == 0 and m:
                n = int(m.group(1))
                lines.append(f"• Search fix: {n} setting(s) changed — the blank/slow "
                             "search box now opens instantly (applied, no reboot)."
                             if n else
                             "• Search fix: already configured — the search box "
                             "is already set to render locally.")
            else:
                lines.append(f"• Search fix: finished with exit code {rc} — check the log.")
                all_clean = False

        elif sid == "flushdns":
            if rc == 0:
                lines.append("• Flush DNS: resolver cache cleared.")
            else:
                lines.append(f"• Flush DNS: finished with exit code {rc} — check the log.")
                all_clean = False

        elif sid == "tempfiles":
            m = re.search(r"Deleted (\d+) temp item\(s\), freed ([\d.]+) MB; (\d+)", out)
            if rc == 0 and m:
                lines.append(f"• Temp files: {m.group(1)} item(s) deleted, "
                             f"{m.group(2)} MB freed ({m.group(3)} in use, skipped).")
            else:
                lines.append(f"• Temp files: finished with exit code {rc} — check the log.")
                all_clean = False

        elif sid == "emptydirs":
            m = re.search(r"Removed (\d+)", out)
            if rc == 0 and m:
                n = int(m.group(1))
                lines.append(f"• Empty folders: {n} leftover empty folder(s) removed."
                             if n else
                             "• Empty folders: none found — already tidy.")
            else:
                lines.append(f"• Empty folders: finished with exit code {rc} — check the log.")
                all_clean = False

        elif sid == "defender":
            # NOT_FOUND / DISABLED are "not applicable" outcomes, not issues —
            # neither one should spoil the 100%-CLEAN verdict, matching how
            # a skipped-not-needed Cleanup step is treated above. A genuine
            # scan failure (any other non-zero exit code) does count.
            if out == "NOT_FOUND":
                lines.append("• Defender quick scan: MpCmdRun.exe not found — "
                             "skipped (Defender may not be installed).")
            elif out == "DISABLED":
                lines.append("• Defender quick scan: Windows Defender is disabled "
                             "— skipped (not applicable).")
            elif rc == 0:
                lines.append("• Defender quick scan: completed, no errors running the scan.")
            else:
                lines.append(f"• Defender quick scan: finished with exit code {rc} — check the log.")
                all_clean = False

        elif sid == "startup_watch":
            m = re.search(r"baseline=(\d+); new_services=(\d+); new_tasks=(\d+)", out)
            if rc == 0 and m:
                baseline_n, new_svc, new_task = int(m.group(1)), int(m.group(2)), int(m.group(3))
                new_total = new_svc + new_task
                if new_total:
                    lines.append(f"• Startup Watch: {new_total} new auto-starting item(s) found "
                                 f"since last check ({new_svc} service(s), {new_task} scheduled "
                                 "task(s)) — see the log for details.")
                    all_clean = False
                else:
                    lines.append(f"• Startup Watch: no new auto-starting items since last check "
                                 f"({baseline_n} tracked total).")
            else:
                lines.append(f"• Startup Watch: finished with exit code {rc} — check the log.")
                all_clean = False

        elif sid == "diag":
            m = re.search(r"CBS unrepairable=(\d+)", out)
            n = int(m.group(1)) if m else 0
            if n:
                lines.append(f"• Diagnostics: CBS.log lists {n} file(s) SFC could not repair "
                             "— details in the log/report.")
                all_clean = False
            else:
                lines.append("• Diagnostics: no unrepairable corruption recorded in CBS.log.")
            if "SetupDiag=failure" in out:
                lines.append("• Diagnostics: a failed feature-update attempt was recorded "
                             "(SetupDiag) — details in the log/report.")

    lines.append("=" * 40)
    if all_clean:
        lines.append("RESULT: the system is 100% CLEAN — no errors. ✔")
    elif needs_reboot:
        lines.append("RESULT: issues were found and/or repaired — a reboot is recommended.")
    else:
        lines.append("RESULT: issues were found and/or repaired — no reboot is needed.")
    return "\n".join(lines), needs_reboot


def save_report(log_text: str, summary: str) -> str:
    """Write the summary + full log to a timestamped file on the Desktop
    (falls back to the app folder if no Desktop is found). Returns the path."""
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
    desktop = os.path.join(os.environ.get("USERPROFILE", ""), "Desktop")
    folder = desktop if os.path.isdir(desktop) else os.path.dirname(os.path.abspath(sys.argv[0]))
    path = os.path.join(folder, f"SystemRepair_{stamp}.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"{APP_NAME} v{APP_VERSION} — report\n")
        f.write(f"Created by {APP_AUTHOR}\n")
        f.write(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write(summary + "\n\n")
        f.write("FULL LOG\n" + "=" * 40 + "\n")
        f.write(log_text)
    return path


# ----------------------------------------------------------------------------
# A simple vector wrench (open-end spanner) glyph, drawn on a Canvas and
# rotated by hand (no PIL dependency, keeps the single-file build). Local
# coordinate space is centered at (0, 0): the open-jaw head sits at negative
# y, a slim tapered handle runs down through positive y to a hang-hole at the
# tip — matching a real open-end wrench's silhouette (jaw + handle + hole),
# not just an abstract blob. Each animation frame rotates every point by the
# current angle and re-draws — same technique as the per-step spinner arc,
# just a bigger, recognizable shape instead of a plain arc.
#
# v1.22: reverted to this hand-drawn vector wrench from the brief v1.14-v1.21
# photo-based version (real turntable-render frames embedded as base64 PNG).
# That approach was dropped before the first public release because the
# source video's rights/provenance were unclear (it carried an embedded
# AI-generation signature) — not worth the risk for an open-source repo.
# This vector wrench has no such question: every point below is hand-
# authored, and the shape is the v1.13 asymmetric adjustable-wrench redesign
# (the v1.7 symmetric open-end-spanner ring read as "cheap"/generic; a real
# adjustable wrench's head is ASYMMETRIC — a big fixed jaw with a diagonal
# top edge, a narrow V-notch "mouth", and a shorter, squarer moving-jaw
# block). Still pure Canvas polygons/lines — the realism comes from shape +
# a simple highlight/shadow tint pair (see _draw_wrench), not from any
# bitmap asset.
# ----------------------------------------------------------------------------

# Handle: wider where it meets the head, tapering slightly toward the
# hang-hole, with a thin lighter "highlight" strip drawn on top of it for a
# metallic sheen (drawn in a tint of whatever the current wrench colour is,
# so idle/running/finished all still read at a glance — see _draw_wrench).
WRENCH_HANDLE = [(-8, -8), (8, -8), (6, 23), (-6, 23)]
WRENCH_HANDLE_HIGHLIGHT = [(-1.6, -7), (1.6, -7), (1, 20), (-1, 20)]
WRENCH_RING_CENTER = (0, 27)
WRENCH_RING_OUTER_R = 6.2
WRENCH_RING_INNER_R = 3.3

# Head: one hand-authored silhouette, clockwise from the bottom-left where
# it meets the handle. A big fixed jaw occupies the left/top with a
# DIAGONAL top edge (not a rounded dome — this is what reads as a crisp,
# mechanical wrench jaw rather than a rounded blob), a narrow V-notch (the
# wrench's "mouth") cuts inward, then a shorter, squarer moving-jaw block
# sits on the right before necking back down to the handle.
WRENCH_HEAD = [
    (-9, -8),    # bottom-left, meets handle
    (-11, -13),  # left shoulder, bulging out
    (-9, -20),   # up the left side
    (-6, -26),   # lower-left of the diagonal top edge
    (0, -30),    # top-left peak — the diagonal edge starts here
    (7, -24),    # sweeps diagonally down-right to the notch (crisp jaw top)
    (2, -18),    # notch: deepest (concave) point of the mouth gap
    (8, -16),    # across the gap: inner top corner of the moving jaw
    (12, -19),   # moving jaw's outer top corner
    (13.5, -13), # moving jaw's widest point, right side
    (11, -8),    # bottom-right, meets handle
]

# Worm-gear adjustment screw: a small, tight cluster of ticks centered in the
# throat below the mouth (not spanning the whole head — a real adjustable
# wrench's worm screw is a compact roller, not a wide ladder), drawn in a
# darker tint (see _draw_wrench) so it reads as a recessed mechanical detail.
WRENCH_GEAR_TICKS = [((0, y), (6, y)) for y in (-15, -13, -11)]


def _rotate_points(local_pts, angle, cx, cy, scale):
    c, s = math.cos(angle), math.sin(angle)
    flat = []
    for x, y in local_pts:
        x, y = x * scale, y * scale
        flat.extend([cx + x * c - y * s, cy + x * s + y * c])
    return flat


def _project_points(local_pts, xscale, yscale, cx, cy):
    """Independent x/y scaling (no rotation) — used to fake a spin around
    the wrench's own vertical/long axis: xscale oscillates with cos(phase)
    while yscale stays constant, so the shape foreshortens to an edge-on
    sliver at the quarter-turns and widens back out, the way a real object
    looks turning on its own axis — instead of spinning flat in the picture
    plane like a clock hand."""
    flat = []
    for x, y in local_pts:
        flat.extend([cx + x * xscale, cy + y * yscale])
    return flat



def _lerp_color(c_from, c_to, t):
    """Linear-interpolate two '#rrggbb' colours at t in [0, 1] — used for the
    short amber-to-green colour pulse on a clean finish."""
    def _rgb(c):
        return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)
    r1, g1, b1 = _rgb(c_from)
    r2, g2, b2 = _rgb(c_to)
    r = round(r1 + (r2 - r1) * t)
    g = round(g1 + (g2 - g1) * t)
    b = round(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


class ToolTip:
    """Minimal, dependency-free hover tooltip: a small themed borderless
    Toplevel that appears near the widget after a short hover delay and
    disappears on leave/click. `text_func` is called fresh each time the
    tip is shown (not once at construction) so it always reflects the
    current language, even if the user switched languages mid-hover."""
    def __init__(self, widget, text_func, delay=450):
        self.widget = widget
        self.text_func = text_func
        self.delay = delay
        self._after_id = None
        self._tip = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None):
        self._cancel_schedule()
        self._after_id = self.widget.after(self.delay, self._show)

    def _cancel_schedule(self):
        if self._after_id is not None:
            self.widget.after_cancel(self._after_id)
            self._after_id = None

    def _show(self):
        self._after_id = None
        if self._tip is not None:
            return
        text = self.text_func()
        if not text:
            return
        x = self.widget.winfo_rootx() + 8
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        tip.wm_geometry(f"+{x}+{y}")
        try:
            tip.attributes("-topmost", True)
        except Exception:
            pass
        tk.Label(tip, text=text, justify="left", bg=FIELD, fg=FG,
                 font=("Segoe UI", 8), padx=8, pady=6, relief="solid",
                 borderwidth=1, highlightthickness=0, wraplength=320).pack()
        self._tip = tip

    def _hide(self, _event=None):
        self._cancel_schedule()
        if self._tip is not None:
            self._tip.destroy()
            self._tip = None


# ----------------------------------------------------------------------------
# GUI
# ----------------------------------------------------------------------------

class RepairApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME}  v{APP_VERSION}")
        self.geometry("860x850")     # +60px: the wrench box grew 90px -> 150px
        self.minsize(780, 700)
        self.configure(bg=BG)

        # window / taskbar icon (embedded PNG)
        try:
            self._icon = tk.PhotoImage(data=ICON_B64)
            self.iconphoto(True, self._icon)
        except Exception:
            self._icon = None

        self._init_style()

        self.q = queue.Queue()
        self.current_step = 0
        self.selected_count = 1
        self._current_step_disp = ""   # translated display name of the running step
        self.lang = "en"               # default language (user can switch)
        self.running = False           # true while a repair run is in progress
        self._start_mode = "start"     # "start" or "again" — for retranslation

        # --- bottom first, so the log can never push it out of view -------
        footer = tk.Frame(self, bg=BG)
        footer.pack(side="bottom", fill="x")
        self.footer_lbl = tk.Label(footer, bg=BG, fg=MUTED, font=("Segoe UI", 8))
        self.footer_lbl.pack(side="left", padx=16, pady=(0, 10))

        btns = tk.Frame(self, bg=BG)
        btns.pack(side="bottom", fill="x", padx=16, pady=10)
        self.start_btn = tk.Button(
            btns, text=self.t("btn_start"), command=self.start,
            bg=ACCENT, fg="#1b1d23", activebackground="#ffb840",
            activeforeground="#1b1d23", relief="flat",
            font=("Segoe UI", 11, "bold"), padx=18, pady=8, cursor="hand2")
        self.start_btn.pack(side="left")
        self.quit_btn = tk.Button(btns, text=self.t("btn_quit"), command=self.destroy,
                  bg=PANEL, fg=FG, activebackground="#31343f",
                  activeforeground=FG, relief="flat",
                  font=("Segoe UI", 10), padx=18, pady=8,
                  cursor="hand2")
        self.quit_btn.pack(side="right")
        # "Open Report" / "Copy Summary" appear here, to Quit's left, once a
        # run finishes and a report was actually saved — no popup dialog to
        # dismiss first. Created now but not packed until there's a report;
        # see _show_report_buttons / _hide_report_buttons.
        self._last_report_path = None
        self._last_report_summary = None
        self.copy_summary_btn = tk.Button(
            btns, text=self.t("btn_copy_summary"), command=self._copy_summary_from_bar,
            bg=PANEL, fg=FG, activebackground="#31343f", activeforeground=ACCENT,
            relief="flat", font=("Segoe UI", 10), padx=14, pady=8, cursor="hand2")
        self.open_report_btn = tk.Button(
            btns, text=self.t("btn_open_report"), command=self._open_report_from_bar,
            bg=PANEL, fg=FG, activebackground="#31343f", activeforeground=ACCENT,
            relief="flat", font=("Segoe UI", 10), padx=14, pady=8, cursor="hand2")

        # --- header (title + status on the left, language picker on the right)
        header = tk.Frame(self, bg=BG)
        header.pack(fill="x", padx=18, pady=(16, 6))
        if self._icon:
            tk.Label(header, image=self._icon, bg=BG).pack(side="left", padx=(0, 10))
        titles = tk.Frame(header, bg=BG)
        titles.pack(side="left")
        self.title_lbl = tk.Label(titles, text=self.t("header_title"), bg=BG, fg=FG,
                                  font=("Segoe UI", 16, "bold"))
        self.title_lbl.pack(anchor="w")
        self.step_label = tk.Label(titles, text=self.t("ready"),
                                   bg=BG, fg=ACCENT, font=("Segoe UI", 10))
        self.step_label.pack(anchor="w")

        # right side of the header: language picker, with Info button to its right
        right = tk.Frame(header, bg=BG)
        right.pack(side="right", anchor="n")
        langbox = tk.Frame(right, bg=BG)
        langbox.pack(side="left", anchor="n")
        self.lang_lbl = tk.Label(langbox, text=self.t("lang_label"), bg=BG, fg=MUTED,
                                 font=("Segoe UI", 8, "bold"))
        self.lang_lbl.pack(anchor="e")
        self.lang_var = tk.StringVar(value=LANGUAGES[0][0])
        self.lang_combo = ttk.Combobox(
            langbox, textvariable=self.lang_var, state="readonly", width=12,
            values=[name for name, _code in LANGUAGES], style="Lang.TCombobox")
        self.lang_combo.pack(anchor="e", pady=(2, 0))
        self.lang_combo.bind("<<ComboboxSelected>>", self._on_language_change)
        self.info_btn = tk.Button(
            right, text=self.t("btn_info"), command=self.show_info,
            bg=PANEL, fg=FG, activebackground="#31343f", activeforeground=ACCENT,
            relief="flat", font=("Segoe UI", 10), padx=16, pady=6, cursor="hand2")
        self.info_btn.pack(side="left", anchor="n", padx=(10, 0), pady=(14, 0))
        self.debloat_btn = tk.Button(
            right, text=self.t("btn_debloat"), command=self.show_debloat_panel,
            bg=PANEL, fg=FG, activebackground="#31343f", activeforeground=ACCENT,
            relief="flat", font=("Segoe UI", 10), padx=16, pady=6, cursor="hand2")
        self.debloat_btn.pack(side="left", anchor="n", padx=(10, 0), pady=(14, 0))

        # thin amber accent line separating the header from the rest of the UI
        tk.Frame(self, bg=ACCENT, height=2).pack(fill="x", padx=18, pady=(0, 8))

        # --- step selection panel, with the wrench animation to its right ---
        stepsrow = tk.Frame(self, bg=BG)
        stepsrow.pack(fill="x", padx=18, pady=(0, 0))

        sel = tk.Frame(stepsrow, bg=PANEL, padx=18, pady=14)
        sel.pack(side="left", fill="both", expand=True)
        hdr_row = tk.Frame(sel, bg=PANEL)
        hdr_row.pack(fill="x", pady=(0, 4))
        self.steps_hdr_lbl = tk.Label(hdr_row, text=self.t("steps_hdr"), bg=PANEL, fg=MUTED,
                                      font=("Segoe UI", 8, "bold"))
        self.steps_hdr_lbl.pack(side="left")
        self.deselect_all_btn = tk.Button(
            hdr_row, text=self.t("btn_deselect_all"), command=self._deselect_all,
            bg=PANEL, fg=MUTED, activebackground=PANEL, activeforeground=ACCENT,
            relief="flat", font=("Segoe UI", 8, "underline"), bd=0, cursor="hand2")
        self.deselect_all_btn.pack(side="right")
        self.select_all_btn = tk.Button(
            hdr_row, text=self.t("btn_select_all"), command=self._select_all,
            bg=PANEL, fg=MUTED, activebackground=PANEL, activeforeground=ACCENT,
            relief="flat", font=("Segoe UI", 8, "underline"), bd=0, cursor="hand2")
        self.select_all_btn.pack(side="right", padx=(0, 10))
        self.defaults_btn = tk.Button(
            hdr_row, text=self.t("btn_recommended"), command=self._apply_recommended_defaults,
            bg=PANEL, fg=MUTED, activebackground=PANEL, activeforeground=ACCENT,
            relief="flat", font=("Segoe UI", 8, "underline"), bd=0, cursor="hand2")
        self.defaults_btn.pack(side="right", padx=(0, 10))
        self.step_vars = []
        self.step_checks = []
        self.step_lights = []          # one small canvas per step: spinner / check
        self.step_tooltips = []        # ToolTip instances, one per checkbox
        for step in STEPS:
            row = tk.Frame(sel, bg=PANEL)
            row.pack(fill="x")
            var = tk.BooleanVar(value=step.get("default", True))
            cb = tk.Checkbutton(
                row, text=self.t("name_" + step["id"]), variable=var,
                bg=PANEL, fg=FG, selectcolor=FIELD,
                disabledforeground=DISABLED,
                activebackground=PANEL, activeforeground=ACCENT,
                font=("Segoe UI", 9), anchor="w", cursor="hand2",
                highlightthickness=0)
            cb.pack(side="left")
            if step.get("slow") or step["id"] in ("wureset", "search", "defender"):
                cb.config(command=lambda s=step, v=var: self._trigger_step_confirm(s, v))
            def _tip_text(sid=step["id"]):
                return self.t("tip_" + sid)
            self.step_tooltips.append(ToolTip(cb, _tip_text))
            light = tk.Canvas(row, width=18, height=18, bg=PANEL,
                              highlightthickness=0)
            light.pack(side="left", padx=(6, 0))
            self.step_vars.append(var)
            self.step_checks.append(cb)
            self.step_lights.append(light)

        # spinner state (animated on the canvas of the running step)
        self._spinner_light = None
        self._spinner_angle = 0
        self._spinner_job = None
        self.selected_indices = []     # maps worker step index -> STEPS index
        self.wu_aggressive = False     # chosen when the WU Reset box is ticked

        # --- big wrench animation, to the right of the step list ------------
        # Slightly lighter panel shade + a thin border sets this box visually
        # apart from the plain step-list panel next to it.
        self.wrenchbox = tk.Frame(stepsrow, bg=PANEL2, width=150,
                                  highlightthickness=1, highlightbackground=TROUGH)
        self.wrenchbox.pack(side="right", fill="y", padx=(10, 0))
        self.wrenchbox.pack_propagate(False)
        self.wrench_canvas = tk.Canvas(self.wrenchbox, bg=PANEL2, highlightthickness=0)
        self.wrench_canvas.pack(fill="both", expand=True)
        self._wrench_angle = 0
        self._wrench_job = None
        self._breathe_job = None       # idle "breathing" scale-wobble loop
        self._breathe_phase = 0.0
        self._pulse_job = None         # amber->green colour pulse on clean finish
        self.update_idletasks()         # so winfo_width/height are accurate below
        self._draw_wrench(0, MUTED)     # idle state: a still, muted wrench
        self._start_breathing(MUTED)    # ... with a very subtle idle breathe

        # --- progress panel -------------------------------------------------
        bars = tk.Frame(self, bg=PANEL, padx=18, pady=16)
        bars.pack(fill="x", padx=18, pady=10)
        self.current_hdr_lbl = tk.Label(bars, text=self.t("current_hdr"), bg=PANEL, fg=MUTED,
                                        font=("Segoe UI", 8, "bold"))
        self.current_hdr_lbl.grid(row=0, column=0, sticky="w")
        self.step_bar = ttk.Progressbar(bars, maximum=100, style="Amber.Horizontal.TProgressbar")
        self.step_bar.grid(row=1, column=0, sticky="ew", pady=(2, 10))
        self.overall_hdr_lbl = tk.Label(bars, text=self.t("overall_hdr"), bg=PANEL, fg=MUTED,
                                        font=("Segoe UI", 8, "bold"))
        self.overall_hdr_lbl.grid(row=2, column=0, sticky="w")
        self.total_bar = ttk.Progressbar(bars, maximum=100, style="Amber.Horizontal.TProgressbar")
        self.total_bar.grid(row=3, column=0, sticky="ew", pady=(2, 0))
        self.pct_label = tk.Label(bars, text="0 %", bg=PANEL, fg=ACCENT,
                                  font=("Segoe UI", 30, "bold"))
        self.pct_label.grid(row=0, column=1, rowspan=4, padx=(20, 6))
        bars.columnconfigure(0, weight=1)

        # --- log (packed LAST: it absorbs remaining space) -------------------
        logframe = tk.Frame(self, bg=BG)
        logframe.pack(fill="both", expand=True, padx=18, pady=(0, 6))
        self.log = tk.Text(logframe, wrap="word", state="disabled",
                           font=("Consolas", 9), bg=FIELD, fg="#c9ccd4",
                           insertbackground=FG, relief="flat",
                           highlightthickness=1, highlightbackground=TROUGH)
        scroll = ttk.Scrollbar(logframe, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.log.tag_configure("good", foreground=GOOD)
        self.log.tag_configure("accent", foreground=ACCENT)

        self.retranslate()             # set the footer + any remaining text

    # ------------------------------------------------------------------
    def _init_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Amber.Horizontal.TProgressbar",
                        troughcolor=TROUGH, bordercolor=TROUGH,
                        background=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT,
                        thickness=16)
        # Flat scrollbar, no arrow buttons — a real layout swap (the
        # up/down-arrow elements are removed from the widget tree entirely,
        # not just hidden, so there's no dead click-zone left behind). A
        # slim "pill" thumb carries a subtle warm tint at rest (a whisper of
        # the amber theme, not flat grey) that brightens on hover and goes
        # full amber while dragging — three states instead of the old
        # on/off amber highlight.
        style.layout("Vertical.TScrollbar", [
            ("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
                ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"}),
            ]}),
        ])
        style.configure("Vertical.TScrollbar",
                        troughcolor=FIELD, background=_lerp_color(TROUGH, ACCENT, 0.18),
                        bordercolor=FIELD, borderwidth=0,
                        relief="flat", width=10)
        style.map("Vertical.TScrollbar",
                  background=[("pressed", ACCENT),
                              ("active", _lerp_color(TROUGH, ACCENT, 0.55))])
        # dark language dropdown. A readonly ttk.Combobox draws its text through
        # the 'readonly' state, so plain configure() is ignored — the colours
        # must come from a state map. The popup list is a Tk Listbox, coloured
        # separately via the option database (set before the widget is built).
        style.configure("Lang.TCombobox", arrowcolor=ACCENT, bordercolor=TROUGH,
                        lightcolor=TROUGH, darkcolor=TROUGH)
        style.map("Lang.TCombobox",
                  fieldbackground=[("readonly", FIELD)],
                  background=[("readonly", PANEL)],
                  foreground=[("readonly", FG)],
                  arrowcolor=[("readonly", ACCENT)],
                  selectbackground=[("readonly", FIELD)],
                  selectforeground=[("readonly", FG)])
        self.option_add("*TCombobox*Listbox.background", FIELD)
        self.option_add("*TCombobox*Listbox.foreground", FG)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", "#1b1d23")
        self.option_add("*TCombobox*Listbox.font", ("Segoe UI", 9))

    # ---- translation helpers ---------------------------------------------
    def t(self, key, **fmt):
        return tr(key, self.lang, **fmt)

    def _step_status_text(self, pct):
        """'Running step X/Y: [name] ... (pct%)' — the percentage is plain
        digits (no translation needed), appended onto the translated
        status_step string so the placeholder/format-string contract for
        status_step itself doesn't change."""
        base = self.t("status_step", n=self.current_step + 1,
                      total=self.selected_count, name=self._current_step_disp)
        return f"{base} … ({pct:.0f}%)"

    def _on_language_change(self, _event=None):
        if self.running:               # locked while a run is in progress
            return
        chosen = self.lang_var.get()
        for name, code in LANGUAGES:
            if name == chosen:
                self.lang = code
                break
        self.retranslate()

    def retranslate(self):
        """Re-apply every piece of interface text in the current language."""
        self.footer_lbl.config(
            text=f"{APP_NAME}  v{APP_VERSION}  —  {self.t('footer_by')} {APP_AUTHOR}")
        self.title_lbl.config(text=self.t("header_title"))
        self.lang_lbl.config(text=self.t("lang_label"))
        self.steps_hdr_lbl.config(text=self.t("steps_hdr"))
        self.select_all_btn.config(text=self.t("btn_select_all"))
        self.deselect_all_btn.config(text=self.t("btn_deselect_all"))
        self.defaults_btn.config(text=self.t("btn_recommended"))
        self.current_hdr_lbl.config(text=self.t("current_hdr"))
        self.overall_hdr_lbl.config(text=self.t("overall_hdr"))
        self.info_btn.config(text=self.t("btn_info"))
        self.debloat_btn.config(text=self.t("btn_debloat"))
        self.quit_btn.config(text=self.t("btn_quit"))
        self.copy_summary_btn.config(text=self.t("btn_copy_summary"))
        self.open_report_btn.config(text=self.t("btn_open_report"))
        self.start_btn.config(
            text=self.t("btn_again" if self._start_mode == "again" else "btn_start"))
        for step, cb in zip(STEPS, self.step_checks):
            cb.config(text=self.t("name_" + step["id"]))
        if not self.running:           # don't stomp a live status line
            self.step_label.config(text=self.t("ready"), fg=ACCENT)

    # ---- per-step status lights (spinner while running, check when done) --
    def _warn_slow(self, step, var):
        if var.get():
            messagebox.showinfo(APP_NAME,
                                self.t("slow_warn", name=self.t("name_" + step["id"])))

    def _confirm_wureset(self, var):
        if not var.get():
            return
        ans = messagebox.askyesnocancel(APP_NAME, self.t("wu_confirm"))
        if ans is None:
            var.set(False)
        else:
            self.wu_aggressive = bool(ans)

    def _confirm_search(self, var):
        if not var.get():
            return
        messagebox.showinfo(APP_NAME, self.t("search_confirm"))

    def _confirm_defender(self, var):
        if not var.get():
            return
        messagebox.showinfo(APP_NAME, self.t("defender_confirm"))

    def _trigger_step_confirm(self, step, var):
        """Shared dispatch for a step's own confirm/warn dialog — used both by
        that step's checkbox and by _select_all, so bulk-selecting never
        silently skips a confirmation a manual click would have shown."""
        if step.get("slow"):
            self._warn_slow(step, var)
        elif step["id"] == "wureset":
            self._confirm_wureset(var)
        elif step["id"] == "search":
            self._confirm_search(var)
        elif step["id"] == "defender":
            self._confirm_defender(var)

    def _select_all(self):
        for step, var in zip(STEPS, self.step_vars):
            var.set(True)
            self._trigger_step_confirm(step, var)

    def _deselect_all(self):
        for var in self.step_vars:
            var.set(False)

    def _apply_recommended_defaults(self):
        """Reset every step to its STEPS-defined 'default' — the same
        sensible-defaults set the app already ships with (Analyze, Restore
        health, Component cleanup, Flush DNS, Temp cleanup, Empty folders,
        Diagnostics ON; SFC/CHKDSK/WU Reset/Search Fix OFF). Reads
        step["default"] rather than a separately hardcoded list, so this can
        never drift out of sync with the actual defaults."""
        for step, var in zip(STEPS, self.step_vars):
            want = step.get("default", True)
            var.set(want)
            if want:
                self._trigger_step_confirm(step, var)

    def show_info(self):
        """A simple, themed 'what does this app do' panel in the chosen language."""
        win = tk.Toplevel(self)
        win.title(self.t("info_title"))
        win.configure(bg=BG)
        win.geometry("640x600")
        win.minsize(480, 400)
        win.transient(self)
        if self._icon:
            try:
                win.iconphoto(True, self._icon)
            except Exception:
                pass
        tk.Label(win, text=self.t("info_title"), bg=BG, fg=ACCENT,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=16, pady=(14, 6))
        body = tk.Frame(win, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        txt = tk.Text(body, wrap="word", bg=FIELD, fg=FG, relief="flat",
                      font=("Segoe UI", 10), padx=12, pady=12,
                      highlightthickness=1, highlightbackground=TROUGH)
        sb = ttk.Scrollbar(body, command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        txt.insert("1.0", self.t("info_body"))
        txt.config(state="disabled")
        tk.Button(win, text=self.t("btn_quit"), command=win.destroy,
                  bg=ACCENT, fg="#1b1d23", activebackground="#ffb840",
                  activeforeground="#1b1d23", relief="flat",
                  font=("Segoe UI", 10, "bold"), padx=18, pady=6,
                  cursor="hand2").pack(pady=(0, 14))
        win.bind("<Escape>", lambda _e: win.destroy())

    # ---- Bloatware Prevention panel (v1.17) --------------------------------
    def show_debloat_panel(self):
        """A scrollable list of Windows default settings that can lead to
        unwanted software being installed without asking. Each row is a live
        toggle — checking it writes the recommended DWORD immediately;
        unchecking it deletes the value, restoring the real Windows default
        (not a guessed 'on' number). See BLOAT_TOGGLES for the researched,
        cross-verified settings themselves."""
        win = tk.Toplevel(self)
        win.title(self.t("debloat_title"))
        win.configure(bg=BG)
        win.geometry("700x780")
        win.minsize(560, 480)
        win.transient(self)
        if self._icon:
            try:
                win.iconphoto(True, self._icon)
            except Exception:
                pass

        tk.Label(win, text=self.t("debloat_title"), bg=BG, fg=ACCENT,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=16, pady=(14, 4))
        tk.Label(win, text=self.t("debloat_intro"), bg=BG, fg=MUTED, font=("Segoe UI", 9),
                 wraplength=660, justify="left").pack(anchor="w", padx=16, pady=(0, 10))

        bulk = tk.Frame(win, bg=BG)
        bulk.pack(fill="x", padx=16, pady=(0, 8))
        tk.Button(bulk, text=self.t("btn_apply_safe"), command=self._debloat_apply_all_safe,
                  bg=ACCENT, fg="#1b1d23", activebackground="#ffb840", activeforeground="#1b1d23",
                  relief="flat", font=("Segoe UI", 9, "bold"), padx=12, pady=6,
                  cursor="hand2").pack(side="left")
        tk.Button(bulk, text=self.t("btn_restore_defaults"), command=self._debloat_restore_all,
                  bg=PANEL, fg=FG, activebackground="#31343f", activeforeground=ACCENT,
                  relief="flat", font=("Segoe UI", 9), padx=12, pady=6,
                  cursor="hand2").pack(side="left", padx=(8, 0))

        body = tk.Frame(win, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        canvas = tk.Canvas(body, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(body, command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        inner = tk.Frame(canvas, bg=BG)
        inner_id = canvas.create_window((0, 0), window=inner, anchor="nw")

        def _on_inner_configure(_e=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
        inner.bind("<Configure>", _on_inner_configure)

        def _on_canvas_configure(e):
            canvas.itemconfig(inner_id, width=e.width)
        canvas.bind("<Configure>", _on_canvas_configure)

        self._debloat_vars = {}
        self._debloat_status_labels = {}
        for item in BLOAT_TOGGLES:
            row = tk.Frame(inner, bg=PANEL, padx=12, pady=10)
            row.pack(fill="x", pady=(0, 8))
            top = tk.Frame(row, bg=PANEL)
            top.pack(fill="x")
            applied = _bloat_toggle_applied(item)
            var = tk.BooleanVar(value=applied)
            self._debloat_vars[item["id"]] = var
            tk.Checkbutton(
                top, text=self.t("name_" + item["id"]), variable=var,
                command=lambda it=item, v=var: self._on_debloat_toggle(it, v),
                bg=PANEL, fg=FG, selectcolor=FIELD, activebackground=PANEL,
                activeforeground=ACCENT, font=("Segoe UI", 10, "bold"),
                anchor="w", cursor="hand2", highlightthickness=0).pack(side="left")
            badge_text = self.t("debloat_safe_badge") if item["safe"] else self.t("debloat_optional_badge")
            badge_color = GOOD if item["safe"] else MUTED
            tk.Label(top, text=badge_text, bg=PANEL, fg=badge_color,
                     font=("Segoe UI", 8, "bold")).pack(side="right")
            # explicit, unambiguous live state — not just the checkbox itself,
            # since "checked" next to a label describing the risky Windows
            # BEHAVIOUR (not the protection) reads ambiguously at a glance
            status_lbl = tk.Label(top, bg=PANEL, font=("Segoe UI", 8, "bold"))
            status_lbl.pack(side="right", padx=(0, 10))
            self._debloat_status_labels[item["id"]] = status_lbl
            self._set_debloat_status_label(item["id"], applied)
            tk.Label(row, text=self.t("desc_" + item["id"]), bg=PANEL, fg=MUTED,
                     font=("Segoe UI", 9), wraplength=600,
                     justify="left").pack(anchor="w", pady=(4, 0))

        tk.Button(win, text=self.t("btn_quit"), command=win.destroy,
                  bg=ACCENT, fg="#1b1d23", activebackground="#ffb840",
                  activeforeground="#1b1d23", relief="flat",
                  font=("Segoe UI", 10, "bold"), padx=18, pady=6,
                  cursor="hand2").pack(pady=(0, 14))
        win.bind("<Escape>", lambda _e: win.destroy())

    def _set_debloat_status_label(self, item_id, applied):
        lbl = self._debloat_status_labels.get(item_id)
        if lbl is None:
            return
        if applied:
            lbl.config(text=self.t("debloat_status_blocked"), fg=GOOD)
        else:
            lbl.config(text=self.t("debloat_status_default"), fg=MUTED)

    def _on_debloat_toggle(self, item, var):
        try:
            _apply_bloat_toggle(item, var.get())
        except Exception as exc:
            messagebox.showwarning(APP_NAME, self.t("debloat_apply_error", err=exc))
            var.set(_bloat_toggle_applied(item))  # reflect what actually happened
        self._set_debloat_status_label(item["id"], var.get())

    def _debloat_apply_all_safe(self):
        for item in BLOAT_TOGGLES:
            if not item["safe"]:
                continue
            try:
                _apply_bloat_toggle(item, True)
            except Exception:
                pass
            applied = _bloat_toggle_applied(item)
            var = self._debloat_vars.get(item["id"])
            if var is not None:
                var.set(applied)
            self._set_debloat_status_label(item["id"], applied)

    def _debloat_restore_all(self):
        for item in BLOAT_TOGGLES:
            try:
                _apply_bloat_toggle(item, False)
            except Exception:
                pass
            applied = _bloat_toggle_applied(item)
            var = self._debloat_vars.get(item["id"])
            if var is not None:
                var.set(applied)
            self._set_debloat_status_label(item["id"], applied)

    def _open_report(self, path):
        try:
            os.startfile(path)
        except Exception as exc:
            messagebox.showwarning(APP_NAME, self.t("open_report_error", err=exc))

    def _open_report_from_bar(self):
        if self._last_report_path:
            self._open_report(self._last_report_path)

    def _copy_summary_from_bar(self):
        if not self._last_report_summary:
            return
        self.clipboard_clear()
        self.clipboard_append(self._last_report_summary)
        # brief non-modal confirmation: flash the button's own label instead
        # of a popup/status widget — nothing to dismiss, nothing blocking.
        original = self.t("btn_copy_summary")
        self.copy_summary_btn.config(text=self.t("btn_copied_flash"))
        self.after(1500, lambda: self.copy_summary_btn.config(text=original))

    def _show_report_buttons(self, path, summary):
        """Reveal Open Report / Copy Summary next to Quit — no popup to
        dismiss first. Packed in this order (after Quit, which was packed
        at construction) so they land to Quit's left: Copy Summary first
        (ends up immediately left of Quit), then Open Report (left of
        that)."""
        self._last_report_path = path
        self._last_report_summary = summary
        if not self.copy_summary_btn.winfo_ismapped():
            self.copy_summary_btn.pack(side="right", padx=(0, 8))
        if not self.open_report_btn.winfo_ismapped():
            self.open_report_btn.pack(side="right", padx=(0, 8))

    def _hide_report_buttons(self):
        self._last_report_path = None
        self._last_report_summary = None
        self.copy_summary_btn.pack_forget()
        self.open_report_btn.pack_forget()

    def _start_spinner(self, light):
        self._spinner_light = light
        if self._spinner_job is None:
            self._spin()

    def _spin(self):
        light = self._spinner_light
        if light is None:
            self._spinner_job = None
            return
        self._spinner_angle = (self._spinner_angle - 25) % 360
        light.delete("all")
        light.create_arc(3, 3, 15, 15, start=self._spinner_angle, extent=280,
                         style="arc", outline=ACCENT, width=2)
        self._spinner_job = self.after(70, self._spin)

    def _stop_spinner(self):
        if self._spinner_job is not None:
            self.after_cancel(self._spinner_job)
            self._spinner_job = None
        if self._spinner_light is not None:
            self._spinner_light.delete("all")
            self._spinner_light = None

    def _mark_step_done(self, steps_idx):
        light = self.step_lights[steps_idx]
        if light is self._spinner_light:
            self._stop_spinner()
        light.delete("all")
        light.create_line(4, 10, 8, 13, fill=GOOD, width=2, capstyle="round")
        light.create_line(8, 13, 14, 5, fill=GOOD, width=2, capstyle="round")
        self.step_checks[steps_idx].config(disabledforeground=GOOD)

    def _reset_step_lights(self):
        self._stop_spinner()
        for light in self.step_lights:
            light.delete("all")
        for cb in self.step_checks:
            cb.config(disabledforeground=DISABLED)

    # ---- big wrench animation, next to the step list -----------------------
    def _draw_wrench(self, phase, color, scale_mult=1.0):
        cv = self.wrench_canvas
        cv.delete("all")
        # winfo_width/height report 1 (Tk's default), not 0, before a window
        # is mapped/realized (e.g. a withdrawn window) — "or 150" alone won't
        # catch that since 1 is truthy, so check explicitly.
        w = cv.winfo_width()
        w = w if w > 1 else 150
        h = cv.winfo_height()
        h = h if h > 1 else 150
        cx, cy = w / 2, h / 2
        scale = (min(w, h) / 57.0) * scale_mult
        # Turning on its own (vertical) axis, not spinning flat like a clock
        # hand: width foreshortens with cos(phase), length stays constant.
        xscale = math.cos(phase) * scale
        yscale = scale

        # Simple two-tone metallic look: a lighter sheen tint and a darker
        # recessed tint, both derived from whatever colour this frame is
        # (MUTED idle / ACCENT running / GOOD finished / mid-pulse) so the
        # existing colour language still reads at a glance — this is shading,
        # not a colour change.
        highlight = _lerp_color(color, "#ffffff", 0.45)
        shadow = _lerp_color(color, "#000000", 0.35)

        cv.create_polygon(_project_points(WRENCH_HANDLE, xscale, yscale, cx, cy),
                          fill=color, outline=color)
        cv.create_polygon(_project_points(WRENCH_HANDLE_HIGHLIGHT, xscale, yscale, cx, cy),
                          fill=highlight, outline=highlight)
        cv.create_polygon(_project_points(WRENCH_HEAD, xscale, yscale, cx, cy),
                          fill=color, outline=color)
        for (x0, y0), (x1, y1) in WRENCH_GEAR_TICKS:
            gx0, gy0, gx1, gy1 = _project_points([(x0, y0), (x1, y1)], xscale, yscale, cx, cy)
            cv.create_line(gx0, gy0, gx1, gy1, fill=shadow, width=1)
        rx, ry = WRENCH_RING_CENTER
        rcx, rcy = cx + rx * xscale, cy + ry * yscale
        outer_rx, outer_ry = WRENCH_RING_OUTER_R * abs(xscale), WRENCH_RING_OUTER_R * yscale
        inner_rx, inner_ry = WRENCH_RING_INNER_R * abs(xscale), WRENCH_RING_INNER_R * yscale
        cv.create_oval(rcx - outer_rx, rcy - outer_ry, rcx + outer_rx, rcy + outer_ry,
                       fill=color, outline=color)
        cv.create_oval(rcx - inner_rx, rcy - inner_ry, rcx + inner_rx, rcy + inner_ry,
                       fill=PANEL2, outline=PANEL2)

    def _start_wrench_spin(self):
        self._stop_breathing()
        self._stop_pulse()
        if self._wrench_job is None:
            self._spin_wrench()

    def _spin_wrench(self):
        self._wrench_angle = (self._wrench_angle + 0.09) % (2 * math.pi)
        self._draw_wrench(self._wrench_angle, ACCENT)
        self._wrench_job = self.after(40, self._spin_wrench)

    def _stop_wrench_spin(self, color=GOOD):
        if self._wrench_job is not None:
            self.after_cancel(self._wrench_job)
            self._wrench_job = None
        self._wrench_angle = 0
        if color == GOOD:
            # a short amber -> green colour pulse to celebrate a clean finish,
            # then settle into the idle breathing loop at green
            self._pulse_wrench_color(ACCENT, GOOD, steps=8, after_color=GOOD)
        else:
            self._draw_wrench(0, color)
            self._start_breathing(color)

    # ---- idle "breathing" (very subtle scale wobble while nothing spins) ---
    def _start_breathing(self, color):
        self._breathe_color = color
        if self._breathe_job is None:
            self._breathe_phase = 0.0
            self._breathe_tick()

    def _breathe_tick(self):
        # +-2% scale, full cycle every ~2.5s at a 40ms tick
        step = (2 * math.pi) / (2500 / 40)
        self._breathe_phase = (self._breathe_phase + step) % (2 * math.pi)
        wobble = 1.0 + 0.02 * math.sin(self._breathe_phase)
        self._draw_wrench(0, self._breathe_color, scale_mult=wobble)
        self._breathe_job = self.after(40, self._breathe_tick)

    def _stop_breathing(self):
        if self._breathe_job is not None:
            self.after_cancel(self._breathe_job)
            self._breathe_job = None

    # ---- short colour pulse (amber -> green) on a clean finish -------------
    def _pulse_wrench_color(self, c_from, c_to, steps, after_color, i=0):
        if i > steps:
            self._pulse_job = None
            self._draw_wrench(0, after_color)
            self._start_breathing(after_color)
            return
        self._draw_wrench(0, _lerp_color(c_from, c_to, i / steps))
        self._pulse_job = self.after(
            35, lambda: self._pulse_wrench_color(c_from, c_to, steps, after_color, i + 1))

    def _stop_pulse(self):
        if self._pulse_job is not None:
            self.after_cancel(self._pulse_job)
            self._pulse_job = None

    def start(self):
        picked = [(i, s) for i, (s, v) in enumerate(zip(STEPS, self.step_vars))
                  if v.get()]
        if not picked:
            messagebox.showwarning(APP_NAME, self.t("select_one"))
            return
        self.selected_indices = [i for i, _s in picked]
        selected = []
        for _i, s in picked:
            s = dict(s)                # copy so we can attach the display name
            s["disp"] = self.t("name_" + s["id"])   # translated log/status name
            if s["id"] == "wureset":   # bind the standard/aggressive choice
                s["func"] = (lambda log, prog, _a=self.wu_aggressive:
                             reset_windows_update(log, prog, aggressive=_a))
            selected.append(s)
        self.selected_count = len(selected)
        self.current_step = 0
        self.running = True
        self.step_bar["value"] = 0
        self.total_bar["value"] = 0
        self.pct_label.config(text="0 %", fg=ACCENT)
        self.start_btn.config(state="disabled", bg=TROUGH, fg=MUTED, cursor="arrow")
        self.lang_combo.config(state="disabled")   # don't switch language mid-run
        self._hide_report_buttons()    # the previous run's report no longer applies
        self._reset_step_lights()
        self._start_wrench_spin()
        for cb in self.step_checks:
            cb.config(state="disabled")
        self.select_all_btn.config(state="disabled")
        self.deselect_all_btn.config(state="disabled")
        self.defaults_btn.config(state="disabled")
        threading.Thread(target=worker, args=(self.q, selected), daemon=True).start()
        self.after(100, self.poll)

    def append_log(self, text, tag=None):
        self.log.config(state="normal")
        self.log.insert("end", text, tag)
        self.log.see("end")
        self.log.config(state="disabled")

    def poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                if kind == "step":
                    self.current_step = msg[1]
                    self._current_step_disp = msg[2]
                    self.step_label.config(text=self._step_status_text(0))
                    self.step_bar["value"] = 0
                    gi = self.selected_indices[msg[1]]
                    self.step_checks[gi].config(disabledforeground=ACCENT)
                    self._start_spinner(self.step_lights[gi])
                elif kind == "pct":
                    pct = msg[1]
                    self.step_bar["value"] = pct
                    total = (self.current_step * 100 + pct) / self.selected_count
                    self.total_bar["value"] = total
                    self.pct_label.config(text=f"{total:.0f} %")
                    self.step_label.config(text=self._step_status_text(pct))
                elif kind == "log":
                    self.append_log(msg[1], msg[2])
                elif kind == "done_step":
                    self.step_bar["value"] = 100
                    self._mark_step_done(self.selected_indices[msg[1]])
                elif kind == "finished":
                    self._stop_spinner()
                    self.running = False
                    self.lang_combo.config(state="readonly")
                    self.total_bar["value"] = 100
                    self.pct_label.config(text="100 %", fg=GOOD)
                    summary = msg[1]
                    needs_reboot = msg[2]
                    clean = "100% CLEAN" in summary
                    headline = self.t("result_clean") if clean else self.t("result_issues")
                    self.step_label.config(
                        text=f"{self.t('all_done')} {headline}",
                        fg=GOOD if clean else ACCENT)
                    self._stop_wrench_spin(GOOD if clean else ACCENT)
                    tag = "good" if clean else "accent"
                    self.append_log("\n" + summary + "\n", tag)
                    # save the report file
                    try:
                        report = save_report(self.log.get("1.0", "end"), summary)
                        self.append_log("\n" + self.t("report_saved", path=report) + "\n", "accent")
                    except Exception as exc:
                        report = None
                        self.append_log("\n" + self.t("report_error", err=exc) + "\n", "accent")
                    self.ask_reboot(summary, needs_reboot, report)
                    return
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def ask_reboot(self, summary: str, needs_reboot: bool, report):
        clean = "100% CLEAN" in summary
        headline = self.t("result_clean") if clean else self.t("result_issues")
        extra = self.t("reboot_report", path=report) if report else ""

        if needs_reboot:
            if messagebox.askyesno(
                self.t("reboot_title"),
                headline + extra + self.t("reboot_q"),
                icon=messagebox.WARNING,
            ):
                subprocess.Popen(["shutdown", "/r", "/t", "5",
                                  "/c", "Rebooting after system repair."],
                                 creationflags=subprocess.CREATE_NO_WINDOW)
                self.destroy()
                return
            self.append_log("\n" + self.t("postponed") + "\n", "accent")
            self.step_label.config(fg=ACCENT)
        else:
            # Nothing that ran needs a reboot — just report the result, no question.
            msg = headline + extra + self.t("no_reboot_needed")
            if clean:
                messagebox.showinfo(self.t("reboot_title"), msg)
            else:
                messagebox.showwarning(self.t("reboot_title"), msg)
            self.step_label.config(fg=GOOD if clean else ACCENT)

        # Reveal Open Report / Copy Summary next to Quit — only reachable
        # when the run wasn't followed by an immediate reboot (the branch
        # above returns before this point in that case) and only when a
        # report file actually exists. No popup to dismiss first.
        if report:
            self._show_report_buttons(report, summary)

        self._start_mode = "again"
        self.start_btn.config(text=self.t("btn_again"), state="normal",
                              bg=ACCENT, fg="#1b1d23", cursor="hand2")
        self.lang_combo.config(state="readonly")
        for cb in self.step_checks:
            cb.config(state="normal")
        self.select_all_btn.config(state="normal")
        self.deselect_all_btn.config(state="normal")
        self.defaults_btn.config(state="normal")


# ----------------------------------------------------------------------------
if __name__ == "__main__":
    if os.name == "nt" and not is_admin():
        relaunch_as_admin()
    app = RepairApp()
    app.mainloop()
# END OF FILE — system_repair.py v1.22
