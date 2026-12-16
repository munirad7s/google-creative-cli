import json
from pathlib import Path

import typer

from gcreative.errors import GCreativeError
from gcreative.output import run
from gcreative.services.music import player
from gcreative.services.music.client import FlowMusicClient

app = typer.Typer(help="Google Flow Music (www.flowmusic.app).", no_args_is_help=True)

account_app = typer.Typer(help="Account, credits, plan, models, settings and health.", no_args_is_help=True)
song_app = typer.Typer(help="Songs/clips: generate, edit, stems, export, manage.", no_args_is_help=True)
chat_app = typer.Typer(help="Producer chat sessions.", no_args_is_help=True)
lyrics_app = typer.Typer(help="Lyrics generation and editing.", no_args_is_help=True)
cover_app = typer.Typer(help="Cover art generation, upload, and animation.", no_args_is_help=True)
playlist_app = typer.Typer(help="Playlists.", no_args_is_help=True)
project_app = typer.Typer(help="Projects (folders of sessions).", no_args_is_help=True)
space_app = typer.Typer(help="Interactive Spaces (audio tools/plugins).", no_args_is_help=True)
video_app = typer.Typer(help="Music videos and social videos.", no_args_is_help=True)
library_app = typer.Typer(help="Uploaded audio and reusable sound/vocal/lyrics library.", no_args_is_help=True)
explore_app = typer.Typer(help="Featured clips, playlists, spaces, videos, templates.", no_args_is_help=True)
search_app = typer.Typer(help="Search songs, playlists, and users.", no_args_is_help=True)
user_app = typer.Typer(help="User profiles, follows, and pinned clips.", no_args_is_help=True)
after_hours_app = typer.Typer(help="After Hours generated sessions.", no_args_is_help=True)
player_app = typer.Typer(help="Control the song that is playing: pause, resume, next, prev, stop, now.", no_args_is_help=True)

app.add_typer(account_app, name="account")
app.add_typer(song_app, name="song")
app.add_typer(chat_app, name="chat")
app.add_typer(lyrics_app, name="lyrics")
app.add_typer(cover_app, name="cover")
app.add_typer(playlist_app, name="playlist")
app.add_typer(project_app, name="project")
app.add_typer(space_app, name="space")
app.add_typer(video_app, name="video")
app.add_typer(library_app, name="library")
app.add_typer(explore_app, name="explore")
app.add_typer(search_app, name="search")
app.add_typer(user_app, name="user")
app.add_typer(after_hours_app, name="after-hours")
app.add_typer(player_app, name="player")


def _with_client(profile: str | None, fn):
    def _exec():
        with FlowMusicClient(profile_name=profile) as client:
            return fn(client)

    run(_exec)


@app.command("play")
def play(
    clip_ids: list[str] | None = typer.Argument(None, help="Song IDs to play, in order."),
    playlist: str | None = typer.Option(None, help="Play a playlist by ID."),
    mine: int = typer.Option(0, help="Play your latest N songs (default 20 when nothing else is given)."),
    favorites: int = typer.Option(0, help="Play your latest N liked songs."),
    shuffle: bool = typer.Option(False, help="Shuffle the order."),
    loop: bool = typer.Option(False, help="Repeat the list."),
    background: bool = typer.Option(False, help="Play in the background; control with `gcreative music player`."),
    profile: str | None = typer.Option(None),
):
    """Play songs through the speakers with mpv (keys: space pause, arrows seek, > next, q quit)."""

    def _exec():
        with FlowMusicClient(profile_name=profile) as client:
            tracks = player.resolve_tracks(
                client,
                clip_ids=clip_ids,
                playlist_id=playlist,
                mine=mine or (0 if clip_ids or playlist or favorites else 20),
                favorites=favorites,
            )
        return player.play(tracks, background=background, shuffle=shuffle, loop=loop)

    run(_exec)


def _player_command(action: str, doc: str):
    def command():
        run(lambda: player.control(action))

    command.__doc__ = doc
    player_app.command(action)(command)


for _action, _doc in (
    ("pause", "Pause playback."),
    ("resume", "Resume playback."),
    ("next", "Skip to the next song."),
    ("prev", "Go back to the previous song."),
    ("stop", "Stop playback."),
    ("now", "Show the song that is playing."),
):
    _player_command(_action, _doc)


def _parse_masks(raw: list[str]) -> list[dict[str, float]]:
    masks: list[dict[str, float]] = []
    for item in raw:
        parts = item.split(":")
        if len(parts) != 2:
            raise GCreativeError(f"Invalid mask '{item}'; expected START:END in seconds (e.g. 10:25).")
        try:
            masks.append({"start_s": float(parts[0]), "end_s": float(parts[1])})
        except ValueError:
            raise GCreativeError(f"Invalid mask numbers in '{item}'.") from None
    return masks


# --- account ---


@account_app.command("health")
def account_health(profile: str | None = typer.Option(None)):
    """Check Flow Music backend health and readiness (public)."""
    _with_client(profile, lambda c: c.health())


@account_app.command("me")
def account_me(profile: str | None = typer.Option(None)):
    """Get the signed-in Flow Music user."""
    _with_client(profile, lambda c: c.me())


@account_app.command("credits")
def account_credits(profile: str | None = typer.Option(None)):
    """Get current credit balance and token allowance."""
    _with_client(profile, lambda c: c.credits())


@account_app.command("subscription")
def account_subscription(profile: str | None = typer.Option(None)):
    """Get current subscription tier and billing plan."""
    _with_client(profile, lambda c: c.subscription())


@account_app.command("billing-summary")
def account_billing_summary(
    tz: str = typer.Option("+00:00", help="Timezone offset, e.g. +01:00."),
    profile: str | None = typer.Option(None),
):
    """Get detailed billing summary."""
    _with_client(profile, lambda c: c.billing_summary(tz=tz))


@account_app.command("models")
def account_models(profile: str | None = typer.Option(None)):
    """List available music generation models (e.g. Lyria 4)."""
    _with_client(profile, lambda c: c.models())


