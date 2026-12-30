"""nextjs.py - knows how Next.js projects are built.

You don't run this file. scan.py, ask_ai.py and write_docs.py use it to answer one question:
"Where can someone from the internet call this app, and does that code check for a login?"

It works on text only: {file name: code}. It uses patterns, so it can miss unusual code.
When it knows that it can't understand something, it says so in not_checked().
"""

import json
import re

METHODS = "GET|POST|PUT|PATCH|DELETE"

# Code that asks "who is calling?": NextAuth, Clerk, Supabase, Better Auth, JWT,
# and functions you named yourself, like requireAdmin() or withAuth().
LOGIN_CHECK = re.compile(
    r"\bauth(?:\.protect)?\s*\("
    r"|\bget\w*Session\s*\(|\bgetToken\s*\("
    r"|\bcurrentUser\s*\(|\bget(?:Current|Auth|Authenticated|LoggedIn)?User\s*\("
    r"|\b(?:require|ensure|check|verify|validate|assert|with)"
    r"(?:Api|Current|Valid)?(?:User|(?:Auth|Session|Admin|Login|LoggedIn|Token|Jwt|JWT)\w*)\s*\("
    r"|\bis(?:Authenticated|LoggedIn|Admin|Authorized)\s*\("
    r"|\bjwtVerify\s*\(|\bjwt\.verify\s*\(")

# Code that changes data: Prisma, Drizzle, Mongoose, Supabase or SQL
CHANGES_DATA = re.compile(
    r"\.(?:create|update|delete|insert)(?:Many|One)?\s*\("
    r"|\.(?:upsert|save|bulkWrite|findByIdAnd\w+|findOneAnd\w+)\s*\("
    r"|\bINSERT INTO\b|\bUPDATE \w+ SET\b|\bDELETE FROM\b")

TEST_FILE = re.compile(r"\.(test|spec)\.|(^|/)__tests__/")
APP_ROUTE = re.compile(r"^(?:.*?/)?app/(?:(.*)/)?route\.[jt]sx?$")
PAGES_ROUTE = re.compile(r"^(?:.*?/)?pages/(api(?:/.*)?)\.[jt]sx?$")
USE_SERVER = re.compile(r"^\s*[\"']use server[\"']", re.MULTILINE)
MIDDLEWARE = re.compile(r"^(?:src/)?(?:middleware|proxy)\.[jt]s$")  # proxy is the newer name


def is_nextjs(project):
    """Is "next" in package.json?"""
    try:
        package = json.loads((project / "package.json").read_text(encoding="utf-8"))
        return "next" in {**package.get("dependencies", {}), **package.get("devDependencies", {})}
    except (OSError, ValueError):
        return False


def remove_comments(text):
    """A login check inside a comment does not protect anything."""
    text = re.sub(r"(?<![\w\"'/])/\*.*?\*/", "", text, flags=re.DOTALL)
    return re.sub(r"(?<![:\"'`\w/])//[^\n]*", "", text)


def handler(name, code, changes):
    """One function that can be called. "changes" is True, False, or None for "can't tell"."""
    return {"name": name, "changes": changes, "login": bool(LOGIN_CHECK.search(code))}


def cut_out(text, match):
    """The code of one exported function: from its "export" to the next one."""
    after = re.compile(r"^export\b", re.MULTILINE).search(text, match.end())
    code = text[match.start():after.start() if after else len(text)]
    # "export const POST = handler" has no code of its own, so look at the whole file
    return code if "function" in code or "=>" in code else text


def app_handlers(text):
    """App Router: every exported GET, POST, PUT, PATCH or DELETE."""
    found = {}
    for match in re.finditer(
            rf"^export\s+(?:async\s+)?(?:function|const|let)\s+({METHODS})\b", text, re.MULTILINE):
        found[match.group(1)] = cut_out(text, match)
    # export { handler as POST }   and   export const { GET, POST } = handlers
    for names in re.findall(r"^export\s+(?:const\s*)?\{([^}]*)\}", text, re.MULTILINE):
        for name in re.findall(rf"\b({METHODS})\s*(?:,|$)", names.strip()):
            found.setdefault(name, text)
    return [handler(name, code, name != "GET") for name, code in found.items()]


