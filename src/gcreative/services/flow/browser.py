import re
from contextlib import contextmanager
from urllib.parse import parse_qs, urlsplit

from gcreative.browser.bridge import Bridge
from gcreative.errors import GCreativeError

from .protocol import APP, HOME, IMAGE_UPSCALE, VIDEO_RPCS, check, price, started, uid


@contextmanager
def page_for(profile, project_id, workflow_id="", compact=False, scene=False):
    from playwright.sync_api import Error

    path = "/project/" + uid(project_id)
    if workflow_id:
        path += ("/scene/" if scene else "/edit/") + uid(workflow_id)
    try:
        with Bridge(profile) as bridge:
            page = bridge.context.new_page()
            page.set_default_timeout(10000)
            width, height = (780, 800) if compact else (1440, 1000)
            page.set_viewport_size({"width": width, "height": height})
            page.goto(HOME.rstrip("/") + path + "?hl=en", wait_until="domcontentloaded")
            button(page, "Back button to go to previous page" if workflow_id else "Add media menu").wait_for(
                timeout=25000
            )
            check(urlsplit(page.url).path == path, "Flow did not open the requested project or editor.")
            if button(page, "Hide").is_visible():
                button(page, "Hide").click()
            yield page
    except Error:
        raise GCreativeError(
            "Flow UI unavailable or timed out. Check project history before retrying."
        ) from None


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def response_for(page, ids, action):
    def matches(r):
        url = urlsplit(r.url)
        return (
            url.hostname == "flow.google.com"
            and url.path == APP + "/data/batchexecute"
            and bool(ids.intersection(parse_qs(url.query).get("rpcids", [""])[0].split(",")))
        )

    with page.expect_response(matches, timeout=60000) as event:
        action()
    result = event.value
    check(result.ok, "Flow rejected the action. Check the project before retrying.")
    return result.text()


def radio(page, name):
    option = page.get_by_role("radio", name=name, exact=True)
    if not option.is_checked():
        option.click()
        page.wait_for_timeout(350)
    check(option.is_checked(), "Flow did not select the requested option.")


def open_settings(page):
    button(page, "Settings trigger").click()
    page.get_by_role("link", name=re.compile(r"^[\d,]+ credits?$")).wait_for()
    page.wait_for_timeout(350)


def close_settings(page):
    page.keyboard.press("Escape")
    page.get_by_role("link", name=re.compile(r"^[\d,]+ credits?$")).wait_for(state="hidden")


def attach(page, opener, name):
    button(page, opener).click()
    options = page.get_by_role("listbox", name="Asset list").get_by_role(
        "option",
        name=re.compile(
            "^" + re.escape(name) + r"(?: (?:Image|Video|Voice|Avatar|Character|Style))?$", re.IGNORECASE
        ),
    )
    options.first.wait_for()
    check(options.count() == 1, "Ambiguous ingredient name. Choose a uniquely named asset.")
    options.click()
    page.wait_for_timeout(400)
    if button(page, "Add to prompt").is_visible():
        button(page, "Add to prompt").click()
    page.get_by_role("listbox", name="Asset list").wait_for(state="hidden")


