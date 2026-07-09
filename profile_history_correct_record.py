import argparse
import os
import re
import time
from datetime import date, datetime

import pandas as pd
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import Select

from db_connection import get_default_connection

TABLE_NAME = "ADPERP.XXADP_AR_CUSTOMER_CREDIT_PROFILE_UPDATE_TAB"
PROFILE_HISTORY_SECTION_XPATH = (
    "/html/body/div[2]/form/div/div[1]/div/div/div/div[3]/div/div[2]/div/div/div/div/div/div/div/div/div/div/div/div/div[1]/div/div/div/div[1]/div[1]/div/div/div[1]/div/div[1]/table/tbody/tr/td[1]/div/div/div/div/div[1]/div/div/div/div/div/div/div/div/div[2]/div/div/div/div/div/div/div/span/div[3]/div[1]/div[2]/div/div[2]/div[4]/div/a"
)
EXACT_CURRENCY_LOV_SELECT_XPATH = (
    "//*[self::select and contains(@id,'cuapplicationsTable2:_ATp:t3:') and contains(@id,':soc1::content')]"
)
EXACT_CONVERSION_LOV_SELECT_XPATH = (
    "//*[self::select and contains(@id,'cuapplicationsTable2:_ATp:t3:') and contains(@id,':soc2::content')]"
)
EXACT_CREDIT_LIMIT_INPUT_XPATH = (
    "//*[self::input and contains(@id,'cuapplicationsTable2:_ATp:t3:') and contains(@id,':it2::content')]"
)


def _find_first_clickable(driver, locators, timeout=8, poll_interval=0.2):
    deadline = time.time() + max(float(timeout), 0.1)
    while time.time() < deadline:
        for by, value in locators:
            try:
                for element in driver.find_elements(by, value):
                    if element.is_displayed() and element.is_enabled():
                        return element
            except Exception:
                continue
        time.sleep(poll_interval)
    return None


def _find_first_present(driver, locators, timeout=8, poll_interval=0.2):
    deadline = time.time() + max(float(timeout), 0.1)
    while time.time() < deadline:
        for by, value in locators:
            try:
                elements = driver.find_elements(by, value)
                if elements:
                    return elements[0]
            except Exception:
                continue
        time.sleep(poll_interval)
    return None



def _click_nearest_clickable(driver, element):
    try:
        clickable = driver.execute_script(
            "return arguments[0].closest('a,button,[role=button],[role=tab],[onclick],tr,td,div,span');",
            element,
        )
    except Exception:
        clickable = None

    if clickable:
        try:
            clickable.click()
        except Exception:
            try:
                driver.execute_script("arguments[0].click();", clickable)
            except Exception:
                return False
        return True

    try:
        element.click()
    except Exception:
        try:
            driver.execute_script("arguments[0].click();", element)
        except Exception:
            return False
    return True



def _parse_effective_date(value):
    if value is None:
        return None

    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()

    text = str(value).strip()
    if not text:
        return None

    for fmt in [
        "%d-%b-%Y",
        "%d-%b-%y",
        "%Y-%m-%d",
        "%b %d, %Y",
        "%B %d, %Y",
        "%d/%m/%Y",
        "%m/%d/%Y",
        "%d-%m-%Y",
        "%Y/%m/%d",
    ]:
        try:
            return datetime.strptime(text, fmt).date()
        except Exception:
            continue

    if " " in text:
        left = text.split(" ", 1)[0].strip()
        for fmt in [
            "%d-%b-%Y",
            "%d-%b-%y",
            "%Y-%m-%d",
            "%d/%m/%Y",
            "%m/%d/%Y",
            "%d-%m-%Y",
            "%Y/%m/%d",
        ]:
            try:
                return datetime.strptime(left, fmt).date()
            except Exception:
                continue

    return None


def _is_inclusive_between(target, start_val, end_val):
    start_dt = _parse_effective_date(start_val)
    end_dt = _parse_effective_date(end_val)
    if not target or not start_dt or not end_dt:
        return False
    return start_dt <= target <= end_dt


def _extract_first_two_dates_from_text(text):
    if not text:
        return None, None

    patterns = [
        r"\b\d{1,2}-[A-Za-z]{3}-\d{2,4}\b",
        r"\b\d{4}-\d{1,2}-\d{1,2}\b",
        r"\b\d{1,2}/\d{1,2}/\d{4}\b",
        r"\b\d{1,2}-\d{1,2}-\d{4}\b",
        r"\b[A-Za-z]{3,9}\s+\d{1,2},\s+\d{4}\b",
    ]

    found = []
    for pattern in patterns:
        for item in re.findall(pattern, text):
            parsed = _parse_effective_date(item)
            if parsed:
                found.append(parsed)
            if len(found) >= 2:
                return found[0], found[1]

    return (found[0], found[1]) if len(found) >= 2 else (None, None)



