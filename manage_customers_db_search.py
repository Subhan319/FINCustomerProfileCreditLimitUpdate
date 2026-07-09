import argparse
import os
import time
from datetime import datetime

import pandas as pd
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from db_connection import get_default_connection


DEFAULT_MANAGE_CUSTOMER_URL = (
    "https://fa-ewzx-dev3-saasfaprod1.fa.ocs.oraclecloud.com/fscmUI/faces/deeplink?objType=AR_CUSTOMER&action=MANAGE"
)
TABLE_NAME = "ADPERP.XXADP_AR_CUSTOMER_CREDIT_PROFILE_UPDATE_TAB"


def fetch_pending_rows(limit=50):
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
        account_number = str(row["ACCOUNT_NUMBER"]).strip()
        if not account_number:
            continue
        party_site_number = str(row.get("PARTY_SITE_NUMBER") or "").strip()
        business_unit = str(row.get("BUSINESS_UNIT") or "").strip()
        rows.append(
            {
                "rid": str(row["RID"]),
                "account_number": account_number,
                "party_site_number": party_site_number,
                "business_unit": business_unit,
                "effective_date": row.get("EFFECTIVE_DATE"),
                "credit_currency_code": str(row.get("CREDIT_CURRENCY_CODE") or "").strip(),
                "conversion_rate_type": str(row.get("CONVERSION_RATE_TYPE") or "").strip(),
                "credit_limit": row.get("CREDIT_LIMIT"),
            }
        )
    return rows


def fetch_pending_account_numbers(limit=50):
    """Backward-compatible wrapper returning only account numbers."""
    rows = fetch_pending_rows(limit=limit)
    return [row["account_number"] for row in rows]


def mark_rows_success_by_rowid(rowids):
    if not rowids:
        return 0

    conn = get_default_connection()
    cursor = conn.cursor()
    updated = 0
    try:
        for rid in rowids:
            cursor.execute(
                f"""
                UPDATE {TABLE_NAME}
                SET PROCESS_FLAG = 'Y'
                WHERE ROWID = :rid
                """,
                {"rid": rid},
            )
            updated += int(cursor.rowcount or 0)
        conn.commit()
    finally:
        cursor.close()
        conn.close()
    return updated


def _find_first_clickable(driver, locators, timeout=8, poll_interval=0.2):
    """Find first clickable element across multiple locators with one overall timeout."""
    deadline = time.time() + max(float(timeout), 0.1)
    while time.time() < deadline:
        for by, value in locators:
            try:
                elements = driver.find_elements(by, value)
                for element in elements:
                    if element.is_displayed() and element.is_enabled():
                        return element
            except Exception:
                continue
        time.sleep(poll_interval)
    return None


def _find_first_present(driver, locators, timeout=8, poll_interval=0.2):
    """Find first present element across multiple locators with one overall timeout."""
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
                "arguments[0].focus();"
                "arguments[0].value = arguments[1];"
                "arguments[0].dispatchEvent(new Event('input', {bubbles:true}));"
                "arguments[0].dispatchEvent(new Event('change', {bubbles:true}));",
                element,
                value,
            )
            return True
        except Exception:
            return False


def _search_one_account(driver, wait, account_number):
    account_input_locators = [
        (By.XPATH, "//label[contains(normalize-space(.), 'Account Number')]/following::input[1]"),
        (By.XPATH, "//input[contains(@id,'qryId1:value00::content')]"),
        (By.XPATH, "//input[contains(@name,'qryId1:value00')]"),
        (By.XPATH, "//input[contains(@aria-label,'Account Number')]"),
        (By.CSS_SELECTOR, "input[id*='qryId1:value00::content']"),
        (By.CSS_SELECTOR, "input[name*='qryId1:value00']"),
    ]
    search_button_locators = [
        (By.XPATH, "//button[normalize-space()='Search']"),
        (By.XPATH, "//a[normalize-space()='Search']"),
        (By.XPATH, "//span[normalize-space()='Search']/ancestor::a[1]"),
        (By.XPATH, "//input[@type='submit' and @value='Search']"),
        (By.XPATH, "//*[contains(@id,'qryId1::search')]"),
    ]

    account_input = _find_first_present(driver, account_input_locators, timeout=10)
    if not account_input:
        return False, "Could not find Account Number input"

    if not _set_input_value(driver, account_input, account_number):
        return False, "Could not set Account Number value"

    search_button = _find_first_clickable(driver, search_button_locators, timeout=6)
    if search_button:
        try:
            search_button.click()
        except Exception:
            driver.execute_script("arguments[0].click();", search_button)
    else:
        try:
            account_input.send_keys(Keys.ENTER)
        except Exception:
            return False, "Could not trigger Search action"

    # Allow taskflow refresh after Search.
    time.sleep(1)
    return True, "Search triggered"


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