def pages_handlers(text):
    """Pages Router: one function for all methods, so look for checks like req.method === "POST"."""
    names = re.findall(rf"method\s*[!=]==?\s*[\"']({METHODS})[\"']", text)
    names += re.findall(rf"case\s+[\"']({METHODS})[\"']", text)
    if names:
        return [handler(name, text, name != "GET") for name in dict.fromkeys(names)]
    return [handler("Any method", text, True if CHANGES_DATA.search(text) else None)]


def action_handlers(text):
    """Server Actions: functions the browser can call directly, just like an API route."""
    first_code = text.lstrip()
    if first_code.startswith(("'use server'", '"use server"')):  # the whole file is Server Actions
        found = []
        for match in re.finditer(
                r"^export\s+(?:default\s+)?(?:async\s+function|const)\s+(\w+)", text, re.MULTILINE):
            code = cut_out(text, match)
            found.append(handler(match.group(1), code, True if CHANGES_DATA.search(code) else None))
        return found
    return [handler("in this file", text, True if CHANGES_DATA.search(text) else None)]


def make_address(path):
    """Turn a folder path into a web address. (group) and @slot folders are not in the address."""
    parts = [part for part in (path or "").split("/")
             if part and not part.startswith("@") and not re.fullmatch(r"\([^.)][^)]*\)", part)]
    return "/" + "/".join(parts)


def find_doors(files):
    """Every place where the internet can call the app: API routes and Server Actions."""
    doors = []
    for name, original in files.items():
        if TEST_FILE.search(name):
            continue
        text = remove_comments(original)
        app, pages = APP_ROUTE.search(name), PAGES_ROUTE.search(name)
        if app:
            doors.append({"file": name, "kind": "route", "address": make_address(app.group(1)),
                          "handlers": app_handlers(text)})
        elif pages:
            address = "/" + re.sub(r"/index$", "", pages.group(1))
            doors.append({"file": name, "kind": "route", "address": address,
                          "handlers": pages_handlers(text)})
        elif USE_SERVER.search(text):
            doors.append({"file": name, "kind": "action", "address": "",
                          "handlers": action_handlers(text)})
    return doors


def is_login_library(door):
    """NextAuth and Better Auth use a route like /api/auth/[...nextauth]. It has to be open."""
    return "/auth/[..." in door["address"]


def is_open_on_purpose(name):
    """Login, sign-up and webhook routes can't ask for a login. Works on addresses and names."""
    words = [word.lower() for word in re.findall(r"[A-Z]?[a-z]+", name)]
    pairs = [first + second for first, second in zip(words, words[1:])]  # sign + In = signin
    return bool({"login", "logout", "signin", "signup", "signout", "register", "webhook",
                 "webhooks", "forgot"}.intersection(words + pairs))


def find_login_middleware(files):
    """Middleware that seems to check logins. We can't tell which routes it covers."""
    for name, original in files.items():
        text = remove_comments(original)
        if MIDDLEWARE.search(name) and (
                LOGIN_CHECK.search(text) or re.search(r"next-auth|clerk|supabase|better-auth", text)):
            return name
    return None


def find_login_files(files):
    """Matches Login.tsx, login/page.tsx, lib/auth.ts and middleware.ts, but not Login/Header.tsx."""
    pattern = re.compile(r"(^|/)(login|signin|sign-in|auth(?!or))[^/]*(/page)?\.[jt]sx?$", re.IGNORECASE)
    return [name for name in files if not TEST_FILE.search(name)
            and (pattern.search(name) or MIDDLEWARE.search(name))]


def find_service_files(files):
    """Files with a form, or that call an API or another service, like a contact page."""
    pattern = re.compile(r"<form\b|\bonSubmit=|\bfetch\s*\(|\baxios\s*[.(]")
    return [name for name, original in files.items() if not TEST_FILE.search(name)
            and pattern.search(remove_comments(original))]


def not_checked(project, files):
    """Be honest about what we could not understand. No news is not good news."""
    if not is_nextjs(project):
        return ["API routes: this is not a Next.js project (no \"next\" in package.json), "
                "so some routes may be missed"]
    messages = [f"{door['file']}: could not understand its exports" for door in find_doors(files)
                if not door["handlers"]]
    if any("@trpc/server" in text for text in files.values()):
        messages.append("tRPC: the login checks of its procedures are not supported yet")
    return messages
