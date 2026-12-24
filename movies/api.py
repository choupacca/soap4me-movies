"""Small, synchronous v2 client. No automatic retries or off-host redirects."""

import hashlib
import json
import math
import time
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from http.cookiejar import Cookie, CookieJar
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, Request, build_opener

from .storage import Problem, Temporary

BASE = "https://api.soap4.me/v2"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def retry_time(header):
    now = time.time()
    try:
        if header.isascii() and header.isdigit():
            return now + max(1, int(header))
        return max(now + 1, parsedate_to_datetime(header).timestamp())
    except (ValueError, TypeError, OverflowError, OSError):
        return now + 60


def positive(value):
    s = str(value)
    return int(s) if s.isascii() and s.isdigit() and len(s) <= 10 and 0 < int(s) < 2**31 else None


def account_id(login):
    return hashlib.sha256(login.encode()).hexdigest()


def succeeded(data):
    # JSON true, numeric 1 and string "1". Never treat a nonempty "0" as success.
    return isinstance(data, dict) and data.get("ok") in (True, 1, "1")


class Client:
    def __init__(self, store, login, password, log, user_agent):
        self.store = store
        self.login = login
        self.password = password
        self.log = log
        self.account = account_id(login)
        self.requests = 0
        self.login_retry = "login_retry:" + self.account
        self.jar = CookieJar()
        self.opener = build_opener(NoRedirect(), HTTPCookieProcessor(self.jar))
        self.opener.addheaders = [("User-Agent", user_agent)]
        session = store.get("session") or {}
        self.token = None
        if session.get("account") == self.account and session["until"] > time.time():
            self.token = session["token"]
            self.until = session["until"]
            for data in session["cookies"]:
                self.jar.set_cookie(Cookie(**data))

    def _save(self):
        cookies = []
        for cookie in self.jar:
            data = vars(cookie).copy()
            data["rest"] = data.pop("_rest")
            cookies.append(data)
        self.store.put("session", dict(account=self.account, token=self.token,
                                       until=self.until, cookies=cookies))

    def _login_failed(self, code, reason):
        # Only pass fixed diagnostic labels, never an API error string.
        self.log(f"login={reason}")
        self.store.put(self.login_retry, time.time() + 60)
        raise Problem(code, reason) from None

    def _request(self, event, path, form=None):
        if self.store.get("retry", 0) > time.time():
            raise Temporary(30015)
        data = urlencode(form).encode() if form is not None else None
        req = Request(BASE + path, data=data, headers={"Accept": "application/json"})
        if self.token:
            req.add_header("X-API-TOKEN", self.token)
        started = time.monotonic()
        status = "network"
        try:
            self.requests += 1
            with self.opener.open(req, timeout=12) as response:
                status = response.status
                result = json.load(response)
        except HTTPError as exc:
            status = exc.code
            exc.close()
            if status == 429:
                self.store.put("retry", retry_time(exc.headers.get("Retry-After", "").strip()))
                raise Temporary(30015) from None
            if event == "login" and status in (401, 403):
                self._login_failed(30027, f"HTTP {status}")
            if status == 401:
                self.store.put("session", None)
                raise Problem(30012) from None
            if event == "description" and status == 404:
                raise Problem(30067) from None
            if status == 408 or 500 <= status < 600:
                raise Temporary(30014) from None
            raise Problem(30013 if status == 403 else 30016) from None
        except ValueError:
            if event == "login":
                self._login_failed(30029, "JSON")
            raise Temporary(30014) from None
        except (OSError, HTTPException):
            raise Temporary(30014) from None
        finally:
            elapsed = int(1000 * (time.monotonic() - started))
            self.log(f"api={event} status={status} ms={elapsed}")
        if self.token:
            self._save()
        return result

    def authorize(self):
        if not self.login or not self.password:
            raise Problem(30011)
        if self.token:
            return
        remaining = self.store.get(self.login_retry, 0) - time.time()
        if remaining > 0:
            raise Problem(30028, math.ceil(remaining))
        result = self._request("login", "/auth/", dict(login=self.login, password=self.password))
        if not succeeded(result):
            if isinstance(result, dict) and result.get("ok") in (False, 0, "0"):
                self._login_failed(30027, "ok=0")
            self._login_failed(30029, "ok")
        token = result.get("token")
        if not isinstance(token, str) or not token.strip():
            self._login_failed(30029, "token")
        self.until = positive(result.get("till")) or int(time.time()) + 86400
        if self.until <= time.time():
            self._login_failed(30030, "till")
        self.token = token
        self._save()

    def family(self):
        self.authorize()
        data = self._request("family", "/family/")
        if not isinstance(data, dict) or not isinstance(data.get("family"), list):
            raise Problem(30016)
        profiles = {}
        for entry in data["family"]:
            fid = positive(entry.get("fid")) if isinstance(entry, dict) else None
            if not fid or fid in profiles:
                raise Problem(30016)
            name = entry.get("name")
            profiles[fid] = name if isinstance(name, str) and name.strip() else str(fid)
        selected = data.get("selected", False)
        if selected is None:
            return profiles, 0
        fid = positive(selected.get("fid")) if isinstance(selected, dict) else None
        if fid not in profiles:
            raise Problem(30016)
        return profiles, fid

    def switch(self, fid):
        data = (self._request("select", f"/family/set/{fid}/", {"fid": fid}) if fid
                else self._request("unset", "/family/unset", {}))
        if not succeeded(data) or self.family()[1] != fid:
            raise Problem(30017)

    def catalog(self):
        return self._request("movies", "/movies/")

    def description(self, mid):
        data = self._request("description", f"/movies/description/{mid}/")
        if not isinstance(data, dict) or positive(data.get("id", mid)) != mid:
            raise Problem(30016)
        return data