def _fill_site_filters_if_present(driver, wait, party_site_number, business_unit):
    if not party_site_number and not business_unit:
        return False

    used_filter = False
    site_number_input_locators = [
        (By.XPATH, "//label[contains(normalize-space(.), 'Site Number')]/following::input[1]"),
        (By.XPATH, "//input[contains(@id,'SiteNumber') or contains(@name,'SiteNumber')]"),
    ]
    site_name_input_locators = [
        (By.XPATH, "//label[contains(normalize-space(.), 'Site Name')]/following::input[1]"),
        (By.XPATH, "//input[contains(@id,'SiteName') or contains(@name,'SiteName')]"),
    ]

    if party_site_number:
        site_num_input = _find_first_present(driver, site_number_input_locators, timeout=3)
        if site_num_input and _set_input_value(driver, site_num_input, party_site_number):
            used_filter = True

    if business_unit:
        site_name_input = _find_first_present(driver, site_name_input_locators, timeout=3)
        if site_name_input and _set_input_value(driver, site_name_input, business_unit):
            used_filter = True

    if used_filter:
        search_button_locators = [
            (By.XPATH, "//button[normalize-space()='Search']"),
            (By.XPATH, "//a[normalize-space()='Search']"),
            (By.XPATH, "//span[normalize-space()='Search']/ancestor::a[1]"),
        ]
        search_button = _find_first_clickable(driver, search_button_locators, timeout=3)
        if search_button:
            try:
                search_button.click()
            except Exception:
                driver.execute_script("arguments[0].click();", search_button)
            time.sleep(1)

    return used_filter


def _open_site_number_link(driver, wait, party_site_number, business_unit):
    if not party_site_number:
        return False, "PARTY_SITE_NUMBER is empty"

    party_lit = _xpath_literal(party_site_number)
    party_ci_lit = _xpath_literal(party_site_number.casefold())

    # Prefer the Sites results table when headers are available, then fall back.
    site_table_xpath = (
        "//table[.//th[normalize-space()='Site Number'] and .//th[normalize-space()='Site Name']]"
    )

    row_with_bu_xpath = None
    row_with_bu_ci_xpath = None
    table_row_with_bu_xpath = None
    table_row_with_bu_ci_xpath = None
    if business_unit:
        bu_lit = _xpath_literal(business_unit)
        bu_ci_lit = _xpath_literal(business_unit.casefold())
        table_row_with_bu_xpath = (
            site_table_xpath
            + "//tr[.//*[normalize-space()="
            + bu_lit
            + "] and .//a[normalize-space()="
            + party_lit
            + "]]//a[normalize-space()="
            + party_lit
            + "]"
        )
        table_row_with_bu_ci_xpath = (
            site_table_xpath
            + "//tr[.//*[translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')="
            + bu_ci_lit
            + "] and .//a[translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')="
            + party_ci_lit
            + "]]//a[translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')="
            + party_ci_lit
            + "]"
        )
        row_with_bu_xpath = (
            "//tr[.//*[normalize-space()="
            + bu_lit
            + "] and .//a[normalize-space()="
            + party_lit
            + "]]//a[normalize-space()="
            + party_lit
            + "]"
        )
        row_with_bu_ci_xpath = (
            "//tr[.//*[translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')="
            + bu_ci_lit
            + "] and .//a[translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')="
            + party_ci_lit
            + "]]//a[translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')="
            + party_ci_lit
            + "]"
        )

    candidate_locators = []
    if table_row_with_bu_xpath:
        candidate_locators.append((By.XPATH, table_row_with_bu_xpath))
    if table_row_with_bu_ci_xpath:
        candidate_locators.append((By.XPATH, table_row_with_bu_ci_xpath))
    if row_with_bu_xpath:
        candidate_locators.append((By.XPATH, row_with_bu_xpath))
    if row_with_bu_ci_xpath:
        candidate_locators.append((By.XPATH, row_with_bu_ci_xpath))
    candidate_locators.extend(
        [
            (By.XPATH, site_table_xpath + "//a[normalize-space()=" + party_lit + "]"),
            (
                By.XPATH,
                site_table_xpath
                + "//a[translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')="
                + party_ci_lit
                + "]",
            ),
            (By.XPATH, "//a[normalize-space()=" + party_lit + "]"),
            (
                By.XPATH,
                "//a[translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')="
                + party_ci_lit
                + "]",
            ),
            (By.XPATH, "//span[normalize-space()=" + party_lit + "]/ancestor::a[1]"),
        ]
    )

    link = _find_first_clickable(driver, candidate_locators, timeout=4)
    if not link:
        return False, f"Could not find Site Number hyperlink for {party_site_number}"

    try:
        link.click()
    except Exception:
        driver.execute_script("arguments[0].click();", link)

    time.sleep(1)
    if business_unit:
        return True, f"Opened Site Number {party_site_number} for Site Name {business_unit}"
    return True, f"Opened Site Number {party_site_number}"