def _open_profile_history_section(driver):
    try:
        section = driver.find_element(By.XPATH, PROFILE_HISTORY_SECTION_XPATH)
        _click_nearest_clickable(driver, section)
        return True, "Clicked Profile History tab via direct XPath"
    except Exception:
        fallback = [
            (By.XPATH, "//*[self::a or self::button or self::span or self::div][normalize-space()='Profile History']"),
            (By.XPATH, "//*[self::a or self::button or self::span or self::div][contains(normalize-space(.), 'Profile History')]"),
            (By.XPATH, "//*[@role='tab' and contains(normalize-space(.), 'Profile History')]") ,
            (By.XPATH, "//*[@role='button' and contains(normalize-space(.), 'Profile History')]") ,
        ]
        section = _find_first_clickable(driver, fallback, timeout=2, poll_interval=0.1)
        if not section:
            return False, "Profile History tab not found"
        _click_nearest_clickable(driver, section)
        return True, "Clicked Profile History tab"



def _select_profile_history_row_for_effective_date(driver, effective_date):
    target_dt = _parse_effective_date(effective_date)
    if not target_dt:
        return False, f"Invalid EFFECTIVE_DATE: {effective_date}"

    ok, tab_message = _open_profile_history_section(driver)
    if not ok:
        return False, tab_message

    # Fast path: structured table rows in Profile History.
    row_locators = [
        (By.XPATH, "//table[@summary='Profile History']//tbody/tr[@_afrrk]"),
        (
            By.XPATH,
            "//h1[contains(normalize-space(),'Profile History')]/ancestor::*[self::div or self::span][1]"
            "//table//tbody/tr[@_afrrk]",
        ),
    ]
    rows = []
    for by, xp in row_locators:
        try:
            rows = driver.find_elements(by, xp)
        except Exception:
            rows = []
        if rows:
            break

    for idx, row in enumerate(rows):
        try:
            cells = row.find_elements(By.XPATH, ".//td")
            if len(cells) < 3:
                continue
            start_text = cells[1].text.strip() if len(cells) > 1 else ""
            end_text = cells[2].text.strip() if len(cells) > 2 else ""
            if _is_inclusive_between(target_dt, start_text, end_text):
                _click_nearest_clickable(driver, row)
                return True, (
                    f"{tab_message}; Selected Profile History row {idx + 1} for {target_dt} "
                    f"between {start_text} and {end_text}"
                )
        except Exception:
            continue

    # Fallback: card-like profile history entries (limited patterns to keep it fast).
    card_locators = [
        (
            By.XPATH,
            "//*[contains(normalize-space(.),'Effective Start Date') and "
            "contains(normalize-space(.),'Effective End Date') and "
            "not(descendant::*[contains(normalize-space(.),'Effective Start Date') and "
            "contains(normalize-space(.),'Effective End Date')])]",
        ),
        (
            By.XPATH,
            "//*[contains(normalize-space(.),'Start Date') and "
            "contains(normalize-space(.),'End Date') and "
            "not(descendant::*[contains(normalize-space(.),'Start Date') and "
            "contains(normalize-space(.),'End Date')])]",
        ),
    ]

    cards = []
    for by, xp in card_locators:
        try:
            cards = driver.find_elements(by, xp)
        except Exception:
            cards = []
        if cards:
            break

    for idx, card in enumerate(cards[:120]):
        try:
            block_text = (card.text or "").strip()
            start_dt, end_dt = _extract_first_two_dates_from_text(block_text)
            if not start_dt or not end_dt:
                continue
            if not (start_dt <= target_dt <= end_dt):
                continue

            _click_nearest_clickable(driver, card)
            return True, (
                f"{tab_message}; Selected Profile History block {idx + 1} for {target_dt} "
                f"between {start_dt} and {end_dt}"
            )
        except Exception:
            continue

    # Fallback 2: generic grid rows in Fusion with row keys.
    try:
        generic_rows = driver.find_elements(By.XPATH, "//tr[@_afrrk or @role='row']")
    except Exception:
        generic_rows = []

    for idx, row in enumerate(generic_rows[:300]):
        try:
            row_text = (row.text or "").strip()
            if not row_text:
                continue
            start_dt, end_dt = _extract_first_two_dates_from_text(row_text)
            if not start_dt or not end_dt:
                continue
            if not (start_dt <= target_dt <= end_dt):
                continue

            _click_nearest_clickable(driver, row)
            return True, (
                f"{tab_message}; Selected Profile History grid row {idx + 1} for {target_dt} "
                f"between {start_dt} and {end_dt}"
            )
        except Exception:
            continue

    # Fallback 3: explicit date inputs used by ADF (cuinputDate::content) in start/end pairs.
    try:
        date_spans = driver.find_elements(
            By.XPATH,
            "//*[contains(@id,'cuinputDate') and contains(@id,'::content')]",
        )
    except Exception:
        date_spans = []

    for idx in range(0, len(date_spans) - 1, 2):
        try:
            start_text = (date_spans[idx].text or "").strip()
            end_text = (date_spans[idx + 1].text or "").strip()
            if not _is_inclusive_between(target_dt, start_text, end_text):
                continue

            try:
                row = date_spans[idx].find_element(By.XPATH, "ancestor::tr[1]")
            except Exception:
                row = date_spans[idx]
            _click_nearest_clickable(driver, row)
            return True, (
                f"{tab_message}; Selected Profile History date pair {int(idx / 2) + 1} for {target_dt} "
                f"between {start_text} and {end_text}"
            )
        except Exception:
            continue

    return False, f"{tab_message}; No matching Profile History entry for EFFECTIVE_DATE {target_dt}"



