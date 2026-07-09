import os
import time
import shutil
import argparse
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, InvalidElementStateException, NoSuchFrameException

FIRST_URL = "https://fa-ewzx-dev3-saasfaprod1.fa.ocs.oraclecloud.com/fscmUI/"
#"https://fa-ewzx-dev3-saasfaprod1.fa.ocs.oraclecloud.com"
SIGNIN_URL = (
    #"https://idcs-3e00aedb1d334ba2af882e66cd4f529a.identity.oraclecloud.com/ui/v1/signin"
    "https://fa-ewzx-dev3-saasfaprod1.fa.ocs.oraclecloud.com/fscmUI/faces/deeplink?objType=AR_CUSTOMER&action=MANAGE"
)

# Common locator lists reused by both main() and login_and_return_driver()
USERNAME_LOCATORS = [
    (By.NAME, "username"),
    (By.ID, "username"),
    (By.NAME, "login"),
    (By.ID, "login"),
    (By.CSS_SELECTOR, "input[type='email']"),
    (By.CSS_SELECTOR, "input[name*='user']"),
]
PASSWORD_LOCATORS = [
    (By.NAME, "password"),
    (By.ID, "password"),
    (By.CSS_SELECTOR, "input[type='password']"),
    (By.CSS_SELECTOR, "input[name*='pass']"),
]

def find_input(wait, locators):
    for by, val in locators:
        try:
            return wait.until(EC.presence_of_element_located((by, val)))
        except Exception:
            continue
    return None


def locate_input(driver, wait, locators):
    # Try locators in main document
    el = find_input(wait, locators)
    if el:
        return el

    # Try inside iframes
    frames = driver.find_elements(By.TAG_NAME, "iframe")
    for idx, frame in enumerate(frames):
        try:
            driver.switch_to.frame(frame)
            el = find_input(wait, locators)
            if el:
                return el
        except NoSuchFrameException:
            continue
        finally:
            driver.switch_to.default_content()
    return None


def fill_input(driver, el, value):
    """Robustly populate an input element: try click+send_keys, then JS fallback that dispatches events."""
    if el is None:
        return False
    try:
        try:
            el.click()
        except Exception:
            pass
        try:
            el.clear()
        except Exception:
            pass
        try:
            el.send_keys(value)
            return True
        except Exception:
            # JS fallback: set value and dispatch input/change events
            try:
                driver.execute_script(
                    "arguments[0].focus(); arguments[0].value = arguments[1];"
                    " arguments[0].dispatchEvent(new Event('input', {bubbles:true}));"
                    " arguments[0].dispatchEvent(new Event('change', {bubbles:true}));",
                    el,
                    value,
                )
                return True
            except Exception:
                # last resort: try to find an inner input and set its value
                try:
                    inner = el.find_element(By.CSS_SELECTOR, "input")
                    driver.execute_script(
                        "arguments[0].focus(); arguments[0].value = arguments[1];"
                        " arguments[0].dispatchEvent(new Event('input', {bubbles:true}));"
                        " arguments[0].dispatchEvent(new Event('change', {bubbles:true}));",
                        inner,
                        value,
                    )
                    return True
                except Exception:
                    return False
    except Exception:
        return False


def create_chrome_driver(close_on_complete="0", chromedriver_path=None, log_path=None):
    opts = webdriver.ChromeOptions()
    try:
        if str(close_on_complete) != "1":
            opts.add_experimental_option("detach", True)
    except Exception:
        pass

    if chromedriver_path and os.path.exists(chromedriver_path):
        service = Service(chromedriver_path, log_path=log_path)
        return webdriver.Chrome(service=service, options=opts, keep_alive=False)

    cd = shutil.which("chromedriver")
    if cd:
        service = Service(cd, log_path=log_path)
        return webdriver.Chrome(service=service, options=opts, keep_alive=False)

    # Fallback to Selenium Manager (may require outbound internet/proxy).
    return webdriver.Chrome(options=opts, keep_alive=False)


