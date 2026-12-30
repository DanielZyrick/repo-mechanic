"""Tests for nextjs.py: finding routes and login checks. Each one scans a tiny made-up project."""

import ask_ai
import nextjs
import scan
import write_docs
from tests.helpers import FolderTest

NEXT_PACKAGE = '{"dependencies":{"next":"1"}}'
SAVE = "await db.x.create({})"
OPEN_POST = [("high", "POST has no login check")]
MAYBE_POST = [("medium", "POST has no login check")]


class Routes(FolderTest):
    def check(self, label, files, expected, notes=None, package=NEXT_PACKAGE):
        """expected = [(level, title)] from the scanner. notes = how many "not checked" messages."""
        with self.subTest(label):
            project = self.folder / label.replace(" ", "-")
            self.write({"package.json": package, **files}, project)
            code = scan.get_code_files(project)
            found = [(item["level"], item["title"]) for item in scan.check_open_api(project, code)]
            self.assertEqual(found, expected)
            if notes is not None:
                self.assertEqual(len(nextjs.not_checked(project, code)), notes)
            # The other files read the same project, so they must not crash on it
            ask_ai.get_files_to_send(project)
            write_docs.get_routes(write_docs.get_files(project))

    def test_app_router(self):
        route = "app/api/a/route.ts"
        self.check("simple", {route: "export async function POST(){%s}" % SAVE}, OPEN_POST, 0)
        self.check("src folder", {"src/" + route: "export const POST = async () => {%s}" % SAVE}, OPEN_POST, 0)
        self.check("outside api", {"app/(shop)/cart/route.js": "export async function POST(){}"}, OPEN_POST, 0)
        self.check("get only", {route: "export async function GET(){}"}, [], 0)
        self.check("export as", {route: "const h=()=>{}\nexport { h as GET, h as POST }"}, OPEN_POST, 0)
        self.check("one of two protected", {route: "export async function PUT(){ await auth() }\n"
                                                   "export async function POST(){}"}, OPEN_POST, 0)
        self.check("wrapped", {route: "export const POST = withAuth(async () => {})"}, [], 0)
        self.check("login in other function", {route: "async function h(){ await requireAdmin() }\n"
                                                      "export const POST = h"}, [], 0)
        self.check("login in comment", {route: "export async function POST(){\n // await auth()\n"
                                               " /* getServerSession() */ }"}, OPEN_POST, 0)
        self.check("login only imported", {route: "import { auth } from 'x'\nexport async function POST(){}"},
                   OPEN_POST, 0)
        self.check("strange export", {route: "export * from './b'"}, [], 1)

    def check_calls(self, calls, expected):
        for place, call in enumerate(calls):
            with self.subTest(call):
                self.check(f"call{place}", {"app/api/a/route.ts": "export async function POST(){ await %s }" % call},
                           expected)

    def test_these_are_login_checks(self):
        self.check_calls(["getServerSession(o)", "auth()", "auth.protect()", "currentUser()",
                          "supabase.auth.getUser()", "auth.api.getSession({})", "jwt.verify(t,s)",
                          "getIronSession(a)", "getCurrentUser()", "verifyToken(t)", "isAdmin(u)",
                          "getToken({req})", "requireUser()", "requireAdminRole()", "withAuthentication(f)"], [])

    def test_these_are_not_login_checks(self):
        self.check_calls(["getUserById(1)", "createUser(b)", "getUsers()", "db.user.findMany()",
                          "prisma.user.create({})", "new User({})", "author()", "validateUserInput(b)",
                          "checkUserExists(e)"], OPEN_POST)

    def test_pages_router(self):
        any_method = "Any method has no login check"
        self.check("post", {"pages/api/a.ts": "export default function h(req,res){ if (req.method === 'POST') "
                                              "{%s} }" % SAVE}, OPEN_POST, 0)
        self.check("switch", {"src/pages/api/a/index.js": "export default (req)=>{ switch(req.method){ "
                                                          "case 'GET': break; case \"DELETE\": } }"},
                   [("high", "DELETE has no login check")], 0)
        self.check("any method saves", {"pages/api/a.js": "export default async()=>{%s}" % SAVE},
                   [("high", any_method)], 0)
        self.check("any method unknown", {"pages/api/a.js": "export default async()=>{ go() }"},
                   [("medium", any_method)], 0)
        self.check("protected", {"pages/api/a.js": "export default async(req)=>{ await getServerSession(); %s}"
                                                   % SAVE}, [], 0)

    def test_server_actions(self):
        self.check("file", {"app/actions.ts": "'use server'\nexport async function addPost(){%s}\n"
                                              "export async function safe(){ await auth(); %s}" % (SAVE, SAVE)},
                   [("high", "Server Action has no login check: addPost")], 0)
        self.check("inline", {"app/page.tsx": "export default function P(){ async function s(){\n"
                                              " 'use server'\n %s } }" % SAVE},
                   [("high", "Server Action has no login check: in this file")], 0)

    def test_routes_that_are_open_on_purpose(self):
        post = "export async function POST(){}"
        self.check("nextauth", {"app/api/auth/[...nextauth]/route.ts": "const handler = NextAuth({})\n"
                                "export { handler as GET, handler as POST }"}, [])
        self.check("destructured", {"app/api/auth/[...all]/route.ts": "export const { GET, POST } = handlers"}, [], 0)
        self.check("register and webhook", {"app/api/register/route.ts": post,
                                            "app/api/stripe/webhook/route.ts": post},
                   [("info", "POST has no login check")] * 2)
        self.check("blog is not login", {"app/api/blog/info/route.ts": post}, OPEN_POST)

    def test_middleware(self):
        route = {"app/api/a/route.ts": "export async function POST(){}"}
        login = "export default clerkMiddleware() // clerk\nimport '@clerk/nextjs'"
        self.check("middleware", {"middleware.ts": login, **route}, MAYBE_POST, 0)
        self.check("proxy", {"src/proxy.ts": login, **route}, MAYBE_POST, 0)
        self.check("without login", {"middleware.ts": "export function middleware(){}", **route}, OPEN_POST, 0)

    def test_what_it_says_when_it_cannot_check(self):
        self.check("only a test file", {"pages/api/a.test.ts": "x", "app/page.tsx": "x"},
                   [("info", "No API routes or Server Actions found")], 0)
        self.check("not nextjs", {"index.js": "app.post('/x')"}, [], 1, package="{}")
        self.check("trpc", {"app/api/trpc/[trpc]/route.ts": "import {x} from '@trpc/server'\n"
                            "const h=()=>{}\nexport { h as GET }"}, [], 1)

    def test_make_address(self):
        self.assertEqual(nextjs.make_address("(shop)/@modal/cart/[id]"), "/cart/[id]")
        self.assertEqual(nextjs.make_address(None), "/")

    def test_find_service_files(self):
        files = {"a.tsx": "<form>", "b.ts": "await fetch('/x')", "c.ts": "axios.post(1)",
                 "d.tsx": "// fetch(1)\n<Formula/>", "e.ts": "refetch()", "f.test.ts": "fetch(1)",
                 "g.ts": "import axios from 'axios'"}
        self.assertEqual(nextjs.find_service_files(files), ["a.tsx", "b.ts", "c.ts"])