def _open_actions_and_click_correct_record(driver):
    actions_locators = [
        (By.XPATH, "//div[@role='menuitem' and @aria-label='Actions']"),
        (By.XPATH, "//a[normalize-space()='Actions']/ancestor::div[contains(@class,'x1jp')][1]"),
        (By.XPATH, "//*[contains(@id,'cuapplicationsTable3:_ATp:ATm')]//*[normalize-space()='Actions']"),
    ]

    actions = _find_first_clickable(driver, actions_locators, timeout=6)
    if not actions:
        return False, "Actions menu not found"

    _click_nearest_clickable(driver, actions)

    correct_record_locators = [
        (By.XPATH, "//tr[@role='menuitem'][.//td[normalize-space()='Correct Record']]") ,
        (By.XPATH, "//*[contains(@id,'cucorrectRecord') and @role='menuitem']"),
        (By.XPATH, "//td[normalize-space()='Correct Record']/ancestor::tr[@role='menuitem'][1]"),
    ]
    correct = _find_first_clickable(driver, correct_record_locators, timeout=6)
    if not correct:
        return False, "Correct Record option not found in Actions menu"

    _click_nearest_clickable(driver, correct)
    time.sleep(1.5)
    return True, "Clicked Actions > Correct Record"


def _wait_for_currency_settings_section(driver, timeout=10):
    locators = [
        (By.XPATH, "//*[contains(normalize-space(.),'Currency Settings') and not(ancestor-or-self::*[@aria-hidden='true'])]"),
        (By.XPATH, "//table[.//th[contains(normalize-space(.),'Currency')] and .//th[contains(normalize-space(.),'Conversion Rate Type')]]"),
    ]
    return _find_first_present(driver, locators, timeout=timeout, poll_interval=0.1)



def _open_credit_limits_and_late_charges_tab(driver):
    tab_locators = [
        (By.XPATH, "//a[normalize-space()='Credit Limits and Late Charges' or contains(normalize-space(.), 'Credit Limits and Late Charges')]"),
        (By.XPATH, "//span[normalize-space()='Credit Limits and Late Charges' or contains(normalize-space(.), 'Credit Limits and Late Charges')]/ancestor::a[1]"),
        (By.XPATH, "//*[normalize-space()='Credit Limits and Late Charges' or contains(normalize-space(.), 'Credit Limits and Late Charges')]") ,
        (By.XPATH, "//*[contains(normalize-space(.), 'Credit Limits and Late Charges')]/ancestor::*[@role='tab'][1]") ,
        (By.XPATH, "//*[contains(normalize-space(.), 'Credit Limits and Late Charges')]/ancestor::*[self::a or self::button or self::div][1]") ,
        (By.XPATH, "//a[normalize-space()='Credit Limits and Late Charges']"),
        (By.XPATH, "//*[contains(@id,'cushowDetailItem6') and contains(@id,'::disAcr')]"),
        (By.XPATH, "//*[contains(@id,'cushowDetailItem') and contains(@id,'::disAcr') and (self::a or self::div or self::span)]"),
    ]

    tab = _find_first_clickable(driver, tab_locators, timeout=12, poll_interval=0.1)
    if not tab:
        return False, "Credit Limits and Late Charges tab not found"

    _click_nearest_clickable(driver, tab)
    time.sleep(1.0)
    return True, "Opened Credit Limits and Late Charges tab"



def _click_currency_settings_create(driver):
    section = _wait_for_currency_settings_section(driver, timeout=10)
    if not section:
        return False, "Currency Settings section not found"

    create_btn = _find_first_clickable(
        driver,
        [
            (By.XPATH, "//*[self::a or self::button][contains(@id,'cuapplicationsTable2:_ATp:create') and not(contains(@id,'::'))]"),
            (By.XPATH, "//*[self::img][contains(@id,'cuapplicationsTable2:_ATp:create::icon')]"),
        ],
        timeout=3,
        poll_interval=0.1,
    )
    if create_btn:
        try:
            driver.execute_script("arguments[0].scrollIntoView({block:'center', inline:'nearest'});", create_btn)
        except Exception:
            pass
        if not _click_nearest_clickable(driver, create_btn):
            return False, "Could not click exact Currency Settings Create"
        time.sleep(0.2)
        return True, "Clicked exact Currency Settings Create"

    create_locators = [
        (By.XPATH, ".//*[self::a or self::button][contains(@id,':create') and not(contains(@id,'::'))]"),
        (By.XPATH, ".//*[self::img][contains(@id,':create::icon')]"),
    ]

    create_btn = None
    for by, value in create_locators:
        try:
            for element in section.find_elements(by, value):
                try:
                    if element.is_displayed() and element.is_enabled():
                        create_btn = element
                        break
                except Exception:
                    continue
        except Exception:
            continue
        if create_btn:
            break

    if not create_btn:
        return False, "Currency Settings Create (+) button not found"

    try:
        driver.execute_script("arguments[0].scrollIntoView({block:'center', inline:'nearest'});", create_btn)
    except Exception:
        pass
    try:
        create_btn.click()
    except Exception:
        return False, "Could not click Currency Settings Create (+)"
    time.sleep(0.2)
    return True, "Clicked Currency Settings Create (+)"