def resilient_get(driver, make_driver, url, label, attempts=6):
    last_exc = None
    for attempt in range(1, attempts + 1):
        try:
            print(f"{label}: {url}")
            driver.get(url)
            return driver
        except Exception as e:
            last_exc = e
            if attempt < attempts:
                print(f"Warning: navigation failed for {label} (attempt {attempt}/{attempts}): {e}")
                try:
                    driver.quit()
                except BaseException:
                    pass
                time.sleep(1)
                driver = make_driver()
                continue
            raise RuntimeError(f"Failed to navigate to {url} after {attempts} attempts. Last error: {e}")
    raise RuntimeError(f"Failed to navigate to {url}. Last error: {last_exc}")


def main():
    # Load local .env file if present so VS Code Run/Play (launch) can supply creds
    def load_env_file(path=".env"):
        try:
            if not os.path.exists(path):
                return
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip('"').strip("'")
                    # don't override existing environment variables
                    if k and os.environ.get(k) is None:
                        os.environ[k] = v
        except Exception:
            pass

    load_env_file()
    parser = argparse.ArgumentParser(description="Auto-login to IDCS sign-in page")
    parser.add_argument("--user", help="IDCS username (overrides IDCS_USER env)")
    parser.add_argument("--pass", dest="p", help="IDCS password (overrides IDCS_PASS env)")
    args = parser.parse_args()

    # Environment or CLI-provided credentials
    user = args.user or os.environ.get("IDCS_USER")
    pwd = args.p or os.environ.get("IDCS_PASS")
    if not user or not pwd:
        raise SystemExit("Set IDCS_USER and IDCS_PASS environment variables before running, or pass --user/--pass on the command line.")
    close_on_complete = os.environ.get("IDCS_CLOSE_ON_COMPLETE", "0")
    chromedriver_path = os.environ.get("CHROMEDRIVER_PATH")
    try:
        driver = create_chrome_driver(close_on_complete=close_on_complete, chromedriver_path=chromedriver_path)
    except Exception as e:
        raise RuntimeError(
            "Could not start Chrome WebDriver. Set CHROMEDRIVER_PATH or install chromedriver on PATH to avoid network/proxy errors. Original error: %s" % e
        )

    try:
        make_driver = lambda: create_chrome_driver(close_on_complete=close_on_complete, chromedriver_path=chromedriver_path)
        if FIRST_URL and FIRST_URL != SIGNIN_URL:
            driver = resilient_get(driver, make_driver, FIRST_URL, "Opening")
            time.sleep(1)

        driver = resilient_get(driver, make_driver, SIGNIN_URL, "Navigating to sign-in")
        wait = WebDriverWait(driver, 30)
        # capture immediate snapshot for debugging page structure
        try:
            time.sleep(2)
            snap_png = os.path.join(os.getcwd(), "autologin_page.png")
            snap_html = os.path.join(os.getcwd(), "autologin_page.html")
            driver.save_screenshot(snap_png)
            with open(snap_html, "w", encoding="utf-8") as f:
                f.write(driver.page_source)
            print(f"Saved initial page snapshot to {snap_png} and {snap_html}")
        except Exception:
            pass

        username_locators = USERNAME_LOCATORS
        password_locators = PASSWORD_LOCATORS

        # Prefer direct ID selectors from the page HTML
        try:
            try:
                username = driver.find_element(By.ID, "idcs-signin-basic-signin-form-username|input")
            except Exception:
                username = locate_input(driver, wait, username_locators)

            try:
                password = driver.find_element(By.ID, "idcs-signin-basic-signin-form-password|input")
            except Exception:
                password = locate_input(driver, wait, password_locators)

            # If only username is present initially (two-step flow), handle Next -> password
            if username and not password:
                print("Detected two-step flow: entering username and clicking Next")
                fill_input(driver, username, user)

                # try to find a Next/Continue button and click it
                next_clicked = False
                next_selectors = [
                    (By.XPATH, "//button[contains(., 'Next') or contains(., 'Continue')]"),
                    (By.CSS_SELECTOR, "button[type='button']"),
                ]
                for by, val in next_selectors:
                    try:
                        btn = wait.until(EC.element_to_be_clickable((by, val)))
                        btn.click()
                        next_clicked = True
                        break
                    except Exception:
                        continue

                # wait for password input
                if next_clicked:
                    password = locate_input(driver, wait, password_locators)
                else:
                    # give the page extra time and attempt to locate password
                    time.sleep(2)
                    password = locate_input(driver, wait, password_locators)

            # If neither found, give extra time then retry
            if not username or not password:
                time.sleep(3)
                username = username or locate_input(driver, wait, username_locators)
                password = password or locate_input(driver, wait, password_locators)

            print("username element:", bool(username), "password element:", bool(password))
            if not username or not password:
                raise TimeoutException("username/password inputs not found")
        except Exception as ex:
            # capture debug artifacts for inspection
            try:
                debug_png = os.path.join(os.getcwd(), "autologin_debug.png")
                debug_html = os.path.join(os.getcwd(), "autologin_debug.html")
                driver.save_screenshot(debug_png)
                with open(debug_html, "w", encoding="utf-8") as f:
                    f.write(driver.page_source)
                print(f"Saved debug screenshot to {debug_png} and HTML to {debug_html}")
            except Exception:
                pass
            raise RuntimeError("Could not find username/password inputs on the sign-in page. Original error: %s" % ex)

        # If we haven't already entered username in a two-step flow, set values now
        try:
            # If username element still present and not populated, set it
            try:
                # Basic heuristic: if input has no value attribute, populate
                val = driver.execute_script('return arguments[0].value;', username)
            except Exception:
                val = None
            if not val:
                fill_input(driver, username, user)

            try:
                fill_input(driver, password, pwd)
            except Exception:
                # ignore typing errors here; we'll try submitting anyway
                pass
        except Exception:
            # ignore typing errors here; we'll try submitting anyway
            pass

        print("Credentials populated; attempting submit...")

        # Try the known submit button ID first, click inner <button> if necessary
        submitted = False
        try:
            btn = driver.find_element(By.ID, "idcs-signin-basic-signin-form-submit")
            try:
                btn.click()
            except Exception:
                try:
                    inner = btn.find_element(By.TAG_NAME, "button")
                    inner.click()
                except Exception:
                    raise
            submitted = True
        except Exception:
            # fallback to previous locator attempts
            submit_locators = [
                (By.CSS_SELECTOR, "button[type='submit']"),
                (By.CSS_SELECTOR, "input[type='submit']"),
                (By.XPATH, "//button[contains(., 'Sign In') or contains(., 'Sign in') or contains(., 'Next')]")
            ]
            for by, val in submit_locators:
                try:
                    btn = driver.find_element(by, val)
                    btn.click()
                    submitted = True
                    break
                except Exception:
                    continue

        if not submitted:
            password.send_keys(Keys.ENTER)

        time.sleep(2)
        print("Sign-in attempted. Checking for post-login...")

        # Basic post-login verification: wait for URL to change away from the sign-in page
        verify_success = False
        verify_deadline = time.time() + 20
        try:
            while time.time() < verify_deadline:
                cur = driver.current_url
                if SIGNIN_URL not in cur and '/signin' not in cur:
                    verify_success = True
                    break
                time.sleep(1)
        except Exception:
            pass

        if verify_success:
            print("Login appears successful — current URL:", driver.current_url)
            # If caller provided a MANAGE_CUSTOMER_URL, navigate there and save snapshot
            manage_url = os.environ.get("MANAGE_CUSTOMER_URL")
            if manage_url:
                try:
                    print("Navigating to MANAGE_CUSTOMER_URL:", manage_url)
                    driver.get(manage_url)
                    time.sleep(1)
                    out_png = os.path.join(os.getcwd(), "manage_customers_page.png")
                    out_html = os.path.join(os.getcwd(), "manage_customers_page.html")
                    driver.save_screenshot(out_png)
                    with open(out_html, "w", encoding="utf-8") as f:
                        f.write(driver.page_source)
                    print(f"Saved Manage Customers snapshot to {out_png} and {out_html}")
                except Exception as e:
                    print("Failed to navigate to MANAGE_CUSTOMER_URL:", e)

            # Post-login hook: run account search loop in a separate script after login.
            # Enabled by default; set RUN_MANAGE_CUSTOMERS_DB_SEARCH=0 to disable.
            if os.environ.get("RUN_MANAGE_CUSTOMERS_DB_SEARCH", "1") == "1":
                try:
                    from manage_customers_db_search import fetch_pending_rows, run_post_login_search

                    batch_limit = int(os.environ.get("MANAGE_CUSTOMERS_BATCH_LIMIT", "20"))
                    mark_success = os.environ.get("MANAGE_CUSTOMERS_MARK_SUCCESS", "0") == "1"
                    run_profile_history = os.environ.get("RUN_PROFILE_HISTORY_CORRECT_RECORD", "1") == "1"
                    account_rows = fetch_pending_rows(limit=batch_limit)
                    print(f"Post-login DB account search enabled. Pending accounts fetched: {len(account_rows)}")
                    if not mark_success and not run_profile_history:
                        print("PROCESS_FLAG update disabled (search-only mode).")
                    elif run_profile_history:
                        print("PROCESS_FLAG update enabled for successful Profile History save-and-close runs.")
                    if run_profile_history:
                        print("Profile History Correct Record flow enabled.")
                    run_post_login_search(
                        driver,
                        account_rows,
                        manage_url=manage_url,
                        mark_success=mark_success,
                        navigate_to_manage=False,
                        run_profile_history=run_profile_history,
                    )
                except Exception as e:
                    print("Post-login Manage Customers DB search failed:", e)
        else:
            print("Login not confirmed within timeout. Current URL:", driver.current_url)
            try:
                debug_png = os.path.join(os.getcwd(), "autologin_post_debug.png")
                debug_html = os.path.join(os.getcwd(), "autologin_post_debug.html")
                driver.save_screenshot(debug_png)
                with open(debug_html, "w", encoding="utf-8") as f:
                    f.write(driver.page_source)
                print(f"Saved post-login debug screenshot to {debug_png} and HTML to {debug_html}")
            except Exception:
                pass
    finally:
        # Close browser optionally (set IDCS_CLOSE_ON_COMPLETE=1 to quit)
        if str(close_on_complete) == "1":
            try:
                driver.quit()
            except Exception:
                pass


