"""make_page.py - turns ROADMAP.md into a page with pictures.

How to run it:
    python make_page.py

It reads ROADMAP.md and saves roadmap.html. Open that file in a browser.
No AI is used here. Every word about your project comes from ROADMAP.md,
and Python picks the picture for each step.

It remembers old steps in seen_steps.json, so new ones get a "New" sign.
"""

import hashlib
import json
import re
import sys
from datetime import datetime
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROADMAP = HERE / "ROADMAP.md"
PAGE = HERE / "roadmap.html"
SEEN = HERE / "seen_steps.json"

# Each kind of problem has a short name and two small picture stories.
# A story is a list of (icon, words).
STORIES = {
    "secret": ("Secrets",
               [("key", "Password in the code"), ("box", "Saved in git"), ("person", "Anyone with the code can read it")],
               [("key", "New password"), ("lock", "Only in .env"), ("person", "Others can't see it")]),
    "package": ("Packages",
                [("box", "Old package"), ("hole", "Known weak spot"), ("person", "Attackers can try it")],
                [("box", "Safe version"), ("lock", "Weak spot closed"), ("person", "That attack stops working")]),
    "door": ("No login check",
             [("person", "Anyone"), ("server", "API answers"), ("data", "Your data changes")],
             [("person", "Anyone"), ("lock", "Login check"), ("stop", "Strangers are stopped")]),
    "twice": ("Duplicates",
              [("person", "Two people, same choice"), ("server", "No rule to stop it"), ("data", "Both are saved")],
              [("person", "Two people, same choice"), ("lock", "Unique rule"), ("data", "Only one is saved")]),
    "early": ("Timing",
              [("page", "Click the button"), ("page", "Next page opens"), ("hole", "Saving may have failed")],
              [("page", "Click the button"), ("data", "Wait until it is saved"), ("page", "Next page opens")]),
    "form": ("Broken form",
             [("page", "Fill in the form"), ("page", "Click the button"), ("hole", "Nothing happens")],
             [("page", "Fill in the form"), ("server", "Server checks it"), ("page", "You see the answer")]),
    "tests": ("Tests",
              [("page", "Change the code"), ("hole", "Something breaks"), ("person", "Users find it first")],
              [("page", "Change the code"), ("stop", "A test fails"), ("person", "You find it first")]),
}

# Thin line icons, drawn on a 24 x 24 grid
ICONS = {
    "person": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7"/>',
    "key": '<circle cx="7.5" cy="12" r="4"/><path d="M11.5 12H21M17.5 12v4"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "box": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9"/>',
    "server": '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
    "data": '<ellipse cx="12" cy="5.5" rx="8" ry="2.5"/><path d="M4 5.5v13C4 19.9 7.6 21 12 21s8-1.1 8-2.5v-13M4 12c0 1.4 3.6 2.5 8 2.5s8-1.1 8-2.5"/>',
    "page": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/>',
    "hole": '<path d="M12 4 2.5 20h19zM12 10v4M12 17h.01"/>',
    "stop": '<circle cx="12" cy="12" r="9"/><path d="m5.7 5.7 12.6 12.6"/>',
}


# ---------- Reading ROADMAP.md ----------

def read_roadmap(text):
    """Split ROADMAP.md into the project name, the steps, and the other lists."""
    project = re.search(r"^# Roadmap for (.+)$", text, re.M)
    if not project:
        sys.exit("ROADMAP.md looks different than expected. Run main.py again.")
    steps, lists, later = [], [], False
    for part in re.split(r"^## ", text, flags=re.M)[1:]:
        title, _, body = part.partition("\n")
        numbered = re.match(r"(\d+)\. (.+)", title)
        if title.startswith("More steps, for later"):
            later = True  # every step after this heading can wait
            continue
        if not numbered:
            lists.append((title.strip(), re.findall(r"^- (.+)$", body, re.M), body))
            continue
        # Lines look like "- **Why:** some text". Impact and Effort share one line.
        fields = dict(re.findall(r"^- \*\*([^:*]+):\*\* (.+)$", body, re.M))
        impact, _, effort = fields.get("Impact", "").partition(" | **Effort:** ")
        steps.append({
            "number": int(numbered[1]), "title": numbered[2], "later": later,
            "what": fields.get("What to do", ""), "why": fields.get("Why", ""),
            "file": fields.get("File", "").strip("`"), "done": fields.get("Done when", ""),
            "impact": impact, "effort": effort,
            "source": fields.get("Found by", ""), "note": fields.get("Second check", ""),
            "first": fields.get("Do first", ""),
        })
    return project[1].strip(), steps, lists


