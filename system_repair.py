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
APP_VERSION = "1.27"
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
STOP_BG = "#6b2d2d"   # Stop button while a run is active
STOP_ACTIVE = "#8a3a3a"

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
    "btn_stop": {"en": "■  Stop", "nl": "■  Stoppen", "fr": "■  Arrêter", "de": "■  Stoppen"},
    "btn_stopping": {
        "en": "Stopping…", "nl": "Bezig met stoppen…",
        "fr": "Arrêt en cours…", "de": "Wird gestoppt …"},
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
    "result_stopped": {
        "en": "The repair was stopped — not all steps were run.",
        "nl": "De reparatie is gestopt — niet alle stappen zijn uitgevoerd.",
        "fr": "La réparation a été arrêtée — toutes les étapes n'ont pas été exécutées.",
        "de": "Die Reparatur wurde gestoppt — nicht alle Schritte wurden ausgeführt."},
    "status_stopping": {
        "en": "Stopping… finishing the current step safely.",
        "nl": "Bezig met stoppen… de huidige stap wordt veilig afgerond.",
        "fr": "Arrêt en cours… fin sécurisée de l'étape actuelle.",
        "de": "Wird gestoppt … der aktuelle Schritt wird sicher beendet."},
    "stop_confirm": {
        "en": "Stop the repair now?\n\nThe step that is running is cancelled where that is safe "
              "(DISM, SFC, CHKDSK, Defender scan). Steps that change settings are never cut off "
              "half-way: they finish first. The remaining steps are skipped, and you can run "
              "them again later.",
        "nl": "De reparatie nu stoppen?\n\nDe stap die bezig is, wordt geannuleerd als dat veilig "
              "kan (DISM, SFC, CHKDSK, Defender-scan). Stappen die instellingen wijzigen worden "
              "nooit halverwege afgebroken: die maken eerst af. De overige stappen worden "
              "overgeslagen en u kunt ze later opnieuw uitvoeren.",
        "fr": "Arrêter la réparation maintenant ?\n\nL'étape en cours est annulée lorsque c'est "
              "sans risque (DISM, SFC, CHKDSK, analyse Defender). Les étapes qui modifient des "
              "paramètres ne sont jamais interrompues en cours de route : elles se terminent "
              "d'abord. Les étapes restantes sont ignorées et vous pourrez les relancer plus tard.",
        "de": "Die Reparatur jetzt stoppen?\n\nDer laufende Schritt wird abgebrochen, wenn das "
              "gefahrlos möglich ist (DISM, SFC, CHKDSK, Defender-Scan). Schritte, die "
              "Einstellungen ändern, werden nie mittendrin abgebrochen: Sie werden zuerst "
              "beendet. Die übrigen Schritte werden übersprungen, und Sie können sie später "
              "erneut ausführen."},
    "hint_update_lang": {
        "en": "\n\nA Windows update could not install because the language files for "
              "{langs} are missing. Fix: Settings > Time & language > Language & region > "
              "Add a language, add {langs}, then retry the update (you can remove the "
              "language again afterwards). If that does not help: Settings > System > "
              "Recovery > Fix problems using Windows Update (keeps your files and apps).",
        "nl": "\n\nEen Windows-update kon niet worden geïnstalleerd omdat de taalbestanden "
              "voor {langs} ontbreken. Oplossing: Instellingen > Tijd en taal > Taal en "
              "regio > Een taal toevoegen, voeg {langs} toe en probeer de update opnieuw "
              "(u kunt de taal daarna weer verwijderen). Helpt dat niet: Instellingen > "
              "Systeem > Herstel > Problemen oplossen met Windows Update (uw bestanden en "
              "apps blijven behouden).",
        "fr": "\n\nUne mise à jour Windows n'a pas pu s'installer car les fichiers de "
              "langue pour {langs} sont manquants. Solution : Paramètres > Heure et langue > "
              "Langue et région > Ajouter une langue, ajoutez {langs}, puis relancez la mise "
              "à jour (vous pourrez supprimer la langue ensuite). Si cela ne suffit pas : "
              "Paramètres > Système > Récupération > Résoudre les problèmes à l'aide de "
              "Windows Update (vos fichiers et applications sont conservés).",
        "de": "\n\nEin Windows-Update konnte nicht installiert werden, weil die "
              "Sprachdateien für {langs} fehlen. Lösung: Einstellungen > Zeit und Sprache > "
              "Sprache und Region > Sprache hinzufügen, {langs} hinzufügen und das Update "
              "erneut versuchen (die Sprache können Sie danach wieder entfernen). Hilft das "
              "nicht: Einstellungen > System > Wiederherstellung > Probleme mit Windows "
              "Update beheben (Ihre Dateien und Apps bleiben erhalten)."},
    "hint_update_base": {
        "en": "\n\nA Windows update could not install because original Windows files are "
              "missing from this PC ({files} files in {langs} language(s)). Adding languages "
              "will not help. Fix: Settings > System > Recovery > Fix problems using Windows "
              "Update. This reinstalls Windows and keeps your files and apps. Back up your "
              "files first.",
        "nl": "\n\nEen Windows-update kon niet worden geïnstalleerd omdat er originele "
              "Windows-bestanden ontbreken op deze pc ({files} bestanden in {langs} taal/talen). "
              "Talen toevoegen helpt niet. Oplossing: Instellingen > Systeem > Herstel > "
              "Problemen oplossen met Windows Update. Windows wordt dan opnieuw "
              "geïnstalleerd; uw bestanden en apps blijven behouden. Maak eerst een back-up "
              "van uw bestanden.",
        "fr": "\n\nUne mise à jour Windows n'a pas pu s'installer car des fichiers Windows "
              "d'origine manquent sur ce PC ({files} fichiers dans {langs} langue(s)). Ajouter "
              "des langues ne servira à rien. Solution : Paramètres > Système > Récupération > "
              "Résoudre les problèmes à l'aide de Windows Update. Windows est alors réinstallé ; "
              "vos fichiers et applications sont conservés. Sauvegardez d'abord vos fichiers.",
        "de": "\n\nEin Windows-Update konnte nicht installiert werden, weil auf diesem PC "
              "originale Windows-Dateien fehlen ({files} Dateien in {langs} Sprache(n)). Sprachen "
              "hinzuzufügen hilft nicht. Lösung: Einstellungen > System > Wiederherstellung > "
              "Probleme mit Windows Update beheben. Windows wird dabei neu installiert; Ihre "
              "Dateien und Apps bleiben erhalten. Sichern Sie Ihre Dateien vorher."},
    "hint_update_failed": {
        "en": "\n\nA Windows update could not install (error {code}). Retry it now. If it "
              "keeps failing: Settings > System > Recovery > Fix problems using Windows "
              "Update (keeps your files and apps).",
        "nl": "\n\nEen Windows-update kon niet worden geïnstalleerd (fout {code}). Probeer "
              "het nu opnieuw. Blijft het mislukken: Instellingen > Systeem > Herstel > "
              "Problemen oplossen met Windows Update (uw bestanden en apps blijven behouden).",
        "fr": "\n\nUne mise à jour Windows n'a pas pu s'installer (erreur {code}). "
              "Relancez-la maintenant. Si l'échec persiste : Paramètres > Système > "
              "Récupération > Résoudre les problèmes à l'aide de Windows Update (vos "
              "fichiers et applications sont conservés).",
        "de": "\n\nEin Windows-Update konnte nicht installiert werden (Fehler {code}). "
              "Versuchen Sie es jetzt erneut. Schlägt es weiter fehl: Einstellungen > "
              "System > Wiederherstellung > Probleme mit Windows Update beheben (Ihre "
              "Dateien und Apps bleiben erhalten)."},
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
            "• Repair Windows Update when updates keep failing, and explain why an update "
            "would not install (for example missing language files).\n"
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
            "SPEED UP\n"
            "The ⚡ Speed up button turns off animations, transparency and other extras "
            "that slow down an older PC. Your own settings are saved first, so you can "
            "put them back.\n\n"
            "IS IT SAFE?\n"
            "Yes. The app only uses actions Microsoft itself recommends. It never deletes your "
            "personal files. Where it changes a setting, the change is reversible and written "
            "to the report.\n\n"
            "HOW TO USE IT\n"
            "1. Choose which steps to run — hover any step for a short explanation, or use "
            "\"Select all\", \"Select none\", or \"Recommended defaults\" above the list.\n"
            "2. Press Start.\n"
            "3. Watch the progress — the header shows exactly which step is running and how "
            "far along it is. Press Stop to cancel; a step that changes settings is always "
            "finished first.\n"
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
            "• Windows Update herstellen wanneer updates blijven mislukken, en uitleggen "
            "waarom een update niet installeert (bijvoorbeeld ontbrekende taalbestanden).\n"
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
            "VERSNELLEN\n"
            "De knop ⚡ Versnellen zet animaties, transparantie en andere extra's uit die "
            "een oudere pc vertragen. Uw eigen instellingen worden eerst bewaard, zodat u "
            "ze kunt terugzetten.\n\n"
            "IS ZE VEILIG?\n"
            "Ja. De app gebruikt alleen acties die Microsoft zelf aanbeveelt. Ze verwijdert nooit uw "
            "persoonlijke bestanden. Waar ze een instelling wijzigt, is de wijziging omkeerbaar en "
            "wordt ze in het rapport genoteerd.\n\n"
            "HOE GEBRUIKT U ZE\n"
            "1. Kies welke stappen u wilt uitvoeren — houd de muis boven een stap voor een korte "
            "uitleg, of gebruik \"Alles selecteren\", \"Alles deselecteren\" of \"Aanbevolen "
            "standaard\" boven de lijst.\n"
            "2. Druk op Start.\n"
            "3. Volg de voortgang — de kop toont precies welke stap loopt en hoever die is. "
            "Druk op Stoppen om te annuleren; een stap die instellingen wijzigt wordt altijd "
            "eerst afgerond.\n"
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
            "• Réparer Windows Update lorsque les mises à jour échouent sans cesse, et expliquer "
            "pourquoi une mise à jour ne s'installe pas (par exemple des fichiers de langue "
            "manquants).\n"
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
            "ACCÉLÉRER\n"
            "Le bouton ⚡ Accélérer désactive les animations, la transparence et d'autres "
            "extras qui ralentissent un ancien PC. Vos réglages sont d'abord enregistrés, "
            "vous pouvez donc les rétablir.\n\n"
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
            "son avancement. Appuyez sur Arrêter pour annuler ; une étape qui modifie des "
            "paramètres est toujours terminée d'abord.\n"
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
            "• Windows Update reparieren, wenn Updates immer wieder fehlschlagen, und erklären, "
            "warum sich ein Update nicht installieren lässt (zum Beispiel fehlende "
            "Sprachdateien).\n"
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
            "SCHNELLER\n"
            "Die Schaltfläche ⚡ Schneller schaltet Animationen, Transparenz und andere "
            "Extras aus, die einen älteren PC bremsen. Ihre Einstellungen werden vorher "
            "gespeichert, sodass Sie sie wiederherstellen können.\n\n"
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
            "wie weit er ist. Mit „Stoppen“ brechen Sie ab; ein Schritt, der Einstellungen "
            "ändert, wird immer zuerst beendet.\n"
            "4. Am Ende erhalten Sie eine Zusammenfassung, einen auf Ihrem Desktop gespeicherten "
            "Bericht, und die Schaltflächen „Bericht öffnen“/„Zusammenfassung kopieren“ erscheinen "
            "neben Beenden.\n"
            "5. Bei Bedarf bietet die App an, Ihren PC neu zu starten.\n\n"
            "Die standardmäßig ausgeschalteten Schritte (SFC, CHKDSK, Windows Update-Reset, "
            "Suchreparatur, Defender-Schnellsuche) sind optional — schalten Sie sie nur bei Bedarf "
            "ein. SFC und CHKDSK können auf großen Festplatten viel länger dauern.")},
    # -- Speed up panel (v1.27) ----------------------------------------------
    "btn_speed": {
        "en": "⚡  Speed up",
        "nl": "⚡  Versnellen",
        "fr": "⚡  Accélérer",
        "de": "⚡  Schneller"},
    "speed_title": {
        "en": "Speed up Windows",
        "nl": "Windows versnellen",
        "fr": "Accélérer Windows",
        "de": "Windows beschleunigen"},
    "speed_intro": {
        "en": "These switches turn off visual effects and background extras. That helps "
              "most on an older or slower PC; on a fast PC you may notice little.\n\nYour "
              "current settings are saved before the first change, and switching an item "
              "off puts them back. Sign out and in again (or restart) to see every change. "
              "Services, Windows Update and your antivirus are not touched.",
        "nl": "Deze schakelaars zetten visuele effecten en extra's op de achtergrond uit. "
              "Dat helpt vooral op een oudere of tragere pc; op een snelle pc merkt u er "
              "misschien weinig van.\n\nUw huidige instellingen worden vóór de eerste "
              "wijziging bewaard, en een schakelaar uitzetten zet ze terug. Meld u af en "
              "weer aan (of start opnieuw op) om alle wijzigingen te zien. Services, "
              "Windows Update en uw antivirus blijven ongemoeid.",
        "fr": "Ces interrupteurs désactivent des effets visuels et des extras en "
              "arrière-plan. C'est surtout utile sur un PC ancien ou lent ; sur un PC "
              "rapide, la différence peut être faible.\n\nVos réglages actuels sont "
              "enregistrés avant la première modification, et désactiver un élément les "
              "rétablit. Déconnectez-vous puis reconnectez-vous (ou redémarrez) pour voir "
              "tous les changements. Les services, Windows Update et votre antivirus ne "
              "sont pas touchés.",
        "de": "Diese Schalter deaktivieren visuelle Effekte und Extras im Hintergrund. Das "
              "hilft vor allem auf einem älteren oder langsameren PC; auf einem schnellen "
              "PC merken Sie vielleicht wenig.\n\nIhre aktuellen Einstellungen werden vor der "
              "ersten Änderung gespeichert, und das Ausschalten eines Punkts stellt sie "
              "wieder her. Melden Sie sich ab und wieder an (oder starten Sie neu), um alle "
              "Änderungen zu sehen. Dienste, Windows Update und Ihr Virenschutz bleiben "
              "unberührt."},
    "speed_status_on": {
        "en": "● On",
        "nl": "● Aan",
        "fr": "● Activé",
        "de": "● Ein"},
    "speed_status_off": {
        "en": "○ Off",
        "nl": "○ Uit",
        "fr": "○ Désactivé",
        "de": "○ Aus"},
    "btn_speed_all": {
        "en": "Turn all on",
        "nl": "Alles inschakelen",
        "fr": "Tout activer",
        "de": "Alle einschalten"},
    "btn_speed_undo": {
        "en": "Put my settings back",
        "nl": "Mijn instellingen terugzetten",
        "fr": "Rétablir mes réglages",
        "de": "Meine Einstellungen wiederherstellen"},
    "btn_startup_apps": {
        "en": "Open Startup apps…",
        "nl": "Opstart-apps openen…",
        "fr": "Applis de démarrage…",
        "de": "Autostart-Apps öffnen…"},
    "name_speed_animations": {
        "en": "Turn off animations and shadows",
        "nl": "Animaties en schaduwen uitschakelen",
        "fr": "Désactiver les animations et les ombres",
        "de": "Animationen und Schatten deaktivieren"},
    "desc_speed_animations": {
        "en": "Windows, menus and the taskbar appear at once instead of sliding or fading "
              "in. Text stays smooth. Also turns off the desktop preview at the end of the "
              "taskbar.",
        "nl": "Vensters, menu's en de taakbalk verschijnen meteen in plaats van te schuiven "
              "of te vervagen. Tekst blijft vloeiend. Zet ook het bureaubladvoorbeeld aan "
              "het einde van de taakbalk uit.",
        "fr": "Les fenêtres, les menus et la barre des tâches s'affichent immédiatement, "
              "sans glissement ni fondu. Le texte reste lissé. Désactive aussi l'aperçu du "
              "Bureau au bout de la barre des tâches.",
        "de": "Fenster, Menüs und die Taskleiste erscheinen sofort, ohne Gleiten oder "
              "Einblenden. Text bleibt geglättet. Schaltet auch die Desktopvorschau am Ende "
              "der Taskleiste aus."},
    "name_speed_transparency": {
        "en": "Turn off transparency",
        "nl": "Transparantie uitschakelen",
        "fr": "Désactiver la transparence",
        "de": "Transparenz deaktivieren"},
    "desc_speed_transparency": {
        "en": "The taskbar, Start menu and windows get a solid colour instead of a "
              "see-through effect.",
        "nl": "De taakbalk, het startmenu en vensters krijgen een effen kleur in plaats van "
              "een doorschijnend effect.",
        "fr": "La barre des tâches, le menu Démarrer et les fenêtres ont une couleur unie "
              "au lieu d'un effet transparent.",
        "de": "Taskleiste, Startmenü und Fenster erhalten eine einheitliche Farbe statt "
              "eines durchscheinenden Effekts."},
    "name_speed_menus": {
        "en": "Open submenus faster",
        "nl": "Submenu's sneller openen",
        "fr": "Ouvrir les sous-menus plus vite",
        "de": "Untermenüs schneller öffnen"},
    "desc_speed_menus": {
        "en": "Windows normally waits 0.4 seconds before it opens a submenu. This shortens "
              "the wait to 0.05 seconds. An even shorter wait that you already set is kept.",
        "nl": "Windows wacht normaal 0,4 seconde voordat een submenu opent. Dit verkort de "
              "wachttijd tot 0,05 seconde. Een nog kortere wachttijd die u al had "
              "ingesteld, blijft behouden.",
        "fr": "Windows attend normalement 0,4 seconde avant d'ouvrir un sous-menu. Ceci "
              "réduit l'attente à 0,05 seconde. Un délai encore plus court déjà réglé est "
              "conservé.",
        "de": "Windows wartet normalerweise 0,4 Sekunden, bevor ein Untermenü öffnet. Dies "
              "verkürzt die Wartezeit auf 0,05 Sekunden. Eine bereits kürzer eingestellte "
              "Wartezeit bleibt erhalten."},
    "name_speed_recording": {
        "en": "Turn off game recording",
        "nl": "Game-opname uitschakelen",
        "fr": "Désactiver l'enregistrement de jeux",
        "de": "Spielaufzeichnung deaktivieren"},
    "desc_speed_recording": {
        "en": "Stops the Xbox Game Bar from recording in the background. Leave this off if "
              "you record games or your screen with Win+G.",
        "nl": "Voorkomt dat de Xbox Game Bar op de achtergrond opneemt. Laat dit uit als u "
              "games of uw scherm opneemt met Win+G.",
        "fr": "Empêche la Xbox Game Bar d'enregistrer en arrière-plan. Laissez ceci "
              "désactivé si vous enregistrez vos jeux ou votre écran avec Win+G.",
        "de": "Verhindert, dass die Xbox Game Bar im Hintergrund aufzeichnet. Lassen Sie "
              "dies aus, wenn Sie Spiele oder den Bildschirm mit Win+G aufnehmen."},
    "name_speed_highlights": {
        "en": "Turn off pictures and news in the search box",
        "nl": "Afbeeldingen en nieuws in het zoekvak uitschakelen",
        "fr": "Désactiver les images et actualités dans la recherche",
        "de": "Bilder und Nachrichten im Suchfeld deaktivieren"},
    "desc_speed_highlights": {
        "en": "Removes the daily picture and web content (\"search highlights\") from Windows "
              "Search. Searching itself keeps working. The Search Fix step changes this "
              "setting too.",
        "nl": "Verwijdert de dagelijkse afbeelding en webinhoud (\"zoekhoogtepunten\") uit "
              "Windows Zoeken. Zoeken zelf blijft werken. De stap Zoekreparatie wijzigt "
              "deze instelling ook.",
        "fr": "Retire l'image du jour et le contenu web de la recherche Windows. La "
              "recherche elle-même continue de fonctionner. L'étape de réparation de la "
              "recherche modifie aussi ce réglage.",
        "de": "Entfernt das Tagesbild und Webinhalte aus der Windows-Suche. Die Suche "
              "selbst funktioniert weiter. Der Schritt Suchreparatur ändert diese "
              "Einstellung ebenfalls."},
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
              "if present, including Windows updates that failed to install and the "
              "likely cause. Makes no changes. Fast.",
        "nl": "Alleen-lezen samenvatting van SetupDiag-resultaten en recente "
              "CBS.log-vermeldingen, indien aanwezig, inclusief Windows-updates die "
              "niet konden worden geïnstalleerd en de waarschijnlijke oorzaak. Brengt "
              "geen wijzigingen aan. Snel.",
        "fr": "Résumé en lecture seule des résultats SetupDiag et des entrées "
              "récentes de CBS.log, le cas échéant, y compris les mises à jour "
              "Windows qui n'ont pas pu s'installer et leur cause probable. "
              "N'apporte aucune modification. Rapide.",
        "de": "Schreibgeschützte Zusammenfassung der SetupDiag-Ergebnisse und "
              "aktueller CBS.log-Einträge, falls vorhanden, einschließlich "
              "Windows-Updates, die nicht installiert werden konnten, und der "
              "wahrscheinlichen Ursache. Nimmt keine Änderungen vor. Schnell."},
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
# Windows Setup writes automatically after a failed feature update, scans the
# tail of CBS.log for files SFC could not repair, and looks for Windows updates
# that failed to install. Fixes nothing itself — it makes the report explain
# WHY something failed.
#
# Update failures: Windows rotates CBS.log into CbsPersist_*.log files, often
# right after the failure, so the recent persist logs are read too. A cumulative
# update that fails with 0x800f081f (CBS_E_SOURCE_MISSING) logs one
# "Could not find <component> ... culture '<xx-YY>'" line per missing file;
# when those are language resources of one or two extra languages, the fix is to
# add that language again. Missing files in more languages, or in the system's
# own language, mean the Windows base files themselves are gone from the
# component store: only an in-place repair brings those back.
# ----------------------------------------------------------------------------

UPDATE_LOG_DAYS = 30           # only report update failures this recent
UPDATE_LOG_FILES = 4           # newest CbsPersist_*.log files to read
MAX_ADDABLE_LANGS = 2          # more missing languages than this = base files gone

LANG_NAMES = {
    "en-GB": "English (United Kingdom)", "en-US": "English (United States)",
    "nl-NL": "Dutch (Netherlands)", "nl-BE": "Dutch (Belgium)",
    "fr-FR": "French (France)", "fr-BE": "French (Belgium)",
    "de-DE": "German (Germany)", "de-AT": "German (Austria)", "de-CH": "German (Switzerland)",
    "es-ES": "Spanish (Spain)", "it-IT": "Italian (Italy)", "pt-PT": "Portuguese (Portugal)",
    "pt-BR": "Portuguese (Brazil)", "pl-PL": "Polish", "sv-SE": "Swedish",
}

_RE_UPDATE_DONE = re.compile(
    r"Exec: Processing complete\..*?Identifier: (KB\d+) \[HRESULT = (0x[0-9a-fA-F]{8})")
_RE_MISSING = re.compile(
    r"Could not find (\S+), version [\d.]+.*?culture (?:\[l:\d+\]'([A-Za-z]{2,3}-[A-Za-z]{2,4})'|neutral)")


def _cbs_log_files(cbs_dir, now):
    files = []
    cur = os.path.join(cbs_dir, "CBS.log")
    if os.path.isfile(cur):
        files.append(cur)
    try:
        persist = [os.path.join(cbs_dir, n) for n in os.listdir(cbs_dir)
                   if n.lower().startswith("cbspersist_") and n.lower().endswith(".log")]
    except OSError:
        persist = []
    cutoff = now.timestamp() - UPDATE_LOG_DAYS * 86400
    persist = [f for f in persist if os.path.getmtime(f) >= cutoff]
    persist.sort(key=os.path.getmtime, reverse=True)
    return files + persist[:UPDATE_LOG_FILES]


def scan_update_failures(cbs_dir, now=None):
    """Returns (failures, missing): failures = [(date, code, kb)], newest last;
    missing = {culture or "": [component, ...]} for the "Could not find" lines."""
    now = now or datetime.now()
    cutoff = now.timestamp() - UPDATE_LOG_DAYS * 86400
    failures, missing = [], {}
    for path in _cbs_log_files(cbs_dir, now):
        try:
            with open(path, "rb") as f:
                for raw in f:
                    if b"Processing complete" not in raw and b"Could not find" not in raw:
                        continue
                    line = raw.decode("utf-8", errors="ignore")
                    try:
                        stamp = datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S")
                    except ValueError:
                        continue
                    if stamp.timestamp() < cutoff:
                        continue
                    m = _RE_UPDATE_DONE.search(line)
                    if m and m.group(2).lower().startswith("0x8"):
                        failures.append((stamp, m.group(2).lower(), m.group(1)))
                        continue
                    m = _RE_MISSING.search(line)
                    if m:
                        comps = missing.setdefault(m.group(2) or "", [])
                        if m.group(1) not in comps:
                            comps.append(m.group(1))
        except OSError:
            continue
    failures.sort(key=lambda x: x[0])
    return failures, missing