def configure(page, mode, model, aspect, resolution, seconds, thinking, variants):
    if mode in ("image", "video", "frames", "ingredients"):
        radio(page, "Image" if mode == "image" else "Video")
        if mode != "image":
            radio(page, "Frames" if mode == "frames" else "Ingredients")
    if model:
        select = button(page, "Select model family")
        if (
            select.inner_text().splitlines()[0].strip().removeprefix("🍌 ").casefold()
            != model.removeprefix("🍌 ").casefold()
        ):
            select.click()
            page.get_by_role(
                "menuitem",
                name=re.compile("^(?:🍌 )?" + re.escape(model.removeprefix("🍌 ")) + "$", re.IGNORECASE),
            ).click()
            page.wait_for_timeout(450)
    if aspect:
        if page.get_by_role("radio", name=aspect, exact=True).count():
            radio(page, aspect)
        else:
            page.get_by_role("button", name=re.compile("^Aspect ratio")).click()
            page.get_by_text(aspect, exact=True).last.click()
    if resolution:
        radio(page, resolution.lower())
    if thinking:
        radio(page, thinking.capitalize())
    if seconds:
        check(1 <= seconds <= 15, "Invalid duration.")
        slider = page.get_by_role("slider", name=re.compile("length", re.IGNORECASE))
        if slider.count():
            slider.press("Home")
            for _ in range(15):
                page.wait_for_timeout(150)
                if page.get_by_text(re.compile(r"\b" + str(seconds) + r" sec\b", re.IGNORECASE)).count():
                    break
                slider.press("ArrowRight")
            else:
                raise GCreativeError("Duration unavailable for this model.")
        else:
            radio(page, str(seconds) + "s")
    if mode not in ("image-edit", "extend"):
        radio(page, f"x{variants}")
    page.wait_for_timeout(550)


def generate(
    profile,
    project_id,
    mode,
    prompt,
    model,
    aspect,
    resolution,
    seconds,
    thinking,
    workflow_id,
    first_frame,
    last_frame,
    ingredients,
    max_credits,
    preview,
    variants,
):
    root = mode in ("image", "video", "frames", "ingredients")
    check(
        1 <= variants <= 4 and (root or variants == 1),
        "Choose one to four outputs, or one for edits and extensions.",
    )
    check(root or mode in ("extend", "image-edit"), "Unknown mode.")
    check(bool(workflow_id) != root, "Supply a workflow ID only for image-edit or extend.")
    check(
        (mode == "frames") == bool(first_frame) and (not last_frame or first_frame),
        "Frames require a start image.",
    )
    check(
        not ingredients or mode in ("ingredients", "image", "image-edit", "extend"),
        "Incompatible ingredients.",
    )
    check(mode != "ingredients" or ingredients, "Supply at least one ingredient.")
    check(prompt.strip() or preview, "A prompt is required.")
    with page_for(profile, project_id, workflow_id, compact=root) as page:
        if mode == "image-edit":
            if not button(page, "Settings trigger").is_visible():
                button(page, "Edit").click()
        elif mode == "extend":
            button(page, "Add clip").click()
            page.get_by_role("menuitem", name="Extend", exact=True).click()
        open_settings(page)
        configure(page, mode, model, aspect, resolution, seconds, thinking, variants)
        close_settings(page)
        if first_frame:
            attach(page, "Start", first_frame)
        if last_frame:
            attach(page, "End", last_frame)
        for name in ingredients:
            attach(page, "Add ingredients to the prompt box", name)
        if prompt:
            editor = page.locator(".ProseMirror").last
            editor.click()
            page.keyboard.press("Control+End")
            page.keyboard.insert_text(prompt)
        open_settings(page)
        if root:
            check(
                page.get_by_role("radio", name=f"x{variants}", exact=True).is_checked(),
                "Flow changed the output count.",
            )
            kind = "Image" if mode == "image" else "Video"
            check(page.get_by_role("radio", name=kind, exact=True).is_checked(), "Flow changed media type.")
        selected = button(page, "Select model family")
        actual = selected.inner_text().splitlines()[0].strip() if selected.count() else None
        if model:
            check(
                actual and actual.removeprefix("🍌 ").casefold() == model.removeprefix("🍌 ").casefold(),
                "Flow changed the model.",
            )
        if seconds:
            check(
                re.search(r"\b" + str(seconds) + "s", button(page, "Settings trigger").inner_text()),
                "Flow changed the duration.",
            )
        if resolution:
            check(
                page.get_by_role("radio", name=resolution.lower(), exact=True).is_checked(),
                "Flow changed the resolution.",
            )
        quote = page.get_by_role("link", name=re.compile(r"^[\d,]+ credits?$")).inner_text()
        cost = price(quote, float("inf") if preview else max_credits)
        summary = {
            "mode": mode,
            "credits": cost,
            "model": actual,
            "settings": button(page, "Settings trigger").inner_text(),
        }
        if preview:
            return summary
        close_settings(page)
        ids = {"Z9cAtf", "ogiZ0b"} if mode.startswith("image") else VIDEO_RPCS
        text = response_for(page, ids, button(page, "Start generation").click)
        return {**summary, **started(text, ids, project_id)}