def _click_exact_currency_lov_xpath(driver):
    # Required sequence: after Create(+), click the Currency LOV select control.
    lov_select = _find_first_clickable(
        driver,
        [
            (By.XPATH, EXACT_CURRENCY_LOV_SELECT_XPATH),
            (By.XPATH, "//*[self::select and contains(@id,':soc1::content')]"),
        ],
        timeout=6,
        poll_interval=0.1,
    )
    if not lov_select:
        return False, "Currency LOV select not found after Create"

    try:
        driver.execute_script("arguments[0].scrollIntoView({block:'center', inline:'nearest'});", lov_select)
    except Exception:
        pass

    try:
        lov_select.click()
        time.sleep(0.1)
        return True, "Clicked Currency LOV select"
    except Exception as e:
        return False, f"Could not click Currency LOV select: {e}"


def _select_html_select_value(select_el, raw):
    select = Select(select_el)
    try:
        select.select_by_visible_text(raw)
    except Exception:
        try:
            select.select_by_value(raw)
        except Exception:
            matched = False
            for option in select.options:
                text = str(option.text or "").strip()
                if text.casefold() == raw.casefold() or raw.casefold() in text.casefold():
                    option.click()
                    matched = True
                    break
            if not matched:
                return False, "value selection failed"

    try:
        selected_text = str(select.first_selected_option.text or "").strip()
    except Exception:
        selected_text = ""
    selected_value = str(select_el.get_attribute("value") or "").strip()
    if (
        selected_text.casefold() == raw.casefold()
        or raw.casefold() in selected_text.casefold()
        or selected_value.casefold() == raw.casefold()
    ):
        return True, selected_text or selected_value
    return False, f"selected text={selected_text or 'blank'} value={selected_value or 'blank'}"


def _find_currency_settings_grid(driver):
    locators = [
        (
            By.XPATH,
            "//table[contains(@id,'cuapplicationsTable2:_ATp:t3')]",
        ),
        (
            By.XPATH,
            "//table[.//th[contains(normalize-space(.),'Currency')] and "
            ".//th[contains(normalize-space(.),'Conversion Rate Type')]]",
        ),
        (
            By.XPATH,
            "//*[contains(@id,'cuapplicationsTable2:_ATp')]//table[.//th]",
        ),
    ]
    return _find_first_present(driver, locators, timeout=4, poll_interval=0.1)


def _find_header_index(table, header_text):
    headers = table.find_elements(By.XPATH, ".//th")
    target = header_text.strip().casefold()
    for idx, th in enumerate(headers, start=1):
        label = " ".join((th.text or "").split()).casefold()
        if label == target or target in label:
            return idx
    return None


def _get_grid_cell_and_input(table, header_text, row_index=1):
    try:
        header = table.find_element(
            By.XPATH,
            ".//th[normalize-space()=" + _xpath_literal(header_text) + " or contains(normalize-space(.), " + _xpath_literal(header_text) + ")][1]",
        )
    except Exception:
        header = None

    if not header:
        return None, None

    col_index = len(header.find_elements(By.XPATH, "preceding-sibling::th")) + 1

    row_candidates = []
    for xp in [
        ".//tbody/tr[.//input or .//textarea]",
        ".//tr[.//input or .//textarea]",
    ]:
        try:
            row_candidates = table.find_elements(By.XPATH, xp)
        except Exception:
            row_candidates = []
        if row_candidates:
            break

    for row in row_candidates:
        try:
            try:
                if not row.is_displayed():
                    continue
            except Exception:
                pass
            cells = row.find_elements(By.XPATH, "./td | ./th")
            if len(cells) < col_index:
                continue
            cell = cells[col_index - 1]
            try:
                input_el = cell.find_element(By.XPATH, ".//input[not(@type='hidden')] | .//textarea")
            except Exception:
                input_el = None
            if input_el is not None:
                try:
                    if not input_el.is_enabled():
                        continue
                except Exception:
                    pass
                return cell, input_el
        except Exception:
            continue

    # Last resort: first input after this header in DOM.
    try:
        input_el = header.find_element(By.XPATH, "following::input[not(@type='hidden')][1] | following::textarea[1]")
    except Exception:
        input_el = None
    if not input_el:
        return None, None

    try:
        if not input_el.is_enabled():
            return None, None
    except Exception:
        pass

    try:
        cell = input_el.find_element(By.XPATH, "ancestor::td[1] | ancestor::th[1]")
    except Exception:
        cell = None
    return cell, input_el


def _get_grid_cell_input_by_header(driver, header_text, row_index=1):
    grid = _find_currency_settings_grid(driver)
    if grid:
        cell, input_el = _get_grid_cell_and_input(grid, header_text, row_index=row_index)
        if input_el is not None:
            return cell, input_el

    # Global fallback by exact header text anywhere on page.
    tables = driver.find_elements(By.XPATH, "//table[.//th]")
    for table in tables[:20]:
        try:
            cell, input_el = _get_grid_cell_and_input(table, header_text, row_index=row_index)
            if input_el is not None:
                return cell, input_el
        except Exception:
            continue

    return None, None


