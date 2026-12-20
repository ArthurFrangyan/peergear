"""Trilingual (English default, Russian, Armenian) UI catalog & .desktop renderer for peergear."""

import os
from typing import Dict, Optional

DEFAULT_LANG = "en"
SUPPORTED_LANGS = ("en", "ru", "hy")
LANG_BUTTON_LABELS = {
    "en": "English",
    "ru": "Русский",
    "hy": "Հայերեն",
}


def normalize_lang(code):
    # type: (Optional[str]) -> str
    c = (code or "").strip().lower()
    if c.startswith("ru"):
        return "ru"
    if c.startswith(("hy", "am", "arm")):
        return "hy"
    return "en"


def _lang_pref_path():
    # type: () -> str
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = xdg if xdg else os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "peergear", "ui-lang")


def load_saved_lang():
    # type: () -> str
    p = _lang_pref_path()
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="utf-8") as fh:
                return normalize_lang(fh.read().strip())
        except OSError:
            pass
    return DEFAULT_LANG


def save_lang(code):
    # type: (str) -> str
    lang = normalize_lang(code)
    p = _lang_pref_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(lang + "\n")
    except OSError:
        pass
    return lang


STRINGS = {
    "en": {
        "app_title": "PeerGear",
        "app_subtitle": "Unified Linux Tool Suite Installer (Offline USB & HTTPS APT)",
        "source_embedded": "1-File Offline Mode — {count} `.deb` package(s) embedded inside this file (zero internet required).",
        "source_offline": "Offline USB Mode — Installing straight from local `.deb` files in {path} (zero internet required).",
        "source_online": "Online Mode — Installs via HTTPS APT repository ({url}) in Layer 0 -> 1 -> 2 order.",
        "presets_heading": "Quick Presets (still customizable below)",
        "preset_default": "Recommended",
        "preset_armath": "Armath Lab",
        "preset_client_pi": "Student Pi",
        "preset_host_pc": "Host PC",
        "preset_all": "All Tools",
        "selection_standard": "Selection: {preset} (standard)",
        "selection_baked_custom": "Based on {preset} (changed: {diff})",
        "selection_temp_custom": "{preset} (changed for this install: {diff})",
        "btn_reset_original": "Reset to Original {preset} Defaults",
        "btn_save_custom": "Save as Custom 1-File Installer...",
        "save_custom_title": "Save Current Selection as Custom 1-File Installer",
        "save_custom_ok": "Saved custom 1-file installer ({count} embedded .deb) to: {path}",
        "save_custom_err": "Could not save custom installer: {err}",
        "layer_0": "Layer 0 — System Repair (Recommended Foundation)",
        "layer_1": "Layer 1 — Local Network (Wi-Fi & Ethernet)",
        "layer_2": "Layer 2 — Optional Tools",
        "status_installed": "[Installed]",
        "status_not_installed": "[Not installed]",
        "warn_layer0_unchecked": "Note: You unchecked {tools}. On older Ubuntu 18.04 / Raspberry Pi OS systems, skipping clock sync or APT mirror repair can break HTTPS or package installs.",
        "btn_install_selected": "Install Selected Tools ({count})",
        "btn_check_again": "Check Again",
        "btn_something_wrong": "Something didn't work?",
        "more_options": "More Options",
        "more_options_open": "Hide More Options",
        "more_options_closed": "Show More Options",
        "btn_preview_plan": "Preview Plan (Dry-Run)",
        "btn_add_repo": "Add HTTPS APT Repo",
        "btn_remove_selected": "Uninstall Selected",
        "btn_install_cli": "Install CLI (v{ver})",
        "btn_uninstall_cli": "Uninstall CLI",
        "details_title": "Install Plan & Output Log",
        "ready_hint": "Pick a preset or check/uncheck tools above, then click Install.",
        "working": "Working...",
        "done_ok": "Done.",
        "done_err": "Finished with an error. Open 'Something didn't work?' for recovery steps.",
        "auth_cancelled": "Administrator prompt was cancelled.",
        "no_selection": "Select at least one tool first.",
        "confirm_remove_title": "Uninstall selected tools?",
        "confirm_remove_msg": "This will remove the checked packages: {tools}.",
        "btn_yes": "Yes, Continue",
        "btn_cancel": "Cancel",
        "help_dlg_title": "Something didn't work? — Recovery & Safe Diagnostic Report",
        "help_dlg_intro": "Review the checks below or save/copy this report. All GPG/SSH private keys, passwords, passphrases, cookies, and tokens are automatically stripped.",
        "btn_save_report": "Save Sanitized Report",
        "btn_copy_report": "Copy Report",
        "btn_close": "Close",
        "report_saved": "Saved safely (0600) to: {path}",
        "report_copied": "Copied sanitized report to clipboard.",
    },
    "ru": {
        "app_title": "PeerGear",
        "app_subtitle": "Единый установщик инструментов Linux (USB офлайн и HTTPS APT)",
        "source_embedded": "Автономный режим (1 файл) — внутри встроено {count} `.deb`-пакетов (интернет не нужен).",
        "source_offline": "Офлайн-режим USB — установка напрямую из `.deb`-файлов в {path} (интернет не нужен).",
        "source_online": "Онлайн-режим — установка через HTTPS APT-репозиторий ({url}) в порядке Слой 0 -> 1 -> 2.",
        "presets_heading": "Быстрые профили (можно изменить галочки ниже)",
        "preset_default": "Рекомендуемый",
        "preset_armath": "Лаборатория Armath",
        "preset_client_pi": "Ученик (Pi)",
        "preset_host_pc": "Главный ПК",
        "preset_all": "Все инструменты",
        "selection_standard": "Выбор: {preset} (стандартный)",
        "selection_baked_custom": "На основе «{preset}» (изменено: {diff})",
        "selection_temp_custom": "«{preset}» (изменено для этой установки: {diff})",
        "btn_reset_original": "Сбросить к стандартному «{preset}»",
        "btn_save_custom": "Сохранить как 1-файловый установщик...",
        "save_custom_title": "Сохранить выбор как свой 1-файловый установщик",
        "save_custom_ok": "Сохранён 1-файловый установщик (встроено .deb: {count}): {path}",
        "save_custom_err": "Не удалось сохранить установщик: {err}",
        "layer_0": "Слой 0 — Восстановление системы (рекомендуемая база)",
        "layer_1": "Слой 1 — Локальная сеть (Wi-Fi и Ethernet)",
        "layer_2": "Слой 2 — Дополнительные инструменты",
        "status_installed": "[Установлено]",
        "status_not_installed": "[Не установлено]",
        "warn_layer0_unchecked": "Внимание: снята галочка с {tools}. На Ubuntu 18.04 / Raspberry Pi OS пропуск синхронизации времени или ремонта APT может сломать HTTPS и установку пакетов.",
        "btn_install_selected": "Установить выбранные ({count})",
        "btn_check_again": "Проверить снова",
        "btn_something_wrong": "Что-то не сработало?",
        "more_options": "Дополнительно",
        "more_options_open": "Скрыть доп. действия",
        "more_options_closed": "Показать доп. действия",
        "btn_preview_plan": "Предпросмотр плана",
        "btn_add_repo": "Добавить HTTPS APT-репозиторий",
        "btn_remove_selected": "Удалить выбранные",
        "btn_install_cli": "Установить CLI (v{ver})",
        "btn_uninstall_cli": "Удалить CLI",
        "details_title": "План установки и журнал",
        "ready_hint": "Выберите профиль или отметьте нужные инструменты, затем нажмите «Установить».",
        "working": "Выполняется...",
        "done_ok": "Готово.",
        "done_err": "Завершено с ошибкой. Откройте «Что-то не сработало?» для диагностики.",
        "auth_cancelled": "Запрос пароля администратора отменён.",
        "no_selection": "Сначала выберите хотя бы один инструмент.",
        "confirm_remove_title": "Удалить выбранные инструменты?",
        "confirm_remove_msg": "Будут удалены отмеченные пакеты: {tools}.",
        "btn_yes": "Да, продолжить",
        "btn_cancel": "Отмена",
        "help_dlg_title": "Что-то не сработало? — Восстановление и безопасный отчёт",
        "help_dlg_intro": "Посмотрите проверки ниже или сохраните/скопируйте отчёт. Все приватные ключи, пароли, cookie и токены автоматически удалены.",
        "btn_save_report": "Сохранить безопасный отчёт",
        "btn_copy_report": "Копировать отчёт",
        "btn_close": "Закрыть",
        "report_saved": "Безопасно сохранено (0600): {path}",
        "report_copied": "Безопасный отчёт скопирован в буфер обмена.",
    },
    "hy": {
        "app_title": "PeerGear",
        "app_subtitle": "Linux գործիքների միասնական տեղադրիչ (Անցանց USB և HTTPS APT)",
        "source_embedded": "1-ֆայլ անցանց ռեժիմ — այս ֆայլում ներդրված է {count} `.deb` փաթեթ (ինտերնետ պետք չէ)։",
        "source_offline": "Անցանց USB ռեժիմ — տեղադրում ուղղակիորեն {path} պանակի `.deb` ֆայլերից (ինտերնետ պետք չէ)։",
        "source_online": "Առցանց ռեժիմ — տեղադրում HTTPS APT պահոցից ({url})՝ Շերտ 0 -> 1 -> 2 հերթականությամբ։",
        "presets_heading": "Արագ նախադրյալներ (կարող եք փոխել նշումները ստորև)",
        "preset_default": "Առաջարկվող",
        "preset_armath": "Արմաթ լաբորատորիա",
        "preset_client_pi": "Աշակերտի Pi",
        "preset_host_pc": "Գլխավոր ՀԿ",
        "preset_all": "Բոլոր գործիքները",
        "selection_standard": "Ընտրություն՝ {preset} (ստանդարտ)",
        "selection_baked_custom": "Հիմնված «{preset}»-ի վրա (փոխված՝ {diff})",
        "selection_temp_custom": "«{preset}» (փոխված միայն այս տեղադրման համար՝ {diff})",
        "btn_reset_original": "Վերադառնալ սկզբնական «{preset}»-ին",
        "btn_save_custom": "Պահպանել որպես 1-ֆայլ տեղադրիչ...",
        "save_custom_title": "Պահպանել ընտրությունը որպես 1-ֆայլ տեղադրիչ",
        "save_custom_ok": "Պահպանվեց 1-ֆայլ տեղադրիչ ({count} ներդրված .deb)՝ {path}",
        "save_custom_err": "Չհաջողվեց պահպանել տեղադրիչը՝ {err}",
        "layer_0": "Շերտ 0 — Համակարգի վերականգնում (առաջարկվող հիմք)",
        "layer_1": "Շերտ 1 — Լոկալ ցանց (Wi-Fi և Ethernet)",
        "layer_2": "Շերտ 2 — Լրացուցիչ գործիքներ",
        "status_installed": "[Տեղադրված է]",
        "status_not_installed": "[Տեղադրված չէ]",
        "warn_layer0_unchecked": "Զգուշացում․ հանել եք {tools} նշումը։ Հին Ubuntu 18.04 / Raspberry Pi OS համակարգերում ժամի կամ APT-ի վերականգնումը բաց թողնելը կարող է խափանել տեղադրումը։",
        "btn_install_selected": "Տեղադրել ընտրվածները ({count})",
        "btn_check_again": "Ստուգել նորից",
        "btn_something_wrong": "Ինչ-որ բան չաշխատե՞ց",
        "more_options": "Լրացուցիչ գործողություններ",
        "more_options_open": "Թաքցնել լրացուցիչը",
        "more_options_closed": "Ցույց տալ լրացուցիչը",
        "btn_preview_plan": "Դիտել պլանը (Dry-Run)",
        "btn_add_repo": "Ավելացնել HTTPS APT պահոց",
        "btn_remove_selected": "Հեռացնել ընտրվածները",
        "btn_install_cli": "Տեղադրել CLI (v{ver})",
        "btn_uninstall_cli": "Հեռացնել CLI-ն",
        "details_title": "Տեղադրման պլան և գրանցամատյան",
        "ready_hint": "Ընտրեք նախադրյալ կամ նշեք անհրաժեշտ գործիքները, ապա սեղմեք «Տեղադրել»։",
        "working": "Կատարվում է...",
        "done_ok": "Կատարված է։",
        "done_err": "Ավարտվեց սխալով։ Բացեք «Ինչ-որ բան չաշխատե՞ց»՝ լուծման քայլերի համար։",
        "auth_cancelled": "Ադմինիստրատորի հարցումը չեղարկվեց։",
        "no_selection": "Նախ ընտրեք առնվազն մեկ գործիք։",
        "confirm_remove_title": "Հեռացնե՞լ ընտրված գործիքները",
        "confirm_remove_msg": "Կհեռացվեն նշված փաթեթները՝ {tools}։",
        "btn_yes": "Այո, շարունակել",
        "btn_cancel": "Չեղարկել",
        "help_dlg_title": "Ինչ-որ բան չաշխատե՞ց — Վերականգնում և անվտանգ զեկույց",
        "help_dlg_intro": "Դիտեք ստուգումները ստորև կամ պահպանեք/պատճենեք զեկույցը։ Բոլոր գաղտնի բանալիները, գաղտնաբառերը և թոքենները ավտոմատ հեռացված են։",
        "btn_save_report": "Պահպանել անվտանգ զեկույցը",
        "btn_copy_report": "Պատճենել զեկույցը",
        "btn_close": "Փակել",
        "report_saved": "Անվտանգ պահպանվեց (0600)՝ {path}",
        "report_copied": "Անվտանգ զեկույցը պատճենվեց։",
    },
}  # type: Dict[str, Dict[str, str]]