def login_and_return_driver(user, pwd, close_on_complete=os.environ.get("IDCS_CLOSE_ON_COMPLETE", "0"), chromedriver_path=None, manage_url=None):
    """Perform login and return a live `driver` instance after verification.
    This reuses the same behavior as `main()` but is callable from other scripts.
    """
    # Try to create a working driver/session, retry once if session invalid
    last_exc = None
    for attempt in range(2):
        try:
            driver = create_chrome_driver(
                close_on_complete=close_on_complete,
                chromedriver_path=chromedriver_path,
                log_path=os.path.join(os.getcwd(), "chromedriver.log"),
            )

            wait = WebDriverWait(driver, 30)

            make_driver = lambda: create_chrome_driver(
                close_on_complete=close_on_complete,
                chromedriver_path=chromedriver_path,
                log_path=os.path.join(os.getcwd(), "chromedriver.log"),
            )
            if FIRST_URL and FIRST_URL != SIGNIN_URL:
                driver = resilient_get(driver, make_driver, FIRST_URL, "Opening")
                time.sleep(1)
            driver = resilient_get(driver, make_driver, SIGNIN_URL, "Navigating to sign-in")
            break
        except Exception as e:
            last_exc = e
            try:
                driver.quit()
            except Exception:
                pass
            time.sleep(1)
            continue
    else:
        raise RuntimeError("Could not start Chrome WebDriver: %s" % last_exc)

    # If we're going directly to a deep link, skip the initial page snapshot.
    save_initial_snapshot = manage_url is None
    if save_initial_snapshot:
        try:
            time.sleep(2)
            snap_png = os.path.join(os.getcwd(), "autologin_page.png")
            snap_html = os.path.join(os.getcwd(), "autologin_page.html")
            driver.save_screenshot(snap_png)
            with open(snap_html, "w", encoding="utf-8") as f:
                f.write(driver.page_source)
        except Exception:
            pass

    # reuse locators defined in module-level constants
    username_locators = USERNAME_LOCATORS
    password_locators = PASSWORD_LOCATORS

    # locate inputs (including two-step flows)
    try:
        username = locate_input(driver, wait, username_locators)
        password = locate_input(driver, wait, password_locators)
    except Exception as e:
        # If session became invalid, try one more time by recreating the driver
        try:
            try:
                driver.quit()
            except Exception:
                pass
        except Exception:
            pass
        # recreate driver once
        try:
            driver = create_chrome_driver(
                close_on_complete=close_on_complete,
                chromedriver_path=chromedriver_path,
                log_path=os.path.join(os.getcwd(), "chromedriver.log"),
            )
        except Exception as ee:
            raise
        wait = WebDriverWait(driver, 30)
        make_driver = lambda: create_chrome_driver(
            close_on_complete=close_on_complete,
            chromedriver_path=chromedriver_path,
            log_path=os.path.join(os.getcwd(), "chromedriver.log"),
        )
        driver = resilient_get(driver, make_driver, SIGNIN_URL, "Navigating to sign-in")
        time.sleep(1)
        username = locate_input(driver, wait, username_locators)
        password = locate_input(driver, wait, password_locators)

    # handle two-step flows where password appears after Next
    if username and not password:
        fill_input(driver, username, user)
        # try clicking Next
        next_selectors = [
            (By.XPATH, "//button[contains(., 'Next') or contains(., 'Continue') or contains(., 'Continue')]"),
            (By.CSS_SELECTOR, "button[type='button']"),
        ]
        for by, val in next_selectors:
            try:
                btn = wait.until(EC.element_to_be_clickable((by, val)))
                btn.click()
                break
            except Exception:
                continue
        time.sleep(1)
        password = locate_input(driver, wait, password_locators)

    # populate fields
    try:
        if username:
            fill_input(driver, username, user)
    except Exception:
        pass

    try:
        if password:
            fill_input(driver, password, pwd)
    except Exception:
        pass

    # submit
    submitted = False
    try:
        btn = driver.find_element(By.ID, "idcs-signin-basic-signin-form-submit")
        try:
            btn.click()
        except Exception:
            try:
                inner = btn.find_element(By.TAG_NAME, "button")
                inner.click()
            except Exception:
                pass
        submitted = True
    except Exception:
        # fallback submit locators
        submit_locators = [
            (By.CSS_SELECTOR, "button[type='submit']"),
            (By.CSS_SELECTOR, "input[type='submit']"),
            (By.XPATH, "//button[contains(., 'Sign In') or contains(., 'Sign in') or contains(., 'Next')]")
        ]
        for by, val in submit_locators:
            try:
                btn = driver.find_element(by, val)
                btn.click()
                submitted = True
                break
            except Exception:
                continue

    if not submitted and password:
        try:
            password.send_keys(Keys.ENTER)
        except Exception:
            pass

    # Basic post-login verification: wait for URL to change away from the sign-in page
    verify_success = False
    try:
        verify_deadline = time.time() + 20
        while time.time() < verify_deadline:
            try:
                cur = driver.current_url
            except Exception:
                cur = ""
            if SIGNIN_URL not in cur and '/signin' not in cur:
                verify_success = True
                break
            time.sleep(1)
    except Exception:
        pass

    # If requested, navigate to the Manage Customers URL after successful login
    if verify_success and manage_url:
        try:
            driver.get(manage_url)
            time.sleep(3)
            out_png = os.path.join(os.getcwd(), "manage_customers_deeplink_page.png")
            out_html = os.path.join(os.getcwd(), "manage_customers_deeplink_page.html")
            driver.save_screenshot(out_png)
            with open(out_html, "w", encoding="utf-8") as f:
                f.write(driver.page_source)
            print(f"Saved Manage Customers deep-link snapshot to {out_png} and {out_html}")
        except Exception as e:
            print("Failed to navigate to manage_url:", e)

    # short pause then return live driver to caller
    time.sleep(1)
    return driver


if __name__ == "__main__":
    main()
