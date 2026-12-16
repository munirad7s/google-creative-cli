import base64
import mimetypes
import re
import tempfile

from gcreative import paths, safety
from gcreative.errors import GCreativeError

from .protocol import field, guard


def clean(value):
    if not isinstance(value, str):
        return None
    return re.sub(
        r"AIza[\w-]{35}|ya29\.[\w.-]+|![\w.-]{60,}|(?i:Bearer|SAPISID\w*HASH) \S+",
        "[redacted]",
        value,
    )


def resource(value, collection):
    ident = value.removeprefix(collection + "/")
    if not re.fullmatch(r"[\w.-]+", ident) or ident in (".", ".."):
        raise GCreativeError(f"Expected a {collection} resource ID.")
    return f"{collection}/{ident}"


def rows(data, column=0):
    items = field(data, column, [])
    if not isinstance(items, list) or not all(isinstance(item, list) for item in items):
        raise GCreativeError("Unexpected Studio list response.")
    return items


def pages(call, method, args, index):
    seen = set()
    while True:
        response = call(method, args)
        yield from rows(response)
        cursor = field(response, 1)
        if not cursor:
            return
        if not isinstance(cursor, str) or cursor in seen or len(seen) >= 999:
            raise GCreativeError("Unexpected Studio pagination. Results incomplete.")
        seen.add(cursor)
        args = args + [None] * (index + 1 - len(args))
        args[index] = cursor


def nonempty(text):
    if not isinstance(text, str) or not text.strip():
        raise GCreativeError("Provide nonempty text.")
    return text


def display_name(name):
    if not isinstance(name, str) or not name.strip() or re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", name):
        raise GCreativeError("Provide a nonempty single-line name without control characters.")
    return name.strip()


def attachment(path):
    return safety.upload_file(path, "image", "audio", "video", "document")


def _summary(row):
    info = field(row, 4)
    return {
        "prompt_id": field(row, 0),
        "title": clean(field(info, 0)),
        "description": clean(field(info, 1)),
        "model": field(field(row, 3), 2),
        "modified": field(field(info, 4), 0),
        "created": field(field(info, 4), 1),
        "owned": field(field(info, 2), 1) == 1,
        "capabilities": field(info, 5, []),
    }


def _thread(data):
    def chunks(index):
        return [
            {
                "role": field(c, 8),
                "text": clean(field(c, 0)),
                "tokens": field(c, 18),
                "attachment": any(field(c, i) is not None for i in (1, 2, 3, 4, 5, 6, 7)),
            }
            for c in rows(data, index)
            if not field(c, 19)
        ]

    return {"turns": chunks(0), "draft": chunks(1)}


def _instruction(row):
    if not field(row, 0):
        raise GCreativeError("Missing saved instruction.")
    return {"instruction_id": row[0], "title": clean(field(row, 1)), "text": clean(field(row, 2))}