def run_post_login_search(
    driver,
    account_rows,
    manage_url=None,
    screenshot_dir=None,
    mark_success=False,
    navigate_to_manage=True,
    run_profile_history=False,
):
    if not account_rows:
        print("No account numbers to process.")
        return []

    normalized_rows = []
    for item in account_rows:
        if isinstance(item, dict):
            account = str(item.get("account_number", "")).strip()
            rid = str(item.get("rid", "")).strip()
            party_site_number = str(item.get("party_site_number", "")).strip()
            business_unit = str(item.get("business_unit", "")).strip()
            effective_date = item.get("effective_date")
            credit_currency_code = str(item.get("credit_currency_code", "")).strip()
            conversion_rate_type = str(item.get("conversion_rate_type", "")).strip()
            credit_limit = item.get("credit_limit")
        else:
            account = str(item).strip()
            rid = ""
            party_site_number = ""
            business_unit = ""
            effective_date = None
            credit_currency_code = ""
            conversion_rate_type = ""
            credit_limit = None
        if account:
            normalized_rows.append(
                {
                    "rid": rid,
                    "account_number": account,
                    "party_site_number": party_site_number,
                    "business_unit": business_unit,
                    "effective_date": effective_date,
                    "credit_currency_code": credit_currency_code,
                    "conversion_rate_type": conversion_rate_type,
                    "credit_limit": credit_limit,
                }
            )

    if not normalized_rows:
        print("No valid account numbers to process.")
        return []

    manage_url = manage_url or os.environ.get("MANAGE_CUSTOMER_URL") or DEFAULT_MANAGE_CUSTOMER_URL
    screenshot_dir = screenshot_dir or os.path.join(os.getcwd(), "search_results")
    os.makedirs(screenshot_dir, exist_ok=True)

    wait = WebDriverWait(driver, 30)
    if navigate_to_manage:
        current_url = getattr(driver, "current_url", "") or ""
        if not current_url.startswith(manage_url):
            driver.get(manage_url)
            time.sleep(1)

    results = []
    success_rowids = []
    for idx, item in enumerate(normalized_rows, start=1):
        account = item["account_number"]
        rid = item["rid"]
        party_site_number = item["party_site_number"]
        business_unit = item["business_unit"]
        effective_date = item.get("effective_date")
        credit_currency_code = item.get("credit_currency_code")
        conversion_rate_type = item.get("conversion_rate_type")
        credit_limit = item.get("credit_limit")

        ok, message = _search_one_account(driver, wait, account)
        site_message = ""
        if ok:
            try:
                _fill_site_filters_if_present(driver, wait, party_site_number, business_unit)
            except Exception:
                # Site filters are optional depending on UI layout.
                pass
            site_ok, site_message = _open_site_number_link(driver, wait, party_site_number, business_unit)
            ok = ok and site_ok
            message = f"{message}; {site_message}" if site_message else message

            if ok and run_profile_history:
                try:
                    from profile_history_correct_record import run_profile_history_correct_record_flow

                    ph_ok, ph_message = run_profile_history_correct_record_flow(
                        driver,
                        effective_date,
                        credit_currency_code=credit_currency_code,
                        conversion_rate_type=conversion_rate_type,
                        credit_limit=credit_limit,
                    )
                    ok = ok and ph_ok
                    message = f"{message}; {ph_message}" if ph_message else message
                except Exception as e:
                    ok = False
                    message = f"{message}; Profile History flow failed: {e}"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        shot_name = f"{idx:03d}_{account}_{stamp}.png".replace("/", "_")
        shot_path = os.path.join(screenshot_dir, shot_name)
        try:
            driver.save_screenshot(shot_path)
        except Exception:
            shot_path = ""

        results.append(
            {
                "index": idx,
                "account_number": account,
                "party_site_number": party_site_number,
                "business_unit": business_unit,
                "effective_date": str(effective_date) if effective_date is not None else "",
                "credit_currency_code": str(credit_currency_code or ""),
                "conversion_rate_type": str(conversion_rate_type or ""),
                "credit_limit": "" if credit_limit is None else str(credit_limit),
                "rid": rid,
                "ok": ok,
                "message": message,
                "screenshot": shot_path,
            }
        )
        if ok and rid:
            success_rowids.append(rid)
        print(f"[{idx}/{len(normalized_rows)}] {account} -> {message}")

    should_mark_success = (run_profile_history and bool(success_rowids)) or (mark_success and bool(success_rowids))
    if should_mark_success:
        try:
            updated = mark_rows_success_by_rowid(success_rowids)
            print(f"PROCESS_FLAG updated to 'Y' for rows: {updated}")
        except Exception as e:
            print(f"Failed to update PROCESS_FLAG for successful rows: {e}")

    return results


