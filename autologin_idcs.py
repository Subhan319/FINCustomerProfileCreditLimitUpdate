import os
import time
import os.path
import argparse
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, InvalidElementStateException, NoSuchFrameException

FIRST_URL = "https://fa-ewzx-dev3-saasfaprod1.fa.ocs.oraclecloud.com"
SIGNIN_URL = (
    "https://idcs-3e00aedb1d334ba2af882e66cd4f529a.identity.oraclecloud.com/ui/v1/signin"
)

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


def main():
    parser = argparse.ArgumentParser(description="Auto-login to IDCS sign-in page")
    parser.add_argument("--user", help="IDCS username (overrides IDCS_USER env)")
    parser.add_argument("--pass", dest="p", help="IDCS password (overrides IDCS_PASS env)")
    args = parser.parse_args()

    # Environment or CLI-provided credentials
    user = args.user or os.environ.get("IDCS_USER")
    pwd = args.p or os.environ.get("IDCS_PASS")
    if not user or not pwd:
        raise SystemExit("Set IDCS_USER and IDCS_PASS environment variables before running, or pass --user/--pass on the command line.")
    opts = webdriver.ChromeOptions()
    # Prefer a local chromedriver to avoid network downloads in restricted environments.
    close_on_complete = os.environ.get("IDCS_CLOSE_ON_COMPLETE", "0")
    chromedriver_path = os.environ.get("CHROMEDRIVER_PATH")
    if chromedriver_path and os.path.exists(chromedriver_path):
        service = Service(chromedriver_path)
        driver = webdriver.Chrome(service=service, options=opts)
    else:
        try:
            # This will use chromedriver from PATH if available.
            driver = webdriver.Chrome(options=opts)
        except Exception as e:
            raise RuntimeError(
                "Could not start Chrome WebDriver. Install chromedriver and add it to PATH, or set CHROMEDRIVER_PATH. Original error: %s" % e
            )

    wait = WebDriverWait(driver, 30)

    try:
        print("Opening:", FIRST_URL)
        driver.get(FIRST_URL)
        time.sleep(1)

        print("Navigating to sign-in:", SIGNIN_URL)
        driver.get(SIGNIN_URL)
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

        username_locators = [
            (By.NAME, "username"),
            (By.ID, "username"),
            (By.NAME, "login"),
            (By.ID, "login"),
            (By.CSS_SELECTOR, "input[type='email']"),
            (By.CSS_SELECTOR, "input[name*='user']"),
        ]
        password_locators = [
            (By.NAME, "password"),
            (By.ID, "password"),
            (By.CSS_SELECTOR, "input[type='password']"),
            (By.CSS_SELECTOR, "input[name*='pass']"),
        ]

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
                try:
                    username.clear()
                    username.send_keys(user)
                except InvalidElementStateException:
                    driver.execute_script("arguments[0].value = arguments[1];", username, user)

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
                try:
                    username.clear()
                    username.send_keys(user)
                except InvalidElementStateException:
                    driver.execute_script("arguments[0].value = arguments[1];", username, user)

            try:
                password.clear()
                password.send_keys(pwd)
            except InvalidElementStateException:
                driver.execute_script("arguments[0].value = arguments[1];", password, pwd)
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

        time.sleep(5)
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


if __name__ == "__main__":
    main()
