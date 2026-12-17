"""Check GitHub navigation, local diagrams and the offline viewer in both languages."""
import json
import re
from PIL import Image

from fixture import Results, make_sandbox, pump, start_app
from user_guide import GUIDE, chapters, matches

results = Results("guide")
for lang in ("sv", "en"):
    parts = chapters(lang)
    doc = (GUIDE / (lang + ".md")).read_text(encoding="utf-8")
    headings = [p.title.lower().replace(" ", "-") for p in parts]
    results.check("contents " + lang, len(parts) == 19 and headings == re.findall(r"\]\(#([^)]+)\)", doc))
    for part in parts:
        with Image.open(part.image) as image:
            assert image.size == (1280, 420)
            image.verify()
        assert part.body.startswith("### ") and part.caption
    results.check("search by title and content " + lang,
                  matches(parts, "ZIP")[0] == 6 and 8 in matches(parts, "df -h")
                  and matches(parts, "not-a-guide-term") == [])

    settings = make_sandbox("guide_" + lang)
    settings.with_name("window.json").write_text(json.dumps({"language": lang}), encoding="utf-8")
    root, app = start_app(settings, visible=True)
    root.focus_force()
    pump(root)
    root.event_generate("<F1>")
    pump(root)
    window = app.guide
    results.check("F1 opens offline help " + lang, app.help_button.winfo_ismapped()
                  and window.winfo_viewable() and window.grab_current() is None
                  and window.heading.cget("text") == parts[0].title)
    for i, part in enumerate(parts):
        window.select(i)
        root.update()
        assert window.active == i and window.body.image_names() == ("diagram",)
        assert window.heading.cget("text") == part.title and window.body.index("end") != "2.0"
    app.help_button.invoke()
    results.check("reuse window " + lang, app.guide is window)
    window.query.set("zip")
    pump(root)
    results.check("search highlights " + lang, window.active == 6 and window.body.tag_ranges("match"))
    window.query.set("no-matching-chapter")
    results.check("empty state " + lang, not window.rows and window.next.instate(["disabled"]))
    window.escape(None)
    window.next.invoke()
    pump(root)
    results.check("next " + lang, window.active == 1)
    window.prev.invoke()
    window.geometry("760x510")
    pump(root)
    results.check("resize " + lang, window.active == 0 and 1 < window.photo.width() < window.body.winfo_width())
    window.destroy()
    app.help_button.invoke()
    pump(root)
    results.check("reopen without errors " + lang, app.guide is not window and not app.errors, app.errors)
    root.destroy()

results.finish()