def _find_first_editable_currency_settings_row(driver):
    grid = _find_currency_settings_grid(driver)
    if not grid:
        return None

    row_locators = [
        (By.XPATH, ".//tbody/tr"),
        (By.XPATH, ".//tr"),
    ]
    rows = []
    for by, xp in row_locators:
        try:
            rows = grid.find_elements(by, xp)
        except Exception:
            rows = []
        if rows:
            break

    for row in rows:
        try:
            if not row.is_displayed():
                continue
        except Exception:
            pass

        try:
            inputs = row.find_elements(By.XPATH, ".//input[not(@type='hidden')] | .//textarea")
        except Exception:
            inputs = []
        if not inputs:
            continue

        enabled_found = False
        for input_el in inputs:
            try:
                if input_el.is_enabled():
                    enabled_found = True
                    break
            except Exception:
                enabled_found = True
                break
        if enabled_found:
            return row

    return None


def _get_row_cell(row, cell_index):
    try:
        cells = row.find_elements(By.XPATH, "./td | ./th")
    except Exception:
        return None
    if len(cells) < cell_index:
        return None
    return cells[cell_index - 1]


def _get_cell_input(cell):
    try:
        return cell.find_element(By.XPATH, ".//input[not(@type='hidden')] | .//textarea")
    except Exception:
        return None


def _get_cell_value(cell):
    if not cell:
        return ""

    input_el = _get_cell_input(cell)
    if input_el is not None:
        for attr in ("value", "textContent", "aria-valuetext", "aria-label"):
            try:
                value = input_el.get_attribute(attr)
                if value:
                    return str(value).strip()
            except Exception:
                continue

    try:
        text = cell.text or ""
    except Exception:
        text = ""
    return " ".join(text.split()).strip()


def _xpath_literal(value):
    if "'" not in value:
        return f"'{value}'"
    if '"' not in value:
        return f'"{value}"'

    parts = value.split("'")
    concat_parts = []
    for idx, part in enumerate(parts):
        if part:
            concat_parts.append(f"'{part}'")
        if idx < len(parts) - 1:
            concat_parts.append('"\'"')
    return "concat(" + ",".join(concat_parts) + ")"


def _select_lov_field_value_in_cell(driver, cell, input_el, field_name, value):
    if value is None:
        return False, f"{field_name} value is empty"

    raw = str(value).strip()
    if not raw:
        return False, f"{field_name} value is empty"

    # Currency LOV sometimes renders as a direct HTML select in the newly-created row.
    if field_name.strip().casefold() == "currency":
        for _ in range(3):
            try:
                matches = driver.find_elements(By.XPATH, EXACT_CURRENCY_LOV_SELECT_XPATH)
                if not matches:
                    time.sleep(0.1)
                    continue

                select_el = matches[0]
                try:
                    driver.execute_script("arguments[0].scrollIntoView({block:'center', inline:'nearest'});", select_el)
                except Exception:
                    pass

                ok, details = _select_html_select_value(select_el, raw)
                if ok:
                    return True, f"Selected {field_name}={raw}"
                return False, (
                    f"{field_name} LOV value not confirmed: expected {raw}, {details}"
                )
            except Exception as e:
                if "stale element reference" in str(e).lower():
                    time.sleep(0.1)
                    continue
                break

    if not input_el:
        return False, f"{field_name} input not found"

    if not _set_input_value(driver, input_el, raw):
        return False, f"Could not type {field_name}"

    # requested short wait before LOV selection
    time.sleep(0.1)

    # Open LOV explicitly if dropdown button exists in this cell.
    try:
        btn = cell.find_element(
            By.XPATH,
            ".//*[self::a or self::button or self::span][contains(@class,'p_AFIconOnly') or contains(@title,'Search') or contains(@title,'List') or contains(@aria-label,'Search') or contains(@aria-label,'List')]",
        )
        _click_nearest_clickable(driver, btn)
        time.sleep(0.1)
    except Exception:
        pass

    # Try selecting from LOV popup list by exact visible text.
    lit = _xpath_literal(raw)
    lov_locators = [
        (By.XPATH, "//li[normalize-space()=" + lit + "]"),
        (By.XPATH, "//div[@role='option' and normalize-space()=" + lit + "]"),
        (By.XPATH, "//td[normalize-space()=" + lit + "]/ancestor::tr[1]"),
        (By.XPATH, "//span[normalize-space()=" + lit + "]/ancestor::*[self::li or @role='option' or self::tr][1]"),
    ]

    option = _find_first_clickable(driver, lov_locators, timeout=2, poll_interval=0.1)
    if option:
        _click_nearest_clickable(driver, option)
        time.sleep(0.1)
        return True, f"Selected {field_name}={raw}"

    # Fallback for ADF LOV: choose current suggestion.
    try:
        input_el.send_keys(Keys.ARROW_DOWN)
        time.sleep(0.1)
        input_el.send_keys(Keys.ENTER)
        input_el.send_keys(Keys.TAB)
    except Exception:
        pass
    return True, f"Selected {field_name}={raw}"


def _fill_credit_limit_in_cell(driver, input_el, value):
    if value is None:
        return False, "Credit Limit value is empty"

    raw = str(value).strip()
    if not raw:
        return False, "Credit Limit value is empty"

    if not input_el:
        return False, "Credit Limit input not found"

    if not _set_input_value(driver, input_el, raw):
        # fallback to direct element write
        try:
            input_el.send_keys(Keys.CONTROL, "a")
            input_el.send_keys(raw)
        except Exception:
            return False, "Could not set Credit Limit"

    try:
        input_el.send_keys(Keys.TAB)
    except Exception:
        pass
    return True, f"Set Credit Limit={raw}"