def pick_story(step):
    """Choose the picture for a step. If nothing clearly fits, use no picture."""
    source, title, file = step["source"].lower(), step["title"].lower(), step["file"]
    text = f"{title} {step['what']} {step['why']}".lower()
    if "secret file" in source or "password or key" in source:
        return "secret"
    if "no login check" in source:
        return "door"
    if "unsafe package" in source:
        return "package"
    if "no tests" in source:
        return "tests"
    if "unique" in text and file.endswith((".prisma", ".ts", ".js")):
        return "twice"
    if "navigat" in title or re.search(r"navigates? (immediately|before)|navigates .{0,40}while|before .{0,40}(succeeds|saved)", text):
        return "early"
    if re.search(r"\bform\b", title) and re.search(r"does nothing|nothing happens|no handler|no action", text):
        return "form"
    return None


# ---------- Finding the new steps ----------

def step_names(step):
    """Names that stay the same between scans, even when the AI changes its words."""
    source = step["source"]
    if source.startswith("scanner: "):
        found = source.removeprefix("scanner: ").split("; ")
        return {re.sub(r"\d+", "", f"{step['file']} | {title}") for title in found}
    return {f"{step['file']} | AI | {pick_story(step)}"}


def later_names(lists):
    """The same kind of names, for the scanner's "for later" list."""
    names = set()
    for heading, items, _ in lists:
        if heading.startswith("Also found"):
            for title, files in re.findall(r"^\[\w+\] (.+) \(`(.+)`\)$", "\n".join(items), re.M):
                names |= {re.sub(r"\d+", "", f"{file} | {title}") for file in files.split(", ")}
    return names


def find_new(project, steps, lists, text):
    """Return the numbers of the steps that were not in any earlier roadmap."""
    seen = json.loads(SEEN.read_text(encoding="utf-8")) if SEEN.exists() else {}
    before = seen.get(project)
    version = hashlib.sha256(text.encode()).hexdigest()
    if before and before["version"] == version:
        return set(before["new"])  # same roadmap as last time, so keep the same signs

    known = set(before["known"]) if before else set()
    # On the first run everything would be new, so mark nothing
    new = [step["number"] for step in steps if before and not step_names(step) <= known]
    for step in steps:
        known |= step_names(step)
    known |= later_names(lists)
    seen[project] = {"version": version, "known": sorted(known), "new": new}
    SEEN.write_text(json.dumps(seen, indent=2), encoding="utf-8")
    return set(new)


# ---------- Building the page ----------

def to_html(text):
    """Make text safe for a page, then turn `code` and **bold** into tags."""
    text = escape(text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    return re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)


def draw_level(name, level):
    """Draw a small meter with one, two or three bars filled."""
    filled = {"low": 1, "medium": 2, "high": 3}.get(level, 0)
    bars = "".join(f'<i class="{"on" if place < filled else ""}"></i>' for place in range(3))
    return f'<span class="level"><span class="bars" aria-hidden="true">{bars}</span>{escape(level.capitalize())} {name}</span>'


def draw_story(name):
    """Draw the "Today" and "After the fix" rows."""
    if not name:
        return ""
    rows = []
    for style, heading, scenes in (("bad", "Today", STORIES[name][1]), ("good", "After the fix", STORIES[name][2])):
        cells = "".join(f'<li><svg viewBox="0 0 24 24" aria-hidden="true">{ICONS[icon]}</svg><span>{escape(words)}</span></li>'
                        for icon, words in scenes)
        rows.append(f'<div class="{style}"><h3>{heading}</h3><ol>{cells}</ol></div>')
    return f'<div class="story">{"".join(rows)}</div>'


def make_step(step, is_new, is_open):
    story = pick_story(step)
    kind = STORIES[story][0] if story else "Code"
    marks = '<b class="new">New</b>' if is_new else ""
    if "please check" in step["source"]:
        marks += '<span class="check">Please check</span>'
    extra = f"<li><b>Do first:</b> {to_html(step['first'])}</li>" if step["first"] else ""
    extra += f"<li><b>Found by:</b> {to_html(step['source'])}</li>"
    if step["note"]:
        extra += f"<li><b>Second check:</b> {to_html(step['note'])}</li>"
    return f"""<details id="step-{step['number']}"{" open" if is_open else ""}>
<summary><span class="num">{step['number']}</span><span class="name"><h2>{to_html(step['title'])}</h2>
<span class="meta"><span>{kind}</span><code>{escape(step['file'])}</code>{marks}</span></span>
<span class="levels">{draw_level("impact", step["impact"])}{draw_level("effort", step["effort"])}</span></summary>
<div class="body">{draw_story(story)}
<div class="text"><section><h3>Why it matters</h3><p>{to_html(step['why'])}</p></section>
<section><h3>How to fix it</h3><p>{to_html(step['what'])}</p></section>
<section><h3>Done when</h3><p>{to_html(step['done'])}</p></section></div>
<ul class="extra">{extra}</ul></div></details>"""