def system_ui_language():
    """The language Windows was installed in, e.g. "en-US" ("" if unknown)."""
    try:
        import locale
        lcid = ctypes.windll.kernel32.GetSystemDefaultUILanguage()
        return locale.windows_locale.get(lcid, "").replace("_", "-")
    except Exception:
        return ""


def run_diagnostics(log, progress, windir=None, now=None, sys_lang=None):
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
    progress(70)

    # --- failed Windows updates (CBS.log + recent CbsPersist_*.log) ----------
    failures, missing = scan_update_failures(os.path.join(windir, "Logs", "CBS"), now)
    extra = ""
    if failures:
        when, code, kb = failures[-1]
        log(f"Windows update install failures in the last {UPDATE_LOG_DAYS} days: "
            f"{len(failures)} (latest {when:%Y-%m-%d %H:%M}, error {code}, package {kb}).")
        extra = f"; UpdateFail={code}@{when:%Y-%m-%d}"
        langs = sorted(c for c in missing if c)
        if sys_lang is None:
            sys_lang = system_ui_language()
        base_gone = code == "0x800f081f" and (
            len(langs) > MAX_ADDABLE_LANGS
            or sys_lang.lower() in [c.lower() for c in langs])
        if base_gone:
            total = sum(len(missing[c]) for c in langs)
            log(f"  Missing source files: {total} in {len(langs)} language(s), for example "
                + "; ".join(f"{missing[c][0]} ({c})" for c in langs[:3]) + ".")
            extra += f"; MissingBase={total}/{len(langs)}"
            log("  Likely cause: original Windows base files are missing from the component "
                "store. Adding languages will not help. Fix: Settings > System > Recovery > "
                "Fix problems using Windows Update (reinstalls Windows, keeps your files and "
                "apps). Back up your files first.")
        else:
            for culture, comps in sorted(missing.items()):
                label = culture or "language-neutral"
                log(f"  Missing source files ({label}): " + ", ".join(comps[:4])
                    + (f" and {len(comps) - 4} more" if len(comps) > 4 else ""))
        if base_gone:
            pass                       # the advice is already in the log
        elif code == "0x800f081f" and langs:
            extra += "; MissingLang=" + ",".join(langs)
            log("  Likely cause: the update needs the original language files for "
                + ", ".join(langs) + ", and they are missing. Fix: add that language in "
                "Settings > Time & language > Language & region, then retry the update. "
                "If that does not help: Settings > System > Recovery > Fix problems "
                "using Windows Update.")
        else:
            log("  Retry the update. If it keeps failing: Settings > System > Recovery > "
                "Fix problems using Windows Update (keeps your files and apps).")
    else:
        log(f"No failed Windows update installs recorded in the last {UPDATE_LOG_DAYS} days.")
    progress(100)

    out = f"DIAG: CBS unrepairable={len(cannot)}; SetupDiag={setupdiag}{extra}"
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
            ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
             "SoftLandingEnabled", 0),                 # v1.27
        ],
    },
    {
        "id": "start_suggestions",
        "safe": False,
        "keys": [
            ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
             "SystemPaneSuggestionsEnabled", 0),
            ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
             "SubscribedContent-338388Enabled", 0),    # v1.27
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


# ----------------------------------------------------------------------------
# v1.27: Speed up panel — per-user visual effects and background extras that
# cost time on a slow PC. These are ordinary preferences, not policies, so
# deleting a value is NOT a valid undo (unlike BLOAT_TOGGLES): the original
# values are saved to a small JSON file before the first change, and switching
# an item off puts exactly those back.
#
# Each key is (hive, subkey, value_name, type, fast_value, windows_default).
# The default is only used when an item is switched off and there is no saved
# original, because the setting was already on before this app touched it.
# ----------------------------------------------------------------------------

_EXPLORER = r"Software\Microsoft\Windows\CurrentVersion\Explorer"

SPEED_TOGGLES = [
    {"id": "speed_animations", "keys": [
        ("HKCU", _EXPLORER + r"\VisualEffects", "VisualFXSetting", "dword", 3, 0),
        ("HKCU", r"Control Panel\Desktop", "UserPreferencesMask", "binary",
         "9012038010000000", "9e1e078012000000"),
        ("HKCU", r"Control Panel\Desktop\WindowMetrics", "MinAnimate", "sz", "0", "1"),
        ("HKCU", _EXPLORER + r"\Advanced", "TaskbarAnimations", "dword", 0, 1),
        ("HKCU", _EXPLORER + r"\Advanced", "ListviewShadow", "dword", 0, 1),
        ("HKCU", _EXPLORER + r"\Advanced", "ListviewAlphaSelect", "dword", 0, 1),
        ("HKCU", r"Software\Microsoft\Windows\DWM", "EnableAeroPeek", "dword", 0, 1)]},
    {"id": "speed_transparency", "keys": [
        ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
         "EnableTransparency", "dword", 0, 1)]},
    {"id": "speed_menus", "keys": [
        ("HKCU", r"Control Panel\Desktop", "MenuShowDelay", "sz", "50", "400")]},
    {"id": "speed_recording", "keys": [
        ("HKCU", r"System\GameConfigStore", "GameDVR_Enabled", "dword", 0, 1),
        ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\GameDVR",
         "AppCaptureEnabled", "dword", 0, 1)]},
    {"id": "speed_highlights", "keys": [
        ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\SearchSettings",
         "IsDynamicSearchBoxEnabled", "dword", 0, 1)]},
]


def _speed_backup_path():
    return os.path.join(os.path.dirname(_startup_baseline_path()), "speed_backup.json")


def _load_speed_backup(path=None):
    """{item id: {"HKCU\\...\\Value": [reg type, data] or None}}; None = was absent."""
    import json
    try:
        with open(path or _speed_backup_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}


def _save_speed_backup(data, path=None):
    """Raises on failure: nothing may be changed without a saved original."""
    import json
    path = path or _speed_backup_path()
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(path + ".tmp", path)


def _speed_read(hive, subkey, name, reg_hive_fn):
    """[type, data] with binary data as hex text, or None if the value is absent."""
    try:
        with winreg.OpenKey(reg_hive_fn(hive), subkey, 0, winreg.KEY_READ) as key:
            data, kind = winreg.QueryValueEx(key, name)
    except FileNotFoundError:
        return None
    if kind == winreg.REG_BINARY:
        data = (data or b"").hex()
    return [kind, data]