def _fill_currency_settings_mapped_fields(driver, credit_currency_code, conversion_rate_type, credit_limit):
    messages = []
    messages.append(f"Searching Currency LOV with CREDIT_CURRENCY_CODE={str(credit_currency_code or '').strip()}")

    # Prefer stable ADF IDs for the first row in Currency Settings.
    try:
        currency_select = _find_first_present(
            driver,
            [(By.XPATH, EXACT_CURRENCY_LOV_SELECT_XPATH)],
            timeout=2,
            poll_interval=0.1,
        )
        conversion_select = _find_first_present(
            driver,
            [(By.XPATH, EXACT_CONVERSION_LOV_SELECT_XPATH)],
            timeout=2,
            poll_interval=0.1,
        )
        credit_input = _find_first_present(
            driver,
            [(By.XPATH, EXACT_CREDIT_LIMIT_INPUT_XPATH)],
            timeout=2,
            poll_interval=0.1,
        )

        if currency_select and conversion_select and credit_input:
            ok1, details1 = _select_html_select_value(currency_select, str(credit_currency_code or "").strip())
            ok2, details2 = _select_html_select_value(conversion_select, str(conversion_rate_type or "").strip())
            ok3, msg3 = _fill_credit_limit_in_cell(driver, credit_input, credit_limit)

            messages.append(f"Selected Currency={str(credit_currency_code or '').strip()}" if ok1 else f"Currency LOV value not confirmed: {details1}")
            messages.append(f"Selected Conversion Rate Type={str(conversion_rate_type or '').strip()}" if ok2 else f"Conversion Rate Type LOV value not confirmed: {details2}")
            messages.append(msg3)

            if ok1 and ok2 and ok3:
                return True, "; ".join(messages)
    except Exception:
        pass

    grid = _find_currency_settings_grid(driver)
    if not grid:
        return False, "Currency Settings grid not found after Create"

    editable_row = _find_first_editable_currency_settings_row(driver)
    if not editable_row:
        return False, "Editable Currency Settings row not found after Create"

    currency_index = _find_header_index(grid, "Currency")
    conversion_rate_index = _find_header_index(grid, "Conversion Rate Type")
    credit_limit_index = _find_header_index(grid, "Credit Limit")
    if not currency_index or not conversion_rate_index or not credit_limit_index:
        return False, "Could not resolve Currency Settings column headers"

    ok1 = False
    msg1 = "Currency input not found"
    for _ in range(2):
        currency_cell = _get_row_cell(editable_row, currency_index)
        currency_input = _get_cell_input(currency_cell) if currency_cell else None
        ok1, msg1 = _select_lov_field_value_in_cell(
            driver,
            currency_cell,
            currency_input,
            "Currency",
            credit_currency_code,
        )
        if ok1:
            break
        time.sleep(0.1)

    if ok1:
        expected_currency = str(credit_currency_code or "").strip().casefold()
        observed_currency = _get_cell_value(currency_cell).casefold()
        if expected_currency and expected_currency not in observed_currency:
            ok1 = False
            msg1 = f"Currency LOV value not confirmed in grid row: expected {credit_currency_code}, found {observed_currency or 'blank'}"
    messages.append(msg1)

    ok2 = False
    msg2 = "Conversion Rate Type input not found"
    for _ in range(2):
        conv_cell = _get_row_cell(editable_row, conversion_rate_index)
        conv_input = _get_cell_input(conv_cell) if conv_cell else None
        ok2, msg2 = _select_lov_field_value_in_cell(
            driver,
            conv_cell,
            conv_input,
            "Conversion Rate Type",
            conversion_rate_type,
        )
        if ok2:
            break
        time.sleep(0.1)
    messages.append(msg2)

    # Ensure not writing into Order Credit Limit by using exact Credit Limit column index.
    ok3 = False
    msg3 = "Credit Limit input not found"
    for _ in range(2):
        credit_cell = _get_row_cell(editable_row, credit_limit_index)
        credit_input = _get_cell_input(credit_cell) if credit_cell else None
        ok3, msg3 = _fill_credit_limit_in_cell(driver, credit_input, credit_limit)
        if ok3:
            break
        time.sleep(0.1)
    messages.append(msg3)

    return ok1 and ok2 and ok3, "; ".join(messages)


def _click_save_and_close(driver):
    locators = [
        (By.XPATH, "//*[self::a or self::button][contains(@id,'saveandclose') and not(contains(@id,'::'))]"),
        (By.XPATH, "//*[self::a or self::button][@title='Save and Close' or @aria-label='Save and Close']"),
        (By.XPATH, "//button[normalize-space()='Save and Close']"),
        (By.XPATH, "//a[normalize-space()='Save and Close']"),
        (By.XPATH, "//span[normalize-space()='Save and Close']/ancestor::*[self::a or self::button][1]"),
    ]
    btn = _find_first_clickable(driver, locators, timeout=12, poll_interval=0.1)
    if not btn:
        return False, "Save and Close button not found"

    try:
        driver.execute_script("arguments[0].scrollIntoView({block:'center', inline:'nearest'});", btn)
    except Exception:
        pass

    if not _click_nearest_clickable(driver, btn):
        return False, "Could not click Save and Close"

    time.sleep(1.0)
    return True, "Clicked Save and Close"