def tr(lang, key, **kwargs):
    # type: (str, str, **object) -> str
    L = normalize_lang(lang)
    tmpl = STRINGS.get(L, STRINGS["en"]).get(key, STRINGS["en"].get(key, key))
    if kwargs:
        try:
            return tmpl.format(**kwargs)
        except Exception:
            return tmpl
    return tmpl


def render_menu_desktop_entry(version, exec_path="/usr/bin/peergear"):
    # type: (str, str) -> str
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        "Name=PeerGear (v{})".format(version),
        "Name[ru]=PeerGear — Установщик набора Linux (v{})".format(version),
        "Name[hy]=PeerGear — Linux գործիքների տեղադրիչ (v{})".format(version),
        "GenericName=Unified Linux Suite Installer",
        "GenericName[ru]=Установщик набора инструментов Linux",
        "GenericName[hy]=Linux գործիքների միասնական տեղադրիչ",
        "Comment=Install and manage PeerGrid, RouterMate, ShareWiFi, Remote Browser, APT Repo Guard, and HTTPS Time Sync",
        "Comment[ru]=Установка и управление PeerGrid, RouterMate, ShareWiFi, Remote Browser, APT Repo Guard и HTTPS Time Sync",
        "Comment[hy]=Տեղադրել և կառավարել PeerGrid, RouterMate, ShareWiFi, Remote Browser, APT Repo Guard և HTTPS Time Sync",
        "Icon=system-software-install",
        "Terminal=false",
        "Categories=System;Settings;PackageManager;",
        "StartupNotify=true",
        "Exec={} gui".format(exec_path),
    ]
    return "\n".join(lines) + "\n"