def upload(profile, project_id, path):
    with page_for(profile, project_id) as page:
        button(page, "Add media menu").click()
        with page.expect_file_chooser() as event:
            page.get_by_role("menuitem", name="Upload", exact=True).click()
        ids = {"maseQ"}
        text = response_for(page, ids, lambda: event.value.set_files(str(path)))
        return started(text, ids, project_id)


def sharing(profile, project_id, workflow_id):
    with page_for(profile, project_id, workflow_id) as page:
        page.get_by_role("button", name=re.compile("^Share( media)?$")).click()
        dialog = page.get_by_role("dialog", name="Share", exact=True)
        dialog.wait_for()
        return {
            "workflow_id": workflow_id,
            "anyone_with_link": dialog.get_by_text(re.compile("Anyone with this link")).count() > 0,
            "copy_link_available": button(dialog, "Copy link").count() > 0,
        }


def upscale(profile, project_id, workflow_id, quality, allow_unquoted):
    check(quality in ("2k", "4k", "720p", "1080p"), "Unsupported upscale size.")
    with page_for(profile, project_id, workflow_id) as page:
        button(page, "Download media").click()
        item = page.get_by_role("menuitem", name=re.compile("^" + quality + r"\s+Upscaled", re.IGNORECASE))
        item.wait_for()
        check(item.is_enabled(), "This size is unavailable on the current plan.")
        check(allow_unquoted, "The upscale menu has no credit quote. Set allow_unquoted only if authorized.")
        ids = IMAGE_UPSCALE | {"p0UkFb"}
        return started(response_for(page, ids, item.click), ids, project_id)


def video_edit(profile, project_id, workflow_id, prompt, allow_unquoted):
    check(allow_unquoted, "Video edit has no credit quote. Set allow_unquoted only if authorized.")
    check(prompt.strip(), "A prompt is required.")
    with page_for(profile, project_id, workflow_id) as page:
        editor = page.get_by_role("textbox", name=re.compile("^Describe how to edit this video"))
        editor.fill(prompt)
        ids = {"jIps6"}
        return started(response_for(page, ids, button(page, "Start generation").click), ids, project_id)


def create_tool(profile, project_id, prompt):
    from playwright.sync_api import Error

    pid = uid(project_id)
    base = HOME + "project/" + pid + "/"
    try:
        with Bridge(profile) as bridge:
            page = bridge.context.new_page()
            page.set_viewport_size({"width": 1440, "height": 1000})
            page.goto(base + "create-tool?hl=en", wait_until="domcontentloaded")
            label = page.get_by_text("Creating tools does not currently cost credits.", exact=True)
            label.wait_for(timeout=20000)
            page.locator(".ProseMirror").fill(prompt)
            check(label.is_visible(), "Flow no longer confirms free tool creation.")
            channel = "https://aisandbox-pa-webchannel.clients6.google.com/v1/flowAppletAgent/streamAppletAgentChat/channel"
            with page.expect_response(lambda r: r.url.split("?")[0] == channel and r.ok, timeout=30000):
                button(page, "Start generation").click()
            page.wait_for_url(re.compile(re.escape(base) + r"tool/[a-f0-9-]{36}"), timeout=30000)
            return {"tool_id": uid(urlsplit(page.url).path.split("/")[-1]), "project_id": pid}
    except Error:
        raise GCreativeError("Tool build unconfirmed. Check My tools before retrying.") from None