def fetch_pending_rows_with_effective_date(limit=20):
    sql = f"""
    SELECT
        ROWID AS RID,
        ACCOUNT_NUMBER,
        PARTY_SITE_NUMBER,
        BUSINESS_UNIT,
        EFFECTIVE_DATE,
        CREDIT_CURRENCY_CODE,
        CONVERSION_RATE_TYPE,
        CREDIT_LIMIT
    FROM {TABLE_NAME}
    WHERE PROCESS_FLAG = 'N'
      AND ACCOUNT_NUMBER IS NOT NULL
      AND EFFECTIVE_DATE IS NOT NULL
    ORDER BY ROWID
    FETCH FIRST :limit ROWS ONLY
    """

    conn = get_default_connection()
    try:
        df = pd.read_sql(sql, conn, params={"limit": int(limit)})
    finally:
        conn.close()

    rows = []
    for _, row in df.iterrows():
        rows.append(
            {
                "rid": str(row.get("RID") or "").strip(),
                "account_number": str(row.get("ACCOUNT_NUMBER") or "").strip(),
                "party_site_number": str(row.get("PARTY_SITE_NUMBER") or "").strip(),
                "business_unit": str(row.get("BUSINESS_UNIT") or "").strip(),
                "effective_date": row.get("EFFECTIVE_DATE"),
                "credit_currency_code": str(row.get("CREDIT_CURRENCY_CODE") or "").strip(),
                "conversion_rate_type": str(row.get("CONVERSION_RATE_TYPE") or "").strip(),
                "credit_limit": row.get("CREDIT_LIMIT"),
            }
        )
    return rows



def _set_input_value(driver, element, value):
    try:
        element.click()
    except Exception:
        pass
    try:
        element.clear()
    except Exception:
        pass
    try:
        element.send_keys(Keys.CONTROL, "a")
        element.send_keys(value)
        return True
    except Exception:
        try:
            driver.execute_script(
                "arguments[0].focus();arguments[0].value = arguments[1];arguments[0].dispatchEvent(new Event('input', {bubbles:true}));arguments[0].dispatchEvent(new Event('change', {bubbles:true}));",
                element,
                value,
            )
            return True
        except Exception:
            return False



def _search_one_account(driver, account_number):
    account_input_locators = [
        (By.XPATH, "//label[contains(normalize-space(.), 'Account Number')]/following::input[1]"),
        (By.XPATH, "//input[contains(@id,'qryId1:value00::content')]"),
        (By.XPATH, "//input[contains(@name,'qryId1:value00')]"),
        (By.CSS_SELECTOR, "input[id*='qryId1:value00::content']"),
    ]
    search_button_locators = [
        (By.XPATH, "//button[normalize-space()='Search']"),
        (By.XPATH, "//a[normalize-space()='Search']"),
        (By.XPATH, "//span[normalize-space()='Search']/ancestor::a[1]"),
    ]

    account_input = _find_first_clickable(driver, account_input_locators, timeout=8)
    if not account_input:
        return False, "Could not find Account Number input"

    if not _set_input_value(driver, account_input, account_number):
        return False, "Could not set Account Number value"

    search_button = _find_first_clickable(driver, search_button_locators, timeout=5)
    if search_button:
        _click_nearest_clickable(driver, search_button)
    else:
        account_input.send_keys(Keys.ENTER)

    return True, "Search triggered"



def _open_site_number_link(driver, party_site_number, business_unit):
    if not party_site_number:
        return False, "PARTY_SITE_NUMBER is empty"

    target = str(party_site_number).strip().casefold()
    target_name = str(business_unit or "").strip().casefold()

    table = _find_first_clickable(
        driver,
        [
            (By.XPATH, "//table[@summary='Account Sites' or .//th[normalize-space()='Site Number']]") ,
            (By.XPATH, "//table[.//th[normalize-space()='Site Number'] and .//th[normalize-space()='Site Name']]") ,
        ],
        timeout=6,
    )
    if not table:
        link = _find_first_clickable(
            driver,
            [
                (By.XPATH, f"//a[translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')='{target}']"),
            ],
            timeout=5,
        )
        if not link:
            return False, f"Could not find Site Number hyperlink for {party_site_number}"
        _click_nearest_clickable(driver, link)
        return True, f"Opened Site Number {party_site_number}"

    rows = table.find_elements(By.XPATH, ".//tbody/tr[@_afrrk or @class]")
    for row in rows:
        try:
            text = row.text.casefold()
            if target not in text:
                continue
            if target_name and target_name not in text:
                continue
            link = row.find_element(By.XPATH, f".//a[translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')='{target}']")
            _click_nearest_clickable(driver, link)
            return True, f"Opened Site Number {party_site_number}"
        except Exception:
            continue

    return False, f"Could not find matching site row for {party_site_number} / {business_unit}"