def _speed_write(hive, subkey, name, value, reg_hive_fn):
    if value is None:
        try:
            with winreg.OpenKey(reg_hive_fn(hive), subkey, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
        except FileNotFoundError:
            pass
        return
    kind, data = value
    if kind == winreg.REG_BINARY:
        data = bytes.fromhex(data)
    with winreg.CreateKeyEx(reg_hive_fn(hive), subkey, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, name, 0, kind, data)


def _speed_typed(kind, data):
    return [{"dword": winreg.REG_DWORD, "sz": winreg.REG_SZ,
             "binary": winreg.REG_BINARY}[kind], data]


def _speed_is_fast(name, current, fast):
    if current is None:
        return False
    if name == "MenuShowDelay":        # already shorter than ours is fine too
        try:
            return int(current[1]) <= int(fast)
        except (TypeError, ValueError):
            return False
    return current[1] == fast


def _speed_toggle_applied(item, reg_hive_fn=None):
    if winreg is None:
        return False
    fn = reg_hive_fn or _reg_hive
    try:
        return all(_speed_is_fast(name, _speed_read(hive, sub, name, fn), fast)
                   for hive, sub, name, _kind, fast, _default in item["keys"])
    except OSError:
        return False


def _apply_speed_toggle(item, enable, reg_hive_fn=None, backup_path=None):
    """enable: save the originals (once), then write the fast values.
    disable: put the saved originals back, then forget them."""
    fn = reg_hive_fn or _reg_hive
    backup = _load_speed_backup(backup_path)
    saved = backup.get(item["id"])
    if enable:
        if saved is None:
            backup[item["id"]] = {
                f"{hive}\\{sub}\\{name}": _speed_read(hive, sub, name, fn)
                for hive, sub, name, *_ in item["keys"]}
            _save_speed_backup(backup, backup_path)
        for hive, sub, name, kind, fast, _default in item["keys"]:
            if not _speed_is_fast(name, _speed_read(hive, sub, name, fn), fast):
                _speed_write(hive, sub, name, _speed_typed(kind, fast), fn)
        return
    for hive, sub, name, kind, _fast, default in item["keys"]:
        full = f"{hive}\\{sub}\\{name}"
        original = saved[full] if saved and full in saved else _speed_typed(kind, default)
        _speed_write(hive, sub, name, original, fn)
    if saved is not None:
        del backup[item["id"]]
        _save_speed_backup(backup, backup_path)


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
        "stop_image": "MpCmdRun.exe",   # Stop kills the scanner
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
#           ("done_step", index), ("finished", summary, needs_reboot, stopped)
# ----------------------------------------------------------------------------

class RunControl:
    """Lets the window ask the worker to stop. A command started through
    run_command_stream (DISM, SFC, CHKDSK, ...) is killed at once, together
    with its child processes; a function step may name an executable to kill
    (the Defender scan). Steps that change settings (Windows Update reset,
    search fix, ...) are never interrupted half-way: the worker simply stops
    before the next step."""

    def __init__(self):
        self.stop_requested = False
        self.killed = False          # something was really cancelled mid-step
        self._lock = threading.Lock()
        self._proc = None
        self._image = None

    def attach_process(self, proc):
        with self._lock:
            self._proc = proc
            kill_now = self.stop_requested
            if kill_now:
                self.killed = True
        if kill_now:
            self._kill_tree(proc.pid)

    def detach_process(self):
        with self._lock:
            self._proc = None

    def set_kill_image(self, image):
        with self._lock:
            self._image = image

    def request_stop(self):
        with self._lock:
            self.stop_requested = True
            proc, image = self._proc, self._image
            if proc is not None or image:
                # recorded BEFORE the kill: the worker sees the command end the
                # instant it dies and must already know it was cancelled
                self.killed = True
        if proc is not None:
            self._kill_tree(proc.pid)
        elif image:
            self._kill(["taskkill", "/IM", image, "/F"])

    def _kill_tree(self, pid):
        self._kill(["taskkill", "/PID", str(pid), "/T", "/F"])

    def _kill(self, cmd):
        try:
            subprocess.run(cmd, capture_output=True, timeout=20,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            pass


def run_command_stream(cmd, on_line, control=None):
    """Run a console command, decode robustly (SFC emits UTF-16-ish output),
    feed each line to on_line, return (full_output, returncode). With a
    RunControl the command can be cancelled from another thread."""
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if control is not None:
        control.attach_process(proc)
    try:
        return _read_command_output(proc, on_line)
    finally:
        if control is not None:
            control.detach_process()


def _read_command_output(proc, on_line):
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


def worker(q, selected_steps, control=None):
    control = control or RunControl()
    results = []
    analyze_output = None       # remembered so the cleanup step can decide
    cancelled = None            # name of a step that was cut off by Stop
    stopped_early = False       # Stop was pressed and steps were skipped

    for idx, step in enumerate(selected_steps):
        if control.stop_requested:
            stopped_early = True
            break
        control.killed = False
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
            control.set_kill_image(step.get("stop_image"))
            try:
                output, rc = step["func"](
                    lambda line: q.put(("log", line + "\n", None)),
                    lambda pct: q.put(("pct", pct)),
                )
            except Exception as exc:
                output, rc = f"Unexpected error: {exc}", 1
                q.put(("log", output + "\n", None))
            finally:
                control.set_kill_image(None)
            if control.stop_requested and control.killed:
                cancelled = name
                q.put(("log", "Cancelled by you.\n", "accent"))
                break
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
            output, rc = run_command_stream(step["cmd"], on_line, control)
        except FileNotFoundError:
            output, rc = "Command not found — is this a Windows system?", 1
        except Exception as exc:            # surface anything to the user
            output, rc = f"Unexpected error: {exc}", 1

        if control.stop_requested and control.killed:
            cancelled = name
            q.put(("log", "Cancelled by you.\n", "accent"))
            break

        if step["id"] == "analyze":
            analyze_output = output

        q.put(("pct", 100))
        results.append({"id": step["id"], "step": step["name"],
                        "output": output, "rc": rc})
        q.put(("done_step", idx))

    stopped = stopped_early or cancelled is not None
    summary_text, needs_reboot = build_summary(
        results, stopped=stopped, cancelled=cancelled, total=len(selected_steps))
    q.put(("finished", summary_text, needs_reboot, stopped))


def build_summary(results, stopped=False, cancelled=None, total=None):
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
    if stopped:
        all_clean = False
        of = f" of {total}" if total else ""
        lines.append(f"• RUN STOPPED BY USER — {len(results)}{of} step(s) completed.")
        if cancelled:
            lines.append(f"• Cancelled while running: {cancelled}.")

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
            m = re.search(r"UpdateFail=(0x[0-9a-f]{8})@([\d-]+)", out)
            if m:
                lines.append(f"• Diagnostics: a Windows update FAILED to install on {m.group(2)} "
                             f"(error {m.group(1)}).")
                all_clean = False
                mb = re.search(r"MissingBase=(\d+)/(\d+)", out)
                if mb:
                    lines.append(f"• Diagnostics: original Windows base files are missing ({mb.group(1)} "
                                 f"files in {mb.group(2)} language(s)). Use Settings > System > Recovery > "
                                 "Fix problems using Windows Update (keeps your files and apps).")
                ml = re.search(r"MissingLang=([\w,-]+)", out)
                if ml:
                    names = ", ".join(f"{LANG_NAMES.get(c, c)} [{c}]" for c in ml.group(1).split(","))
                    lines.append(f"• Diagnostics: the update needs missing language files: {names}. "
                                 "Add that language in Settings, then retry the update.")

    lines.append("=" * 40)
    if stopped:
        lines.append("RESULT: the run was stopped by the user — only the steps listed above were done."
                     + (" A reboot is recommended." if needs_reboot else ""))
    elif all_clean:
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
# The wrench animation: pre-rendered frames of a satin-gold adjustable wrench
# turning on its own vertical axis, embedded as small base64 PNGs (the same
# way as the window icon) so the app stays a single file with no runtime
# dependencies. The artwork is original: a turntable video the author
# generated with Grok Imagine from the author's own prompts, cut out and packed
# by tools/make_wrench_frames.py (a build-time tool; nothing here needs PIL).
#   "spin"       one full turn (front view first)
#   "sway_gold"  five small-angle frames (-8..+8 degrees) for the idle sway
#   "sway_steel" the same in muted steel-grey (idle) and "sway_green" (clean)
#   "pulse"      gold-to-green crossfade for a clean finish
# ----------------------------------------------------------------------------
# --- WRENCH FRAMES BEGIN (generated by tools/make_wrench_frames.py; do not edit by hand) ---
WRENCH_FRAMES_B64 = {
    "spin": [
        (
        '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'
        ),
        (
        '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'
        'dKRvN1heSDJdbomZ0xzlJpvz9g9ozT1L3/cu4ciJzizXIO6Rxwn+pdRG/hKtESRr0GWWbIT3LnMK2dtaGR61yJ+H18StsncJQg/N'
        'chu6XufUMfjLT23SXI5ql2OrLE2MpOcuzhjX6xwijg+sqYSk2g0Um8lLgpN8djZGKhyGX3z5t1yYs5vWD07Zpm7JVbTbLK92SIbE'
        'bynfWlVulc+imk7b139Sil41yeHhW04d49RCcF+1ka3dmcrekqxslFTIvGPXWNJ09b0qG3md3VRuSjSVy+qwowxz2MIaS+84mzM7'
        'm/pdpZFoKs/cE51lMonNvPFWtrwofEK2laVPdhjjisjhY37e5YCaf8kMqnojq9goO6Hav3oidUXDQbFT0iPweeifKt99q6qkJDNQ'
        'ypavsA/Hm5H3oU87ZT4f3bp0K7wa8JK0nIjbygvTLXgNlQ/I+WDJO/FJ66bShrReu2b5ipN2rSMtNPUNbiCeV6bHRGtrE22eqioU'
        'BjriIHfMVs7QJPbWTU3PyFc+hnxE7eXdhhzemU8207q+/gBXvr1xRWKV9bWpmQPkkp3qLOQs3StJvwxu+d8VfTFXuapHlecoU93L'
        'J/1RDec2IwzCNirvm40MLG+h4ej28iJWsvXU8CYxt0RCAm7npTklOx25V2rHmiyndZB/TrUgd1L1CwEhLjLIOk50RVaoDuXdjlSv'
        'W93ph3RgGXScdA7dwU3xEu/BiiLjTVw6ZlTeohIa/g6T0DHN6mxD9qb/ABwEZcv2zBgMv4iEQgFBEwmZ1ASBhm7hJbeDZETHm5v0'
        'ApPOz6un1ZAfQIG0A/nGNDHtWbFLkkP/MKebHqdKTOeUnojfHxDoIWtA0sSQb2QKvd0V92aOCQ7WMFJn2LePqik5HbrX244Fv54j'
        'AIVQwEhSHrl7/VWYmVNVwbPJiJ4Osw6hw0CQadolPhhRVfj2+o/hBk80meuN8LHsoI1DA4YmJqSt6u/rT8SCaigQkHE775yL7tZK'
        'vR416p/zk5BpweaQIQOkrybGxsfPjfURXE31I3v5zavZtejBk3ZBG6HD0Eps/Oyz8XPnAKehB2i/93qtyfilEq0dNVfmJYcjUb/g'
        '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'
        ),
        (
        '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'
        'ibgbAUTuAAAAAElFTkSuQmCC'
        ),
        (
        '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'
        'JP8vl118Tut5wgIAAAAASUVORK5CYII='
        ),
        (
        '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'
        ),
        (
        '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'
        'BwAAAABJRU5ErkJggg=='
        ),
        (
        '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'
        'B7SnLMQZF63uAAAAAElFTkSuQmCC'
        ),
        (
        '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'
        ),
        (
        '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'
        'rkJggg=='
        ),
        (
        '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'
        ),
        (
        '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'
        ),
        (
        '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'
        'rkJggg=='
        ),
        (
        'iVBORw0KGgoAAAANSUhEUgAAAFkAAAEsCAMAAACfTe9bAAADAFBMVEWdWR/cYyDcnmeZbyTRr1WYnRzLmCWpY0vWZ1lxVBns5V7t'
        'oI8qEAkcGgWpiyl2UhJpZgrNqFuYcyL5EO1gmAebMCX8ICR2Vg/o4pmc3R3rYJkuEwlGIwu0ji6ni1DAnjn/meyd6F0B8P+OaSXL'
        'qmLWLFH8ZujAljdqyg/+6KfCmjmtoF50VVUiJkxcYI3w4xdmDgDxz4e1lU8jqgCJcU+lgyDiw2rnyWlMND6eNVUQ0gCWGak4FQMA'
        'RsQSkVgACqD/N7MjmIlbPxeTn4K9m0EOqv8AAP+VU/91P6iSc4See0I1TACEDM9+xZ1bxkFeWW7jxHwAAACqhC6jfSibeCXPqEqP'
        'aRXoxWy4kjeZcxvas1fEmzrjvGSjdxulhCl5Vw9rRwzEm0Wthi7MqEnhuVzJoj2mhSuxhyynhCpWNQmJaSdJJwashy41FQMnCAGq'
        'eS21lDS6l0W6mjS2hS6zdzPImkoXAACCXA0QAAGUaRm5lzWXdRW6lTYrAQCadybJqEWdgSu7mjXcuGKUZyKNaRGLaBWWdBeceybz'
        '0nr12YnDoj3Ts1GZdyf///385Ji7lkZzVgVRKQCRahf6/LWYcRevajL+/9GWZRfDhzh1ViS3iEuIZhOXhiuceCvId063iEpaNACQ'
        'VynjuVeLaBT+6orOeDGbchaZdxvtx2qtikXoxW5vSAH92nWlaSqwdhjLl0yoeBrCl0ehfSahfifSiE3NqFXZtFjewmf/+I3nxWaV'
        'cxryVjt8Wwo9IgZ6VgxIGAD643e2eUWuihViOQbCoTxlOQGolxO4lEIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADdgbR6AAAAyHRSTlMdDhZi'
        'nAIFDg/yAxSpCONnA1+dAgEQBa4GAQnL6VNUmAgBAsv1CAVOAfndDlgJGwEIXd8BZKuU5FoNAQVtBgEFBQGdHr8DAgYKCacCBAMB'
        'C20A/v7+/P39/P7++f7+0/39/gQC/vmzTo/9/vpw+vEDAv7ONywC6P7YTowEbgGS1vyu/kwGjoqu/PzTA9YC+gMFAXIBawwCOC3+'
        'MNEECAkEAS8BqwEaV6wC/7EEASsuMAFRjc0ObNH4AszQDNb9kQMDKwT/rQEBUasMnrkAABI+SURBVHja1d2Jf9NGvgBwxbm5wn3D'
        'Uui5PfY+37Hvvq+ZkWTJTmzZSZz4TEwSAg1HIEkJJVlSKOGm7dI+CizQAoWWpfAo2/bfer8ZWbaOkRJL9ntdffqhJXG+/fGbU9LM'
        'ICBf13ODJxb6iFA1Ggr9LVObT9RWXosaYrHUqrPJAfjNYC3l5WgYw6X83aoQ2K8O1jIbtzC7FKnp9sCfoZaayWNoEpfoBNhJhJL+'
        '5O4RhzwWK9E4IRWbQsgtbE+ZhrOkwfKlAZMMtHTo05WopbVaGeDuHyI0H7ps/lqyIkOyJemzVvTPVcrPodCtph+FWtGaWbPcfQeb'
        'LklKNJ3/z+rkQTSQiyWOha//6NUDla+eQBtz2EpLh759vRr5E9TQj3ExDNcv/qsFhcrfmG20yDgC9rev/3XLYuVP0GA/TWSYXUvQ'
        'x5VvDWMnvf111LrYmGnEcOnyUrTE+PokOo+d9KFVlU94y80N2zBfvogujttkpRPoIfSDxchfoW0rrPLnxrcuoUv2mHG0R5LuP7VF'
        'zZVPo0up0g8dYfIqtwptVJCI1NO0zho1V25u6cdluRPkz8yVsTvlkHG4U4o0rdu5kDyIKlVWl1fRkjO+uaSfOORiOBKJrPrNiLc8'
        'gIQVlXJnchPNr3HN55wyfC4SaXr6bz/wlNe2/gwbxU+kcCfQTT80d5ZDHBnyEQk3/Wqnl3wRmZuvLv/8RmVkgiLkydJ0Z+eDT9/4'
        'd3e5Bd2OOeTrk6jbJGPeNR0+Er4u7HSXL6J+7JC/GDTLJ2I8OXIs/CD82T8scZMH0HbL5xMgd4a/SFZGjvdQd4wf9PSD8PVQue8S'
        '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'
        '6BDHvQkU7wAAAABJRU5ErkJggg=='
        ),
        (
        'iVBORw0KGgoAAAANSUhEUgAAAFkAAAEsCAMAAACfTe9bAAADAFBMVEWfoBakZR+ub1HnYlzbp2AjDgzh3WG1lE2SaR75551SIwFl'
        'XAPtoPHdmhFvUhf95+HtCRXMoE3naSC5nTjvaJeLZRxoowfzmZbCnjt2VxT0FVXXtVnQrVyWciWk3iH8CvYmHgb0a+8wFQRLKg3F'
        'mTsrGBtILR9o0Ae8k0cjYBK8n0ny3JG7mUOVb1gW8f+qKCCdgCNuSwo2mgCg6lXoOI3R2yzjw2ij7quNb+stLUd0lW5kZp9iYFdg'
        'PE3mw3EAAP/Ajj9eODoxWVUhb5NIMmEQU/+fiqakfUOTd2Iij7Y+mse1JsKUAElTx9B//5d2yWVzof95Y2Q59QDXs7EAAACshi+k'
        'fSjDm0HCmTy8lTnNpkmcdyW9l0Las1aLaBbrxm6YchvjvGOuhi15Vg/KpkZsSQ66mTe7mTe3lTOphStYNwq6mDaNaCWlhSupeirg'
        'uFsmCAHGoj27ljj///s2FwHQlkeDWxKegSlJJwSrhi3auWbKl0SqhivGlznRhk2jdiuadyUwBAC0iTGQahScciUQAQGifCjEmTvJ'
        'iUmuikQYAQGqdi/NeTG2hDWmaS6ceyZ6WQpySAbOp02cdiP01Higfib02YiaeCKOaBjNeE2JZxLJhTOLZhbHkja7kzeHZhGZdyRI'
        'GAD645dlOgSSdBWWdBqaai2OZhrBmTnDojzGjDeHWgp4VAvIp0fQpU7lu1qUaCVtOgHylU2hfSfCoDsxFQnNp0vNqkl1VgXBmzmU'
        'hg/ux237h2qVcxnzhVHVtFPodkqUcht4WCZ4Vg3EoD3mpXOupDakeh4AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADAC0kKAAAAyHRSTlMDFhcK'
        'GqQCCV0GBAYKAvMFBVgM5wqZAQioYAat6doBAgkE4eVpWZ0BXQTl7pVZAwy7mgEBCAHVARU7JBMcTbIB/3IOATwBKf+SBAwFBg8B'
        'AQV6AUsA/v7+/v3+/f78+vz+/gP9Af3QsQSw+5H90QH+8PpvAvgt/fL8cPwDkQMNS48BTgNU0HFOJ/7nMxEwLs/MAnRu/bD3rm4P'
        'swmTNFXTAgH1/wiSNVFtAS8Cj9RTAU8BEZKN0I2xBtUBAQvSEQYSrfux3BYC/ymSfacAABRTSURBVHjazd2HW1RX2gDwGYqAEowF'
        'jb3FaPqmbLL1672Xc26duTMwDmUYkDpUQcACogguKiqKa01idNWsxhSTqDH7b33vOefeO7cPngvPfvchPhGG37zznvbeagTxbWVl'
        'hV4R4VAPNEThz2W1iy9frH945/k02A2LK7+OPpNF5fap57fALltMeTs6IUuSpCgPSyDulxZRnkYTRCb2Jgh5GZfc/3GFO5W16Fod'
        'uKIotSnxVb9BHS0vLtOffX/BW5ZERYGvTSV+hr/cj9CFkpJ3vWKupzGLACsQ9qMXjHkrWl1ySo6v+n65Sx7thVQQWZQUSYlvKkIf'
        'Rxcur0MtR+tlOR7fdOe4U27pFXVaIlErf1H0a1S2UDmCfvikTgYZfrEEVdh/uH5EFkXRlCXlozse3c9bbkD322VZl++4Ps4JUyZ9'
        'D7pI4s40Wr0QuR+VNAEryTES06lh1GJ/2wZZjInGBp1PUhKnXkfHC8uDaJBGLJpyrT3RkTrTFUnXg7ATe//GkWsveU9xO40Yvqgc'
        'RQ12ubZetGy0FeOJVcMQUrAcQe2k8WAIi1R+eM0uN6DaJlF02vHEXmSjIx6td6JOorAuf+mIGbZXJRct9n10FAZBgDyIztXLsk2u'
        'LShTO7F5lbXvueR1xU2ySz5ge8kKMkO75DeUGRiNB3zlBnSJtJ1Vvt2APrW95mvaoSVXqvsSD4vyHcQhX0Cf1UlmzKxD3z6AfnK8'
        'O+l2dlmi+ag5hX7uI0fQgMx6HJvdaYcec7zK2e3Yu5D+MRPPpzrigEf0XFjlLvSBc05a5ZAllo9E4stio+vZ5Jf+drBelj1k55JU'
        'vEqSnDKlz3x0ynixTY5sazebzyKXOOX3kUWW2Kb3vDNfjuntHbFNRP31RvMxmA3vO+5R2iVLRhNKJk0yfaXvVDEqdso/ISPkAjKZ'
        '7fQ4rTKhz5zZ1MX6R8Q6+r5rMpNslU8tt0+jRK5TJHs2GC32QdDbtjrkA+goWZStDajL9+zTKLyypBcrojMbdMScScByvs8uR1Y3'
        'kVhtfYNNdqPIVR0ObqjWbTsMbRhn3SNiCeRinSTbuzOtKrwmuxXw9R62yLTnkVdDG0Km+61yA2pn3c0Ky6L3ZEe+8XZ1zByAlunj'
        'SgKafJlVjqD6NomSstkoUoysRm65/yd0f+9bsZjoMZm+eSV+6t/QubzcAMnQx4hDbnNNdjCfdTXJbpf1jjfjmy9COiL2ZNCQrXJM'
        'Edco+2hjWz7d/Ut11uXbJitv9kE69uXlCGqy5DdPK6Lc1mXtQtA4XW/Jkui3KVfeVB5Coo1f+Xbdtia2XhsbexuYOIi81dKFYG9C'
        'NnqFZRY15TNn4g+j6ELE/IWxOtkWtC5DPkA26q/+/jLUVc9EKS/aPgHIt0+gAxEzzSNsMZEsNAgxTcNtJWgl6xHk1Qea9FQwmb6L'
        'TU5cid8+apV7rUPP6Nci1jQtWU7YBpKRC3vfqifTnETHRX7OkOyy0o4aIuY6kZfzIzwmA6ydj6JaeN22rvZ6WP8UydF/9LnGWAEk'
        'Ir+KPo2YM+iAl5wEeP4GeQGwX5FOZQZqTxzLEP0ofSD/Ef1kyB+gRn01kfObiHOaVnXzv/6yZFXTV1DPipJt2pS9ZInKr6BIxKgG'
        'VjdaTbaRJKfm9rY3vUGSoLeUo8PT1Ortw5q07wyJeV3ESPNxtyyq6VRKq3sDym/bauol5/8CstL2iim3eMSMBS0nYNcYy/f1vBwz'
        'Jify176EIr/iE7NE2KSKY7TFHBOEt2z+FAsCluV2Lxl+D9g/YZmwkuRSjY4BuwT6d2NsI1nBqiArWJAvmf2Zythg4V29Zxsp/7lE'
        'fRaFP2UmA6tiWZk5I+LGi3QEsDzTmDFO+rOsD1hbWE8DY0lAohLDCigDG1GR2eu+a4Sf0SQEbDaWjCSWBWAhXJhwYxjiwhj3Qt1o'
        'ysuuJzGWnMWrO7/G6IzpOYjFaGPDO8Uw2cgHb5z4e1NGq2HhFt2zix1m8xSg5h+UJV0TWAF6BQv5SPEHUV0mc6jsNW+ZMNNFNvfI'
        'eiJI/nSWuGQj8s8mYLeAycf3bBxoM37bfx2S6Yc1soGxqpEuD41nsAzuPoL2mJUMzKFBpO4mYebDLL/AJnVWsG4k080naEllyFEo'
        'ASXRNTTyrKqqWronkwVZ1lnRwQpGx/jaUjGWoSY9HZ6soCa1VHpna2vrU0iuBr3IaDPBFfLpMVYFRiw7a55ppjOIlkv3dHa2th47'
        'llE12mayh0th2pct8gV0oV5xy+RzJ5O5dAZUcA+XlpZmZc9wVUP+WZFebEd0+HX0litm0qk0LZ3p6YRgjx0G+Zcdy1XsFS2VCSwY'
        'IRsx3182eDBmlWFmUjVIAmGBPAzhZjKHd3dE5wXfjbzlwKCxf8DkjuiRL54JSl4GWMuR5NJoYfvv/y3Nqp0PXiutYh9c8M7yyRFz'
        'xwPkc6h45MlJNZtS8tM5HEHC6askYFBfK921s/SfDo/HOmHrUR2yanwDQu4e2LanKC9fQxNn4e1iqXHRMvHU1Gi5VDrds/Nw6dsP'
        '1Ezrzs43+jJbxsfTKc/GMwdJS74EPbdnWy8ZtBg6fx7GYo2gpTI9x3b2HC5NK1U96UysLxfrS4ynDcmWCZblI7ZK/xxaS4sYmBNw'
        'fnFNagqGbtHaqu5qPZbq+8c0zqp96ngioaQtMWLzf+l/py0hgzyIihspTNYa9hZkecBxEUZza0ZJV6VTm2NZMaYqWO1TlHTWIef/'
        'PFIMcVrkPVB4YQJrhKZzApkbxBrtamdrVV+VOq6JSlZRVDyukeZI5eG8TMd1UZH9ONLX6HeYyfA7ySSmMyS0S40AIzrdp+LNAlbU'
        'mCJoUPJm1WyaYtikDbl5yHYIM0ImuqFmMpWBnIJWjNFVDf6mKJmeVDY2LmweV2MCfOWwms5ls1ezBqvnlzYf7h74cKsj5jJUeZZE'
        'DDVcahwzFrYkrklfzWIMbAysVDabyuJ0OpVLb8EWmkUs23ucMQanUbmmZqHqrEpnIcvGpvUJV3OCijVItDaeS2dTKZzNpNOZtNF8'
        '1sBhwoi4jl5eRkVTGg0Z0mHZYgrImqCm1GxOEK6mUuksvtoDA1O1xcy2LY6QqbwedZSnqAulpyVotSZ3FT6KkM7lUtnxVCZ9NS1k'
        'YZo+9hS7aOF37oNdsL38TsmzVBWBq57BhGymQxnvSedSwpZ0Csa02pPJZLJq5hhMI/Y802k5iqJeR4mHUdF76XTVVPXd9eX5kJO4'
        'rwfyChokNzue7unp3JnNdpZWbtBcIfe6jimaf++6e/dGEeycFT+x0DXZXRlIQQqSm1HVntadpQ+qqg7/8lfnnfDpElQUfMx8egW6'
        'a5Hlzbs6OyEFEG1rWn3aWfrb35Y+KN3+L9UOWR1CUd/j/NHp6Wn4aRFae94a9NPWY60Z9Wlr64MHmadPH+xG7/zi17/aYIsZRlbj'
        'mCtk97Hc36NDj8mcS2AhKW6GrnC4Cubn197eXbrrtd2oIjpb7ewZam/l6ws567F+TjXnXjWR6nwAS2B61+5/7/iHv/tNxc1qQRL/'
        'ShAcIf/zQs7UTKPJeYGuQCRomDwyr73916Wlu99B66PlB/USxh7ySOXCzi5tr5hVjSVIxQkt/ay8q/IXlSs2VG+RWdlozzJuPOfO'
        'sqd8CxU9MRdotUZJ5ebKD22oPglH0WT3qIZvjbBCbgFnah5BzzMTHZvRUlNT84Lo6dKQx+ynO4LOAf1PyZP8kpzoU1XZm2Vyb+WK'
        'BZ/Fi6KJx+ayHEvUKCL22WB1c87LwWfErq2cc1SY2DfkAc8s+8n30ORJvACbhDziHbLf+cEV6w+qCwhZgpC//fqFzpYOd0yquJBL'
        'Zb+Q/c+W7jiLC7AsGYMver77HhoqCNNk+Aq+544jlQWDlmkyal9UXo4OFQoayvfG4zzXFRSdLCDD8YaBgA/tC19G1wskQyTJiL64'
        'PIxuBstwzKj5ON/1G4NbCskByQiSV3TY00H3dSzJgDT3oloeGdbaZqur0eIs3zMU46gAx5Uhk6fzsJaCY6Q5UmEbyVBw4w+cV+As'
        'QwdNWUtpZAdKzZm0IuEm1MAn38v3DsFMg6bTMshBaS5wBc6kGXI+v5pmNKA8wi+/3GyEbKkucipLs9x8jvtKpxKkN2HSOoWwoOFs'
        'SKPjbPULyKNsfw5kW0lkyPVBDVjoSqdDbBq2z3qawOSmMPIQTaljWNPcxBU4yBxCnmxmPddeIYIsU/kAv1zsJ8f2K3D4OoS8ttFH'
        'FmsU+WIIeRlqpCn1lOsGQ1wTuA994SGTKkRMKHU/hJIP+sgKyOdCyGUkZnm/j1wcQr6MekkHE73ll1fyy6NMlhZfvmWTZadcsViy'
        'QetyfehsSD7ZeOXljjAteCRIRv8f5VqSDXEp5H1oIEDeGCrmpZLRykYiO/dfFyEbqLKRrv8+coheh3Y00rXUU/5qY0fImP3kuiWT'
        'w8W81l+Oh5qf0b8GyGtWh5E3Uhm7ZRHkUDGvbg6Qw6ywKNosL5E8gf3lH4+HkSeD5B+WTA4Zs38L/him+oL6GWJu85Zvh5SxtxxL'
        '7P9xLLQsechyOHkYlS+RvDxQlj7jl6dJUeArt4WI+RGRZV+5i18e9ZdxzX4lhNxC5bi3XCN2+d9QU0huCJZX8cv7guWjqIL/WMEX'
        'wfI3vPI3pPjykePhZSlALgkpy4svl1DZNT3rsvQJ+gOv3PGyv6yEkuGKgyD5Vf4WpLK4JPK7niVSXubPxrvN/nKi7Y/oe245GiTD'
        'RaF/WCL5YYiYJwvEvG/RZSG8jJdKvvFnkuvDym1LJkueskjkTznlYXTXVxZCydvp4We/mOHw5dqtnPJyn1LUkNd8y1vJPCog13HL'
        'oz4FI5VjsEv/Ha982U+GiUMgcv+SyDLIXbxyS6BcE0KuLSRf5JXLyHFt2V/+6jNemR4xl3xkXKNIF4OWq8B5o/KLIDkOcgmnvL6g'
        'zBvz2tP+eQZZPrr4sroIsiAr8hLIxadJnoPk7znlc6c9S1Emx+NrPgklQykqeMv75U+CFsJgubGQvIxTLmomN2n4yArIxSiELEp+'
        'clz+ZCOvPFlAbueMebiAzJ+NYTRB8hwgN3HLQ8104veS6Y5KE2evGzaKgkWXtwfKQgh5uVF8LYXc/GeSxXpO+V5ANoRQ8nSwDCVj'
        'fdCvR4JOwvrKgi6v5xsp7IqTQJlzDF5eMrmFyXKAzHkNVW1edl6DCdcYCxLI34aVXVd3Cqxk5JcP+sj0Jhq5T6n/jk+OMBlj9/Wo'
        'VN4fvKMSJO8gF5y0ecCmPMgnv1RJL7/xumqU3t0I8hif/PMduiz4yl188jKQBbh000tWmfxZwHVDAXLFh0SWlkBGH55mMl50eW0h'
        'WeKVJ+BWIknybcG4UneJS4ZC5qRPIWPKR3nlLfQaZ49rwgVWmkPR388tS0HymqMBC2Ek4OJZo6wLiplT7vaTzQKaU54sKLdzyneX'
        'SIZTpYXkNbzyoW56/bvXrQiLJwuLm+chXEhu4pQPGTJ2rbBwIwi/zApziR7VX1z5EZrVZa9KBhKkxCU+edRfFsLJl2m5IWGvXkdl'
        'kcifcsi1uux5yw6V90v1vHK3GbPzNlUmty2GLLjzTORtPPdN/Ofqs/lsWGjznm4x3la/g0f+j5eY/Kf8XfIOeT+n/PH9s3BftiFj'
        'c7joMqYxr13HVTGSW4zyMbvucJch5m/f55FXM9nz4QGmzFUxHveTLTF/xyVfMGTsI8cVTvl4Ybnu/mJkA5uj0fgGt7z6pKecj51b'
        'ngySVSbzHI1fjqKBMitGu/wn6Ij/MkhkVoqa65VT/qrLvxgtELMpW2ajsLIes7z4Mtz02A1yfrGy92smw47Ki8vTpKwTPB7Bwr6j'
        'QjEDN7+MLI6sxy+ElG/p2fCYjsiWBBselXuJo9eNkoLRIjvaMJyM8zK7+zUmkr5Cl4IkDiHDsR7BHILktkz6+FqFrTJhZYjTcNld'
        'cnG4YA/K02QY+RqT28gemjmBwpcIF6mRJ6wwuZ1DhuOA5LDqjJSkTyqxDBG4CiKsTGKeESkMj1sgT+jQkjTumjgt+xVym9iL9+cW'
        '/T48mT0CZap69uahmxs+nyI3VWJy+zt3zC3GTZpws2py6vMb7LsdN8qnksa0yi93s4IW4PKVaPu90ejoo+1wtcjnGmtNXrnWkLuT'
        'KYAfsUPNg9cQes5o8hQ13phVdi43V11hedn65aiC0vS0chNfzOx+0uTUBHI86qDsWVLFYWQ2C2mz3zhvTu24q6lCaDk5P+S88eJr'
        '9Pw8dJDQ8uMLMNJt23PUcTOE3IKuE1lOXq91PZFgBboxzy+vA7m7W5bXXD/uuqO9BV0+T58JGLRD6Cu/v/KJ0E0Oqn3R4oq5Fn0/'
        'Z8gHXlheQWIW4Dz6wKhLLkMV1VQOutk2YIW9rpJ9a3kg6npRLSqZg24Hci+HPI1mk+zqriLXc+xrUdkcbcGg+7AD6rpymN3lmf23'
        'y5xDEHrh6BMiS8188pAGc/BMIr7qlvPXR9Gjx0SWg27RD6jMy0jPSswkNp1wP0fhZjd9cGbjYAPX0Z45SDQ8zzl+ytGG8Bj9OfpI'
        'TngSQi3XUTVIh0CC3nzJ8ex/dDOJoa/LkOZRnv2UrSvPk+sVIdObR5CV7jgBTzECmTxWh/OKhVkSdM1MXLk9UmS88vcIjZ3X195e'
        'tIJTHnumkjskZuJiXa95Q9jKCeO5SydPIO6rwQ9NCYyGTz609h34VmXR7Hz+QVy3uK/qXLmB5EOOJ4A+efb67Ozs3GPzVt4nRYg7'
        '5nvo+TP6CAExDvU9LWno80NZLooCOkbBmIfR2Hua/kwMusUMV308FHj34AL+ZZauzzXV43jd46EKFPZfwHm+YUpTbadroC4/P9GB'
        'wv+rPSvvQp2oxy2Qx3Ym52fHOlD/Ivx7QB0l5WBr+mPctPm5iYoF/NYCZAiuY30UCtx5bX7+/NzNsYW4C/y3dcgY7lgWiUaj1/ZV'
        'dNDZrrD8f5r9YmnpoMMuAAAAAElFTkSuQmCC'
        ),
        (
        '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'
        'RU5ErkJggg=='
        ),
        (
        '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'
        ),
        (
        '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'
        'TkSuQmCC'
        ),
        (
        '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'
        ),
        (
        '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'
        '0BLDMZss0q3JGjOuX7a1tV0nPWuVndns/fRwQg1aidbyKOezeSEBJ2A2HRMkSTLl2bmZoomeCrNq0Fnq26cAPdyrKlaitcR8SkjN'
        'ZzNCLJtKpdNZTSzQl5IOTvlPYPS7VtEykI4bdjmWzS/Mp7NqBlpnKOEYk3V7drrLPhlTbf65eaMiqNA2qIrVWArpdEaAJKhbdqfh'
        'uB/TqGQcGHJ9c+YsaGw9gsGgVYQL6fvKjfRw9vsdv1yzBQfdRsxwYF2erG/OvAODhp40yFYRxtPp3m1r1vzywYrWvi0AZ3y2kJew'
        'gkC6TjI3GLQSvXvNjg4Y6eU6ntgyn9LOcpzPCrlrKaseLXeUEnkCptt7utqe2AaN/i5ss30G/bvk0taArt3SZasI38ptB3ZLJs77'
        'o9ho8z6dFqFiPL4E+T96TmPQalAzi3DrE09sS8HgNqq7PNIoHzn+jG2Srp51qwe3sAyts1CUe9WzERwbR3jzQFrc2lrBqCR3bYaa'
        'B4eVaLGE1W2Jjv0nubIkeYQEbjFZs+RSFo/9746Qi0srwRaSO60w2Uy0j3c4xE9XkK4lrg8eJA9OsmsXJhpbB8mJPpIkP17qmuZ7'
        'pOe0kWixIiw9N+Jc5aqult4kLym6LGET4ZyMn77gXOWqypPk41vYtdEbNZ+jfGRPZaDq2jEO8FU1XBHef3Sw9Ipdl3yGtJ7UMB0V'
        'XKwZra7kGXLuNku0yFc4xLEXyHfu7is4gYtuGq0kv5skj7la/b9JXtypwVFJ3v+c89pubXmSTMIgX1PlSsn49Ff/5foui9PQM1WF'
        'CgX4yljFE7CWvIm8BL1pzVaEbJ7Nqs2rHToD9clnSNMhnKExE+2TYRpXsNIO7dxhl/JV8tRGuywHBZgnUM1/rv9Hp95AXXLLJrJW'
        'AzmsS2FB4n1hmC2nRqNRpc7VKsEvoUZD0HrloALLCFXygimvci2fMYqQVY4ByQg9r1CjOQq4lgPkxXFTFq1y1PLsQ1RrjmrKk+TK'
        'hFntqGTWiXBewz91tAuaFrdyM8x74CQekwtXbEVB+a1q50ktGW7kOM2WC2E2xdZ6aAr8KXED+bOHe6hOsdVAlH22tlTAIhTfgMVV'
        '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'
        ),
        (
        'iVBORw0KGgoAAAANSUhEUgAAAFkAAAEsCAMAAACfTe9bAAADAFBMVEXapGKWcx5ZHgSckh7VnB3MqFmbYiZeXQPv03T44N7WbFga'
        'GwDu4WIVXQBTMgb+6aupcU2ScB754Zaa1xDUsFF0VQvpy3T5n/Ctl1zwoYnlbiJyoBTp0IjrzXbs8CPz2oyWbB5yTgzEnzf4GQJH'
        'JwspjACqiCjYp1B5Vw5k1lm7oEzZaJutjCctEgSeESiYbE+kfEe/oD7cv4O7m0EwEQG2non/VvVPLg+X9Go/NE6i9v+VwqsAxP+/'
        'o00Aiok0f0sT/5qrAKR07QB/tUJCQkIAAADQpkeshi/bs1Tvy2700nfFmju5kzeaeCWkfCfiuFmYcxuPaRTGnUKyiSzKoj332ISk'
        'dxflvGPNmE1qRgq2ky9YNge7lkSuhyx4VQ4UAACqhSuphCpJKAeNaCb85ZGqhC6xhyszFgKEWw6phC3auGbJlDLJpEz+/v6XeBaa'
        'eSklCAKrhxaZdhepeAuqfCuXdimoeyq6kzWcdie5mEWjfCmxihjsqWyXdRrKpDzMozjGh0vBmzacdSbPqUVjPAa6ljK5kkvSmGrm'
        'wFyxika3lTOieSnFoUmmfiedgSaruBK3iEzEojaaeC+MZxfqm3M9IgeUpxDBmDcLAAH55JTQp1DKhy3wtW26lDSGZBK5kzOtaC6w'
        'hkyMaQyOZhZFiADy2oenqBPHoz2LaBS5uShvZQCqawHCnjnSqmLw2oKPaSqNaRmoeiWXdSJ3VQh4Vyavhh2vlRf6tqr/2P/Np0nv'
        '15BWNAVcQQSifBbpxG+QWBB6Vg7//5fuulSGtwD/qI5uTADupVj9p6sAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAqMf5zAAAAyHRSTlMZpAoI'
        'CVojA+QHCgMGAaYGGNf3Aa3qoAYuBgUBXlwCommaYALoAZnwZQH5B/fdCEX/SVGifSYCVwEsCxwBQgIBAQQBAiIA/v3+/v7+/v3+'
        '/v7+/gX9+/7+BPwG/P4s++nRsPv+9nFR9/6M/QcEAgMC7ys1FAhPLlRwTZADBkiykgeujc/7sAoC//vPczio/AIIcTiVA/cBktrV'
        'TAkJjKxxDCsFUAGtAsfWAgIN0P/RS3NU0c38RwIJA4501/0lbgmuAgMCBwMLB3BhkRIAABJWSURBVHja7d2JexNHlgBw2Rib+wqE'
        'MwMEJslMMsfOvfdZVd3qQ90tyXLraGPJtmQZgwmOIQQYA+Yw17IcM9wJZLNh2WFCgJmEkJkENse/ta+qu6XWLbla+Sbft00CRsBP'
        'T6+Orq6uLgdQu47A7P5ZOOyf7FrH4vH4ep9iDofnlL/07NlChDo55T+yn9c93d15jX7xdeBY/FrXUMfcNQh9ySOfozHHJyaHNw1t'
        'gL+6IDU0MjCwjZDe/JW5Dej6chdCU6khoF6To5QaBpQdCh688hOEPputPIrQrpcodlYeHKTyGwU5GWVv1T07+Rj6u/MdZ5k0OBgc'
        'fAGh111ZBTm6MYDGZiffRakBGjAh0cEgkycLMolGg9H3AjRfrctzUN8p+6PnAQ7Oq5CDg5/8sHaqa8txdHGvwpjvD4ISDP4Z5AHi'
        'HiJ97cqGTrSgVbkPoQ+X20iUwUGIeWJAdouQyUFI9aJW5R6UWu7JBWRjI1q64HBBzjM5+kknCrcmv4VG3U9u54LK8wP73GQogv3q'
        'lQ1ofkvyRTQ27JTVPDvk4Lz30HfQ3oKMbTn43na0vRU5blc4OJJOyGB0euXvuy9vaCnPfWjtkEM4WXbkIVJshM7LG09XL8RAjaqc'
        'cmtuNFqQoSkXZeK+PvjJQvROs3IfGnMJoZCM4O+h4xwuyu7LwSvVa16gRshnHCFYgIO/f9PbJSmF16OfILSs2Wy4FcNTfiBfReh8'
        'oXkrojfop83JYXRsoFB+RTl41dtxeGTaXLqakncW0ylGPTL0x25dJKqW93yaW1DVm5D70FK3/OQoy7Noxwdd0jtn5LJGyILeUCXT'
        'gWodft+I88+dhkZl+J/JFY2QVchb0LYay2GUcv+5/YlF+wg+j57+8z65ohHSoH/SVAn2eNNchKn8HVTs7JJeeWNPRZcXqBLyqJsM'
        '4g0Z5M5F6CW5ohE6rWhRE3LYrQDJqFgiQ/MekSsbIfwV6JfGGspzimnGUbEIi8F5570dhyp65Y2fQck3kP+xmOY8yKJHTnlk4mkq'
        'NB2n0bMGsjfNIIte+e9dWcnkLFPxpiP6Qnk6AnXSTLwRU5qOv+7olvlpAg4zkYl6E70Q2m4DudA1V5G75i9JfJr49FOTHgklKhbk'
        '9+JlZ60KeUexAEkpLMK44Bq6tSQBKIs6YcJbs9ZJ/3BRWb2rkG+jSVKsdKXyn9FYJ6UT6TSwZi7v1Mog/fFCo1rXgz6sIQfn7dkC'
        'neXkQ9O0rFzOUqMlvcrznWiirrwQDcs15JWdT9dNnurQ6ZHLQRsUCzJ8+XxZoqv0G0W5NM/z9sB4ueOsRl09N+ME7DQl+LLsdBio'
        'cnItyOUho+EBRdFowDniZqKkTtaTr8FIQ3ZoubQA30TvdiiKAiGrBHvjLZQvFH9tOYwCIMuVcnDlslEKE0MQg9FoWcB2V1jSkwYq'
        'hl19Tsxymfy48/BM0lFFUSyHQd5R0ikFKi56FlWRT4RwxDgiBquE6qmUoyValbrxoVxo3a4awYK3Z6shB+rKoyVy7GUsSaCWdJi1'
        'ZPE0WlpH7irWZ0WTDEOIeUYsdWVRLL2Iq8jGOqhaGtQBRVVIvixWHrnrDwNO6ZUNF5uAxau15TCK272+qiqqquowqos2D4OM6sgd'
        'qkJRsFVVI9VkcXbyaAeLFpqwomqaJrYC15efnTqrqCSTzo5fyqiajqOlaD04WE9Gi9EwlRP9/eP9WaBJk2mGV0/gk9115DCaA31O'
        'ZrwfjvFsprdXjIpV4DIffoNlGa+8XTIgLZdTyxVi9rPjclbXcFEunkDEGG2WxXApC78+/rJOX7cDhTt6FTO96pGZGO+/nNaKF20u'
        'IwpYUnNqCZuHXwU8/HGdbATQrQ5NIzL0FjNm9vJlqzdWkukYxpKsWqbeK7AswO9otGIevjgaQHNqymtfPTeinJUNjEMQQ2Yc8iF5'
        'xkE4IhHFSmezCUsXvNFCIJI8dJF2Z9XlnTDwUqAWK8kY/aj3fpztN18rVOkQUTOPLrGyvZSwCLCxYBSixYZEj5O3yq6vAt7i+2qv'
        'Yp/oknBNBXam/5ImOL19MJnIjl++zCpNOmHCyCzKcu4c8lBfacilcvwBlZUM0NHoCjFmpPstyZWVyz+4PD6eTmcvwQDJMqJ2FiKO'
        'fHISra957u5Bk7TvZFHDlZMIn/RRf0J1ho3BZH82cSmbNTMJKqs0CYaBHTlyY6L8QiXgOZs83aQp9OqUBg19cx4bkA7dqbonlPHx'
        'rTPQ7h/dM9MgG8Cyg8JYHq57bbX0Xc2+8KVBJwVsyJnxbI6dZ6EeJDOJrY9ihpn+cd6EEgTSKMiRgXD9a6sDijMPoOgwrsBJYvWP'
        'WyQkyEQSgvmZJAzGV9xT0nkjbcEfOzKtGvLwajRVW4axosbOJWcVer6CLzWzPwuJoa1BDM0k7uUz1swKMWNFTRNkw5Vx5GS87jVs'
        'GG2/Q9j4iMkqUfQElaEZ0myQ6VwMqzksxqy8moBsGHaqIcuvvf0Fnd+rKcOV/H3NSCZlwuoeJNsc70/rugG1Ft7QUHLKipmMEssr'
        'ZCZBYAxiH8BDK1nf4Op4zU2CkyxoBmf7qazKMi0lI2np93DGShqZTBJijkRcXLoxVZmMUvkf/qb7joyTSRhqKLqVoN101tKJ0xgM'
        'HcpNN9UZGDwnVFw8TqbQfza+ou++CfUDRt+56Szr/7MZTS3IJknqpqLmcsnpohyJHA1Xm8GsGMks2LT55k1L17dmGQ1yryOrOVMh'
        'uYRCLFuO2G4EWsn6Jue+xua/kiMW9BDsbKhpLM2yBP0yqGmVmDnixgx6jZAr5c7OL2+jY5/raiJ9aRxkpSibIJtpVZ3OqZ48y0OB'
        'yipXI2a4VrlvaRkIerz/UqmsJhIkk8gsTxNv+c1pevYyzILObIV8pF1ZkpRpM5NJJ4g5DW9akCM3whUNu+788wdQjzPp8fFHIDvV'
        'LpOeVqyslUmbiWwxGxDyb1qYy10HbUbTiWpm6NnLlaFvTieWp7PwoyDTkMOtzca/oUNzIXRwZ8uypFzKQM9M2URi2s1GZBgGVq3I'
        '29H1C5p72LKh/GDJ1q1PnpiWaU5bsZAtH52EifuWYu5B5+/AWbwoS1j52V+v/tHnq2AOwiLioGCHPLSA3TVrQQ6g+W7Qut28Iz/9'
        '+b/9cskT08wY4uCgaIf8uxRa3+pdj7to8o4dstNxGC//8mdPpi31XhRuYomCk4xztZJRWz6OlsLFME2IrtjyzJInMBAZBDcvuOU3'
        '9Ivqlbnu3aUeqNP03KI5TcVIwlBhxYpBMSYU2t/varS/+vJx9BENuiBLhrhiBRtuFQ7h6AQKz+JeGwu6GLMkCTBw9h4CHnq1Vs2o'
        'K59D527S0xY0RjjZ0XpXEO1fBGnSuQHc6p3HHvSu5sq44hAE4VCdZNSVd6LX76g0HWpVV8Bvd89S7kPHL9iyVKEyebjKjYPm7h1D'
        'OliiNamKK4RWTtaucw1kSAdcytK+v4Klx4136iSjvnwOHeugoxqN4Co0Hvph6axiC/JxNLaJDnpryB+i52Z9978TvaHYslBJvz9Z'
        'ZczVrLwFrXlA06ECSP8rifno7nppbij/vMOVBYZ7jrq1ueEqi8WQaKBVIySUH1Cbn5v9KovViN7TVRVNdmUsuYEf4ZJZEdKZH+K4'
        'Mpy7cKGdxDnk2+j8g6KMCZ18JtiWw3XT3Eg+hlIddCqMCCEmGwbJ6extTvx0QdWBYrNyH7p+mMk4FgKYVmiS0zB9m7frp7mRfB2N'
        'FeQQNlh70XRWnsPov7hWDd1Gb1BZxWIoZFcLCJqm48ieOutNmpF3og9cWZDsqod1HbJ+JFW/ajQhF2LG2KnUqg5frazfthvLE+zm'
        'uaoacFXvyoTKj/+HUw7D2hi5TJZ0+ASPUb3OuSk57MixgoypPBctmuKSj6EpuPWqsJgFV9awKMxtUJ0byn3o1REacxJiDrlyrx/y'
        'cbSa3i72yPCT2k4Z76k31mhBJhUx/1WNJT0tyL9ok7z2u2ioQiYgv8krw5xIURb+X7ZlA/q6Evmqf7JQkENUPt0OWaC/O92ebPgh'
        'X3TqMw4yGaq0/zLNRqhtsh1zyB958TckO7UO5DXcMiwUkqrJp/l70Rrym/zy2EhlNiQqd/GeYT/+xmQ6SJJ9kec7MvbIxBf567bJ'
        'X9iyiMuz8e/tkAkdybRL9iHm/W2SYVLXboO+Z2M7xFwhy22UY35kI9AmuQ9tryxBn+S+AVcW/JZH2iPH0ZyBJF0V7pUlkPeg/+aV'
        'U9sqZdUfuUrMvT7I4aox+yXL3zp5sv0xCyXy3AaTPU3Nb9iyUSpf5ZV3Oo8dlMkh4cV68+XNz8lUleOIfx6pbTLNc8wjYz9luUwW'
        'Qv/Bm+ea8ottkvEJ32KGxUlF2WDy+jbIuPdlH+WQUYRt+V/55B3VZQx143t88t0asgByF6d8ypFxufxPo5zyXionRaFCRnxyD9or'
        '23J5nrf4IBMnZuyVf72OU15sy0Z75QLM5N188v4KGbsy52z8fmSXoCs7tx99kcfaJ++zZTbcwP7J29HSw+2R4VHQfXYJ2rJQlHfz'
        'yvv3eYb87ZKLKwDaLb/VDtmgJcgpf1Um2zcfDR9iriGf4M9zX/VscMtxNHqmqiwe3F1n9U1LcskanF4pdpAzz0VZ8lm2bzy2VY6V'
        'yrIPcuqbl9/ils9UlUMHd3HLy6vJxAf5T+yZo7bI7HIQh/yXX68tc7XuiZry+7v41kK4suC7vLumfMQXWa2UY7zyjm+zLHyrZPLt'
        'kw+0VYaWgktllbul7HTkWLksRNonz/EnG2WyCvIf+Naq1ZX/2Aa51z85VE3+TRtklV92dy+olGEhKpd815lwLZd7MeZcx9iD2CZX'
        'cplM+OWF9iRE+2RSKUf48nwdoVNVY9Yw9ks2fJfHasi8tW4/ms8uB6WqMf8vh9yHPrJlwStH2iVHbHkPp3zRnpIRJN/lvnbLuJq8'
        'vh2yTuXn/rJlb56hoUM2YJ05zwp2kM9UkQ1+eRTF7UvYkrohSfxyHIVt2ZtnyY+Y4RHogQrZAFnH9Fmd0fbIv/2LlZ0pGU8J0gfR'
        '+OWwV7Yfumb7HhB46Pu37/A86xF2tpWDZ4BBliIl8md88qSTZyYXnvWX/ZQjLBuGUZQnePIMUwVFGRfzLOtJKsf5ZFKQsc+yXCIb'
        'RTnMKdtTMlgqk2Xh0G6eEnzLI9ubCPgrq22Qw22T3Qv6omxvP9IWOVKQ/8QnHyiXnTYoYz9le0uFiC/yztKYJU/MwqFd/LJ9TqGb'
        'fglOpql8dJdfMUv4BCw4pA/OwdtwyzvYhSaTMdysgc16YnlYxI4F2eCUe4oyLM8SnefywYZnpPjyfLcoAxyl2//ItBiFqBg5lOKR'
        'F7NNfakMpTeYxzLsftJLwIZn6Q/yynQ/FdguBQuDorGtYwnslajbDzgfTHH0z/sXsgtNhWYjJOJtB8aWUVrrNWx59jHDvf9TTjag'
        'Nsub4CHWV6ZNU2dPOPskQ22WXqJbQAQ2wzaPLGhOeYzJMj1vb0vBiQCCtiyLBf0+j3wcfcweDqYlJo0sgM26u9G71iorxy33odWH'
        'XXnbMF3otRPdeggbPeokQndu4JG/tmWYcB2YontLnENrP6fbXvLLH7kxy0Nsbdoy9HWH/ewxbzb2H6Z7PEHMsIVOmD2zv/qmP3Kf'
        'I0e22c4UbCVC99QkbIeMOL+MIwPXCjKhW8wIgg+y6sjXmPwFk2WBnq18kUe2fO8aG+hN3SREg4dL8aEwl3z9At1BkcroV+vsJa8P'
        'ZNixX5gn3OjiGJnDYy8d7Pl82ARpy68m7CWCClsUJ+IX0XcDPP3GfXtbCOGovTnBDntRHA6K8h6uWbWF6L5mbwtxktW6CbSgg47U'
        'YQsckHnuINyG/UhglwwVBjHDFIJtMx7QkKNRfLKLa0UZjL502JulV45EbsCHn0IfXaBbrwkrRHzjKy6Z3kjXdY0VIcR4Gx2g32dA'
        'DjaRjIZzMtcvOF1b5G14n/0s5DyMOwYa9BpNzJm/QmW6hcpLKdjn4wF88wkpOJiXh9axNslzb6L7IchsHPB42QcdsJEnoUOlkw1D'
        'bry2Z+lmy04H1LzlsF+GRGF5ZIpXphu/0KAVeqUpwGZuMAaDHR+3daN/QYj3Kb/5NGjYjI/SdMtAun/g3gUNQ278PCycUzevWkVp'
        'yZ36IiPLGi2rbvI74PwIxgGMtg9yJgUl64O8Fo19sBloqMlgw9LDjknoT3z53jrP0MfLlqyyVlEbzif3A35+p6Gx+d2bP3/4UL9z'
        '8373WuTz9zAa+9s1y7q7R5c2+/fR/wGwQtN70T8sSAAAAABJRU5ErkJggg=='
        ),
        (
        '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'
        ),
        (
        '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'
        ),
        (
        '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'
        'xXXHX68QXckZbu5phNymlD94cU1vYmXOL/YsOVSNwymI7Jd9uj+Vy8g5c26t2HPRFbnTCHlUlZw1y/EUhXGge604SDk/9SmAXDjh'
        'G1ZwfTuOcswDTtEiOQWR6brWPTqkD5hl5QqMrPSIEcq+r3KmX3LFgyA5GC2CnH3l2DmY7AdyWA1POVLLkL5xM8xZw55H411mreQa'
        'kP5864maTE2ocpYSxtMI+WzJESIqcyD7lhAQ+eUTyhBxnR2aX07QfDWBkN+ZUfTxq0lbZZ9+uYCQx2+qkqrJ5SsWfYSzkNnqrRLR'
        'VtSfy1eoGMKA9LrUmyWlSuV13/dLXxqslCl/YUF6Xerlh2nsHyzOztKcUqmUrWeJ3gqRn7l5XTnlIsXsYKXia3kBI48fL+mkg6iU'
        'abY1jGXQPmVFy+tFcgcHfcujBmwBye/cqmj6Ln+F5BJNLobI/xy1t3ormKk+eaXsGI5Ho8gEbHd8ZkZ5nheOpTQN5N+DyTsLWvY8'
        'K1zpAu+4jk+RHK6gtTzRj7tXcEapWKbLpBN4l7gzKLSnJ3G6TB4HytsKsUwx/QXk3fg36uTTp5DySiRr+kwKKd85E8tCXIbKd9AF'
        'Hm6v0PLWKS/auIn8Y1B5/I2a/CPsU+kttJEN2k8sg+WVSBZi/m64HDXg9FWsfCTaeJN8ECs36RbUsnt6CCv/Z58TbOddd6ILK++o'
        'yodTPLKEy1/eF5SZQf5oVf4VWu4Iu4YULWC5iU3+4SiX/GKHxSTvYJNv77AMHvl3kWzjWzCshouX/xbmnMHLfYEsGOR/hbJMS7S8'
        'k03+Y0cwCcp0M1p+JJAzcqR5L5NsSrS82hrL3wDLAyQLOkdlNqPl/tYgZduE1/kZNvloW9g1EidLLfeC5WOhTE+WHmWTexMj72/l'
        'lekkFXysO8Uu74LLR9nk1arciV6LVuVvg+UuNnmVTe5nq/MetpxfYMt5P5t8kk2+N8k5y4bMKZ9kk0815Lo4xDYPNuRNldsbct26'
        'jkGOVgXtZkOuypJLzsjk5ZxIudGfG/Jmyv1sV3dDbsgfkuwyymm8fE9bkuVeNvmBhrwp8uPo2SqUbQ7ZYpN1zlkb/0QszJlH5sr5'
        'mM5ZcMgnY1n+mkuevA19L3cqzvkJtNzGJr8ayVn0k8eTZ7nk78Qy/En6/tZY/haHrEckeYQl5yTKGSZZFzpR8tlYfgx9FqItltH9'
        'eWAT5CcSk/Mqm9xX4OobfaNscpgzXd0/ActDbUYoZ9Hy7khuz14Gy1er8nmmarQPn+eqxnALXLaYcj7ILqfFeaZqpIfRK5ndrQ15'
        'M2U7SXJHJMNX5kMdel1HNwuefIjj/LOWx9Dy1Q6DSd7NlvPu6Pyzne9NjHwwkbLRkP9Xvh/f63jkPsacq70OL49G8jC8zlX5US45'
        'yya7fPJWDlk/iXXh6+dCJIsEym5y5KFRnmr0BWsknjoPxSMSn8xT56TK+L6xL1wx2gJ7XrQr1VWV32OTOxMm0/kscAtujsxVDZst'
        'Z3sYLQ+xyTdCOSuHea5uku+Hy+fCNyzIPFruOhf9ffeTe8Hy6jknkh8CywOhbGTzt4Hl/pngXUOGm9+bGoDKeyJZ5PvB8tEZz+KR'
        'j80oRpniWSP/NlSmE+wF/RIcemXU8h/QT/GiF0YZywPos/GxvIiWD9XJq9iTIQX9zi/lWYv3oJ/+F0oB7SzuQf9V1LVQ9qYPof8f'
        '0Jsvla5fJ/rCvWj59WsvPUwx1YL/H0YvvLjyftOdD2z7f+X/Ao3w7HGS58OrAAAAAElFTkSuQmCC'
        ),
        (
        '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'
        ),
        (
        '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'
        'ICerlzvIuaYiOe7Kp3Pwohk1yVtI55Ary5Z2Zb1Aritd0H7y5l5JWYzFcKgrlCX90LTSQMin6C71iqrTlkHTNIvlZS/qh0K1yC+R'
        'L3tHPXjZMsexJcx1t58ADnJ99TKUs8ZzMIbtyulmrxc+N6ORfFq13E76FqLFlzlHsTmOK9N0fuD4trF0V/GR3xIyZZZlzTTyMdO0'
        'NzyDXF9DzAnS3iVGIN7f338vw8bdbLTipUq0b78ifTXICbxuw1SOMQkzLmnTvcKC3lyLDOU85P71xSx/ZGTE/S3zLt5w+f6uhjwv'
        'Ic/3Uq5Bcvl5ZNnIiJWXvUnHd6WvsWVlmHBBEuBThJ44Rga7FvkW7NyciykGRq5RLSM/QdaSpx+uQT6D474GzcAGsmHYjp2B/7LE'
        'XDS6MhoNh0M1yO+RrZqQNUPiBkZvQ+PuNBf+WVnTuEGeETJ1XWiiq0B948gHKy203yTTq5VF5zbcZOSDxtE6ou+LuU0fKD3vLy3X'
        'b0TZyDe3B3oz8yT+MvdyyfloKXkxebdLy0XrwQanojea6TSsNiNXrrQ++FipkaOUvICs6NKKgqaIC9k0ZW/HNbj+LPlLdXKCLBgy'
        'ckWXC9tgpowZ/o0J+TJmrjo50WUU5xnD5iLg9J9S2XkpK4b7Bj3kNlK1TMckwxADn8nixvDO4eHhQSMG8gvVyp04JzDGJoOyEbiO'
        '053YhofnwV8gtrbUwt5XpiLPVGZY/MpizAR4cP48DNuOM7NquYMc6cIPEBKgib7nysw0hrO74bvtHtw5fBTkF0otZH16ykI5alDN'
        'tvMxM2NwN7P6YemSdnZm4yPmrmrlT7B3wyBqA27jXEPIAM8HmEWhA7Y235GC5FQtkynkmV5MBsLZwVRGylZ2N7XMsM6YxVm4lbFT'
        '08j2KmWY8f9bJJpp9ons4G7xOTLHwcUyRA3N0tIPsrtXlZoz+s0KmmxBa3YqO2jI6/ZRg1pxt3Mzpul33L296pjbyacbNVc+kc0+'
        'TrFCbAfijuOmndSpXoNMLpJDB7yYHdsWle1AvT2ZBjcuA6fxqR3VyzDh2CNk7tiGk8HhiZ4AGQZQbBi1Rc3uRPUy9JW9mtZra9ym'
        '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'
        'rkJggg=='
        ),
        (
        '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'
        '4G9IVJf/A46Xy42Ul0yBAAAAAElFTkSuQmCC'
        ),
        (
        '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'
        ),
        (
        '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'
        ),
        (
        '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'
        ),
        (
        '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'
        'wCdeLPn/AMUBPHERcDgYAAAAAElFTkSuQmCC'
        ),
        (
        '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'
        ),
        (
        'iVBORw0KGgoAAAANSUhEUgAAAFkAAAEsCAMAAACfTe9bAAADAFBMVEXXomGeXSCfoBZmVgTrpJmhZlLWaB733JuccyRaHgyeIAwt'
        'Fhzi32OwjVbglCCWcx/61/geGQuWcSLUrlvSbVcsFRZtTxkrUQftqNvMqVXjx5JpngrgxolUMwJ7URVc3xusjTNuSxHgxWu4l0TO'
        'q1/l2RpvVGVSLRrJoTy4mEfewmkoEgPuz4e1ki/DlzZsolNGKgfmDBq4kzPCmzW8mEHbYJPRvY+Rc0H/GfrlxHwfxHhkVV2Mdoyz'
        'V/8D1Y6te00PigCyiYybmNka7gByP0JENkWrAP//7MKJPUR6//9g/0Q9AGOO/wC53mV1col7YUB3Vlep///6GYQAoKHlSf+xb6AA'
        'AACuiC+7kzjctVbFnELNpEnDmDvhuVvow2ekfSeNZhTkvWKadyayhjC3lTGYchyFXQ6reS26lkV6VxLauGP//vyNaSSsiChqRw7L'
        'p0iOahSMZBpHJwWyhzHLlU/OoT2QayNXNgq0hkiKZRD303WQYxnLp0fnwl3LikyadyXEmzvJlDU2GAN5VwysaDCQaCJ4Vwr52YfK'
        'pEV6VwzDmTgPAQGykSfYs1Wohi6ZdSOadCqOaByqdyyVZyqxeEitiC6neSvWlWqMZxjLizjIpUuRdhCCWheTaSqsehgWAQAUBQq3'
        'kzOZdhyshy+NhxC5lTeJaBaLWxWwhhouFQWgeB6WciYnCgB8UxKshyuYdRYIOACwi0iAXBOUZygwFxDZsVHxym4DJQDmxXEWBglu'
        'ZwT+45PPimWLWxX//8+FVyVJVgDol249IwtiPAlnOAjFnDurZxHlxnMAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAtsDZ8AAAAyHRSTlMZFwYL'
        'FRQGCGELB14CFxDbBQaYZwug6gEIo2QBmaFOAd+j6JvmAShfq9al0+RMXwXWA63gbgZU/wFoAWJ3AwFGATABATNiCOoWAQELAQIy'
        '/YIDBwQBFwD+/v7+/v7+/v78/vsEA/3+Cf36+gP+LvvOB276UAL+jvsFMf5Ssv8G0IoC8a4McM/8jZFx0y7Rz68Ljy8vDm5MB64F'
        'BAZsCAzornO1kQKS0VEL0v+W7m6zJgH/qk+ytAQB0owC+go2A0oCA/T+B64IkGg7QfoAABXHSURBVHja1d35XxPH3wDwjRAOURQQ'
        '1LZab+vRfnt+z+e+7/uZPWaz2SyGbA4CBGgQ8SgiiH7FemC9z2rVqtVqrVZbW+3xbz2fmT2yVxaYxB+efVWrmLz55DOfmZ1MdgcO'
        'zXicWoBYDm6mB8yj7vyqy9vIb7u433EzhzAnuRN+jXFtmzNKG1pQTXkhQj9z+0UxQ+TT1ZMhEY3NX4mxmCiKiffRQNBjstsY5HkI'
        'pdoOifRIZPpRkBEB+9wc5VQ9mt9mBAy/lENHac7dxwBqbhuj/BzkT6H12mi4hC4jc+iquByef30O8qsINX8VE80D5JGIX45k54+I'
        'ma2voDJl45ebmz+FTByyYUhHYu18NOZ9XC/6tichZpRX5qP62crQdKLjAHka/avvcefR9h7y7ZXfRdB3s5HhVR/dL8YM0qQDS6MT'
        'NWD6z8pr0dnEDHD3iAGDbPx/56Fj/7M+oN6nzccpv0QCXjvnh3vsLMQMGxpwWbPvmadBprWTEZVXGtH6cNkJl2hlOcpGAuSr9iOV'
        'V0iLhsinoJZ6aJixUjJiYmZtUGEtQGvFMNqTjS9GHNVmRZ6ZDkhjpP6dtTvtx2bWcGHZWIpS71qt5iiNxKGGgNL4Gc0fcTw09hrn'
        'GQ45Z2PX7bECNcvOeKU90WXzfPJ1kjhH0Su/tLiHEM7Reo3Toqv1rBwu/wcUDSjnE45+Suhfl89GtzMIR+usbVkQDSln80i8dtyl'
        'caXh7fxPYuCRuTI/oDROo0tumdZHNCjmsQPBcCzTgOYFyVc9rzCztd45NplyXTM62uNPMX2VPQ0oFVTOI97cKa85G9GWaw64ep6j'
        'AXuOBch1qM4ni1tr/Xl+FXXjYBgacCxATqFj/vZOvNZYeihnllDvVfdo4egEV//rX5b45CHInleOiY9qS+OA1YLdOBZQyvQPV4Ia'
        'cAD1i37ZWR6cN2SvrODpoHPogK/oyMMTcBLY5pTPoAh2yzEz3lgGT/UHnLeh6N4P7FX1rhbsRNumg+SYmMDJ/GouqOhOo/1BHZak'
        'Y6gkf4p+/sl1RrVmMAkhnV+x8lRdwFmu/p2RwKEAuvhpRzZqT2BHk5lZJicTPb/iWS0KkD8KKmcadK113uLI2HLmqnO4N08l9Dwl'
        'rv27xqCJykdo3qFg+RVHnmtQapV7fmHLMeXRLwtRfTRA7g6WSWcZKmXjBHbLdmeB35Q1bY1kJu2V38SBcubRkNlHOKiM0w0+2fof'
        '/NqpbP4RNftG5/7gkZF0w5J85k5Zmf5OZirr/8oln0Pbp0Qc2oRErpkSA7NhH8rmaMv6BQ8XOEbfb9BGXsTYr2dqUdbO81HB136u'
        'ThOLrdlsjI8LHtabeiPa2AEuHF75FUcfPCG4eklQ+Mqjzb+0cZ+QZ6x/SPAoqt04Tmmv/OuSnN2hB5+mnHnZqSjKo0e/tLXV/ilC'
        'ry94ONCSja5QRSNq7In5uCX36W7Qk3T7GyhEX7O5jTNSk125QsPm4ZTNIuU6UX2DLpY/HHEn4L8E6Gs2L9/f8GzDPy/buEIXvbJo'
        'dRUiHxFmJScSlKa4kulZt+nD1Q948hC37ZAftgoYzywnbJn8hegJUed5XpDIs0s6m+w8LB0LNk/iF5f/aMsL+nhxdokuhWwfRFdi'
        'VOdlqtsyQt99pvICDqdFZ64dMgRt6oooUV5qqzFrA34dU+P8zSTP4/K2FbpfBltxBC/zbeeMd/9E3nVYyCjwgjSNxJ6IBXWaMNn4'
        'vxl67BBnzO6IzJ1NQrzwL1ji4/GyujvhsVKaPcfyFE0HHUtXqskkETG8MNCTSaonYqEDYFl5Uy+dRlA5uhdkOHhexyJpDB30OGlV'
        'e+TD5FslfGErfjtz5XxJXnZb1bQ4aVlDz9CmJrFbrYrJi5JxjLaWFXOwjBua4T25Na/j9iYNmeLwJ8GI3cwMVjLpdJeqUh24UiP6'
        'c7Fm6hics205S4Lm7SPu1uMqjhdGC8V8WgUd+psIg6qp+0Nu/dh4z8kZSxUpR9BuPUO7cP7WhYMHL4BOcFUzEqMEyVMrzdkaZ0yG'
        's2dVj2zi8EUJkpEfPXixHewLt0aLHSR2eLQkKv6EiOON5gKiNX/+ZK+q+VnzEPgXN9r/5EH73z6+CPotmpgutUuVfMke5q+933nG'
        'NTPPPlPjdtBxlwuyWrj4hwe3tmxA0fbH7US/MPq8+CKvYi+d0PDge29wnfMd79pqVye1MiHzenr04sVCbktTtmnLjabshqaLF0li'
        'CppHTgzrMh2pR/rrHO8HI2lvedgyX3z74Kiujz7euKWj8Dj7bxcPNkWbLm4p5GBYdo4ZimLV/7olttyJuEl3IzpkrZAv5ib0wuit'
        'jkzHwf9oLxQv1v7vjcILHSqStLBIOhDxsZAhC1qZrRnX+k9kPBlM6+m8pOkT8VyuiCc6Rm+Mar+5saHxRiEN4wyt97ihK4qGMyLp'
        'BH+/yiEPofrbnsqz05y/p/CZrTzWNUXpWFQsZu7d+Mum0aJq1Tvo8Exd1HMkyZk1ExOX3QvWR73dxUpzeh3mM1hKYF7B+rpc7sm9'
        'WyvabxVzvGMUw3p8Vf43WCL0xLrWhw55ALpLOkgWtNy9HC/xWNH5jJ7ZqutPcvmOwmhRKzUxGcWGMwVN13VJX7duqvW0e4Foyd6k'
        't7vAf7qa06DYcxLWeP0etH9Gyek4Xcg7yodEhP/9+Sp4+j3Qp/rr3XJ2h2tgMgcPPZ1TuzQVXjskVk9keIx1jLuKXe7ulOSfFzWN'
        'PP8ePxVFn3Kud+kDk/5G5Pl8V1rVuiDwXFy7B82oA6ynizlXzUNtXujIqcSO83d+heo8i2FQeZ6BCdJczOdzuXQu1wV+nM9BVFjQ'
        '8i80d8hCxwUYqXK5HMhXnrpjRrtQ/VnPwARKerTwIrcor6YJruVoV9XUYt6dDJ4vjKbhUElC+wNWXI+Oe0dTvXjwQlHL59P5tNbV'
        'lVPT5CWr6ULOI+fGV+cNOT61BN4Xc56VsO/6PEEL/Nvt7UW1WMwX0xoMnmnwoUVfFDVPyOmG5r7VHUAnV60dQkPemGHmtNcdtKS9'
        '/awpny48Hy1A7zYih8BpzZVGAE3IaQ1QA88mV4+PH44GrItyKLvPXR6SuuLPH+fzNx60P8+Bly+qalpN5wuL6HAej1tnntzUdvQj'
        'CB8cO8YtCFrZrqHncaecXsE1jcKo3PQ8lx8tPC/k4DSeLxac5/r4TSG3qmE9+ujHxrvm5yxB6/xwdnEGjdOruY2Pmzb8vuntXOHB'
        '6vaCli8URknXNk8/Rs3zrSljgaXxx5qx4HX+Osi0s6YT2ur7ZAa4tOVB4cEG1FTUCgcftN/KO89tcEwdJR/CzPB5SvYzZ3kkhoVr'
        'Z2s2LEao6fHGZS1Nb+cPNmX/sCXn+Obkj/0LoTfMIJ9Bu5xBS8rEcGbT57cbydm+ZX60/WDTYhJ53AW3LvQtNvnlH0jQjogEnBh+'
        'QvGVUXgjuKFpYfY/V6R5l6ydMGZcM2RjHto16So8ch5VJiaUTYdv19BSXbYi5x5bWgfIJ1Izyt6geUGw8Mym1r6V0ezfdLhHgEXd'
        '6C9m9YlYDTr+pUZF66A+OStNTKzpuXNlteqCtYast/nKyJ/AW2oIWnDLRs5FZXhYEbFLvryQTphn8ynez2ghBC34Dvo6JJxJ6C65'
        'AbXM4dNST9CexLhD7gxa3iwjf4MiX5aRHbkxR9kGdGb2n5ZCps9qZWWnLQiXtwWGXC4bNehbmg4ZjtCgBf4EfHY0BxlOCqQNZVkK'
        'kgVHyIePe4eicBnS0RAiG+0IhwRZNpaNZl0bNejYNVhXkCVJLp9uQRZg9Lw+t8/oj6NUK8gCoa2wZd93kYWGD1B0zlcsQHWQmCWz'
        'FeWAFyBDyPPmel0BVMc1GIhMWTZg+tcSLMlXgntJqNyJUid5gzZwyS9j4UTZkMvLUB19miVLVsCSZKSXvAQYQaa60ba5X79xF+1I'
        '2jIJ1TgvmS+A/I4HQ5IRIsOHLCfNRJNfMHtWu2A2Sr9EX4FMkvHXDNecDCDuQxKicfBJYFWY1UGntzKOV5WvjDD5B1p3FqyCSN7+'
        'qXn4A5Xhrc6dzvJpDqvnGrTSbsKkav6B14AWDBhP/xBwlpqF3ItqFpnp4JN2SwpaWqVfxCKk+VWmq4bOoQjp4ES5WaoRSVC7jKDF'
        'VSE1FyofR0v2URmXGpK+gC4SNCyGvdtdvuZCZViD3KcZsoDNzGJMWxPeZ8Nfr6QYZfQ9uq/R9V9YNrJg8i20Lp6EjKfrKpeJiG2a'
        '74rD32K4H73OeN1XL9q+25ZLB5UlHOvpD+knM8k1RBax7JIx36XB91N6QksjVE6h3sNQFj5ZV5Nk3bECGYboz6HsYqJHlogM1+WE'
        'Ft0MMY+RMSkm4kB5eYpZHkJPQcaxmAN1yPvZ5QFU+zmRRUfFGbIq4JiyfIxZ/gQtbqDZkF0hW/KenyuQs/ucstXDQdaJHKlUTpiy'
        '5JITyp75lWSDxkzrWZJKgxLJRkXy03KyVqnsj9m0K5Z3eWSr6nC1Yy71F5ClhLJ/ftDlF7PtKbQPekekqskJnxyvkqy4Zckhs48b'
        'PzhkqzSoDP1neH8lteHIhlV1ErblSAUyV14WK5GH0JIAmcw/KpU7bbk0QcLGzJTKYxXI0c8Ft2wEb8qpCs6wY5/zPplMOKog+7JB'
        'bZB1PDxSsQy922g4e+iogpyi8qAxzEm4JMPEbniks9I8GzJ2zBqprFQgp9A5Q/YMSKb8VUXzOlOWnBFb8qFK5O2HA2MWKpXPoO2X'
        'bVlynFRA1iuSz5uy7OonTpl1Zl5jydgNE1nAisg+51+KIk7Zmeeblcl30VGXLFVNhmwscmbDDlsgE+hK5DPBMqxsgCxVIvf6ZHN8'
        'rrJMp0nGSUUm74+rGLM5BXsJculEaMg7pyt5dxz3yZIpy8rOS+h1jlnmXdmwaSIniIwqks3ToDWQVkP+Hu0gH3S4TrDWgpUp72K9'
        'Y64PZNErQ9hEjimX0D9VTzbPh3EqH2COuSU4ZjgsGTHKX4fJEsjvkLtw2OR9IbKoHKiDq5UZx+dw+S1meaaY21hl+CeyxhgrI2Nl'
        'P7ucpfKgvcTvlc8zygP0LWywTFYZlZHzjCuuA2gZyXOQzBvydUbZeANEY5Z8Mp2MzmOUU6YsvwQ5OoPMvrIdpQuB5eVIRXkWRPq5'
        'jE+WYWr+BeP68xA6bmRDCpA1oWJZisnOj62qIlsLroFysjI5Ysm+bNAp4yFW+WMUoQvb5ueaHpmn8rYKZVn2ySrI61h7Sq9bdo4e'
        'Ap1+HWLtKfDB9G4qlw6XnBBZ5aUzyDHxTWb52910WuenK5S/N+RyMcsVxyyWiRnktxg/H1yKdsRDZIHIv2KS71qyVG25JVCmuJCk'
        '8gFG+WsyffZmQ3bIOw+g3zPOcsNlEeQ/a2bMhvFmwn0YHyAbctgkaeZsYPMaCwetVygjhyw4swFXQ2g0z3vqUHOFsjNoKsdJzArI'
        '15nzLLhj9sjnQ04qoVcs9AXJMpW7qMx2xQJcw+2QHbZgyrg6siPmkrycVV7slM3LhKovC24Zpl9E7q6abF+6Zsg93Uy1AVN+Kg+6'
        'ZMEjs8S8y3gz4ZIFoRpyJ9pFJ7mDJmzVXjXkUy7ZvnTKkiV2udMtG8VnyXBBEbucMqf8sjPFlpysSG51y86rDSuULxvZCLqOEaa5'
        'cgKzySl05rARc6BM1qjwHxnl3sPls0Eno4zyx+hYeMyVyLtnyIbY/5LkWOhqLhdyQdn2/6eyjMPl1xnk3lnJrzLJNdrLifkb9Fm4'
        'LIix6d+WXxnlQt5MzCjvnF5SfmU0TN4RIhsT6EvvsMhfh8paF5XrWOS7odkgMo5dXRK839qMMl9ejhvyGIN8ypg+h8o797DIdXBT'
        'F8iD1ZdP0akoiVkIluOwdrInxXD98ykj5vLZoHIvg9yJmmeUd/7EKB+ZMeblbPKpI6EtSGJ+43wlshDchFQeYbk2vhN95Jf5Ksp4'
        '0JEN3i1LsR42ubOVyLIVLM/zLlmrQD7sl22cThmrEbNQVTkVKqtEDpt+hchHD7tk80YuxzRXiGGWmFPoi922zAefCF+CzJunWCb5'
        'Y2PyZWfDXXSW3M9w54tXdoXOV0V2NaHRDUn4RMb4zfLTLy7kshC3bN+CZ8uwxvQWQ8y95WTBIcM6MbssyL47Bx3yWwzZAFkrJwu2'
        'fKAS2VUZZhtacqwSWXbL9vhhyWUnHFz56fO3mrvqzI5iy3Eil18ZDbmvzTthNGRryEsyy9+bk1xednQ8/uXIzt5CZZiMwvSLRYZV'
        'fnlQ8A4cDllikpcak9xB/3TDJZ+fu3zXlHn/fZ92ntliNifmMl9aBYTLZGQ7zzcNufzKKFd2HdCYPsu8tURsXxEoG3eLU/mn6wzy'
        'MioPvgdRk+U0uA2Kbn8GGyZR25S3MciLDRnClsnYE6M37Zi3d2OZynLsjbnLQ6jWnpjHYWMb+8ZPuJxzWDGuJ+ZlkUGGK8GpHBOF'
        'OBYlR7+GW0qViQwWblL5j3OW4RILMhUVYDsXsr+ZQDbzUI29kYg9DF9nlDtNGdOtzeBUfXKyD46zk3vTKs1SAr7MKA99SGQy1EG3'
        '+HIHlzU3Od8xmYaJFy1zWeypQCaw2goPa6np7e395muy8ViHavQfGYdMRmeSySiUvF2Paoae0q9/cL0FZe+Pq3R7BJCZYj5iDhPa'
        'ZK3r3D9A6CQdrdnklCnzJznP1s5wCdRkmm4NwCKn0Mcn6SxATu5Ajci7UwIHQZPqw+wyhPzUvwrViCbp1gCVxCwHbnRwDt1P32TM'
        'syUPLjoRcLfPOTMdjHIrlaciAfJTlN2brCxmefDOkqA7lL6GRBP5PZaqO24sQtwJ2IzeaEIqdzOMz08/JLOC2J1oUMw1aJJmY9Xc'
        'ZbjX6giRd/50LkAee3XZl+Rf8bvX57yrAPl8l9SV0hO0LXEERa7RXF05P/f9CmAmQ/Y7VBKXAl5vC+wpQjYzGLz027nPN2D+fA1e'
        'sDi81l92x2G7O40Osf0M7zSHYBcVcvnGMOwav82/tc812kGnuhnWkWBz2rM0HRMj59xPr0fZo3uNcfDKLpadEL5BJ1QatPKuawvv'
        'JSgLO0rRkZ9nW+eHuqM1Kz5Zc/U6mhex+0i234SFO2yfHcNs9P44KVrlSWZVf4R2D/qMvnHNnKTDrjoDbNcEwo52ZCFCeaLod6Zh'
        'L9vs4mXRvi/Jnf80F4ebWe+jR//IkdGB36Q8mcgIuy8fOXLk5LUkvamewDC+ItafzLIUdZPBksxnYHskLMH+cTiRIS7AWsPi0B+q'
        'MtMPiTlGaWPXvmFzr1k6w1vUUBt628QMMmyatXCvsQuTQDdw0HVz5rjoxLL/RpX8BBygP7nt23mO106eyIZdPzWrn9qD0OL7MEt0'
        'bgKpLdo3hCr/eUBkVyXu2eQ47CxK9tNLquq1voWLZ/HEWcQM41G2/hjMb8fHF1072dew6zvk34OLSSZDCOALTn96/HgnR39UysNZ'
        'POn/ALoON0kQab6OAAAAAElFTkSuQmCC'
        ),
    ],
    "sway_gold": [
        (
        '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'
        ),
        (
        'iVBORw0KGgoAAAANSUhEUgAAAFkAAAEsCAMAAACfTe9bAAADAFBMVEXaomCaWh6dlhxkWAyTbCbn2WrQqFf55ZWVcCCka13wn5ei'
        'EgQoExUdGAHRrVrZbh7UnSnQrVLv7uFaKRMpEhtrow1vUBbxDR8oXAbmx43faFG2mFpvTAz4mN+QbBx6UhLz14dNLg74cZ1e4hJQ'
        'Lx21jShMLweujzjkxHPGoTxjWF8qDwXewGpkK1zgx4rDnToc0hL04SCUcIxkTkjwZOuZ5qazj0VZ9EyY8BfDlDa352PbtYWSdUnh'
        'w3n/Gf+Y//m+nEONZ1sgE0U0JkH/AJENUoilp8GijaROK46+okmWcYE+///gv4gAAP+GIUMARMhpeZkAAACwiDC7kjjaslPFnELR'
        'qEvDmDqkfCfhuFqPZhXrxWnjvGKadiWyhjCacxy4ljKseC55VhK7lkT//v6uiCpsSQ7buGaOaSWKZRDNqEeEXBHNlUzNoT2RaSPI'
        'lTmOaRKnhSvKpUX303WqeSuUcxjDmzu6lTdIKAZWNgi1iC7IilCadiOUZhm5iEnFiTPmw1x5VwuPZxs1FwKceSOSbCP72oqWciSu'
        'eUgTAgF5WAqwiS2PaRt4VQ4XAgCIZxOykiyVaCQ9IgeheR2neReIXBeleijTlm1iPAmadiSIZRNQVADBmDW6lEqqaCsWBQqphy+6'
        'l0nMpkqsi0W7lzcENQCYcx3WslOsiC+WZigvFQZ8VhC6ljfKdE0mCgSueksqFRTmyHWMWQ3so2zUpW2yaE2lehpoWALnmFSbdBr0'
        'poj7yvyRqSmpiBOCXBELQgCXaizvmm7mw3WZeB3+u/jvt4upZxPIoT4AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAFxdrAAAAAyHRSTlMVGwcN'
        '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'
        '51eW/w/ysVS1j80QeQAAAABJRU5ErkJggg=='
        ),
        (
        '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'
        ),
        (
        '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'
        'XmuwMDgAAAAASUVORK5CYII='
        ),
        (
        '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'
        ),
    ],
    "sway_steel": [
        (
        'iVBORw0KGgoAAAANSUhEUgAAAFkAAAEsCAMAAACfTe9bAAADAFBMVEUFBQWkqbCPlJqHi5GWmqF9gYd5fYNwdHqdoaivs7qPk5pm'
        'am+FipCWm6K3u8LHytClqbCFipBxdXvQ0NFSVVpGSE2vtLqdoah9gYd3fIJydntmam9wdHmWm6J4fYOPk5lydnu9wciPk5ozNTgm'
        'JypFR0xZXWKPk5rEyM68w81xdXuYnaNkaG53e4GRlZx5fYNSVVpkaG22u8N3e4Foa3GFipBdYWaZnaSDiI6jqK59gYdlaW6doah3'
        'fIKFipBlaW6kqK8yNTgVFhdmam93fIIXFxiEiI8WFhiwtLqHi5JYW2GWmqGRlpw7PUGcoaddYWdvc3ikqK6Pk5q2usF9gYdTVViz'
        'trucoac+QER8gYhdYWcVFhilqa+Xm6Kws7iip62ws7lydnwkJScJCQqdoqk+QUUjJSdeYWevsrYzNTemqrAXGBk3ODl9gYheYWeW'
        'mqFSVVk7PUEkJihTV1w0NTcxMjNaXmNaXWJaXWIMDA29wcYkJScdHiBVWV5TVViwtLpdYWcSExQoKClCREhJSkxCQ0ZaXmNGR0pC'
        'REkdHiB/gol9gYieoqlTVlsfICIeICE8P0I+P0E+P0EfICI+QEE/QURJTFEJCgpZXWMwMDLKzdG6vcEbHB5cYGZeYmgdHiAvLzAe'
        'HyAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAvKPXIAAAAyHRSTlMA/v7+'
        '/v39/f39BPwHA/4GBS8GA/r7BgQKB20ILY6vK4z+c/TxA/xQ/ARNrI5PiM8EsQVuME77z8zRz3HTkY7NLQLRUCeyrunKcQNQsP23'
        'BNC00UsqNnEt9mvSAVQtU5CsrJPRjgIBW5GlaouItZNrmgHN0XNOjKRS4km1z2lHKLV6dW5BMdWMrXJMlFq2y+LaUDWrUt7Qg24k'
        'KyNDLHABT44AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAMzlyzwAABMCSURBVHjazZ2HfxO5tsc1kqZ53OIa'
        'xwlOYsfYwZBCkg0EkhA2hL7AhYWlbIHdZXuvb8vd3dvb672///QdaYqnaBxbY959Yj+Q/TB8ffLT0dHRGUlB6PCWyefQM2jpPHom'
        'LcW49Z93x86tgs27D28qpxooNVYhEFq++4oCjZ7IoVVBB8gb/Oh1hTe8vYqqwofkDE4/PGWDFbKdQ9GezE1KWQwGv6K4jVzKoUro'
        'iTzKv/MyPFYf1eDaHz2uYqjzqBYV+dEZ5dVdhAqjgRuv98EKPX00qmgGHT1jKBdfHqUjGfiUD6zgpSsi8iX+ly8icecK2iTKXTnj'
        'Byvkwm7UsAya50opL9aHHPwFlPrQUIJkcI1qlHzC+esX60N5Hzw1EwIr6jZTKOxz3WPMYtbeWh6iGwsofUIJN3CNyahbpp6zHcfW'
        'un6oxemZCNgA10hHxWiccW02TPCQ5YHgyyIwON0jkWtM+PyHoUeWAjrwfYFrpNC6/5mLje7qIHfLzCsi8nZX5BrBZ9+aRAuxkxJC'
        'VwwRGVxjEsU7net752Kl7qLGcyKwoV4SOFUVBXvEMB++GS/yVRFYwdp61DWq3J0D7dV6NyMOFimhyEAWOV0VVa+HH3y4UBQbLRaZ'
        'ucZdkdM1Tpkh1S42BNMD0+KYEkO+UBHFo6Onwv2hvLiQi4TxPFr+MAasaNvdTP4wp7PHy26qGx18Yr/gZJFrCMlgdHRAFebjwHRJ'
        '4BrwLwRhQLk4jbrh5xo0joyXjgrJ182o5ysvRx6rn4gDK2RJ4Bowcd80BQ/fXA5aAdH+VqzJ6oW82OlET5v/FnK81aMxvoytkgVO'
        'Vx3C6ewh/heh4VcXj2tFLZVK/7glyI/ErmFPXCk/eQILHzMA/Ol36RxCQ5MvVnzJVBoVtg2xGrj92/MFcXI2Iyab/4r6htRQfTPW'
        'M65DelURzZdxseBngedixOA2XHznMorIUUG5OPJbCz6/y60bSjzafHUiYnUGVWP63Hh10utCJrMyqJkXj0aco45+j92cIBRK897D'
        '6UEyO2hYpmQqlVW/O318iXGh5w3e+gP85x75BdTAymHoh1zqfN6jp9HkBU40omS3W84dTgb0zevv3F1lcSwFtlf4VDG92TfZoxsB'
        '51g/lAz9aJqnTt185Y+7OXt1lHphAT3dNIJNYb9847sIZMNQDm8suAH9nV0nBqe/o4pBw2wfOfcSNoYiuw2MPzG1daee64JT+dAK'
        't/ln/XE6KpkpA5BbSysf/QkHZTYMGiCfHNFmB581DUwJNEydf835YZuV0ZvJ6SAHIarq4I3AhCVL5j3K+fAFxbb11O91xeMqVWSb'
        '6dce8Br2+/PEr3WNEJoI7dGVhw98edcSpljVdVWCboZncJMtmN0IUJ0lBjxhwPcyOt2MfNKJvJcGFs9bGoivcDrYDv9jyAtP1EZf'
        '6NsrgNNUrrVje5huDP0taOqEzzueMrCqcjoQwXhK4P88ukE05rHRbz5Kxtqmz2bU2OFkG87orKOZNA7d1NuWBd+XyuimOchkoi1l'
        'fMWQ4pbuojme0x3hiapjWm62mmWbPrATTKqV/pDvz7HLqLbiJ9vG28JzJ9Wvtf5q7+uD1rUSgw+gm7jchlnTlyYVz/uNJh6cyWuY'
        'Wa3c3Nv7Zu/J118fNMsl13aRGO1rS8zgQqFf04gYzTVncI1Qq9z89qO3P/vlT/v7Tw5aIEyJmU4i5KxqYTy/m6mn0/3peM1SBWT+'
        'ByGle61v/7K1dwdNv/3ue/tPnhwctJrXSjoNDxNFZ5GUHruS9s3y+Q/0qNIa/52AGK1Wydr7vPi41fp7lPrvx9/s7e219PBwzRLi'
        'zHuv+Msd05aAzOAaBjGaJcV68tN7Zb31T8Xv9w8+Ky7/T0snto/7FkuO7VnS8K1Jc1u6qgnI4MSla+W2kS0195oKae1P7d9r7jfQ'
        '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'
        ),
        (
        'iVBORw0KGgoAAAANSUhEUgAAAFkAAAEsCAMAAACfTe9bAAADAFBMVEUFBQWPlJqnq7KYnKOEiY+usrl9gYicoadwdHp4fIOFipCP'
        'lJpna3C3u8LHy9CFiY+Xm6Klqa9wdHrQ0NFSVVp9gYhwdHrDx81xdXqvs7pxdXt3fIJna3Bmam+PlJq9w8xGSU0zNTidoaiXm6K9'
        'wcdZXGG2u8KkqK54fIJFSExwc3lmaW5laW6Pk5mdoqh4fIKPk5qZnaRkaG59gYdeYWeEiI9maW4nKCs0NjmFiZBydnx9gYdRVFkW'
        'FxiRlpxkZ22RlZuytrsnKSyGipBdYWaEiI6doaiYnKOztrwWFhgYGBp3e4F4e4EkJiilqK6GipB4fIJwdHmRlZx8gIekqK5eYWY+'
        'QURZXGEyNDYkJSextLh3e4FZXWKYnKGjp66lqK6WmqILDAwzNThHSEpdYWZ9gYddYWewtLmvsrcUFRc6PUFTV1x8gIc3ODqXnKKd'
        'oacmJykyNDdGR0leYWdZXWNYXGFTVls8PkEiIyQWFxm6vcMzNDY+QUSdoqinqrAlJihSVFgXFxm3u8BFR0pFSExFSEw6Oz26vcJ7'
        'gIZdYWZcX2NRVVofICFRVVrCxcsfICI9QES3u8FaXmO1ucAODxBcXV8fICJeYWaeo6pKTlO+wccfICG4u78dHiALDAydoafBxMgU'
        'FBYAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADjlT0OAAAAyHRSTlMA/v7+'
        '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'
        ),
        (
        'iVBORw0KGgoAAAANSUhEUgAAAFkAAAEsCAMAAACfTe9bAAADAFBMVEUFBQWusrmQlZuEiY+coaeXnKKmq7J9gYhwdHpmanCPk5p4'
        'fIK3u8KGipDHy9CFiY9wdHqXm6Kkqa/Q0NHDx819gYhkaG5RVFmvtLllaW94fIKkqK9vcnhwdHq9wceRlZydoahvc3lGSEw0Njlm'
        'aW69w8x3e4KXnKNwdHpaXWJFR0wnKCucoad9gYcyNTheYWdSVVmOk5pxdXplaW6FiZBkZ21laW+3u8JnanCipq2QlJqvs7mvsreF'
        'iY9ZXWKQlJoWFxidoqgoKi2WmqFaXmOws7gVFheQlJp9gYeDh415fYOZnaOZnaSFiZC4vMFZXWI+QUULDAx4fIIlJymmqrCcoaey'
        'trsYGBk+QESkqK5VWF4oKSqZnaQVFhgjJCZydnx4fYOGipBZXWJVV1knJymusbaRlZtcYGZ2eoA1NzpGR0l8gIaWm6IaGht9gYem'
        'qrBWWV1dYWZ6fYR8gIYzNDZ9gYZaXWJcYWdeYWddYGZISUw6PEBdYWZVWF24u8G5vMBGSU41NjlSVFg0NTa4u8Gvsremqa6doafE'
        'yM0XFxgmJygWFxg1NjdIS1AfICJDRkq5vcJTVVgeHiCdoac+QUUNDQ4eHyEMDQ0eHyEdHiAODxBeYmlZXWJZXGELDAy4vMEfICJB'
        'QUKfo6k5PEA8PkE7PkK9wMYxMjQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADDUt6nAAAAyHRSTlMA/v7+'
        '/v7+/v38Bfv+BgYtCAIEBP4KL/wEBwrQck7+cAWQ/PdvA82NrfwD7qwsAvwGUS5UTNCuBYy0jNOIcq4u6ckCc9Ju0q9OyzDPsJHS'
        'BQLUS8+RlbW0/C/RkCwCsctrs5MrcifIsq/STNRVj7Btl4iPko1teANTbyz80rQvU5CudUtwVEsnMllKd2S31cuXTbd1muEJs83p'
        'SDNVPYe7sGVAoV8MKC8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAzQjz8AABNcSURBVHja1Z2Hdxs3tocxmBlM4bBT'
        'IqkuUrJEy5JoNcuyJcu2LEtuce+9JXZiO70nm/J207bvvt3Xe/k33wUwwykEGyid3YfjI/so5MfLHy4uLi4wCEItm51OoN1oPeP0'
        '58zOc5nR//PlEzS+o1w7jVDfjRNXlXMnUGKHDe67cZko0P6ADuwcN55B6DbnKsqCWI1EWkYJMPgX/ZyrHFpopHPHIsUT6M7ty4rX'
        '+pP0kyItg258+Rq8tCNwCkR+5RpM9ThYFAAKaOLQiUxn6I8QSh5UAm1C9K0T8SuE/OsvOkGnUPyt/iBYGYavXu85qaO0C342A9a3'
        '1dJxZP+BhMBkleoTaX2o9ygT62+OtTeM7AyyrxCFBNn9FwXfOI4G2csAXRR8pXrwAZTcR0JcxTlY5cM8Qr7PDSDK4WJrrW0bJc/A'
        'i0NoZ99HgnfaaNW1mSgn7qBiC3Dcc4oQekXkGml01nsZUX7eetxRsGuK31ZFOh5AJ30DnJ+jRLUp+9S+sFd4Y9sWuPOxkw6Vjb/h'
        '3JN4017smxCAlf5pAZm6c4Cs/DaZaRI0R4ZFYOdgSuh0c/1BsnK4mmjgIPDr/f2KCH0GJWwhWQl0CPRisWHgm94XdgnfNQpI7M7c'
        'n933XBUFRGh7Uc8EifhEM9dg7sypniQnqCvWtRGUHhZiwTW2RCNsBK24IdYjk0NP7IIovvWdEYOd/lMicoK6c+gdMMr3ir7bseOE'
        'iMln+oSuYZ9xamK4Lz33pJ5cRMmj4u5TlJPjiREBeZo7HdPCe+fhY1EjUsheURrYTM6KxIDI1c/fEXBpcu7L+lCd1BqSPxCTF4gb'
        'YILvOxGZu+KoukLEZOKQi2LyquIKEXzfVTvs06CyroQ/vNb07SOiAZBGK8Qn1+RQvo98ft8qEYOxmV97IrZ5RfGN9h0vLAfMNSf5'
        '3BBtaiX/q3lRDMskxveJ1FCuxsMDdkFTiMjp1NJXvVnhBI9GauTQtz33fSDIxFH8rKtZvRoLaCYhJB/pD6hBvFlLUX4WeNV5lDzp'
        'J1qRdg6m/GxKTCY1rwtYdflPkIn4zqwLBx9/8W9F+VWaxvKgyTU0CO2P2MSqppDofB0w+9VMnd/BQOmPgIk7DMdrSXwR2WfFSC8k'
        'KYdT0ZS/D53ajpL5WFcStdfuRfZ2UzIVrxiPjycKPj6VSnylKkLy98j3pqTqhu7G6MM3mC8VDhwY9+x5flMXGE1CzpHE7uc1Rjvn'
        'rl5+9R2nj48DvYrsrzY0EflEgLyFCSGtBHFg2rp6+NV/MEUKhcz5bO8fLSJogfGdvYhrIrVshw4dfnWDK5L93W9MEXmmRk4MtGNz'
        'iH5w4v78IzvzX7/S63vx8HmXHHfJSgfNAWnI6e3Rt5/F6m0+XHW9P965zS4dpkGsYowjLgITuEc+MIqJBJrTHaJhVVUp3h3tQI67'
        'eWJhQCX1aNIJneguHd5Vsxl6cN4ysOaFQTfgKp18B0pXFA1TcfQTRT8Hm1uMGbGY6tIVP8CQTqVRiI4nin78Sk5ihfYGpXtJT7v+'
        'XQ8/dCOwgH7HBKXh9yBXzXYi1asginM1VYvQ2Y8tM6YyouPZrgXT187MfhpYIhxZM2OGoaoiejQrbIkm78V9cmLMAhJrBqXTT2bK'
        'GKrXqwb8G7dDd/AHIz45m1wEo1WXbbj0IV/3ITJbsSwTNNNJK6HfnAul2ctWjRygu71qmCRWnipfz3M4fGrjNqRNVlEwKT6yYYbQ'
        'ATrYrpD81OaFC+tT5dIswM1YQ2Ec581/OhCY6m2mdIhscDj9pQ75aL68ee33m3+7vr5eLpXysya1QyTMkLbxCFWLwQSMukfIYNds'
        '1nQ1f+nFwN3H//7i2jWwHEynwlgWrjN5KLa40NMTSkyyYaNrZPYXNkvX3r47del3KHnrxa0LoAsVJp83NSfafzGMn07cjvv5yTFk'
        'fxE02reZCoNny3d/f9289EP28ealH1H1l9f+fGH976fKZrQvczxY431vBVZZ2fmKGelD9xPgD8g8hfHUi2/+bvazf8nOXdt83Pvt'
        'i82yhaNae/H4YDGwBsq8bcXq0cA1cAy+uTWklqc2LZLfHLs1VbqWzN4tlzBE/eAAcnSVp+G5Q6Gy8mC95/GGrYqu4pxhzZb0XL78'
        'bMqyfv3po0vlik5nRPD3mheaOs85cierwVVQ4qHVgFzBjkocVcem48xapRJRf/3o+dR1i80jSi0SENUiNLmBjrwfTrqTG6aQTN+g'
        'wnynaOqQholp5dSp999fv266o4nRFd0wSibMKbqmOUe3wuTEJ0KjsWGq8H1VTcEqdNEQVnNmvjI1VTI9fzd4nCFlU2WTufZgf2Sh'
        'kFwTKY1hPMNHgoZAUCGY6bkY1ivlPCgQaKpmldm7YTp8eSNSm4UpQES2oMVMsAe+Pgw7QyOYaFbJMnyySifS8nXTteysHV4mfITs'
        'tXqlsZq3KlYMph3LNExMcEyH/ESfDYhBW0yNrbNgSAPW8Ei0VJ0drDcavLmSN80KSAKxAgyHoUqwkS8FtAC3j+H8BYjhPBTawVUQ'
        'Hy4HHlpRsm5BZDYtsIfCmeTwaVYpHzIZ3lWaqsxS4czYg3j9mik7+HnUaL20vl4y8/lKvsKsZiHUnAWZw2RraTFfsYBtGsMZQQEl'
        '8U7EaKw+u3WtBMMjX6qAs1mVWWZ4SAxm8uzq7bEvbuZhalCT4tLaRtho3fh67nF+tgzNMktgOZhtWhUuhlrrPmzFFmCXZPCdtZuL'
        '74oqgiMo8U3IaKxbf7zxOF+69P5dCBfX86USI+c/s4zAlAydar1MsUpxYnpaXMacocPFCJG/STwuX/oB/XjJyk+Vy5+BwVb+ejnw'
        'Imq8aVykalbvNCyOwnCBMR4kb3yY+PSnH4voH55Z5X/78G7ZzJfLMLRjRnia+MCtxtjVYoPyaBUdeT1gD1bMtwfZAvB/vy7dfYR+'
        'Kpufbd76eirviuG98sFrLQvyMFzmfaUxhhlo8pNHVMFvf3peQD88q6z/Mvt8ylRD/by9gKot9xCq6Lua0TRwKbkceTr68af/zVYI'
        'n97avPVk/HEp7Jqx+3Yb+zUF12jsNZgicjnl6bvzvX2won707Vw2+34lPJr2zKGRNnZUIGdfiwXIdPWkDAH89Htj/8yKKPH/NMOR'
        'ZasNLdx5fNEIkjmcWn76wcB8Kvv8N+Fh+kZcsEfUYN9qKUoOWP7yvS+ssMmDaG+7m46QMQnQdB6icDpfB8mT8ba326DmCEpjcaO5'
        'Og5Nk4PRaNzMPSA3bUSmi74gGL+b6WCH8DWUpH2oN0CHVT4FL2+7ZSBOm0DWG9rth+/REfGWRIN2Hn1sUTKwdfaTdl/ogzwtIMZ9'
        '1NHeMTgeLHfc5joG+0fka6jv9qCONr0hLo2Z3GjXYBz4jCAZ8qxOxKBy9EJY8m12yXXwl8k2h19Ajp4lIyCH7rfgyFHvd2oyjXi+'
        'HOEWAOvbyfZHib+P1UvJWjO0ht+zO9z9Z3KkAnII4bqmbgk2ldsYLGOxCJk5ni+6pj1ISpChzYeExu7Q8H9D9LOZTvuPB7y5yYDQ'
        'kPmzdDDwYQRvdepybpQeWTZqZMg+6Xp4dtZDa7DWeTAtJQYMw2UmNGXDioIFKAMSJAO7ZO2shGfUhAaCBuiY6Y10SNGZ1UDG91E7'
        'RxVEQZp7NDQ15uttgiAu+VTnw8SdaHuXDE422E9mvQ4LIqoHyHxyWlIMiKTLhsqMg3WmVmMbszHMOvBsXJI8wscKMGBZrfkNWyYj'
        'a6tpGW/mQWmAkglRtWDTYYUFZEVbkD4MdgwNsppalKxSMqHkjCT5vEcOiQGeYkGPEud0sq00UTy+e/fQtTrRw2RY7bhkW5IM54Im'
        'PTKpJ59Jyo5AiAl9nMz2elws/K0DGUoaJ+PSZHjnKKtVRskmI6/Ik22UpmQnRNY8srJiS+ucRoVRVW1IHpYnwyAcADJVIzJUTFrr'
        'GkZdkQ0xWefktCQ5w8i6E/VnjZOP7wq5SzUyTGcxWXOcYdFhok568P8XOc29ziFaA7K0zjbKiMkxq0synAwajZJJjTy0w2TPZr0r'
        'MuRfLjnSjO7JhWVG1t18IEhWhroY3Wk0vkyjKNGE5OPdkAujAbKPNmDyZuQuvA7IxLdZr03ejBzvgmyHyVqIPNHThdf1jGKfDOwg'
        'OXcl3hVZDZH1IPmyLd2DcZYV+GqEbCaUbEvnG6k3qBoRLTzyvngXOVLqDWpzdHB75J4uyEVOjjbMyAe7sblXSCYuWT5jTLFctF4N'
        'jzy942RXjf5dIRs6Geqfls4Ym5Nz3ZMVfbdsbkDO9XftG0Iy1oa6IBcbk2EVO0R2i+yQhV0gQ5KkO0o35H98U0jWOXm/tG+AzX8x'
        'chc6Q+FcaUJOd0nWdpycakqmC5WCJLmKBsVkLeaSE/L1jRZk2ZrMXk4m9Wp4ZFk5GpF1jzwuW+6JkGmGpAfJx6XJVTQQInt5EpTs'
        'oMzYDXkvGqMbsWE1OJkmdo48eYaS4RRrSGJGZimjM5GRLH5Bv4/BEjZK1l0ycSZkk1EoQA9EyVxqj5yWJPPFccRmbSdsbkjm9Usy'
        'NCGbMkKpYLRODZb2u+Qrsmku3UIQ9GCN7FzpkyTTynYz8pB00s+Ll7riOVukTkyGpBNoWEws7Rp5kqrBwXpQEp4ySqfmPlkTkDFL'
        'Rrsj657RNbhO0y9NngxndSZpWVSrl4ORHelkNEVL5oysh2xmuzU7QtYbkuXV6L0XtNkTpEYmyW7IWExmtUBpctElh/aP+cd0ST6P'
        'Tu2JkL1phafm0uQZRiYhm4NkBZYTccltq2lKJlr9brpLlk3NZ9BFRtZ3nMy32sJq7JTNu0eeb0y2eDK68zbHaJIE5HShCzIRnYUA'
        'MpZPoF01doF8rAWZULJkMjpvtCDLpbk0Fa2RowdmDEaGBFpyRRgkh9iYkR3JOjE8GjfQipyScmhQA1JRjxw5kbRjZIwjx6hURr4i'
        'R6YHFugZV+IfQIqSz/RIkW144M0lezb7aE6WrBPzHSCfHBAbd0eO093uENk1mh1+o4kdJcdld+iDYxC7B+0C5GS3ZOyRde9oIyXD'
        '4xFJSTXik1QNrSZG4DCZ2k1iR8/uBcjBs4xdknvoYoIm5qKznYysyJMnd4s814xsypP7GBkO34gOulKy3gX5jcZknnAckfLnFJrb'
        'Q8l6E/J+STJUn2FBKT72+9dMxn8xm22pat1crBmZBqv9UvnGXprWNSbT0E/kaq5tkCXTrzbJI5JJbkNyrAvysRpZb0wel6tftkEe'
        'kUsZacrfgixTvyzwhFFrSpaqX9J6KzxZ04jME2ioX3ZFxo3IjlRllB+Ba01OS1ZyG5LdNFcmseNk3IysKROS5GVK1hqRafq1T6aa'
        'a9MjQy3IilSa6ya5zci6IlUndlPRxmQ4wKxIJaM+Ge88uXGK5JGlkiRWMW9KxrtGlrWZV593k9zomSuaFsiS51qTIRnt2+HkyyVr'
        'Mja3QyZSBy3aI8ukjO2R39p5m1WPPPJXRC62RT4ukTLyhLGVzscTO0+OMfJwofPJ+7xLxk3JKwc6J8+0R850Tj7WBhnSAqlktC2y'
        '1Gb6ILtPpgVZajOdpnW61uiJWKML8mCY7G4ABRNoXYp8h9a1YTFRKy5q3i1quks2JMk85dcJ57Knu9kdX/RKI52luS7ZltaZlUF1'
        '7zYveL7boXarBlND4qQyrxGr9MiXzsqBwcfe6YeoXOfOyfxYCN2OgWtZFM17iJk93q05ObiphWqlnJEij1EyQBTCqAa9aQIu16B0'
        'koMLn7BcMppmdW3QYcihd4+p5uLy6NjA2CcP1yyTXyGjSZJtvkyhT4BSF1saO+LeK2jPv117el8nUmQ4ca+6j6Wby7dpjOqz03G4'
        'PqAwtmGqHjkpQU5zMgMn0Iztzh1xuK1y8CZHd0uOLWVCD9Qm4A6GDX7pAJE4wsGfIGFethh9OBz85iG/dIAclSH3jPJbMsyBursZ'
        'Umia6aHLkCExZ2QdL31XH3RmEDNaKoGukdVRwVPLRQRXbcF/JdJk6EG4j6BHdHHETUY+Kk/WtpPCu8yzX9ChSE7L9CBdDkKs2xbt'
        'mcRnsmvdkpVt4ZPWr2XXWPnqjAw5s0wjv/JUdMUvXLS1xspXEk+BptlDxxBFT4sWDCm4RYNFPImnQNlNCBDTHLhB3xb4xjy97EvT'
        'h6Ue0R9kZGdF8N4Z9CGL0nBRb1rm0X+4NkQlOYHLwuj+nA9Qmc02CElLtAtzykoichs2PAv5IQuj+gOZygm/cgJWk7nT+8dDX3kc'
        'JQZp/wF7NSGTyFS5HHrOeXo7aBmMv63X+XylLkgVXPktKtRo5eR+uCJ/xltlZC++7s5WZ0dkn/Ae/JzdvZQj26vT3u+y9thijKe+'
        'xkIn971EBovFRnhOwS8/SGYS2cT49NgSva6AX56SkT3Qv5deHMWtzhG8597k5NIS2Et4NUXdk5Q0mbVTGwytAdthuR1xU1EAb6E7'
        '0lw4DjF30+S3g8LNd5ByuVxwuXtb0gdOuH+gU6/z+65wYBsd2r2trPSzDR56ZOzz6KV2RmxyMCt1qUc4j87OPZwN3PJnxMx7A0eQ'
        '3AUnkQULKvQ+3ODX6dHr8ZYG7IT0Sf7o/9Qhmzg1v7y0CG1pYI5yq2hnGnXbbCLTF7fjBZrs3mnHKf4PN3AyNephsbcAAAAASUVO'
        'RK5CYII='
        ),
        (
        'iVBORw0KGgoAAAANSUhEUgAAAFkAAAEsCAMAAACfTe9bAAADAFBMVEUFBQWwtLuXm6Kip66FiZCRlZudoai3u8JwdHpna3F4fIJ9'
        'gYiPk5qFiY/GytCEiY/Dx82YnKK9wchxdXukqa94fIKwtLl9gYdlaW/Q0NFSVVpna3Ccoadvc3lFSEyWm6G8w81dYWZucnijqK5l'
        'aW8zNThxdHpna3BucXdGSU1ZXGFxdXuOk5kmKCp9gYh4fIOwtLpxdHm4vcSlqa9QU1mQlZukqK+RlZozNTh4fIKYnKNlaW9nanBk'
        'aG6coaixtLhYXGGFiY4nKCuFiY+doacWFxklJyh4fIOxtblZXGK6vcOHi5GEiI6coahUV12PlJqWm6I7PUFYXGFZXGEUFRaYnaOG'
        'i5GQlJpeYWclJiixtbq4vMFSVltdYGU9QEQMDQ1dYWcTFBWlqKxeYWYWFhg0Njh4fINRVFg0NTYYGBp8gIaZnaRTVluPk5qmqa4n'
        'KCmdoaecoKelqK5GSU0jJCUzNThER0sXGBlUVlhDRUkzNTh+gYd9gYd3e4KusbZ6fIEeICFZXGFZXGBdYWYrLC49QEQdHiA7PkK5'
        'vMFJSktLTU/Dxsu3vMEICAhZXGEfICI1NjdcYGUyMzQKCgqztbp8gIYdHyG4u8GZnaQeHyA9QEQ8PkE7PUE9PkAdHiAcHR8bHB0O'
        'DxB9gojBxcpBQkNdYGU8P0O7vsK9wMa+wse9wce9wcYfICLBxcoAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACSv3PvAAAAyHRSTlMA/v7+'
        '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'
        'bwcAAAAASUVORK5CYII='
        ),
        (
        'iVBORw0KGgoAAAANSUhEUgAAAFkAAAEsCAMAAACfTe9bAAADAFBMVEUFBQWkqa+YnKO2u8GFipCxtrydoaiPlJq8wMdwdHpna3B4'
        'fIKGipCQlJp9gYjDx81wdHrGys+kqK5laW54fIKFiY+YnKPQ0NGvs7poa3FTVltHSU1mam99gYedoahFSExmaW9xdHpdYWZlaW8z'
        'NThwdHqkqK9aXWKkqa95fYOXnKMoKiy8w823vMOXm6KOkplSVVo0NjlnanBxdnx9gohvc3mytbqkqK5ZXGJ3e4JucnidoqmwtLoX'
        'GBmQlJuGipCSlZpdYWeytbqmqa0+QER3e4FZXGFkaG6YnaO5vcImKCpTVlwlJylZXGE9QESGipFUV12ZnKKztrwUFRZTVlpJS053'
        'e4GFiZCFiI+QlJq5vcOlqa9ucXWwtLkLCwyGipAlJihUV1u9wcZYXGFdYWZaXWJTVlqeoqmSlpx9gYheYWc6PUEmJyiZnqRZXWKQ'
        'lJoYGRqcoadFSEwlJigYGRo4OTvBxMqlqbCYnaR3e4F3fIIxMzacoKU7PkE2NjheYWY+QURJS059gYcMDQ0lJihGSU5ER0sJCQod'
        'HiC9wcZ9gogXFxhdYWa6vcIfICIeICJeYmheYmc5OjzGys4NDQ4YGRoyNDZZXGAeICEqKyx9gogFBQW/w8oPDxC8v8S6vcK7vsO6'
        'u76eoqkPEBEeHyEeHyEdHiB8gIa9wMZLT1M7PkE7PUA/P0A1NzsAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAADfiHoZAAAAyHRSTlMA/v7+'
        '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'
        ),
    ],
    "sway_green": [
        (
        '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'
        'AbQ2zmZPmXxT+o6yzmZVIOvsrLHMNbVBaQ6UYaBVx2Mm6YcaZhMl5mvyMlyV6/iMYoaMHXl1MXIXnCo+smH+OSQt7+atHTF95PXy'
        'MrSjlXB6+8oV0nIf9O40kVwFsmmu3yAtv5pDbph5OTxrMlwHmHxw1uTOgKtgblkPkL+SllndYGP6LJkWG3MOuVE+5i43G/UZMuFy'
        'TeNQkTKZRZn8n8vbiytByHOi4DLl4kvQT+4suhXNlLErl0nL29CEN89ZMcvLMHKrU4UlWIWxWbO6rIjr4DZ/2ahZ/UlR126hrHH5'
        '21DgDfM5Zd1fLqZXEPLKOPm3Fob+TU0R/Y0QG12JYtbDanFyRbD8bVH9umZhCTry5/JyGWqfNfnZZj1A3l+EvNNPhhWwmgPtsyUr'
        '7UVlQ5hnFWRSY12UlqvRs1tA3uQjK/+WPrvh1q5WgQwDZUfuKErWxTJ0GceUDulsdKI9LOaMjgxOyEaHz1Me+ch/Esp4lmWzaFlR'
        'VnpznJAxkzdIykM8z9kyceWm7Ns98x7R7wySTZB7ZeVVXCbZMnXkXRukZS1DTnX6uYyKlFemnyfJrnnT5v9/8jpRNtLl8pnOsyvf'
        'lJVfScpYKL9wUlZ+L4fceLL4mEXZMJY23pTPc6UwZphXq4LpnqWNoSJkWGFS6tMbuqRcs1pWPoOcmLOTAbJajNyLfhPIrNnAWrFy'
        'D89GRqvvkcskZ1zL0a46mN5QMi8obP6yWHm0LiPmhKwXJ1ewVSBdkA0m6yRX1zxQLmfyJhd0Gv3EnKsOndE18nJFM5s4IcS7oOSV'
        '2yXlHWigWfWXLXmZDyZmSa7eAvImr+wuqzCZjB2QleFRjWZfWZsB2RTIfNbclJarRTJOlyskY4bBBNxmSLJpR1Zk14DYYAI65rMn'
        'K0FyuaS8x5VxonebIXcUGfNKgjODVnnHLnigEiy3ujL2k+ViZgMgLuOZlqvzkOVKEJbaNLcEs45EB/rmGRmZdUV9YmadpFxd80D5'
        'XwGyyuRdcqvSOWTVkJaHguQquKibTa8HjDWLko/cDDhVZLPhyAuKket986yY67fKyTBMge5Gfb1f3VDMxoN+twwFy6dzy51y92/A'
        '4j/rfAll6DLKy/DAXYAMc4GWrNznymSlKpRhui2wM1oS0DGPzJK8Ad2rVJOyKpTbJeUJj5wVM5vWXNMumQ1Y88gh75eS2TCFyStV'
        'fzmow5GfrM6w3OvIK1Xshp16A704uTwVc+JeV/cdVN7NNT+XlRsy5ZQNMsRs1UpdU0J8nQZnxDwzchkbWjE5dbOlV4YOx3NStW4g'
        'U069g0feOvMylZer2cqEQMYJmcjLcJ+Tb8w2m6MC+ZisrKbqhoozZUNebk2T07IBMjaUppmXVRtK0FBOpTbyKEiG7rOoBHnNplwO'
        '6owGyc+zO08dGWfoutMtaFrg37Hzlze6sio4kvJB/9M7SN4DMqkPlLfKyc+LZee2UadjN+DfjJYEzj4nZZwt60wuk5FP5ydL3EvM'
        '5oh1bzawtz4z2WKd0ZDMXK4jrxQlWqVVXC6TlNmDXGSlqHIUK2uzIr/Ou6K+siYvn3G6orCc6ysHd0YlZFyk3IseFcvO0zuu3C4h'
        'b2Az5uKYnYEKu/9CSi53OrlcxoI8h5m8Rk7uCpahhZWT+S1DsyTzGfMAWZWWQzllg8g8kRFCA1xeKZZ1edmZMQ+SdS4X3vI7s8+5'
        '5ZCEvHNLQlZ95Q7/gbe8zLZvsGZDrnLlARmZ5bk+UFZ+kMgz6+T6y/AIJcgKyJ9IyHv62WSP6hMz7xYof5OKOR/5h1mT/4bQGUmZ'
        'BMsvnPHt5pYEd8xzyJteeLxwmT8illu+Wbi8Ng/ZYjctSMjwqM5syVoecsPsyGRmZGelNPmQMOsykk2NRcvOCizfy4h4ZDPgRouS'
        'gIetNPaEWCJk4mxjBXuIKfUqe6jbiTlUeMyvOMMULsPfbPMltt2YWVPDN8lKyaFC5bfcARB/qk1J5pdNDrcYsJOMI6+WkNltIawb'
        'ZAJspZ5iZn9aYzVwZydlGQro5vrJE65cU+OUGey/FGYHewoeLiYtpoIl5VFHhjEfEPCEePjc1KFDqw59NnWe7bMFq7OGrNznypi5'
        'Oj13yN0fDL159zx0j5xNB0BuL1hmM+aa5m6GEP7mPqjgp7/a2PkVPIv/7q8xlybKmuLk8FQEDSU2JNixDvbD2uvsOYCLk1U6NZG2'
        'L3EDivw6zn8E8h8KlmG/JFfWzh3O6AjtRpGpsBtzbcEyv7GHy1W/Zu0a0Im+5/koUj7Xm93o/IimqnQu75eQX+Uy0a4Ldg2oRp+G'
        'WZWUi7nLlVcJnmd/G+0+Jy/31fG921rbRR3ZIXSOtbFKwEy/f92Y4HJ9q/BJ63XoG3b9lYkZbidjMtn0ofDfrkNTsjJ/KhFkU/zY'
        'shMzrr+wX6Z9ZjuL4aVEdJ/625tHr/IJmwuFt3VQRp+yHfxqlOUCGWYJX1SZfKShcBkmXNmGPPC4z4K/HMt+27tOB6oJFX6FLeN7'
        'UulKi+BeitDm0fOsy4DhqfTCR0DbYDsjVoQtY9lX0dPoCZu3SHdq5WbVrsDGUarZYjUdi6RHHXnzPN8vRF3eJTMv2gkbQDpBkz+i'
        'zQu8PZGjU7AbGlxo9QcCHtEPWtPseaJKZ5k2yallT6LkzbqRD6Zsne9EsuUXdFBmJX0j2nlO4/kw8U9vnkxGfWUvdZawtOOR00hG'
        'fhWhT8fZVmJmyxhurXtg20QkEtl95ZtrOl8h5BsBlck+u3RvKsw2ozFgIyBM+5uXX716jep80wKg+9uFu+rktS/EEOo7T3XWSpst'
        '0Cvi9/sqiT4e7LYk2nM6799Tcxj6LSxseOp6bIz1cQnv2wB8vCf498Dk/A04vdfHqbvzV2IDFdZvpJU9vnun5Cmj0UN72eZeiR2v'
        'GKzR/lU9gUnOS0aR56f28l3p3M2LKL1Wdzji+xtZ8pfhFzL0gB0LO3uzhcPXru+/Fwl8rDTfmNm22RNlV66f2wvHuX2rdkzMzO8w'
        'Qsj5VTSRiQ2dZaGyDT05f12PK/8vWxlVYfm8nsUAAAAASUVORK5CYII='
        ),
        (
        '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'
        'AF+U/78e2QAAAABJRU5ErkJggg=='
        ),
        (
        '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'
        '8U3/B2QbnV5SbOjoAAAAAElFTkSuQmCC'
        ),
        (
        'iVBORw0KGgoAAAANSUhEUgAAAFkAAAEsCAMAAACfTe9bAAADAFBMVEUPJxgSUioXLR9o05Bt2pUf2mQxpVwuoVhYlG+Q4q4XZjRl'
        'soEqmFNSbVua37MLMBmr7sQneEWM6K4UWS4obkIva0VGsG1m15AnUzei/cQXgT4Wgj4mo1QVhD567KSP5a9HnWduoIFN0H2NrpoM'
        'lT8jLydVbV43/4DN49Uqb0NAk17A/dc7wW1P0H+RrZsAAABJxXdq5ZdW04U3rGJEunA7s2dUzYF366IxpVwqmFNk25AYikJ586ZJ'
        'uHImiUs6t2gqmFMsplmJ+bIVeDlLxnhN0X38//0tp1onikw5qWNLqG1JxHYUaDMOVykollEckkdqyI1c4Y0njEwpmFIpik1LyHmr'
        '/cmN+rYplFEGORk0xWoLdzM3rGJY04Zlyopq15MqmVMUhD1N/I5FqWoJZywNhToU/WqD6qkSdzdMyHp3+6gXmUcHVyVax4Nq5JcF'
        'KBJU2YUolFAPp0cniEuK6a0NSSMEOBc8w24VdTg3smQlikpFvHESdDYZiUI3t2YaiEMneEUXikEciEQHRB0ohksSgzwHJhIdfUBm'
        '25FGuXBX04Q6tGdLt3MZeDwFRBxPyXxs2JTZ/+c5qWMMai/E/9oMeDRFxXQBDAUCGApDq2oLJhVE13pHu3JY0oV556KG2qVOmWqO'
        '67FNp25su4l456EDFws6qWM4tWZVzIGP466N5q5r2ZMEKRFRxHwFFwxu8J4r/3kSt09l+pyS6rMqtV4GTiENajArl1MuoFhiy4k0'
        'd0175aJo4ZUwolpYyYJIlmUhfEMch0MahUJKunQBFwkIGQ4yo1yK2KcAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAB9B0vSAAAAyHRSTlOnnmBl'
        'HAGXYxAjXh/QIGHhD5Od5SZaqKkf+c+qIFbW6u9vrxkEJFUCGOxJ7FPEcQD+/v7+/v7+/f39/v3/BPwDCQz++AT+BC1xBQZu/P20'
        '/wj+j85OkQgHT/QFBDDR/gMv/AL8AwMB9NCvAwcCBATsApQDCwb2A/+VLahsrwpOTvsnbfovLdL9zlCxai9rAs2LCEzUCDRV1+yp'
        'rwfLlNANDcwxEqrOj9DLi3KwAyaQ/wEEBLEKBK9w2NMOAdSOji11za+XAW2xWFnnB2oAABWcSURBVHja5d2HdxPHugBwuWCM6T29'
        '3CS3vzfbtbsqtiRbLkjgho0xGBtXwMaAbWJqHEwMBBJaQg81EEJLSG+kJ/ffet83q7KSZlf2yj7nnvMmCRyw8tOnb6ft7O7IRbKW'
        '8vIm4qC4sr1gF3FYssi+rfjLnAVzSPO0yqUDhAwVFnx41b2km2yaRjlAyIOHp47ybt69sntz7bTJ1dsJeXiKp8V9imxmvWZ4wIFc'
        'Q8i2gqN8TC4gn7Jf1jRV2decDBjllxnyDrKjsJuQWVOSAxjwD0n4hRNkbsaLBsiqH+5tsqSZchchJ5IBg/zhd5idtNJM1uruzxfA'
        'B5y03EXWnzvKm+VTX2bKB0jrCvjZjQVdZHiScoCUF6TAcAB7tma8rJu8f4X+8N67zIRkyOU+Uv6BzqfKxxiV7gApOWn89F4rqw9w'
        'ZcKBD1Jd3rvkp5rMqlFGnldib3yvC/6UTa4hlSvTYDiAZYyqESCzhfgL7mFy7OUhUvk2nyHfJ6czj3812ZlIWu9/smWjNTMVRttm'
        '9HQ+8iR5OIBumm8jd5HAWp4hFxBG/7CZXDS95sac7kXW8jYSWKUz5KvHSHkGXBzetsL8oo/nvmIpV5PN5wRWyD9sYMhlZAiqsykf'
        'Hy+zycaeozyrrAyQWoZ8+K5ZpkexmClvI9u2MGH+FMlsgSA3bgTZRH9eTHpYcisp3aczYTiA2xkDA2lMe3nvAvLpfGY2jm1khwxt'
        'e4Alf50m6zcKW2syZajJFrn45AXWASSXyZ2MED5+jRT70uRy8mCfwJa90Dlnxnx90a6LGS99cQ6pLU6Tu0j7Sp6dZu/9/qYBi0qX'
        'Vno/fpD8eK7Y69YfZ7vwGX9kjdtl5M2Tma+9UZgcBeJ5rjzJW5V9rI69mqxjHHDs9GrMcinptw4ZqkYpU2Ydl89vJUZFV6wn2mIF'
        '61dOsIbQmoxKZ2R6TlqtazpjUTF0LZT3GQTI6EPvMOUFiXS4jD7uN55ZM5TQ2bzGW8xJNfmN+RE/r41/QiPmPSdTeoBkyKG8uXPm'
        's+Ratsz3LkrJxvrjArsyu/mCIfhxJjzrdA/7yCTTQWXfb5ZV7oUlhaQ5s6srJY9Xso/4ki/N8okrvHW5ce+7zF60lFRa9F+Q6GtJ'
        '+QxnI0NHMzeDDpD2jXwdK4M3mmJ9rgtiXz9b4G3L54Xps68hcngeuzpBjX4vJu8ixX9mkfkP9/Tc+rT5WnJm+BQpzhN5AQcVLOZP'
        'uCBRN7pIzTydz0YX0Mb1/fCwMfP4jtwqOSvxgk5pwYz/JyH3k5uynpV+4er9ggLamW5vboY6+4Aszzur8JQVhGTkOh+vdngE26Xs'
        'Mu91u69e/bCgAA/84+3f15KmkryxWMiUFvA3lHcn5XUSn102+j3gVxYUGO1sbt5SDRNNSfoe2JD1Bf1G+wY5PLtTn5wc869evf/j'
        '7MNP9czPWypRWTcdR31JV0J+71AnPzXa63XzR7+9uDNvoZ9iuinR/MetMTlAmg+J8CN+agV0L693ihzH0f83WUFM8laQ9anKNOdU'
        '5yRZljjBaBLgLGlNZOOzQ5rgCHYnYkddjumnknL4jZCmSsrkcXcMThQvJl7gQH+d0wtajZkBrc+/iJKsTkF3M4oXg0f9x7JEzMS3'
        'V9ThTTmqC1OR+XQcMn10bnJMaXrHj/G6QVckVRU5IXs6LGKHlupeMkynMyiHG/s0TRVlzIbXrXOiptnrbuu0eL29R8to86Y9f+F+'
        'P8hYJI7GbuiSKe26gM4k8u0O/macd1I5XOXBoEVZFFXUBR5SRnWV040IZfi5pPD4ce3lIH8mbJoVnOiLB40FUi1BvN4gxq6qEqe7'
        'g1rI48d3h3eN2W42Hjx5mDxOyn//OQSf3lRU1Gnsbl0SNakt2tIyEjmCOBxsU6bT6aD7yXcpc9GHX5mDNusQb9Dt9rdMnD9/YXA8'
        'esRPQ5cwdDcj5uC3JU0m2UfCEHS6bOBUCfpHJlyXbi+8cGGwJRqNhCgOb5pZNXobnjKNKYnqIcsZNNVlKbLw0f+68pc/ct2GyEGP'
        'jEHofikz5LZ5xwI7TNmoJeHl7KCpLIlR18uuwYllZG7+I9f58+cXDraAHvJIGbIoXyk6d/nyZtN5yi1GphOyNp6X1+IfySf5tyfy'
        'yWv5LheE3jIylh50kJcFoYLbsupha/J8MNwY8TOCNurgkfHbtzUl+uivE5Hoo/Ai1/n8+fmuwZaQqKTmOshxPA5eyqmyhFxGNo0e'
        'SQ9apYcQ0xxZGtH1aMtgtO2l2y/nXRi59Er40viIpkjYsHTe6J3gN9EYantvLDOdw4b/2ceqefCfJIbaJDHY5vdHtWBny9LBf7w0'
        '8dT8ifFoJ7Ya6CJVmep8UBLBdevup5fsNp8dN41mHkQV/+G0TviYQUniNOXpzkhkvFNfOH/5xEgo3uBpU0XdL7VBxO7ef/3YlbIK'
        'cROCZmUaQF1U3DDfEfVeqa0z9OKLLXmuwZEQbUyyZDRVTtX8Y21SG5TeFw9uTZFPv8OsebKkYQOX2twgtylBXQu2RcdaBkfGjMOA'
        'OofdTHBsqSRJCsR9/7m0lZMT+xk1D9LsF+HDaJIuqYqkB9s6g1Kn4h+P+uOy0VS5toV+6MoQv7M+Rd5EwjRoaIiyuTVyml/rgBYn'
        'SjCYwUGTJF7RBX80oqnmosljg5qmdXZ2Sp3Hd5EvXClLX+VfYaZlo4jGO8hcCIqGPZFHVTv1Nk1SFL3NHw2JKbIqLVyIL4JOs/Ng'
        'T2o2tkNzCUFzkVOKJEVCEb8W8mse8DE38HEV6YiRDDHBi9qF6JgHbfGlL8j11DwHyDDUvFRZ5DrHo1G/P+L3Iw6B+6F1iFqEJkNM'
        'ytI/zkdCR7CXVS9Ww2lv2upleB3NtLlwYxcujGhHImNgAY4+HE6PkYykLKor8iKQtiPw5vsuZ6xe+sjW0Y60oLmzrksjWiQK/2hj'
        'IT+mHA5niCZDTMiiOu/gzdGzkciRI5p2k7n+3H7Wn0JzUt7h/Kh/vKWlJQIpCEHkHoSjmnl4UGV1ZynZvKFq9GzI/6SYIZeTrSUh'
        'HAKSspg354+lkYm8S4NjfhhPoiGogp7IeERUzcOarJ3BdeLTzXOrGsuZ688PyM2vPOZMc1rJ6T9aXNA1T/hDLePjLVhNQtEWf0q/'
        'JatFQ+TV9a02K9ubYC5Gq4cUkwV/yXvL/si/RfIX+kdciy8NQo830tIyrqWOD+KZ2JEa6mqtZq/zd5GH+3H8hAJVWZZ56as3cIVq'
        '/muu6KX5JL9Fi952uQaj81K6FvFOWfr6Sob8PbTxDsi0FCvQT/x5qGRZEwnnP/rrIvLHyNhEfrhk0J8KzztBWrNe9WiFcdwkczrM'
        'N769WPX+bnp15qlLE66/9+SPpPRcsja7OWMdMlOGoA+FjHQYReGDwWDvtyu+fn6omYTn579Cml0RU7zw72ofLBllv1LTTW6Zg8a4'
        'Bex9IfJD79OrG8V5/k5zyOrs8KSuAQ3DmYvHHLSB64jfvfj1G2XhkqVxU6Zd7s5yvIY2ietW3cQHQRtgrJjwby/e+cojJ2o8hrxu'
        'slfEcAjwwIiZWiiuwPEMenXF1BdCyDWsRSzmVbxusqEPpvyZsoHzPGeWIeRdk70+iA3Ro0ock6bF3Bk+2cq8Qsi+ptlP2vu09HSk'
        '8Mkh55vKjEZiI9eS9xZnpCMVj8Pyzu2sxXrLK7wPSMkR1UKO47TX4tT2zMtsdnIN+WmxKnP2NC1PqqdwHRbKHBJerGULGmsKVIxZ'
        'U7uS/i5p9NsFTXX45c8Ao/nZyjXk+mJV5LIVeTZhHz9r+RqcbmE6FHt5XiXjCmyW+wr6yfOYDltZ4WaXsy4v2MvVpH0vyIKdLHxU'
        'aZVlG3kTOf0zLEbY0YJQFGBdXch+Z0gjJlpI5EPCHtNcEQWOMUhNQj4QS0dchrlcR4dHS9YXRZAqMwepScg+UruYygatejzaGk8o'
        'FO8DcTW0qMw6GTYyzKaLIEIFC8BrYPVBgcDjNMp3rGtGlnt7GlEGAWANqpjxFkAbss6ts7tbyUZuJe83QKAYnKTRfNPw1RD23PDX'
        '/JV26zpnK5eRZXtFTLQgqPTDQ0Ha06Himwi8bZrt5BriW4wyZEMVEkVRxBCeA8HpVVGpTZrtZBhYqjQqy5xgKpzHgzniheN/s67N'
        'tjJMw6pwSVCoS5UVrUOk8kHLO4ay1Y3dtHKgLKTIYgfmnVfOsKYZk5K/JI0NDFmQDPnkBotxKrvcTd5qwJWvOi5V5jwaLsFvcS6X'
        'kQOrZVz3s5Cr7apGlrvgylbj6kW6rKDMe9cGHMtwjrsTs8FXpMlrUOZzkH1kYKcoM2SNyqsCjvPsI4X1oqxYyj12DcVWhqte9arM'
        'yHNMJp/lIFepssKUdZQ3k2mWhRmUPZKRjRmTc4wZ1lBZsjtXGWvdTMjNNrI7B9lHhuutZe8q1q1Vk5Vr2bIKw9V/rXzNWua9ueZZ'
        'YshirvIAabaTC3KRs8T8WQ5HcCeOViyZQ3lruePRqiYpKykytHkcB32O5bKErJhlmco/OpcDKMtMWQT5A5/j0YrOClBOGwcFCWTd'
        '+0FpbjJmQ2DLuWTjgK1c5ni+UWYtq7nFDHcU2slv5xKzhcyhHMxd/qSCJQve++05y9xMyTxbDh6t/P8mN8RlPDFOy3NO8lsNppiT'
        'NJ6oKN4fnMsH4JTenI24rHBr4Px4OuU4nbvcbSu7+Zxi/kZiyAKnTbcctxWUef6g3fJGFvmtb/CGmYz6rGhrDLnMcZ7fUFmygjKX'
        'i9xFGlUUuNQ5gREz/P2/HWejH2XJkLEJJnhFpfI5x+sb/WQdynWx1j3tsl7HpXUbSkxeRS7nHjNdaVRMskxlUuhcliWcIsXWFxNr'
        'dqqHyj1kh9O6UYXZgCmSYo55GuR+UiWyZTFHeTfKXGLCaNBKUl572eFKINx6DSeaVE6pGfAnuQPuX/GuXe9QhguQlrInJ3kHPe3m'
        '6CQ3lohYmhWZThnXljqUB/C0W4rLNGxl2uT6NDleOYxp7tptDleJfWR7PSPmuCw4l2Fxsj6Z5zQZJxz2p0C2ciAuK4q5rRgyTKAD'
        'DmOG05S9JjnRRyvxmN+udCiXxeSKCtojJfq7aZFXx2TjgkdGzO05y3h9CbvReE4UY2K30XnMQ3CiGZc5xVRylg+kytMY81tm2dBN'
        'sjsXuQHzzFUkLwnGrrzBlBFkYdplhTMmo47l7riccrk4KfOO5S9JO0M2RvE1a3KRd8flijQZfqMTO+GMY7nyG1GuqEuRY8WQbSej'
        'NvK7ZB3IQl1azJxikgMOY16n4uUUS1l3Kr+LF/GkNJmLyR5D3uZQfgPlOtaFfzVXWbWXjzu8Kr3bNmacfu0ju7Y7lNWs8ozErKP8'
        'mbOr//Yx6zDpn1Xo6I4Fcghl5q0hIk5l7K/j5SSv3eXoXgicPlvLHVR+lXzhUBazyN2O5E2EnkywZdmQtznKxg6c8lvKHnx+aouz'
        'PJfjlN9Klgw54FBelEX+xKFsXJOeiZhLiW+npYx5VvgtlQ5j9u2UbeVP7jqTa0iNfTa4T+5umAlZg67/rt0dHHbydZzy19nLpTMj'
        'b3QcM05y6ypmQG5HWZh++TmQRUuZTmUcyrDdiE3MOcoNNjJOOITcZM5G3mMzsbOXxSzyQZsJh7U8NAn52H+dvEyzk2UqP3Ygd+H0'
        '2fL2WZR1kGc5kPuzyoK+L2XXm+mTdYcynADZyKoHHh4G2XqLOGv5gb3cgacw+2zWXK3l3yEb+IC8rUycyIROzLPGPPW7lHHypdrn'
        'GSbQl2dMXj/9cmzS70QegHtnxVgvKrEm0KrTmOlU1LpuiHRiZ7dObCM3G/LrdnLAmVyPcoXFYw10yuhIxtVn2TobOck+exnXqOwm'
        '0C67CSPIFRV2st1qrp0M07pUWUqfJDmS4aZclAVbeeMGRzKuEdvJMBBu3GM9lXHZ3TKEstWjOoa8YQbkNY7lMjoVzSbvcSS/uRpP'
        '6K1kDS+YChtmSBZgylg6zbIUk485eFqH3nBiznPywUqTfM6hzDyCkjkb5xxkY5uVnMizmJPMWcs4xAo2NwDYZUPLLq+ynsq4rG8L'
        'eXMycs/U5a7MaZ25Q5JUQ/7b1OX+mPy6RX2OyZ9a3g/hsr7mYTcVjcn8qs2WA6HLZpUf5YrX7eVZU5fJ5OT1U5d/z5Txef3YoURZ'
        'dSzjlQmQTTR9Li/WcajGhMOZrNLJV5w2LknD7lsYPMgwZVTq1n5h2Qht8gwyZsOQJboVE+5kxfN1FdAJYsxcHUwZHchVKBv1GZfe'
        '6V51POwPBJtN8VxcnnrMw3T1GetzBXx4nU9Oo2F/IDfspSZDXwdyYMrPlm6Ky3UCvTnE/HC3ArvowEOKslM5TGXei0/rAAxbdvn9'
        '8EQl3RRAgGfedc6ZXBuTBdyQSoI9Qn55tr6qqurn0f10AwZOoPmp+8vUZXoygTNzhTa4X57fcDr2lsvzQvDQilGr67ZMXfaRTfXG'
        '46/w4bVfT2BP8urjWbP6CVm0vG+NaIy0gs06sbU8UC/S590BfvYa+d0XO3Uv7oYdXM5qBi38pdSBDE8JiDQw9dm5Kc/gwzMNVWfh'
        'lBzlt/c4kH0xWZq3Ie3hfji6oyE8jBDz1LNRjScTNBvqIVjqSB8j1xk7JQgnncjVMXkeYx/X3WS/B4Ou+x+HMuZSLmJcbB0isBkK'
        'LiHbnE64rCfmWDekCvVrxuXy70hxH8rCSesJtMvuxh5cOPloNkO+Tub00fHXgUxPrfD//eg5xqpqDRneT+Utexzk2VePu1bVMeXr'
        '5Np+mg1HbbC2HhdOeHgIP3OKXEzm9tFxwUG/AQsnRfh5eWaNHSKNv9CxrMhR/3wIZLin8zjjGPWTd/x4us8d73E0k8GNo3i+KHPL'
        'cR9pHqUdh3TQwX4FraQdHvSXhSDcG+TLvOPgGRHlj5yc0UOX9CuMHpwXFhKrM750gIYscUU+B+eDw/h0N948G7yb1hpqcH8VaETQ'
        '8o87WnHtIoefwXoX9K4oN3cdQ3Bs+4yO/6Objla2B/AwQQPXg/yKPcnTkX4YIPs0nDNK8p1rjmRccoU9h+DJqqf1K8cTm6uHb456'
        'ROPEUz3D3u9lEvdeNo/illSc+2m39OfsE83vhU8X/nToGdi6TUFYfLLd4R2ScEKxBzeOQjqoSw2rV+/99Zd54Op0yiSvrrTY72VS'
        '3/kCW+Hg3EDvhU2GdAV3eIKJoxFxQ2XGKDZ5eWucxrloEIuburhHTcNsQmqdf08NVNbK/cb2X7jLkDHlx411xAbY67Oc5PANOEA/'
        'XNxH9x5N7gEEk8fVP4VtHxOYxLf2fA+7CzfuD8V2+cMtnFRNa/ga8vCY5Ph9QFgKG0f7PHQ7PdgFzvPrutrTZBq+acjY03NrZWPR'
        's319z/y6t+qn2jCxrW5TiRlbWrhpU8BX62vG/bd2T+a7gf4PZKiZplbReMMAAAAASUVORK5CYII='
        ),
        (
        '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'
        'X/G4mxKqGFd+AAAAAElFTkSuQmCC'
        ),
    ],
    "pulse": [
        (
        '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'
        ),
        (
        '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'
        'GQAAAABJRU5ErkJggg=='
        ),
        (
        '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'
        ),
        (
        'iVBORw0KGgoAAAANSUhEUgAAAFkAAAEsCAMAAACfTe9bAAADAFBMVEWs2ZQeIRxebVKR3GocJBVlplRypFVo214zXCAvVBmv3ZSa'
        'pZk1nSZwoFSr1JNTXk2v05kiLxozTCIkNRh4rVnY5uI3XCCf1n/L3rax38xepzUQZ29EXTMi3TWAsWNm4ztDUjVxh4sa7qaAp2lC'
        'UjNckT5ZkTmCn2mXy3mOo4Ie0EtfYl1XfId41rRn/8rV78SQu3YJbYDG57FifVEAAAB1qVaVy3WEuGVmmEmj14V8slyb0XtKeC9W'
        'hjlzp1N+smBsmE6v5JGe04Bdi0FEaSz8/fxUhjVnmUmNtm9RejeHqWxMei6QxXFHdis5WCRPeTR2q1iGu2crRhhhikhxplBQejZo'
        'ik0jNhRupE6AuF6GumhXhTt8qmJNeTMaJw5VgzpXlTlYijt8s1xekEBWgzpql06dy4GTw3KEuWZdh0E8ZiNHdSx5tFZll0hpmUys'
        '148WOQ1oilBVhDkxZRoGCARzqFVckT56o2Gqxo8UFxBGay5JayzO19M8ZyOx5ZPD8qgQFwhHai+o1416sFtzqFZ7mGURFwpXhzkp'
        'RxUyVhspVBU9ZCWGmHHY+8uBqWmPwnESJQxmlko1dh1ekEFDaCyr2JFdjEHI+7Cr1JSauYUICgRnl0sMVRQSRhFOV01ki0pDayut'
        '2JW86aJCbCnk+9jF6Kyt/aKCqVdchUI+ZSUIFgY5Zx0TFhJVXFGlu49elD6Jt2qFuGib2IJ2iWNDbSk3Yx2Ct12Dl29ZeERUpi+H'
        'qWxqmT6w4JVelUC30qaTyHVdiEKWpYeUxXcZJw57sVonKSceMRBYdUIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAC5ZyAGAAAAyHRSTlMVYRQK'
        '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'
        ),
        (
        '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'
        'A4nCL5fFHUPNAAAAAElFTkSuQmCC'
        ),
        (
        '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'
        ),
    ],
}
# --- WRENCH FRAMES END ---


def _decode_wrench_frames():
    """tk.PhotoImage objects for every embedded frame (needs a Tk root)."""
    return {name: [tk.PhotoImage(data=b64) for b64 in frames]
            for name, frames in WRENCH_FRAMES_B64.items()}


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
        self.minsize(850, 700)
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
        self.stop_btn = tk.Button(
            btns, text=self.t("btn_stop"), command=self._on_stop,
            bg=PANEL, fg=DISABLED, activebackground=STOP_ACTIVE,
            activeforeground=FG, relief="flat", state="disabled",
            font=("Segoe UI", 10, "bold"), padx=16, pady=8, cursor="arrow")
        self.stop_btn.pack(side="left", padx=(10, 0))
        self._control = None            # RunControl of the run in progress
        self._stop_requested = False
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
        header.pack(fill="x", padx=18, pady=(12, 0))
        if self._icon:
            tk.Label(header, image=self._icon, bg=BG).pack(side="left", padx=(0, 10))
        # packed first, so a long title can never push the buttons out of view
        right = tk.Frame(header, bg=BG)
        right.pack(side="right", anchor="n")
        titles = tk.Frame(header, bg=BG)
        titles.pack(side="left")
        self.title_lbl = tk.Label(titles, text=self.t("header_title"), bg=BG, fg=FG,
                                  font=("Segoe UI", 16, "bold"))
        self.title_lbl.pack(anchor="w")
        # own full-width line: "Running step 3/11: <long name> … (45%)" does
        # not fit next to the three buttons
        self.step_label = tk.Label(self, text=self.t("ready"),
                                   bg=BG, fg=ACCENT, font=("Segoe UI", 10))
        self.step_label.pack(anchor="w", padx=18, pady=(2, 6))

        # right side of the header: language picker, with Info button to its right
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
            relief="flat", font=("Segoe UI", 10), padx=10, pady=6, cursor="hand2")
        self.info_btn.pack(side="left", anchor="n", padx=(8, 0), pady=(14, 0))
        self.debloat_btn = tk.Button(
            right, text=self.t("btn_debloat"), command=self.show_debloat_panel,
            bg=PANEL, fg=FG, activebackground="#31343f", activeforeground=ACCENT,
            relief="flat", font=("Segoe UI", 10), padx=10, pady=6, cursor="hand2")
        self.debloat_btn.pack(side="left", anchor="n", padx=(8, 0), pady=(14, 0))
        self.speed_btn = tk.Button(
            right, text=self.t("btn_speed"), command=self.show_speed_panel,
            bg=PANEL, fg=FG, activebackground="#31343f", activeforeground=ACCENT,
            relief="flat", font=("Segoe UI", 10), padx=10, pady=6, cursor="hand2")
        self.speed_btn.pack(side="left", anchor="n", padx=(8, 0), pady=(14, 0))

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
        self._wrench_photos = _decode_wrench_frames()
        self._wrench_image_id = self.wrench_canvas.create_image(
            75, 150, image=self._wrench_photos["sway_steel"][2])
        self.wrench_canvas.bind("<Configure>", self._on_wrench_canvas_configure)
        self._wrench_frame_idx = 0
        self._wrench_job = None
        self._breathe_job = None       # idle sway loop
        self._breathe_step = 0
        self._breathe_set = "sway_steel"
        self._pulse_job = None         # amber->green crossfade on clean finish
        self._start_breathing("sway_steel")   # idle: a muted grey wrench, gently swaying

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
        self.speed_btn.config(text=self.t("btn_speed"))
        self.quit_btn.config(text=self.t("btn_quit"))
        self.stop_btn.config(
            text=self.t("btn_stopping" if self._stop_requested and self.running else "btn_stop"))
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
        win, inner = self._open_toggle_panel("debloat_title", "debloat_intro", [
            ("btn_apply_safe", self._debloat_apply_all_safe),
            ("btn_restore_defaults", self._debloat_restore_all)])
        self._debloat_vars = {}
        self._debloat_status_labels = {}
        for item in BLOAT_TOGGLES:
            applied = _bloat_toggle_applied(item)
            var = tk.BooleanVar(value=applied)
            self._debloat_vars[item["id"]] = var
            _top, status_lbl = self._add_toggle_row(
                inner, item["id"], var,
                lambda it=item, v=var: self._on_debloat_toggle(it, v),
                badge=(self.t("debloat_safe_badge"), GOOD) if item["safe"]
                else (self.t("debloat_optional_badge"), MUTED))
            self._debloat_status_labels[item["id"]] = status_lbl
            self._set_debloat_status_label(item["id"], applied)

    def _open_toggle_panel(self, title_key, intro_key, buttons):
        """Themed window with a title, intro, button row and a scrollable
        area for switches. Returns (window, frame to put the rows in)."""
        win = tk.Toplevel(self)
        win.title(self.t(title_key))
        win.configure(bg=BG)
        win.geometry("700x780")
        win.minsize(560, 480)
        win.transient(self)
        if self._icon:
            try:
                win.iconphoto(True, self._icon)
            except Exception:
                pass

        tk.Label(win, text=self.t(title_key), bg=BG, fg=ACCENT,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=16, pady=(14, 4))
        tk.Label(win, text=self.t(intro_key), bg=BG, fg=MUTED, font=("Segoe UI", 9),
                 wraplength=660, justify="left").pack(anchor="w", padx=16, pady=(0, 10))

        bulk = tk.Frame(win, bg=BG)
        bulk.pack(fill="x", padx=16, pady=(0, 8))
        for i, (key, command) in enumerate(buttons):
            main = i == 0
            tk.Button(bulk, text=self.t(key), command=command,
                      bg=ACCENT if main else PANEL, fg="#1b1d23" if main else FG,
                      activebackground="#ffb840" if main else "#31343f",
                      activeforeground="#1b1d23" if main else ACCENT, relief="flat",
                      font=("Segoe UI", 9, "bold") if main else ("Segoe UI", 9),
                      padx=12, pady=6, cursor="hand2").pack(side="left", padx=(0 if main else 8, 0))

        # packed before the list, so a long intro can never push it out of view
        tk.Button(win, text=self.t("btn_quit"), command=win.destroy,
                  bg=ACCENT, fg="#1b1d23", activebackground="#ffb840",
                  activeforeground="#1b1d23", relief="flat",
                  font=("Segoe UI", 10, "bold"), padx=18, pady=6,
                  cursor="hand2").pack(side="bottom", pady=(0, 14))
        body = tk.Frame(win, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        canvas = tk.Canvas(body, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(body, command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        inner = tk.Frame(canvas, bg=BG)
        inner_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(inner_id, width=e.width))
        win.bind("<Escape>", lambda _e: win.destroy())
        return win, inner

    def _add_toggle_row(self, parent, item_id, var, command, badge=None):
        """One switch with its explanation. Returns (top row, status label)."""
        row = tk.Frame(parent, bg=PANEL, padx=12, pady=10)
        row.pack(fill="x", pady=(0, 8))
        top = tk.Frame(row, bg=PANEL)
        top.pack(fill="x")
        tk.Checkbutton(
            top, text=self.t("name_" + item_id), variable=var, command=command,
            bg=PANEL, fg=FG, selectcolor=FIELD, activebackground=PANEL,
            activeforeground=ACCENT, font=("Segoe UI", 10, "bold"),
            anchor="w", cursor="hand2", highlightthickness=0).pack(side="left")
        if badge:
            tk.Label(top, text=badge[0], bg=PANEL, fg=badge[1],
                     font=("Segoe UI", 8, "bold")).pack(side="right")
        # explicit, unambiguous live state — not just the checkbox itself,
        # since "checked" next to a label describing the risky Windows
        # BEHAVIOUR (not the protection) reads ambiguously at a glance
        status_lbl = tk.Label(top, bg=PANEL, font=("Segoe UI", 8, "bold"))
        status_lbl.pack(side="right", padx=(0, 10))
        tk.Label(row, text=self.t("desc_" + item_id), bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9), wraplength=600,
                 justify="left").pack(anchor="w", pady=(4, 0))
        return top, status_lbl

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

    # ---- Speed up panel (v1.27) --------------------------------------------
    def show_speed_panel(self):
        """Switches for visual effects and background extras. Ticking one
        saves the current values first; unticking puts them back."""
        win, inner = self._open_toggle_panel("speed_title", "speed_intro", [
            ("btn_speed_all", self._speed_apply_all),
            ("btn_speed_undo", self._speed_undo_all),
            ("btn_startup_apps", self._open_startup_apps)])
        self._speed_vars = {}
        self._speed_status_labels = {}
        for item in SPEED_TOGGLES:
            var = tk.BooleanVar()
            self._speed_vars[item["id"]] = var
            _top, self._speed_status_labels[item["id"]] = self._add_toggle_row(
                inner, item["id"], var,
                lambda it=item, v=var: self._speed_change([it], v.get()))
            self._refresh_speed_row(item)

    def _refresh_speed_row(self, item):
        applied = _speed_toggle_applied(item)
        self._speed_vars[item["id"]].set(applied)
        self._speed_status_labels[item["id"]].config(
            text=self.t("speed_status_on" if applied else "speed_status_off"),
            fg=GOOD if applied else MUTED)

    def _speed_change(self, items, enable):
        error = None
        for item in items:
            try:
                _apply_speed_toggle(item, enable)
            except Exception as exc:
                error = exc
            self._refresh_speed_row(item)
        if error is not None:
            messagebox.showwarning(APP_NAME, self.t("debloat_apply_error", err=error))

    def _speed_apply_all(self):
        self._speed_change([i for i in SPEED_TOGGLES if not _speed_toggle_applied(i)], True)

    def _speed_undo_all(self):
        """Only what this app changed; settings that were already fast before
        it ran are left alone."""
        try:
            saved = _load_speed_backup()
        except (OSError, ValueError) as exc:
            messagebox.showwarning(APP_NAME, self.t("debloat_apply_error", err=exc))
            return
        self._speed_change([i for i in SPEED_TOGGLES if i["id"] in saved], False)

    def _open_startup_apps(self):
        try:
            os.startfile("ms-settings:startupapps")
        except OSError as exc:
            messagebox.showwarning(APP_NAME, self.t("debloat_apply_error", err=exc))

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
    def _on_wrench_canvas_configure(self, event):
        self.wrench_canvas.coords(self._wrench_image_id, event.width / 2, event.height / 2)

    def _set_wrench_image(self, set_name, idx):
        photos = self._wrench_photos[set_name]
        self.wrench_canvas.itemconfig(self._wrench_image_id, image=photos[idx % len(photos)])

    def _start_wrench_spin(self):
        self._stop_breathing()
        self._stop_pulse()
        if self._wrench_job is None:
            self._spin_wrench()

    def _spin_wrench(self):
        self._set_wrench_image("spin", self._wrench_frame_idx)
        self._wrench_frame_idx = (self._wrench_frame_idx + 1) % len(self._wrench_photos["spin"])
        self._wrench_job = self.after(90, self._spin_wrench)

    def _stop_wrench_spin(self, color=GOOD):
        if self._wrench_job is not None:
            self.after_cancel(self._wrench_job)
            self._wrench_job = None
        self._wrench_frame_idx = 0
        if color == GOOD:
            # a short gold -> green crossfade to celebrate a clean finish,
            # then settle into the idle sway in green
            self._pulse_wrench(0)
        elif color == MUTED:
            self._set_wrench_image("sway_steel", 2)
            self._start_breathing("sway_steel")
        else:
            self._set_wrench_image("sway_gold", 2)
            self._start_breathing("sway_gold")

    # ---- idle sway (a few degrees to each side while nothing spins) --------
    _SWAY_ORDER = (2, 3, 4, 3, 2, 1, 0, 1)    # centre, right, right, right, centre, left, left, left

    def _start_breathing(self, set_name):
        self._breathe_set = set_name
        if self._breathe_job is None:
            self._breathe_step = 0
            self._breathe_tick()

    def _breathe_tick(self):
        idx = self._SWAY_ORDER[self._breathe_step % len(self._SWAY_ORDER)]
        self._set_wrench_image(self._breathe_set, idx)
        self._breathe_step += 1
        self._breathe_job = self.after(200, self._breathe_tick)

    def _stop_breathing(self):
        if self._breathe_job is not None:
            self.after_cancel(self._breathe_job)
            self._breathe_job = None

    # ---- short gold -> green crossfade on a clean finish --------------------
    def _pulse_wrench(self, i=0):
        frames = self._wrench_photos["pulse"]
        if i >= len(frames):
            self._pulse_job = None
            self._set_wrench_image("sway_green", 2)
            self._start_breathing("sway_green")
            return
        self._set_wrench_image("pulse", i)
        self._pulse_job = self.after(60, lambda: self._pulse_wrench(i + 1))

    def _stop_pulse(self):
        if self._pulse_job is not None:
            self.after_cancel(self._pulse_job)
            self._pulse_job = None

    # ---- Stop button -------------------------------------------------------
    def _set_stop_active(self):
        self.stop_btn.config(text=self.t("btn_stop"), state="normal",
                             bg=STOP_BG, fg=FG, cursor="hand2")

    def _set_stop_idle(self):
        self.stop_btn.config(text=self.t("btn_stop"), state="disabled",
                             bg=PANEL, fg=DISABLED, cursor="arrow")

    def _on_stop(self):
        if not self.running or self._stop_requested or self._control is None:
            return
        if not messagebox.askyesno(APP_NAME, self.t("stop_confirm"), icon=messagebox.WARNING):
            return
        if not self.running or self._stop_requested:     # the run ended while the box was open
            return
        self._stop_requested = True
        self.stop_btn.config(text=self.t("btn_stopping"), state="disabled",
                             bg=PANEL, fg=DISABLED, cursor="arrow")
        self.step_label.config(text=self.t("status_stopping"), fg=ACCENT)
        self._control.request_stop()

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
        self._control = RunControl()
        self._stop_requested = False
        self._set_stop_active()
        self._start_wrench_spin()
        for cb in self.step_checks:
            cb.config(state="disabled")
        self.select_all_btn.config(state="disabled")
        self.deselect_all_btn.config(state="disabled")
        self.defaults_btn.config(state="disabled")
        threading.Thread(target=worker, args=(self.q, selected, self._control),
                         daemon=True).start()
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
                    self._set_stop_idle()
                    self.lang_combo.config(state="readonly")
                    summary = msg[1]
                    needs_reboot = msg[2]
                    stopped = len(msg) > 3 and bool(msg[3])
                    clean = "100% CLEAN" in summary
                    if stopped:
                        # keep the real percentage reached: it was not a full run
                        self.pct_label.config(fg=ACCENT)
                        self.step_label.config(text=self.t("result_stopped"), fg=ACCENT)
                    else:
                        self.total_bar["value"] = 100
                        self.pct_label.config(text="100 %", fg=GOOD)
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

    def _update_hint(self, summary):
        """Plain-language advice in the UI language when Diagnostics found a
        failed Windows update (the summary itself stays English)."""
        m = re.search(r"Windows update FAILED to install on [\d-]+ \(error (0x[0-9a-f]{8})\)", summary)
        if not m:
            return ""
        mb = re.search(r"base files are missing \((\d+) files in (\d+) language", summary)
        if mb:
            return self.t("hint_update_base", files=mb.group(1), langs=mb.group(2))
        ml = re.search(r"needs missing language files: (.+?)\. Add", summary)
        if ml:
            return self.t("hint_update_lang", langs=ml.group(1))
        return self.t("hint_update_failed", code=m.group(1))

    def ask_reboot(self, summary: str, needs_reboot: bool, report):
        clean = "100% CLEAN" in summary
        stopped = "RUN STOPPED BY USER" in summary
        headline = (self.t("result_stopped") if stopped
                    else self.t("result_clean") if clean else self.t("result_issues"))
        headline += self._update_hint(summary)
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
# END OF FILE — system_repair.py v1.27