class Library:
    def model_get(self, model: str) -> dict:
        """Read a model by catalog ID, including defaults and supported methods. No credits."""
        name = resource(model, "models")
        r = self._call("GetModel", [name])
        if field(r, 0) != name:
            raise GCreativeError("Unexpected model response.")
        return {
            "model": name,
            "version": field(r, 2),
            "name": field(r, 3),
            "description": field(r, 4),
            "input_limit": field(r, 5),
            "output_limit": field(r, 6),
            "methods": field(r, 7, []),
            "temperature": field(r, 8),
            "top_p": field(r, 9),
            "top_k": field(r, 10),
        }

    def model_quota(self, model: str) -> dict:
        """Check model quota by model ID. Empty means unspecified. No credits."""
        name = resource(model, "models")
        response = self._call("GetModelQuota", [name])
        return {"model": name, "limits": [v if isinstance(v, (int, float)) else None for v in response]}

    def token_count(
        self,
        model: str,
        prompt: str,
        history: list[str] | None = None,
        system: str = "",
        attachments: list[str] | None = None,
    ) -> dict:
        """Count tokens in a prompt, optional user/model history pairs, system text and local files. No credits."""
        name = resource(model, "models")
        history = history or []
        if len(history) % 2:
            raise GCreativeError("History requires user/model pairs.")
        contents = [
            [[[None, nonempty(t)]], "model" if i % 2 else "user"] for i, t in enumerate([*history, prompt])
        ]
        for path in attachments or []:
            file = attachment(path)
            mime = mimetypes.guess_type(file)[0] or "application/octet-stream"
            contents[-1][0].append([None, None, [mime, base64.b64encode(file.read_bytes()).decode()]])
        args = [name, contents]
        if system or attachments:
            request = [name, contents]
            if system:
                request += [None, None, None, [[[None, nonempty(system)]], "user"]]
            args = [name, None, request]
        total = field(self._call("CountTokens", args), 0)
        if not isinstance(total, int):
            raise GCreativeError("Studio returned no token count.")
        return {"model": name, "tokens": total}

    def prompt_list(self, search: str = "") -> list:
        """List saved prompts and chats with optional title search. No credits."""
        return [
            _summary(r)
            for r in pages(self._call, "ListPrompts", [100], 1)
            if search.casefold() in field(field(r, 4), 0, "").casefold()
        ]

    def _prompt(self, prompt_id):
        name = resource(prompt_id, "prompts")
        r = self._call("GetPrompt", [name])
        if field(r, 0) != name:
            raise GCreativeError("Unexpected prompt response.")
        return r

    def prompt_get(self, prompt_id: str) -> dict:
        """Read saved prompt text, settings and chat turns by prompt ID. Private content. No credits."""
        row = self._prompt(prompt_id)
        config = field(row, 3)
        return {
            **_summary(row),
            "system": clean(field(field(row, 12), 0)),
            "temperature": field(config, 0),
            "top_p": field(config, 4),
            "top_k": field(config, 5),
            "max_tokens": field(config, 6),
            **_thread(field(row, 13)),
            "comparisons": [
                {
                    **_thread(field(x, 0)),
                    "model": field(field(x, 1), 2),
                    "system": clean(field(field(x, 2), 0)),
                }
                for x in rows(field(row, 14))
            ],
        }

    def prompt_create(self, name: str, prompt: str, model: str, system: str = "") -> dict:
        """Save a draft with a title, prompt, model and optional system instructions. No generation or credits."""
        draft = [None] * 14
        draft[3] = [None, None, resource(model, "models")]
        draft[4] = [display_name(name)]
        if system:
            draft[12] = [nonempty(system)]
        draft[13] = [None, [[nonempty(prompt)] + [None] * 7 + ["user"]]]
        row = self._call("CreatePrompt", [draft])
        if not field(row, 0):
            raise GCreativeError("Studio returned no prompt ID.")
        return {"prompt_id": row[0]}

    def _owned_prompt(self, prompt_id, confirm):
        name = resource(prompt_id, "prompts")
        guard(confirm, name)
        row = self._prompt(name)
        if not _summary(row)["owned"]:
            raise GCreativeError("You must own this prompt.")
        return row

    def prompt_rename(self, prompt_id: str, name: str, confirm: str) -> dict:
        """Rename your saved prompt. Repeat the full prompts/ID in confirm. No credits."""
        name = display_name(name)
        row = self._owned_prompt(prompt_id, confirm)
        row[4][0] = name
        self._call("UpdatePrompt", [row])
        updated = self._prompt(prompt_id)
        if field(field(updated, 4), 0) != name:
            raise GCreativeError("Rename was not confirmed.")
        return _summary(updated)

    def prompt_delete(self, prompt_id: str, confirm: str) -> dict:
        """Delete your saved prompt and its chat. Repeat prompts/ID in confirm. There is no undo command. No credits."""
        name = self._owned_prompt(prompt_id, confirm)[0]
        self._call("DeletePrompt", [name])
        return {"deleted": name}

    def instruction_list(self) -> list:
        """List saved system instruction IDs, titles and text. No arguments or credits."""
        return [_instruction(r) for r in rows(self._call("ListSavedSystemInstructions"))]

    def _instruction_row(self, instruction_id):
        row = field(self._call("GetSavedSystemInstruction", [instruction_id]), 0)
        if field(row, 0) != instruction_id:
            raise GCreativeError("Instruction ID mismatch.")
        return row

    def instruction_get(self, instruction_id: str) -> dict:
        """Read a saved system instruction by ID. No credits."""
        return _instruction(self._instruction_row(instruction_id))

    def instruction_create(self, name: str, text: str) -> dict:
        """Save a named system instruction. No generation or credits."""
        data = self._call("CreateSavedSystemInstruction", [[None, display_name(name), nonempty(text)]])
        return _instruction(field(data, 0))

    def instruction_update(self, instruction_id: str, text: str, confirm: str) -> dict:
        """Overwrite a saved system instruction's text. Repeat its full ID in confirm. No credits."""
        guard(confirm, instruction_id)
        row = self._instruction_row(instruction_id)
        row[2] = nonempty(text)
        return _instruction(field(self._call("UpdateSavedSystemInstruction", [row]), 0))

    def instruction_delete(self, instruction_id: str, confirm: str) -> dict:
        """Delete a saved system instruction. Repeat its full ID in confirm. There is no undo command. No credits."""
        guard(confirm, instruction_id)
        self._instruction_row(instruction_id)
        self._call("DeleteSavedSystemInstruction", [instruction_id])
        return {"deleted": instruction_id}

    def code_templates(self) -> list:
        """Read Get code template and language IDs from Studio. No arguments or credits."""
        return [
            {"type": field(r, 0), "language": field(r, 1), "template": clean(field(r, 2))}
            for r in rows(self._call("GetGetcodeTemplates"), 1)
        ]

    def code_export(self, model: str, prompt: str, settings: str = "{}") -> dict:
        """Export a Python generate_content sample with optional JSON config. No execution or credits."""
        import json

        try:
            config = json.loads(settings)
        except ValueError:
            raise GCreativeError("Expected JSON generation config.") from None
        if not isinstance(config, dict) or clean(settings) != settings:
            raise GCreativeError("Use a JSON object without credentials.")
        name = resource(model, "models").split("/")[1]
        source = (
            "from google import genai\n\nclient = genai.Client()\n"
            f"response = client.models.generate_content(model={name!r}, contents={nonempty(prompt)!r}, "
            f"config={config!r})\nprint(response.text)\n"
        )
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", suffix=".py", prefix="studio-", dir=paths.downloads_dir(), delete=False
        ) as f:
            f.write(source)
        return {"path": f.name}

    def sample_list(self, search: str = "") -> list:
        """Browse bundled public playground sample IDs by optional substring. No generations or credits."""
        samples = [
            "audio-campfire-story",
            "audio-diarization",
            "audio-movie-dialogue",
            "audio-movie-scene-script",
            "audio-podcast-transcript",
            "audio-prompting-best-practices",
            "audio-storyteller",
            "audio-voice-assistant",
            "blog-post-creator",
            "gempix-bouquet-image-combo",
            "brand-extractor",
            "catchy-article-generator",
            "classify-a-request",
            "cook-helper",
            "gempix-croissant-image-edit",
            "docker-script",
            "gempix-dog-image-story",
            "eclipse-search-grounding",
            "email-writer",
            "extract-to-json",
            "gempix-frog-mug-image-combo",
            "geometry-problem",
            "gempix-happy-birthday-card",
            "hurricane-chart-identification",
            "landmark-json-extractor",
            "list-items-from-image",
            "math-tutor",
            "ml-confusion-matrix",
            "modify-tone-writing-style",
            "news-headlines",
            "object-identifier",
            "opposum-search",
            "panda-to-archaeologist",
            "plant-care",
            "platform-building",
            "gempix-plot-graph",
            "poem-writer",
            "ponderings",
            "gempix-popart-transformations",
            "price-json",
            "product-descriptions",
            "gempix-pup-claymations",
            "python-calculator",
            "quantum-guide",
            "gempix-ramen-recipe-instructions",
            "read-disclaimer",
            "recipe-list-json",
            "recipe-to-json",
            "regexed",
            "research-assistant",
            "scavanger-hunt",
            "scifi-novel-writer",
            "sentiment-analysis-chat",
            "simple-summarizer",
            "gempix-sketch-to-paint",
            "social-media-captioner",
            "storytime",
            "strawberry",
            "summarize-survey-results",
            "gempix-swag-ideas",
            "teach-a-concept",
            "time-complexity",
            "trip-recommendations",
            "unit-testing",
            "video-qa",
            "weather-search",
            "welcome-message",
            "what-shape-comes-next",
            "which-is-bigger",
            "worksheet-generator",
        ]
        return [s for s in samples if search.casefold() in s.casefold()]

    def sample_get(self, sample_id: str) -> dict:
        """Read a public playground sample by ID, including turns. No generations or credits."""
        response = self._call("GetSample", [resource(sample_id, "samples")])
        r = field(response, 1)
        if not r:
            raise GCreativeError("No sample returned.")
        return {
            "id": field(response, 0),
            "title": clean(field(field(r, 4), 0)),
            "description": clean(field(field(r, 4), 1)),
            **_thread(field(r, 13)),
        }

    def model_starters(self, model: str) -> list:
        """List model-specific starter cards by catalog ID. No generations or credits."""
        data = self._call("GetEmptyStateConfig", [resource(model, "models")])
        return [{"name": clean(field(r, 1)), "description": clean(field(r, 2))} for r in rows(data, 1)]

    def notice_list(self) -> list:
        """List Studio's announcement text without opening links or claiming offers. No arguments or credits."""
        return [
            {"title": clean(field(r, 0)), "text": clean(field(r, 1))} for r in rows(self._call("ListPromos"))
        ]