def run_profile_history_correct_record_flow(
    driver,
    effective_date,
    credit_currency_code=None,
    conversion_rate_type=None,
    credit_limit=None,
):
    try:
        ok, msg = False, ""
        for _ in range(2):
            try:
                ok, msg = _select_profile_history_row_for_effective_date(driver, effective_date)
                break
            except Exception as e:
                if "stale element reference" in str(e).lower():
                    time.sleep(0.2)
                    continue
                raise
        if not ok:
            return False, msg

        ok, msg2 = _open_actions_and_click_correct_record(driver)
        if not ok:
            return False, msg2

        ok, msg3 = _open_credit_limits_and_late_charges_tab(driver)
        if not ok:
            return False, f"{msg}; {msg2}; {msg3}"

        ok, msg4 = _click_currency_settings_create(driver)
        if not ok:
            return False, f"{msg}; {msg2}; {msg3}; {msg4}"

        ok, msg4b = _click_exact_currency_lov_xpath(driver)
        if not ok:
            return False, f"{msg}; {msg2}; {msg3}; {msg4}; {msg4b}"

        ok5, msg5 = _fill_currency_settings_mapped_fields(
            driver,
            credit_currency_code,
            conversion_rate_type,
            credit_limit,
        )
        if not ok5:
            return False, f"{msg}; {msg2}; {msg3}; {msg4}; {msg4b}; {msg5}"

        ok6, msg6 = _click_save_and_close(driver)
        if not ok6:
            return False, f"{msg}; {msg2}; {msg3}; {msg4}; {msg4b}; {msg5}; {msg6}"

        return True, f"{msg}; {msg2}; {msg3}; {msg4}; {msg4b}; {msg5}; {msg6}"
    except Exception as e:
        return False, f"Profile History flow failed: {e}"



def main():
    parser = argparse.ArgumentParser(
        description="Separate flow: click Profile History tab, then Correct Record and Currency Settings Create"
    )
    parser.add_argument("--user", help="IDCS username")
    parser.add_argument("--pass", dest="p", help="IDCS password")
    parser.add_argument("--limit", type=int, default=1, help="Rows to process from DB")
    parser.add_argument("--chromedriver-path", help="Optional chromedriver path")
    parser.add_argument("--manage-url", help="Manage Customer URL")
    parser.add_argument("--account", help="Optional account number override")
    parser.add_argument("--site-number", help="Optional site number override")
    parser.add_argument("--site-name", help="Optional site name/business unit override")
    parser.add_argument("--effective-date", help="Optional effective date override")
    args = parser.parse_args()

    user = args.user or os.environ.get("IDCS_USER")
    pwd = args.p or os.environ.get("IDCS_PASS")
    if not user or not pwd:
        raise SystemExit("Set IDCS_USER and IDCS_PASS in environment or pass --user/--pass")

    from autologin_idcs import login_and_return_driver

    manage_url = (
        args.manage_url
        or os.environ.get("MANAGE_CUSTOMER_URL")
        or "https://fa-ewzx-dev3-saasfaprod1.fa.ocs.oraclecloud.com/fscmUI/faces/deeplink?objType=AR_CUSTOMER&action=MANAGE"
    )

    if args.account and args.site_number:
        rows = [
            {
                "rid": "",
                "account_number": args.account.strip(),
                "party_site_number": args.site_number.strip(),
                "business_unit": (args.site_name or "").strip(),
                "effective_date": args.effective_date,
                "credit_currency_code": "",
                "conversion_rate_type": "",
                "credit_limit": None,
            }
        ]
    else:
        rows = fetch_pending_rows_with_effective_date(limit=args.limit)

    if not rows:
        print("No rows found with EFFECTIVE_DATE to process.")
        return

    driver = login_and_return_driver(
        user,
        pwd,
        close_on_complete=os.environ.get("IDCS_CLOSE_ON_COMPLETE", "0"),
        chromedriver_path=args.chromedriver_path,
        manage_url=manage_url,
    )

    try:
        for idx, row in enumerate(rows, start=1):
            account = row.get("account_number", "")
            site_number = row.get("party_site_number", "")
            site_name = row.get("business_unit", "")
            effective_date = row.get("effective_date")
            credit_currency_code = row.get("credit_currency_code")
            conversion_rate_type = row.get("conversion_rate_type")
            credit_limit = row.get("credit_limit")

            print(f"[{idx}/{len(rows)}] Processing account={account}, site={site_number}, effective_date={effective_date}")

            ok, msg = _search_one_account(driver, account)
            if not ok:
                print("  Search failed:", msg)
                continue

            ok, msg = _open_site_number_link(driver, site_number, site_name)
            if not ok:
                print("  Site open failed:", msg)
                continue

            ok, msg = run_profile_history_correct_record_flow(
                driver,
                effective_date,
                credit_currency_code=credit_currency_code,
                conversion_rate_type=conversion_rate_type,
                credit_limit=credit_limit,
            )
            print("  Result:", msg)

            shot = os.path.join(os.getcwd(), f"profile_history_result_{idx}_{int(time.time())}.png")
            try:
                driver.save_screenshot(shot)
                print("  Screenshot:", shot)
            except Exception:
                pass

    finally:
        if str(os.environ.get("IDCS_CLOSE_ON_COMPLETE", "0")) == "1":
            try:
                driver.quit()
            except Exception:
                pass


if __name__ == "__main__":
    main()