def make_page(project, steps, lists, new, date):
    if steps:
        title = f"{project} roadmap"
        facts = [(len(steps), "steps"),
                 (sum(step["impact"] == "high" for step in steps), "high impact"),
                 (sum(step["effort"] == "low" for step in steps), "low effort"),
                 (sum("please check" in step["source"] for step in steps), "to double-check")]
        if new:
            facts.append((len(new), "new"))
        intro = "Start at the top. The steps are in the order they should be done."
    else:
        title, facts = f"No known problems found in {project}", []
        intro = "That doesn't prove the project is secure."
    # Two groups: what to do first, and what can wait
    drawn = "\n".join(make_step(step, step["number"] in new, place == 0)
                      for place, step in enumerate(steps) if not step["later"])
    waiting = "\n".join(make_step(step, step["number"] in new, False) for step in steps if step["later"])
    if waiting:
        drawn += f'</div><h2 class="group">For later</h2><div class="steps">{waiting}'
    numbers = "".join(f"<li><b>{number}</b>{words}</li>" for number, words in facts)
    others = "".join(f"<section><h2>{to_html(name)}</h2><ul>{''.join(f'<li>{to_html(item)}</li>' for item in items)}</ul></section>"
                     for name, items, _ in lists if items)
    return (TEMPLATE.replace("{{name}}", escape(f"{project} roadmap"))
            .replace("{{title}}", escape(title)).replace("{{intro}}", intro).replace("{{date}}", date)
            .replace("{{facts}}", f'<ul class="facts">{numbers}</ul>' if facts else "")
            .replace("{{button}}", '<button id="all" type="button">Expand all</button>' if steps else "")
            .replace("{{steps}}", drawn)
            .replace("{{others}}", f'<div class="others">{others}</div>' if others else ""))


TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{{name}}</title>
<meta name="claude:search" content="A clean, ordered list of repairs for a code project. Each row opens to show a small today and after diagram, why it matters, how to fix it and when it is done. Looks like an issue tracker. Also known as a code health report or audit.">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600&family=Geist+Mono&display=swap">
<style>
:root{color-scheme:light dark;--bg:light-dark(#fff,#0e0f11);--ink:light-dark(#111315,#eceef0);--soft:light-dark(#5c636a,#9ba3ab);--line:light-dark(#e3e5e8,#292c30);
--tint:light-dark(#f6f7f8,#17191c);--accent:light-dark(#1f4fd8,#8aa9ff);--bad:light-dark(#c0272d,#ff8a85)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Geist,"Segoe UI",system-ui,sans-serif;overflow-x:clip}
.page{max-width:1080px;margin:auto;padding:clamp(32px,6vw,72px) max(4vw,16px) 64px}
h1{font-size:clamp(32px,5vw,44px);line-height:1.08;font-weight:600;letter-spacing:-.025em;margin:0 0 10px;text-wrap:balance}
.intro{margin:0;color:var(--soft);max-width:60ch}
.facts{display:flex;flex-wrap:wrap;gap:20px 44px;list-style:none;margin:32px 0 0;padding:0;font-size:14px;color:var(--soft)}
.facts b{display:block;font-size:30px;line-height:1.1;font-weight:500;letter-spacing:-.02em;color:var(--ink);font-variant-numeric:tabular-nums}
.bar{display:flex;justify-content:space-between;align-items:center;gap:16px;margin-top:36px;font-size:14px;color:var(--soft)}
button{font:500 14px/1 Geist,"Segoe UI",sans-serif;color:var(--ink);background:var(--bg);border:1px solid var(--line);border-radius:8px;min-height:44px;padding:0 16px;cursor:pointer}button:hover{background:var(--tint)}
.steps{margin-top:12px;border-top:1px solid var(--line)}details{border-bottom:1px solid var(--line)}
summary{display:grid;grid-template-columns:32px minmax(0,1fr) auto;gap:4px 16px;align-items:start;padding:18px 8px;cursor:pointer;list-style:none}
summary::-webkit-details-marker{display:none}summary:hover{background:var(--tint)}
.num{color:var(--soft);font-variant-numeric:tabular-nums;line-height:1.4;font-size:17px}[open] .num{color:var(--accent);font-weight:600}
h2{font-size:17px;line-height:1.4;font-weight:500;margin:0;overflow-wrap:anywhere}
.meta{display:flex;flex-wrap:wrap;align-items:center;gap:2px 14px;margin-top:4px;font-size:14px;color:var(--soft)}
code{font:13px/1.5 "Geist Mono",Consolas,monospace;overflow-wrap:anywhere}
.new{color:var(--accent);font-weight:600}.check{color:var(--ink);border-bottom:1px dashed var(--soft)}
.levels{display:grid;width:148px;gap:4px;padding-top:3px;font-size:14px;color:var(--soft)}.level{display:flex;align-items:center;gap:10px;white-space:nowrap}
.bars{display:flex;gap:3px}.bars i{width:12px;height:4px;border-radius:2px;background:var(--line)}.bars .on{background:var(--ink)}
.body{padding:6px 8px 32px 56px}
.story{border:1px solid var(--line);border-radius:12px;padding:4px 24px}
.story>div{display:grid;grid-template-columns:104px minmax(0,1fr);align-items:center;padding:20px 0}.story>div+div{border-top:1px solid var(--line)}
h3{font-size:14px;font-weight:600;margin:0 0 4px}.story h3{margin:0;font-weight:500;color:var(--soft)}
.story ol{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:40px;list-style:none;margin:0;padding:0}
.story li{position:relative;display:flex;align-items:center;gap:12px;font-size:14px;line-height:1.35}
.story li+li::before{content:"";position:absolute;left:-30px;top:50%;width:16px;height:1px;background:var(--soft)}
.story li+li::after{content:"";position:absolute;left:-20px;top:calc(50% - 3px);width:6px;height:6px;border:solid var(--soft);border-width:1px 1px 0 0;transform:rotate(45deg)}
.story svg{flex:none;width:24px;height:24px;fill:none;stroke:currentColor;stroke-width:1.5;stroke-linecap:round;stroke-linejoin:round}
.bad li:last-child{color:var(--bad);font-weight:500}.good li:nth-child(2){color:var(--accent);font-weight:500}
.text{display:grid;gap:20px 36px;margin-top:24px}.text p{margin:0;font-size:15px;overflow-wrap:anywhere;max-width:68ch}
.extra{list-style:none;margin:22px 0 0;padding:0;font-size:14px;color:var(--soft)}.extra b{font-weight:500;color:var(--ink)}
.others{display:grid;gap:28px 48px;margin-top:48px}.others h2{font-weight:600;margin-bottom:8px}.others ul{margin:0;padding-left:18px;font-size:15px}.others li{margin-bottom:6px;overflow-wrap:anywhere}
.group{font-size:20px;font-weight:600;letter-spacing:-.01em;margin:48px 0 0}
.foot{margin:48px 0 0;font-size:14px;color:var(--soft)}:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
@media(min-width:860px){.text{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:700px){summary{grid-template-columns:24px minmax(0,1fr);gap:4px 12px;padding-inline:0}.levels{grid-column:2;width:auto;display:flex;flex-wrap:wrap;gap:4px 20px}.body{padding:4px 0 28px}
.story{padding:0 16px}.story>div{grid-template-columns:minmax(0,1fr);gap:14px;padding:16px 0}.story ol{gap:22px}.story li{flex-direction:column;align-items:flex-start;gap:8px}
.story li+li::before{left:-18px;top:12px;width:10px}.story li+li::after{left:-13px;top:9px}}
</style></head><body><div class="page">
<h1>{{title}}</h1><p class="intro">{{intro}}</p>{{facts}}
<div class="bar"><span>Scanned {{date}}</span>{{button}}</div>
<div class="steps">{{steps}}</div>{{others}}
<p class="foot">The scanner found the facts, and AI ranked and explained them.</p></div>
<script>{const all=document.getElementById("all"),rows=[...document.querySelectorAll("details")];
const label=()=>{if(all)all.textContent=rows.every(r=>r.open)?"Collapse all":"Expand all"};
if(all)all.addEventListener("click",()=>{const open=!rows.every(r=>r.open);rows.forEach(r=>r.open=open);label()});
rows.forEach(r=>r.addEventListener("toggle",label))}</script>
</body></html>
"""


def main():
    if not ROADMAP.exists():
        sys.exit("ROADMAP.md is missing. Run main.py first.")
    text = ROADMAP.read_text(encoding="utf-8")
    project, steps, lists = read_roadmap(text)
    new = find_new(project, steps, lists, text)
    made = datetime.fromtimestamp(ROADMAP.stat().st_mtime)
    date = f"{made:%B} {made.day}, {made.year}"
    PAGE.write_text(make_page(project, steps, lists, new, date), encoding="utf-8")
    print(f"{len(steps)} steps drawn in {PAGE.name} ({len(new)} new). Open it in a browser.")


if __name__ == "__main__":
    main()