def load_env_file(path=".env"):
    try:
        if not os.path.exists(path):
            return
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and os.environ.get(key) is None:
                    os.environ[key] = val
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser(
        description="Login to Fusion and search Manage Customer by ACCOUNT_NUMBER from DB"
    )
    parser.add_argument("--limit", type=int, default=20, help="Max pending accounts to process")
    parser.add_argument("--user", help="IDCS username")
    parser.add_argument("--pass", dest="p", help="IDCS password")
    parser.add_argument("--manage-url", help="Manage Customer page URL override")
    parser.add_argument("--chromedriver-path", help="Optional chromedriver path")
    parser.add_argument(
        "--mark-success",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="When enabled, set PROCESS_FLAG='Y' for successful searches (default: disabled).",
    )
    args = parser.parse_args()

    load_env_file()
    user = args.user or os.environ.get("IDCS_USER")
    pwd = args.p or os.environ.get("IDCS_PASS")
    if not user or not pwd:
        raise SystemExit("Set IDCS_USER and IDCS_PASS in .env/environment or pass --user/--pass")

    account_rows = fetch_pending_rows(limit=args.limit)
    print(f"Fetched pending account numbers: {len(account_rows)}")
    if not account_rows:
        return

    from autologin_idcs import login_and_return_driver

    driver = login_and_return_driver(
        user,
        pwd,
        close_on_complete=os.environ.get("IDCS_CLOSE_ON_COMPLETE", "0"),
        chromedriver_path=args.chromedriver_path,
        manage_url=args.manage_url or os.environ.get("MANAGE_CUSTOMER_URL") or DEFAULT_MANAGE_CUSTOMER_URL,
    )

    try:
        run_post_login_search(
            driver=driver,
            account_rows=account_rows,
            manage_url=args.manage_url,
            mark_success=args.mark_success,
        )
    finally:
        if str(os.environ.get("IDCS_CLOSE_ON_COMPLETE", "0")) == "1":
            try:
                driver.quit()
            except Exception:
                pass


if __name__ == "__main__":
    main()