@account_app.command("settings")
def account_settings(profile: str | None = typer.Option(None)):
    """Read account settings (custom instructions, memories, safe mode, watermark, after hours)."""
    _with_client(profile, lambda c: c.settings_get())


@account_app.command("persona")
def account_persona(profile: str | None = typer.Option(None)):
    """Read the user's Mono producer persona."""
    _with_client(profile, lambda c: c.persona_get())


@account_app.command("export")
def account_export(profile: str | None = typer.Option(None)):
    """Check status of account data export."""
    _with_client(profile, lambda c: c.account_export())


# --- song ---


@song_app.command("list")
def song_list(
    filter: str | None = typer.Option(None, help="Optional filter: generations, uploads."),
    limit: int = typer.Option(30),
    offset: int = typer.Option(0),
    include_disliked: bool = typer.Option(False),
    profile: str | None = typer.Option(None),
):
    """List your songs/clips."""
    _with_client(
        profile,
        lambda c: c.song_list(filter=filter, limit=limit, offset=offset, include_disliked=include_disliked),
    )


@song_app.command("favorites")
def song_favorites(
    limit: int = typer.Option(30),
    offset: int = typer.Option(0),
    author: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """List liked/favorited songs."""
    _with_client(profile, lambda c: c.song_favorites(limit=limit, offset=offset, author=author))


@song_app.command("user")
def song_user(
    user_id: str,
    limit: int = typer.Option(30),
    offset: int = typer.Option(0),
    public_only: bool = typer.Option(True),
    profile: str | None = typer.Option(None),
):
    """List songs by a specific user ID."""
    _with_client(
        profile, lambda c: c.song_user(user_id, limit=limit, offset=offset, public_only=public_only)
    )


@song_app.command("get")
def song_get(
    clip_id: str,
    public_only: bool = typer.Option(False),
    profile: str | None = typer.Option(None),
):
    """Fetch full details for a single song/clip."""
    _with_client(profile, lambda c: c.song_get(clip_id, public_only=public_only))


@song_app.command("generate")
def song_generate(
    prompt: str = typer.Argument(..., help="Musical style / mood / instrument description."),
    lyrics: str = typer.Option("", help="Custom lyrics text (leave empty for auto-lyrics or instrumental)."),
    title: str = typer.Option("", help="Song title."),
    instrumental: bool = typer.Option(False, help="Generate an instrumental track with no vocals."),
    bpm: int | None = typer.Option(None, help="Target BPM."),
    length_s: int | None = typer.Option(None, help="Target length in seconds."),
    seed: int | None = typer.Option(None, help="Random seed."),
    image_id: str | None = typer.Option(None, help="Existing cover image ID."),
    prompt_strength: float = typer.Option(1.0, help="Prompt adherence strength (0.01-1.0)."),
    conversation_id: str | None = typer.Option(None, help="Existing session ID."),
    model: str | None = typer.Option(None, help="Model public_name (defaults to account default)."),
    wait: bool = typer.Option(True, help="Wait until the audio is finished."),
    timeout: float = typer.Option(300.0),
    profile: str | None = typer.Option(None),
):
    """Generate a new song (spends credits)."""
    _with_client(
        profile,
        lambda c: c.song_generate(
            prompt,
            lyrics=lyrics,
            title=title,
            instrumental=instrumental,
            bpm=bpm,
            length_s=length_s,
            seed=seed,
            image_id=image_id,
            prompt_strength=prompt_strength,
            conversation_id=conversation_id,
            model_name=model,
            wait=wait,
            timeout=timeout,
        ),
    )


@song_app.command("extend")
def song_extend(
    clip_id: str,
    extend_s: float = typer.Option(30.0, help="Seconds to extend."),
    extend_from_s: float | None = typer.Option(None, help="Timestamp in seconds to extend from."),
    instruction: str = typer.Option("", help="Direction for the extension."),
    title: str = typer.Option("", help="Title for the extended clip."),
    seed: int | None = typer.Option(None),
    conversation_id: str | None = typer.Option(None),
    model: str | None = typer.Option(None),
    wait: bool = typer.Option(True),
    timeout: float = typer.Option(300.0),
    profile: str | None = typer.Option(None),
):
    """Extend an existing song (spends credits)."""
    _with_client(
        profile,
        lambda c: c.song_extend(
            clip_id,
            extend_s=extend_s,
            extend_from_s=extend_from_s,
            instruction=instruction,
            title=title,
            seed=seed,
            conversation_id=conversation_id,
            model_name=model,
            wait=wait,
            timeout=timeout,
        ),
    )


@song_app.command("replace")
def song_replace(
    clip_id: str,
    mask: list[str] = typer.Option(..., "--mask", help="Section to replace as START:END seconds (repeatable)."),
    instruction: str = typer.Option("", help="What should replace the masked section."),
    title: str = typer.Option(""),
    seed: int | None = typer.Option(None),
    conversation_id: str | None = typer.Option(None),
    model: str | None = typer.Option(None),
    wait: bool = typer.Option(True),
    timeout: float = typer.Option(300.0),
    profile: str | None = typer.Option(None),
):
    """Replace/inpaint one or more sections of a song (spends credits)."""
    _with_client(
        profile,
        lambda c: c.song_replace(
            clip_id,
            _parse_masks(mask),
            instruction=instruction,
            title=title,
            seed=seed,
            conversation_id=conversation_id,
            model_name=model,
            wait=wait,
            timeout=timeout,
        ),
    )


@song_app.command("cover")
def song_cover(
    clip_id: str,
    instruction: str = typer.Option("", help="Style/direction for the cover/remix."),
    strength: float = typer.Option(0.5, help="Transformation strength (0.01-1.0)."),
    title: str = typer.Option(""),
    seed: int | None = typer.Option(None),
    conversation_id: str | None = typer.Option(None),
    model: str | None = typer.Option(None),
    wait: bool = typer.Option(True),
    timeout: float = typer.Option(300.0),
    profile: str | None = typer.Option(None),
):
    """Remix/cover an existing song in a new style (spends credits)."""
    _with_client(
        profile,
        lambda c: c.song_cover(
            clip_id,
            instruction=instruction,
            strength=strength,
            title=title,
            seed=seed,
            conversation_id=conversation_id,
            model_name=model,
            wait=wait,
            timeout=timeout,
        ),
    )


@song_app.command("trim")
def song_trim(
    clip_id: str,
    start_s: float = typer.Option(..., help="Start timestamp in seconds."),
    end_s: float = typer.Option(..., help="End timestamp in seconds."),
    title: str = typer.Option("Trimmed"),
    conversation_id: str | None = typer.Option(None),
    wait: bool = typer.Option(True),
    timeout: float = typer.Option(300.0),
    profile: str | None = typer.Option(None),
):
    """Trim a song to the part between start_s and end_s."""
    _with_client(
        profile,
        lambda c: c.song_trim(
            clip_id, start_s=start_s, end_s=end_s, title=title, conversation_id=conversation_id, wait=wait, timeout=timeout
        ),
    )


@song_app.command("stems-split")
def song_stems_split(
    clip_id: str,
    conversation_id: str | None = typer.Option(None),
    wait: bool = typer.Option(True),
    timeout: float = typer.Option(300.0),
    profile: str | None = typer.Option(None),
):
    """Split a song into individual stems (spends credits)."""
    _with_client(
        profile,
        lambda c: c.song_stems_split(clip_id, conversation_id=conversation_id, wait=wait, timeout=timeout),
    )


@song_app.command("stems-download")
def song_stems_download(
    clip_id: str,
    output_dir: Path | None = typer.Option(None, help="Directory to write stem .m4a files into."),
    profile: str | None = typer.Option(None),
):
    """Download split stems for a song into downloads_dir/music/stems-<id>/."""
    _with_client(profile, lambda c: c.song_stems_download(clip_id, output_dir=output_dir))


@song_app.command("download")
def song_download(
    clip_id: str,
    fmt: str = typer.Option("mp3", "--format", "-f", help="Export format: mp3, wav, m4a, mp4."),
    preset: str = typer.Option("modern", help="MP4 video preset: modern, player, simple."),
    output: Path | None = typer.Option(None, help="Destination file path."),
    timeout: float = typer.Option(300.0),
    profile: str | None = typer.Option(None),
):
    """Download a song as MP3, WAV, M4A, or MP4 video."""
    _with_client(
        profile,
        lambda c: c.song_download(clip_id, fmt=fmt, preset=preset, output_path=output, timeout=timeout),
    )


@song_app.command("batch-download")
def song_batch_download(
    clip_ids: list[str] = typer.Argument(..., help="Clip IDs to download as a ZIP."),
    fmt: str = typer.Option("m4a", "--format", "-f", help="Audio format inside ZIP: m4a, mp3, wav."),
    output: Path | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Batch-download multiple songs as a ZIP archive."""
    _with_client(profile, lambda c: c.song_batch_download(clip_ids, fmt=fmt, output_path=output))


@song_app.command("cover-download")
def song_cover_download(
    clip_id: str,
    output: Path | None = typer.Option(None),
    public_only: bool = typer.Option(False),
    profile: str | None = typer.Option(None),
):
    """Download a song's cover art JPEG."""
    _with_client(
        profile, lambda c: c.song_cover_download(clip_id, output_path=output, public_only=public_only)
    )


@song_app.command("video-start")
def song_video_start(
    clip_id: str,
    preset: str = typer.Option("modern", help="Preset: modern, player, simple."),
    profile: str | None = typer.Option(None),
):
    """Start an MP4 clip video render job and return its job_id or video_url."""
    _with_client(profile, lambda c: c.song_video_start(clip_id, preset=preset))


@song_app.command("video-status")
def song_video_status(job_id: str, profile: str | None = typer.Option(None)):
    """Check status of an MP4 clip video render job."""
    _with_client(profile, lambda c: c.song_video_status(job_id))


@song_app.command("video-wait")
def song_video_wait(
    job_id: str,
    timeout: float = typer.Option(180.0),
    poll_interval: float = typer.Option(2.0),
    profile: str | None = typer.Option(None),
):
    """Wait for an MP4 clip video render job to complete."""
    _with_client(profile, lambda c: c.song_video_wait(job_id, timeout=timeout, poll_interval=poll_interval))


@song_app.command("status")
def song_status(op_id: str, profile: str | None = typer.Option(None)):
    """Check status of an audio creation operation."""
    _with_client(profile, lambda c: c.song_status(op_id))


@song_app.command("wait")
def song_wait(
    op_id: str,
    timeout: float = typer.Option(300.0),
    poll_interval: float = typer.Option(3.0),
    profile: str | None = typer.Option(None),
):
    """Wait for an audio creation operation to complete."""
    _with_client(profile, lambda c: c.song_wait(op_id, timeout=timeout, poll_interval=poll_interval))


@song_app.command("update")
def song_update(
    clip_id: str,
    title: str | None = typer.Option(None),
    privacy: str | None = typer.Option(None, help="public, unlisted, or private."),
    allow_public_use: bool | None = typer.Option(None),
    lyrics: str | None = typer.Option(None, help="Edited lyrics text."),
    image_id: str | None = typer.Option(None),
    video_id: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Update a song's metadata (title, privacy, lyrics, cover image/video)."""
    _with_client(
        profile,
        lambda c: c.song_update(
            clip_id,
            title=title,
            privacy=privacy,
            allow_public_use=allow_public_use,
            user_edited_lyrics=lyrics,
            image_id=image_id,
            video_id=video_id,
        ),
    )


@song_app.command("publish")
def song_publish(
    clip_id: str,
    privacy: str = typer.Option("public", help="public, unlisted, or private."),
    profile: str | None = typer.Option(None),
):
    """Publish or change visibility of a song."""
    _with_client(profile, lambda c: c.song_publish(clip_id, privacy=privacy))


@song_app.command("delete")
def song_delete(
    clip_ids: list[str] = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Delete one or more songs."""
    _with_client(profile, lambda c: c.song_delete(clip_ids))


@song_app.command("like")
def song_like(
    clip_id: str,
    state: str = typer.Option("liked", help="liked, disliked, or none."),
    profile: str | None = typer.Option(None),
):
    """Like, dislike, or clear preference on a song."""
    pref = None if state.lower() in ("none", "clear", "") else state.lower()
    _with_client(profile, lambda c: c.song_like(clip_id, preference_state=pref))


@song_app.command("recipes")
def song_recipes(clip_ids: list[str] = typer.Argument(...), profile: str | None = typer.Option(None)):
    """Get edit recipes for clips."""
    _with_client(profile, lambda c: c.song_recipes(clip_ids))


@song_app.command("lineage")
def song_lineage(clip_id: str, profile: str | None = typer.Option(None)):
    """Get lineage graph for a clip."""
    _with_client(profile, lambda c: c.song_lineage(clip_id))


@song_app.command("oembed")
def song_oembed(clip_id: str, profile: str | None = typer.Option(None)):
    """Get oEmbed metadata for a public song."""
    _with_client(profile, lambda c: c.song_oembed(clip_id))


# --- chat ---


@chat_app.command("list")
def chat_list(
    limit: int = typer.Option(30),
    offset: int = typer.Option(0),
    include_internal: bool = typer.Option(False),
    profile: str | None = typer.Option(None),
):
    """List producer chat sessions."""
    _with_client(
        profile, lambda c: c.chat_list(limit=limit, offset=offset, include_internal=include_internal)
    )


@chat_app.command("get")
def chat_get(
    conversation_id: str,
    mono: bool = typer.Option(False),
    limit: int | None = typer.Option(None),
    before: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Fetch a producer chat session and its message history."""
    _with_client(profile, lambda c: c.chat_get(conversation_id, mono=mono, limit=limit, before=before))


@chat_app.command("create")
def chat_create(
    project_id: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Create a new producer chat session."""
    _with_client(profile, lambda c: c.chat_create(project_id=project_id))


@chat_app.command("rename")
def chat_rename(conversation_id: str, title: str, profile: str | None = typer.Option(None)):
    """Rename a producer chat session."""
    _with_client(profile, lambda c: c.chat_rename(conversation_id, title))


@chat_app.command("delete")
def chat_delete(
    conversation_id: str,
    delete_clips: bool = typer.Option(False),
    delete_spaces: bool = typer.Option(False),
    delete_music_videos: bool = typer.Option(False),
    profile: str | None = typer.Option(None),
):
    """Delete a producer chat session."""
    _with_client(
        profile,
        lambda c: c.chat_delete(
            conversation_id,
            delete_clips=delete_clips,
            delete_spaces=delete_spaces,
            delete_music_videos=delete_music_videos,
        ),
    )


@chat_app.command("send")
def chat_send(
    message: str,
    conversation_id: str | None = typer.Option(None),
    model: str | None = typer.Option(None),
    mode: str | None = typer.Option(None),
    wait: bool = typer.Option(True),
    timeout: float = typer.Option(300.0),
    profile: str | None = typer.Option(None),
):
    """Send a chat message to the Producer (may spend credits if it triggers song/video generation)."""
    _with_client(
        profile,
        lambda c: c.chat_send(
            message, conversation_id=conversation_id, model_name=model, mode=mode, wait=wait, timeout=timeout
        ),
    )


@chat_app.command("stream")
def chat_stream(
    job_id: str,
    last_id: str = typer.Option("0"),
    timeout: float = typer.Option(300.0),
    profile: str | None = typer.Option(None),
):
    """Stream events from an in-flight chat/tool job until complete."""
    _with_client(profile, lambda c: c.chat_stream(job_id, last_id=last_id, timeout=timeout))


@chat_app.command("running-job")
def chat_running_job(conversation_id: str, profile: str | None = typer.Option(None)):
    """Check if a conversation has an active running job."""
    _with_client(profile, lambda c: c.chat_running_job(conversation_id))


@chat_app.command("stop")
def chat_stop(
    conversation_id: str,
    mono: bool = typer.Option(False),
    profile: str | None = typer.Option(None),
):
    """Stop an active producer response in a conversation."""
    _with_client(profile, lambda c: c.chat_stop(conversation_id, mono=mono))


@chat_app.command("summary")
def chat_summary(conversation_id: str, profile: str | None = typer.Option(None)):
    """Get conversation summary."""
    _with_client(profile, lambda c: c.chat_summary(conversation_id))


@chat_app.command("transcript")
def chat_transcript(conversation_id: str, profile: str | None = typer.Option(None)):
    """Get full JSON transcript of a conversation."""
    _with_client(profile, lambda c: c.chat_transcript(conversation_id))


@chat_app.command("artifacts")
def chat_artifacts(conversation_id: str, profile: str | None = typer.Option(None)):
    """Get artifact summary (clips, spaces, videos) for a conversation."""
    _with_client(profile, lambda c: c.chat_artifacts(conversation_id))


@chat_app.command("main")
def chat_main(create: bool = typer.Option(False), profile: str | None = typer.Option(None)):
    """Get (or create) the user's Mono main chat."""
    _with_client(profile, lambda c: c.chat_main(create=create))


@chat_app.command("react")
def chat_react(conversation_id: str, part_id: str, emoji: str, profile: str | None = typer.Option(None)):
    """React with an emoji to a message part in a Mono chat."""
    _with_client(profile, lambda c: c.chat_react(conversation_id, part_id, emoji))


@chat_app.command("tool-call")
def chat_tool_call(
    tool_name: str,
    args_json: str = typer.Option("{}", help="JSON object of tool arguments."),
    conversation_id: str | None = typer.Option(None),
    wait: bool = typer.Option(True),
    timeout: float = typer.Option(300.0),
    profile: str | None = typer.Option(None),
):
    """Execute any backend Producer tool directly."""
    try:
        parsed_args = json.loads(args_json)
    except json.JSONDecodeError as exc:
        raise typer.BadParameter(f"Invalid JSON: {exc}") from None
    _with_client(
        profile,
        lambda c: c.tool_call(
            tool_name, parsed_args, conversation_id=conversation_id, wait=wait, timeout=timeout
        ),
    )


# --- lyrics ---


@lyrics_app.command("generate")
def lyrics_generate(
    prompt: str,
    conversation_id: str | None = typer.Option(None),
    use_lyria: bool = typer.Option(True),
    profile: str | None = typer.Option(None),
):
    """Generate lyrics from a prompt."""
    _with_client(
        profile, lambda c: c.lyrics_generate(prompt, conversation_id=conversation_id, use_lyria=use_lyria)
    )


@lyrics_app.command("edit")
def lyrics_edit(
    lyrics: str = typer.Option(..., help="Existing lyrics text."),
    prompt: str = typer.Option(..., help="Edit instruction."),
    clip_id: list[str] = typer.Option([], help="Optional reference clip ID(s)."),
    conversation_id: str | None = typer.Option(None),
    use_lyria: bool = typer.Option(True),
    profile: str | None = typer.Option(None),
):
    """Edit existing lyrics with an instruction."""
    _with_client(
        profile,
        lambda c: c.lyrics_edit(
            lyrics,
            prompt,
            reference_clip_ids=clip_id or None,
            conversation_id=conversation_id,
            use_lyria=use_lyria,
        ),
    )


# --- cover ---


@cover_app.command("generate")
def cover_generate(
    prompt: str,
    image_type: str = typer.Option("clip", help="clip, playlist, project, or profile."),
    profile: str | None = typer.Option(None),
):
    """Generate cover art from a text prompt."""
    _with_client(profile, lambda c: c.cover_generate(prompt, image_type=image_type))


@cover_app.command("upload")
def cover_upload(
    file: Path,
    image_type: str = typer.Option("clip", help="clip, playlist, project, or profile."),
    profile: str | None = typer.Option(None),
):
    """Upload a local image file as cover art."""
    _with_client(profile, lambda c: c.cover_upload(file, image_type=image_type))


@cover_app.command("animate-start")
def cover_animate_start(image_id: str, prompt: str, profile: str | None = typer.Option(None)):
    """Start animating a cover image into a looping video."""
    _with_client(profile, lambda c: c.cover_animate_start(image_id, prompt))


@cover_app.command("animate-status")
def cover_animate_status(job_id: str, profile: str | None = typer.Option(None)):
    """Check status of a cover animation video job."""
    _with_client(profile, lambda c: c.cover_animate_status(job_id))


@cover_app.command("animate-wait")
def cover_animate_wait(
    job_id: str,
    timeout: float = typer.Option(300.0),
    poll_interval: float = typer.Option(3.0),
    profile: str | None = typer.Option(None),
):
    """Wait for a cover animation video job to complete."""
    _with_client(
        profile, lambda c: c.cover_animate_wait(job_id, timeout=timeout, poll_interval=poll_interval)
    )


# --- playlist ---


@playlist_app.command("list")
def playlist_list(
    user_id: str | None = typer.Option(None, help="Defaults to current signed-in user."),
    favorites: bool = typer.Option(False),
    public_only: bool = typer.Option(False),
    limit: int = typer.Option(30),
    offset: int = typer.Option(0),
    profile: str | None = typer.Option(None),
):
    """List playlists for the signed-in user or a specified user."""
    _with_client(
        profile,
        lambda c: c.playlist_list(
            user_id=user_id, favorites=favorites, public_only=public_only, limit=limit, offset=offset
        ),
    )


@playlist_app.command("get")
def playlist_get(playlist_ids: list[str] = typer.Argument(...), profile: str | None = typer.Option(None)):
    """Get metadata for one or more playlists."""
    _with_client(profile, lambda c: c.playlist_get(playlist_ids))


@playlist_app.command("clips")
def playlist_clips(
    playlist_id: str,
    limit: int = typer.Option(50),
    offset: int = typer.Option(0),
    resolve: bool = typer.Option(False, help="Also fetch full clip metadata for each entry."),
    profile: str | None = typer.Option(None),
):
    """List clips inside a playlist."""
    _with_client(
        profile, lambda c: c.playlist_clips(playlist_id, limit=limit, offset=offset, resolve=resolve)
    )


@playlist_app.command("create")
def playlist_create(
    name: str,
    description: str | None = typer.Option(None),
    image_id: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Create a new playlist."""
    _with_client(profile, lambda c: c.playlist_create(name, description=description, image_id=image_id))


@playlist_app.command("update")
def playlist_update(
    playlist_id: str,
    name: str | None = typer.Option(None),
    description: str | None = typer.Option(None),
    privacy: str | None = typer.Option(None, help="public, unlisted, or private."),
    image_id: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Update a playlist's metadata or visibility."""
    _with_client(
        profile,
        lambda c: c.playlist_update(
            playlist_id, name=name, description=description, privacy=privacy, image_id=image_id
        ),
    )


@playlist_app.command("delete")
def playlist_delete(playlist_id: str, profile: str | None = typer.Option(None)):
    """Delete a playlist."""
    _with_client(profile, lambda c: c.playlist_delete(playlist_id))


@playlist_app.command("add")
def playlist_add(
    playlist_id: str,
    clip_ids: list[str] = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Add clips to a playlist."""
    _with_client(profile, lambda c: c.playlist_add_clips(playlist_id, clip_ids))


@playlist_app.command("remove")
def playlist_remove(
    playlist_id: str,
    clip_ids: list[str] = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Remove clips from a playlist."""
    _with_client(profile, lambda c: c.playlist_remove_clips(playlist_id, clip_ids))


@playlist_app.command("reorder-clips")
def playlist_reorder_clips(
    playlist_id: str,
    clip_ids: list[str] = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Reorder clips inside a playlist."""
    _with_client(profile, lambda c: c.playlist_reorder_clips(playlist_id, clip_ids))


@playlist_app.command("reorder")
def playlist_reorder(
    playlist_ids: list[str] = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Reorder your playlists."""
    _with_client(profile, lambda c: c.playlist_reorder(playlist_ids))


@playlist_app.command("favorite")
def playlist_favorite(
    playlist_id: str,
    unfavorite: bool = typer.Option(False),
    profile: str | None = typer.Option(None),
):
    """Favorite or unfavorite a playlist."""
    _with_client(profile, lambda c: c.playlist_favorite(playlist_id, set_favorite=not unfavorite))


@playlist_app.command("following")
def playlist_following(
    limit: int = typer.Option(30),
    offset: int = typer.Option(0),
    profile: str | None = typer.Option(None),
):
    """List playlists from followed creators."""
    _with_client(profile, lambda c: c.playlist_following(limit=limit, offset=offset))


@playlist_app.command("trending")
def playlist_trending(
    period: str = typer.Option("daily", help="daily, weekly, or monthly."),
    limit: int = typer.Option(30),
    offset: int = typer.Option(0),
    profile: str | None = typer.Option(None),
):
    """List trending playlists."""
    _with_client(profile, lambda c: c.playlist_trending(period=period, limit=limit, offset=offset))


# --- project ---


@project_app.command("list")
def project_list(
    limit: int = typer.Option(30), offset: int = typer.Option(0), profile: str | None = typer.Option(None)
):
    """List projects."""
    _with_client(profile, lambda c: c.project_list(limit=limit, offset=offset))


@project_app.command("get")
def project_get(project_id: str, profile: str | None = typer.Option(None)):
    """Get a single project."""
    _with_client(profile, lambda c: c.project_get(project_id))


@project_app.command("create")
def project_create(
    title: str,
    description: str = typer.Option(""),
    cover_image_id: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Create a project."""
    _with_client(
        profile, lambda c: c.project_create(title, description=description, cover_image_id=cover_image_id)
    )


@project_app.command("update")
def project_update(
    project_id: str,
    title: str | None = typer.Option(None),
    description: str | None = typer.Option(None),
    cover_image_id: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Update a project."""
    _with_client(
        profile,
        lambda c: c.project_update(
            project_id, title=title, description=description, cover_image_id=cover_image_id
        ),
    )


@project_app.command("delete")
def project_delete(
    project_id: str,
    delete_conversations: bool = typer.Option(False),
    profile: str | None = typer.Option(None),
):
    """Delete a project."""
    _with_client(profile, lambda c: c.project_delete(project_id, delete_conversations=delete_conversations))


@project_app.command("conversations")
def project_conversations(
    project_id: str,
    limit: int = typer.Option(30),
    offset: int = typer.Option(0),
    profile: str | None = typer.Option(None),
):
    """List sessions in a project."""
    _with_client(profile, lambda c: c.project_conversations(project_id, limit=limit, offset=offset))


@project_app.command("clips")
def project_clips(project_id: str, profile: str | None = typer.Option(None)):
    """List clip IDs in a project."""
    _with_client(profile, lambda c: c.project_clip_ids(project_id))


@project_app.command("add-conversations")
def project_add_conversations(
    project_id: str,
    conversation_ids: list[str] = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Add sessions to a project."""
    _with_client(profile, lambda c: c.project_add_conversations(project_id, conversation_ids))


@project_app.command("remove-conversations")
def project_remove_conversations(
    project_id: str,
    conversation_ids: list[str] = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Remove sessions from a project."""
    _with_client(profile, lambda c: c.project_remove_conversations(project_id, conversation_ids))


@project_app.command("reorder")
def project_reorder(
    project_ids: list[str] = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Reorder projects."""
    _with_client(profile, lambda c: c.project_reorder(project_ids))


# --- space ---


@space_app.command("list")
def space_list(
    user_id: str | None = typer.Option(None),
    filter: str | None = typer.Option(None),
    space_type: list[str] = typer.Option([], help="e.g. frontend_component, vst_effect, vst_instrument."),
    limit: int = typer.Option(30),
    offset: int = typer.Option(0),
    profile: str | None = typer.Option(None),
):
    """List user Spaces."""
    _with_client(
        profile,
        lambda c: c.space_list(
            user_id=user_id,
            filter=filter,
            space_type=space_type or None,
            limit=limit,
            offset=offset,
        ),
    )


@space_app.command("get")
def space_get(version_id: str, profile: str | None = typer.Option(None)):
    """Get full Space definition and source files."""
    _with_client(profile, lambda c: c.space_get(version_id))


@space_app.command("metadata")
def space_metadata(version_id: str, profile: str | None = typer.Option(None)):
    """Get Space metadata."""
    _with_client(profile, lambda c: c.space_metadata(version_id))


@space_app.command("update")
def space_update(
    version_id: str,
    name: str | None = typer.Option(None),
    privacy: str | None = typer.Option(None),
    description: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Update a Space."""
    _with_client(
        profile, lambda c: c.space_update(version_id, name=name, privacy=privacy, description=description)
    )


@space_app.command("delete")
def space_delete(space_id: str, profile: str | None = typer.Option(None)):
    """Delete a Space."""
    _with_client(profile, lambda c: c.space_delete(space_id))


@space_app.command("delete-version")
def space_delete_version(version_id: str, profile: str | None = typer.Option(None)):
    """Delete a specific Space version."""
    _with_client(profile, lambda c: c.space_version_delete(version_id))


@space_app.command("favorite")
def space_favorite(
    version_id: str,
    unfavorite: bool = typer.Option(False),
    profile: str | None = typer.Option(None),
):
    """Favorite or unfavorite a Space."""
    _with_client(profile, lambda c: c.space_favorite(version_id, set_favorite=not unfavorite))


@space_app.command("remix")
def space_remix(version_id: str, profile: str | None = typer.Option(None)):
    """Create a new Producer session forked from a Space version."""
    _with_client(profile, lambda c: c.space_remix_session(version_id))


# --- video ---


@video_app.command("list")
def video_list(
    user_id: str | None = typer.Option(None),
    filter: str | None = typer.Option(None),
    limit: int = typer.Option(30),
    offset: int = typer.Option(0),
    profile: str | None = typer.Option(None),
):
    """List music videos."""
    _with_client(
        profile, lambda c: c.video_list(user_id=user_id, filter=filter, limit=limit, offset=offset)
    )


@video_app.command("get")
def video_get(video_id: str, profile: str | None = typer.Option(None)):
    """Get a single music video."""
    _with_client(profile, lambda c: c.video_get(video_id))


@video_app.command("status")
def video_status(video_id: str, profile: str | None = typer.Option(None)):
    """Check generation status of a music video."""
    _with_client(profile, lambda c: c.video_status(video_id))


@video_app.command("wait")
def video_wait(
    video_id: str,
    timeout: float = typer.Option(600.0),
    poll_interval: float = typer.Option(5.0),
    profile: str | None = typer.Option(None),
):
    """Wait for a music video to finish generating."""
    _with_client(profile, lambda c: c.video_wait(video_id, timeout=timeout, poll_interval=poll_interval))


@video_app.command("quota")
def video_quota(profile: str | None = typer.Option(None)):
    """Check social video quota."""
    _with_client(profile, lambda c: c.video_quota())


@video_app.command("create-social")
def video_create_social(
    clip_id: str,
    length_s: float = typer.Option(15.0),
    conversation_id: str | None = typer.Option(None),
    wait: bool = typer.Option(True),
    timeout: float = typer.Option(300.0),
    profile: str | None = typer.Option(None),
):
    """Create a short social video for a clip (spends credits/quota)."""
    _with_client(
        profile,
        lambda c: c.video_create_social(
            clip_id, length_s=length_s, conversation_id=conversation_id, wait=wait, timeout=timeout
        ),
    )


@video_app.command("create")
def video_create(
    clip_id: str,
    prompt: str = typer.Option("", help="Visual direction for the music video."),
    aspect_ratio: str = typer.Option("9:16", help="9:16 or 16:9."),
    resolution: str = typer.Option("720p"),
    start_s: float = typer.Option(0.0),
    duration_s: float = typer.Option(30.0),
    render_lyrics: bool = typer.Option(True),
    conversation_id: str | None = typer.Option(None),
    wait: bool = typer.Option(True),
    timeout: float = typer.Option(300.0),
    profile: str | None = typer.Option(None),
):
    """Create a music video for a clip (spends credits)."""
    _with_client(
        profile,
        lambda c: c.video_create_music_video(
            clip_id,
            user_message=prompt,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            start_s=start_s,
            duration_s=duration_s,
            render_lyrics=render_lyrics,
            conversation_id=conversation_id,
            wait=wait,
            timeout=timeout,
        ),
    )


@video_app.command("update")
def video_update(video_id: str, privacy: str, profile: str | None = typer.Option(None)):
    """Update a music video's privacy."""
    _with_client(profile, lambda c: c.video_update(video_id, privacy=privacy))


@video_app.command("delete")
def video_delete(video_id: str, profile: str | None = typer.Option(None)):
    """Delete a music video."""
    _with_client(profile, lambda c: c.video_delete(video_id))


@video_app.command("favorite")
def video_favorite(
    video_id: str, unfavorite: bool = typer.Option(False), profile: str | None = typer.Option(None)
):
    """Favorite or unfavorite a music video."""
    _with_client(profile, lambda c: c.video_favorite(video_id, set_favorite=not unfavorite))


@video_app.command("download")
def video_download(
    video_id: str, output: Path | None = typer.Option(None), profile: str | None = typer.Option(None)
):
    """Download a music video MP4."""
    _with_client(profile, lambda c: c.video_download(video_id, output_path=output))


# --- library ---


@library_app.command("upload")
def library_upload(
    file: Path,
    is_recording: bool = typer.Option(False),
    confirm: bool = typer.Option(True),
    timeout: float = typer.Option(180.0),
    profile: str | None = typer.Option(None),
):
    """Upload a local audio file for remixing or saving to your library."""
    _with_client(
        profile,
        lambda c: c.audio_upload(file, is_recording=is_recording, confirm=confirm, wait_timeout=timeout),
    )


@library_app.command("audio-list")
def library_audio_list(
    asset_type: str = typer.Option("Sound", help="Sound, Vocal, or Stem."),
    profile: str | None = typer.Option(None),
):
    """List saved audio ingredients in your library."""
    _with_client(profile, lambda c: c.audio_library_list(asset_type=asset_type))


@library_app.command("audio-save")
def library_audio_save(
    clip_id: str,
    asset_type: str = typer.Option("Sound", help="Sound or Vocal."),
    profile: str | None = typer.Option(None),
):
    """Save an audio clip as a reusable Sound or Vocal ingredient."""
    _with_client(profile, lambda c: c.audio_library_save(clip_id, asset_type=asset_type))


@library_app.command("audio-rename")
def library_audio_rename(item_id: str, title: str, profile: str | None = typer.Option(None)):
    """Rename an audio library ingredient."""
    _with_client(profile, lambda c: c.audio_library_rename(item_id, title))


@library_app.command("audio-trim")
def library_audio_trim(
    item_id: str, start_s: float, end_s: float, profile: str | None = typer.Option(None)
):
    """Trim an audio library ingredient."""
    _with_client(profile, lambda c: c.audio_library_trim(item_id, start_s=start_s, end_s=end_s))


@library_app.command("audio-delete")
def library_audio_delete(item_id: str, profile: str | None = typer.Option(None)):
    """Delete an audio library ingredient."""
    _with_client(profile, lambda c: c.audio_library_delete(item_id))


@library_app.command("text-list")
def library_text_list(
    asset_type: str = typer.Option("Lyrics"), profile: str | None = typer.Option(None)
):
    """List saved text/lyrics items in your library."""
    _with_client(profile, lambda c: c.text_library_list(asset_type=asset_type))


@library_app.command("text-save")
def library_text_save(
    title: str,
    text: str,
    asset_type: str = typer.Option("Lyrics"),
    profile: str | None = typer.Option(None),
):
    """Save a lyrics/text snippet to your library."""
    _with_client(profile, lambda c: c.text_library_save(title, text, asset_type=asset_type))


@library_app.command("text-update")
def library_text_update(
    item_id: str,
    title: str | None = typer.Option(None),
    text: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Update a saved text/lyrics item."""
    _with_client(profile, lambda c: c.text_library_update(item_id, title=title, text=text))


@library_app.command("text-delete")
def library_text_delete(item_id: str, profile: str | None = typer.Option(None)):
    """Delete a saved text/lyrics item."""
    _with_client(profile, lambda c: c.text_library_delete(item_id))


# --- explore ---


@explore_app.command("clips")
def explore_clips(
    category: str = typer.Option("featured", help="featured or live."),
    limit: int = typer.Option(20),
    offset: int = typer.Option(0),
    profile: str | None = typer.Option(None),
):
    """Browse featured or live community songs (public)."""
    _with_client(profile, lambda c: c.featured_clips(category=category, limit=limit, offset=offset))


@explore_app.command("playlists")
def explore_playlists(profile: str | None = typer.Option(None)):
    """Browse featured playlists (public)."""
    _with_client(profile, lambda c: c.featured_playlists())


@explore_app.command("spaces")
def explore_spaces(
    category: str = typer.Option("featured", help="featured or live."),
    limit: int = typer.Option(20),
    offset: int = typer.Option(0),
    profile: str | None = typer.Option(None),
):
    """Browse featured or live Spaces (public)."""
    _with_client(profile, lambda c: c.featured_spaces(category=category, limit=limit, offset=offset))


@explore_app.command("videos")
def explore_videos(
    category: str = typer.Option("featured", help="featured or live."),
    limit: int = typer.Option(20),
    offset: int = typer.Option(0),
    profile: str | None = typer.Option(None),
):
    """Browse featured or live music videos (public)."""
    _with_client(profile, lambda c: c.featured_videos(category=category, limit=limit, offset=offset))


@explore_app.command("suggestions")
def explore_suggestions(profile: str | None = typer.Option(None)):
    """List prompt style suggestions (public)."""
    _with_client(profile, lambda c: c.suggestions())


@explore_app.command("templates")
def explore_templates(profile: str | None = typer.Option(None)):
    """List random sound condition templates (public)."""
    _with_client(profile, lambda c: c.templates())


@explore_app.command("daw-plugin")
def explore_daw_plugin(
    channel: str = typer.Option("prod"), profile: str | None = typer.Option(None)
):
    """List Flow Music DAW plugin releases (public)."""
    _with_client(profile, lambda c: c.daw_plugin_releases(channel=channel))


# --- search ---


@search_app.command("clips")
def search_clips(
    query: str,
    limit: int = typer.Option(20),
    offset: int = typer.Option(0),
    profile: str | None = typer.Option(None),
):
    """Search public songs by title and sound."""
    _with_client(profile, lambda c: c.search_clips(query, limit=limit, offset=offset))


@search_app.command("playlists")
def search_playlists(
    query: str,
    limit: int = typer.Option(20),
    offset: int = typer.Option(0),
    profile: str | None = typer.Option(None),
):
    """Search public playlists."""
    _with_client(profile, lambda c: c.search_playlists(query, limit=limit, offset=offset))


@search_app.command("users")
def search_users(query: str, profile: str | None = typer.Option(None)):
    """Search users by username."""
    _with_client(profile, lambda c: c.search_users(query))


# --- user ---


@user_app.command("profile")
def user_profile(user_id: str, profile: str | None = typer.Option(None)):
    """Get a user's public profile by ID."""
    _with_client(profile, lambda c: c.user_profile(user_id))


@user_app.command("by-username")
def user_by_username(username: str, profile: str | None = typer.Option(None)):
    """Resolve a username to user ID and info."""
    _with_client(profile, lambda c: c.user_by_username(username))


@user_app.command("details")
def user_details(user_ids: list[str] = typer.Argument(...), profile: str | None = typer.Option(None)):
    """Get detailed info for one or more user IDs."""
    _with_client(profile, lambda c: c.user_details(user_ids))


@user_app.command("stats")
def user_stats(user_ids: list[str] = typer.Argument(...), profile: str | None = typer.Option(None)):
    """Get follower/following/song stats for one or more user IDs."""
    _with_client(profile, lambda c: c.user_stats(user_ids))


@user_app.command("follow")
def user_follow(
    user_id: str, unfollow: bool = typer.Option(False), profile: str | None = typer.Option(None)
):
    """Follow or unfollow a user."""
    _with_client(profile, lambda c: c.set_follow(user_id, follow=not unfollow))


@user_app.command("followers")
def user_followers(
    user_id: str,
    limit: int = typer.Option(30),
    offset: int = typer.Option(0),
    profile: str | None = typer.Option(None),
):
    """List a user's followers."""
    _with_client(profile, lambda c: c.followers(user_id, limit=limit, offset=offset))


@user_app.command("following")
def user_following(
    user_id: str,
    limit: int = typer.Option(30),
    offset: int = typer.Option(0),
    profile: str | None = typer.Option(None),
):
    """List accounts a user follows."""
    _with_client(profile, lambda c: c.following(user_id, limit=limit, offset=offset))


@user_app.command("pins")
def user_pins(user_id: str, profile: str | None = typer.Option(None)):
    """List pinned songs on a user's profile."""
    _with_client(profile, lambda c: c.pinned_clips(user_id))


@user_app.command("pin")
def user_pin(clip_id: str, profile: str | None = typer.Option(None)):
    """Pin a song to your profile."""
    _with_client(profile, lambda c: c.pin_clip(clip_id))


@user_app.command("unpin")
def user_unpin(clip_id: str, profile: str | None = typer.Option(None)):
    """Unpin a song from your profile."""
    _with_client(profile, lambda c: c.unpin_clip(clip_id))


# --- after-hours ---


@after_hours_app.command("list")
def after_hours_list(
    limit: int = typer.Option(30),
    offset: int = typer.Option(0),
    mono: bool = typer.Option(True),
    profile: str | None = typer.Option(None),
):
    """List After Hours background-generated sessions."""
    _with_client(profile, lambda c: c.after_hours_sessions(limit=limit, offset=offset, mono=mono))


@after_hours_app.command("accept")
def after_hours_accept(
    conversation_id: str,
    reject: bool = typer.Option(False),
    mono: bool = typer.Option(True),
    profile: str | None = typer.Option(None),
):
    """Accept or reject an After Hours session."""
    _with_client(
        profile, lambda c: c.after_hours_accept(conversation_id, accepted=not reject, mono=mono)
    )


@after_hours_app.command("status")
def after_hours_status(conversation_id: str, profile: str | None = typer.Option(None)):
    """Check status of an After Hours session."""
    _with_client(profile, lambda c: c.after_hours_status(conversation_id))
