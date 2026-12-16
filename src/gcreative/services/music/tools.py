from typing import Any

from gcreative.services.music import player
from gcreative.services.music.client import FlowMusicClient


def register(mcp) -> None:
    def _run(profile: str | None, fn):
        with FlowMusicClient(profile_name=profile) as client:
            return fn(client)

    # --- Playback ---

    @mcp.tool
    def music_play(
        clip_ids: list[str] | None = None,
        playlist_id: str | None = None,
        mine: int = 0,
        favorites: int = 0,
        shuffle: bool = False,
        loop: bool = False,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Play songs on this machine's speakers (mpv, in the background). Free. Args: clip_ids (in order), playlist_id, mine (latest N own songs; 20 when nothing else is given), favorites (latest N liked), shuffle, loop. Control with music_player."""

        def _resolve(c):
            return player.resolve_tracks(
                c,
                clip_ids=clip_ids,
                playlist_id=playlist_id,
                mine=mine or (0 if clip_ids or playlist_id or favorites else 20),
                favorites=favorites,
            )

        return player.play(_run(profile, _resolve), background=True, shuffle=shuffle, loop=loop)

    @mcp.tool
    def music_player(action: str = "now") -> dict[str, Any]:
        """Control playback started by music_play. Args: action, one of pause, resume, next, prev, stop, now (default: show what is playing)."""
        return player.control(action)

    # --- Account & Health ---

    @mcp.tool
    def music_account_health(profile: str | None = None) -> dict[str, Any]:
        """Check Flow Music backend health and readiness. Free public read. Args: profile (optional)."""
        return _run(profile, lambda c: c.health())

    @mcp.tool
    def music_account_me(profile: str | None = None) -> dict[str, Any]:
        """Get the signed-in Flow Music user profile (id, email, roles). Free read. Args: profile (optional)."""
        return _run(profile, lambda c: c.me())

    @mcp.tool
    def music_account_credits(profile: str | None = None) -> dict[str, Any]:
        """Get remaining Flow Music generation credits/tokens. Free read. Args: profile (optional)."""
        return _run(profile, lambda c: c.credits())

    @mcp.tool
    def music_account_subscription(profile: str | None = None) -> dict[str, Any]:
        """Get current Flow Music subscription tier and plan details. Free read. Args: profile (optional)."""
        return _run(profile, lambda c: c.subscription())

    @mcp.tool
    def music_account_models(profile: str | None = None) -> list[dict[str, Any]]:
        """List available Flow Music generation models (e.g. Lyria 4). Free read. Args: profile (optional)."""
        return _run(profile, lambda c: c.models())

    @mcp.tool
    def music_account_settings(profile: str | None = None) -> dict[str, Any]:
        """Read Flow Music settings (custom instructions, memories, safe mode, watermark, after hours). Free read. Args: profile (optional)."""
        return _run(profile, lambda c: c.settings_get())

    @mcp.tool
    def music_account_persona(profile: str | None = None) -> Any:
        """Read the user's Mono producer persona (name, avatar, color). Free read. Args: profile (optional)."""
        return _run(profile, lambda c: c.persona_get())

    @mcp.tool
    def music_account_export(profile: str | None = None) -> Any:
        """Check status of account data export ZIP parts. Free read. Args: profile (optional)."""
        return _run(profile, lambda c: c.account_export())

    # --- Songs / Clips ---

    @mcp.tool
    def music_song_list(
        filter: str | None = None,
        limit: int = 30,
        offset: int = 0,
        include_disliked: bool = False,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """List the signed-in user's songs/clips. Free read. Args: filter ('generations' or 'uploads', optional), limit (default 30), offset (default 0), include_disliked (default False)."""
        return _run(
            profile,
            lambda c: c.song_list(
                filter=filter, limit=limit, offset=offset, include_disliked=include_disliked
            ),
        )

    @mcp.tool
    def music_song_favorites(
        limit: int = 30,
        offset: int = 0,
        author: str | None = None,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """List the user's liked/favorited songs. Free read. Args: limit (default 30), offset (default 0), author (optional user_id)."""
        return _run(profile, lambda c: c.song_favorites(limit=limit, offset=offset, author=author))

    @mcp.tool
    def music_song_get(
        clip_id: str,
        public_only: bool = False,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Fetch full metadata, lyrics, duration, and media URLs for a song. Free read. Args: clip_id, public_only (default False)."""
        return _run(profile, lambda c: c.song_get(clip_id, public_only=public_only))

    @mcp.tool
    def music_song_generate(
        prompt: str,
        lyrics: str = "",
        title: str = "",
        instrumental: bool = False,
        bpm: int | None = None,
        length_s: int | None = None,
        seed: int | None = None,
        image_id: str | None = None,
        prompt_strength: float = 1.0,
        conversation_id: str | None = None,
        model_name: str | None = None,
        wait: bool = False,
        timeout: float = 300.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Generate a new song (typically two takes with cover art). SPENDS CREDITS. Pass wait=False (default) to start and return job_id/conversation_id immediately, then call music_chat_stream or music_song_wait; pass wait=True to return only when the audio is finished (applies title too). Args: prompt (style/genre/mood), lyrics, title, instrumental, bpm, length_s, seed, conversation_id, model_name."""
        return _run(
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
                model_name=model_name,
                wait=wait,
                timeout=timeout,
            ),
        )

    @mcp.tool
    def music_song_extend(
        clip_id: str,
        extend_s: float = 30.0,
        extend_from_s: float | None = None,
        instruction: str = "",
        title: str = "",
        seed: int | None = None,
        conversation_id: str | None = None,
        model_name: str | None = None,
        wait: bool = False,
        timeout: float = 300.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Extend an existing song by extend_s seconds. SPENDS CREDITS. Pass wait=False (default) to get job_id immediately, or wait=True to wait for clip_ids. Args: clip_id, extend_s (default 30), extend_from_s (optional timestamp), instruction, title."""
        return _run(
            profile,
            lambda c: c.song_extend(
                clip_id,
                extend_s=extend_s,
                extend_from_s=extend_from_s,
                instruction=instruction,
                title=title,
                seed=seed,
                conversation_id=conversation_id,
                model_name=model_name,
                wait=wait,
                timeout=timeout,
            ),
        )

    @mcp.tool
    def music_song_replace(
        clip_id: str,
        masks: list[dict[str, float]],
        instruction: str = "",
        title: str = "",
        seed: int | None = None,
        conversation_id: str | None = None,
        model_name: str | None = None,
        wait: bool = False,
        timeout: float = 300.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Replace/inpaint time sections of a song. SPENDS CREDITS. Args: clip_id, masks (list of {'start_s': float, 'end_s': float}), instruction, title, wait (default False)."""
        return _run(
            profile,
            lambda c: c.song_replace(
                clip_id,
                masks,
                instruction=instruction,
                title=title,
                seed=seed,
                conversation_id=conversation_id,
                model_name=model_name,
                wait=wait,
                timeout=timeout,
            ),
        )

    @mcp.tool
    def music_song_cover(
        clip_id: str,
        instruction: str = "",
        strength: float = 0.5,
        title: str = "",
        seed: int | None = None,
        conversation_id: str | None = None,
        model_name: str | None = None,
        wait: bool = False,
        timeout: float = 300.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Remix/cover an existing song in a new style. SPENDS CREDITS. Args: clip_id, instruction, strength (0.01-1.0, default 0.5), title, wait (default False)."""
        return _run(
            profile,
            lambda c: c.song_cover(
                clip_id,
                instruction=instruction,
                strength=strength,
                title=title,
                seed=seed,
                conversation_id=conversation_id,
                model_name=model_name,
                wait=wait,
                timeout=timeout,
            ),
        )

    @mcp.tool
    def music_song_trim(
        clip_id: str,
        start_s: float,
        end_s: float,
        title: str = "Trimmed",
        conversation_id: str | None = None,
        wait: bool = True,
        timeout: float = 300.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Trim a song to [start_s, end_s] seconds. Free (audio effect). Args: clip_id, start_s, end_s, title."""
        return _run(
            profile,
            lambda c: c.song_trim(
                clip_id,
                start_s=start_s,
                end_s=end_s,
                title=title,
                conversation_id=conversation_id,
                wait=wait,
                timeout=timeout,
            ),
        )

    @mcp.tool
    def music_song_status(op_id: str, profile: str | None = None) -> dict[str, Any]:
        """Check status of an audio creation operation by op_id. Free read. Args: op_id."""
        return _run(profile, lambda c: c.song_status(op_id))

    @mcp.tool
    def music_song_wait(
        op_id: str,
        timeout: float = 300.0,
        poll_interval: float = 3.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Poll an audio creation operation until completed or failed. Free read. Args: op_id, timeout (seconds, default 300), poll_interval (default 3)."""
        return _run(profile, lambda c: c.song_wait(op_id, timeout=timeout, poll_interval=poll_interval))

    @mcp.tool
    def music_song_update(
        clip_id: str,
        title: str | None = None,
        privacy: str | None = None,
        allow_public_use: bool | None = None,
        user_edited_lyrics: str | None = None,
        image_id: str | None = None,
        video_id: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Update a song's title, privacy ('public', 'unlisted', 'private'), remix permission, lyrics, or cover art. Free. Args: clip_id, optional fields to update."""
        return _run(
            profile,
            lambda c: c.song_update(
                clip_id,
                title=title,
                privacy=privacy,
                allow_public_use=allow_public_use,
                user_edited_lyrics=user_edited_lyrics,
                image_id=image_id,
                video_id=video_id,
            ),
        )

    @mcp.tool
    def music_song_publish(
        clip_id: str,
        privacy: str = "public",
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Publish or change visibility of a song ('public', 'unlisted', or 'private'). Free. Args: clip_id, privacy (default 'public')."""
        return _run(profile, lambda c: c.song_publish(clip_id, privacy=privacy))

    @mcp.tool
    def music_song_delete(clip_ids: list[str], profile: str | None = None) -> Any:
        """Permanently delete one or more songs. Free (destructive). Args: clip_ids (list of clip UUIDs)."""
        return _run(profile, lambda c: c.song_delete(clip_ids))

    @mcp.tool
    def music_song_like(
        clip_id: str,
        preference_state: str | None = "liked",
        profile: str | None = None,
    ) -> Any:
        """Like, dislike, or clear preference on a song. Free. Args: clip_id, preference_state ('liked', 'disliked', or None)."""
        return _run(profile, lambda c: c.song_like(clip_id, preference_state=preference_state))

    @mcp.tool
    def music_song_stems_split(
        clip_id: str,
        conversation_id: str | None = None,
        wait: bool = False,
        timeout: float = 300.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Split a song into individual stems (vocals, drums, bass, etc.). SPENDS CREDITS. Args: clip_id, conversation_id (optional), wait (default False)."""
        return _run(
            profile,
            lambda c: c.song_stems_split(
                clip_id, conversation_id=conversation_id, wait=wait, timeout=timeout
            ),
        )

    @mcp.tool
    def music_song_stems_download(
        clip_id: str,
        output_dir: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Download split stems for a song as .m4a files under downloads_dir/music/. Free read (requires stems to exist or computes stems depending on plan). Args: clip_id, output_dir (optional)."""
        return _run(profile, lambda c: c.song_stems_download(clip_id, output_dir=output_dir))

    @mcp.tool
    def music_song_download(
        clip_id: str,
        fmt: str = "mp3",
        preset: str = "modern",
        output_path: str | None = None,
        timeout: float = 300.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Download a song as MP3, WAV, M4A, or MP4 video to downloads_dir/music/ and return the saved file path. Free. Args: clip_id, fmt ('mp3'|'wav'|'m4a'|'mp4'), preset ('modern'|'player'|'simple' for mp4), output_path (optional)."""
        return _run(
            profile,
            lambda c: c.song_download(
                clip_id, fmt=fmt, preset=preset, output_path=output_path, timeout=timeout
            ),
        )

    @mcp.tool
    def music_song_batch_download(
        clip_ids: list[str],
        fmt: str = "m4a",
        output_path: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Batch-download multiple songs as a ZIP file under downloads_dir/music/. Free. Args: clip_ids, fmt ('m4a'|'mp3'|'wav'), output_path (optional)."""
        return _run(profile, lambda c: c.song_batch_download(clip_ids, fmt=fmt, output_path=output_path))

    @mcp.tool
    def music_song_cover_download(
        clip_id: str,
        output_path: str | None = None,
        public_only: bool = False,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Download a song's cover art JPEG to downloads_dir/music/. Free read. Args: clip_id, output_path (optional), public_only (default False)."""
        return _run(
            profile,
            lambda c: c.song_cover_download(clip_id, output_path=output_path, public_only=public_only),
        )

    @mcp.tool
    def music_song_video_start(
        clip_id: str,
        preset: str = "modern",
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Start an MP4 video render for a song clip and return job_id (or immediate video_url). Free. Args: clip_id, preset ('modern'|'player'|'simple')."""
        return _run(profile, lambda c: c.song_video_start(clip_id, preset=preset))

    @mcp.tool
    def music_song_video_status(job_id: str, profile: str | None = None) -> dict[str, Any]:
        """Check status of an MP4 clip video render job. Free read. Args: job_id."""
        return _run(profile, lambda c: c.song_video_status(job_id))

    @mcp.tool
    def music_song_video_wait(
        job_id: str,
        timeout: float = 180.0,
        poll_interval: float = 2.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Wait for an MP4 clip video render job to complete and return video_url. Free read. Args: job_id, timeout (default 180), poll_interval (default 2)."""
        return _run(
            profile, lambda c: c.song_video_wait(job_id, timeout=timeout, poll_interval=poll_interval)
        )

    @mcp.tool
    def music_song_lineage(clip_id: str, profile: str | None = None) -> Any:
        """Get parent/child edit lineage for a song. Free read. Args: clip_id."""
        return _run(profile, lambda c: c.song_lineage(clip_id))

    # --- Producer Chat / Sessions ---

    @mcp.tool
    def music_chat_list(
        limit: int = 30,
        offset: int = 0,
        include_internal: bool = False,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """List producer chat sessions. Free read. Args: limit (default 30), offset (default 0), include_internal (default False)."""
        return _run(
            profile, lambda c: c.chat_list(limit=limit, offset=offset, include_internal=include_internal)
        )

    @mcp.tool
    def music_chat_get(
        conversation_id: str,
        mono: bool = False,
        limit: int | None = None,
        before: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Get a producer chat session and its message history. Free read. Args: conversation_id, mono (default False), limit, before."""
        return _run(profile, lambda c: c.chat_get(conversation_id, mono=mono, limit=limit, before=before))

    @mcp.tool
    def music_chat_create(
        project_id: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Create a new empty producer chat session. Free. Args: project_id (optional)."""
        return _run(profile, lambda c: c.chat_create(project_id=project_id))

    @mcp.tool
    def music_chat_rename(
        conversation_id: str,
        title: str,
        profile: str | None = None,
    ) -> Any:
        """Rename a producer chat session. Free. Args: conversation_id, title."""
        return _run(profile, lambda c: c.chat_rename(conversation_id, title))

    @mcp.tool
    def music_chat_delete(
        conversation_id: str,
        delete_clips: bool = False,
        delete_spaces: bool = False,
        delete_music_videos: bool = False,
        profile: str | None = None,
    ) -> Any:
        """Delete a producer chat session (optionally deleting its clips/spaces/videos). Free (destructive). Args: conversation_id, delete_clips, delete_spaces, delete_music_videos."""
        return _run(
            profile,
            lambda c: c.chat_delete(
                conversation_id,
                delete_clips=delete_clips,
                delete_spaces=delete_spaces,
                delete_music_videos=delete_music_videos,
            ),
        )

    @mcp.tool
    def music_chat_send(
        message: str,
        conversation_id: str | None = None,
        model_name: str | None = None,
        mode: str | None = None,
        wait: bool = False,
        timeout: float = 300.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Send a chat message to the AI Producer to create or edit songs conversationally. MAY SPEND CREDITS if the Producer generates audio/video. Pass wait=False (default) to get job_id immediately, then call music_chat_stream; or wait=True to stream until complete. Args: message, conversation_id (optional), model_name (optional), mode (optional), wait."""
        return _run(
            profile,
            lambda c: c.chat_send(
                message,
                conversation_id=conversation_id,
                model_name=model_name,
                mode=mode,
                wait=wait,
                timeout=timeout,
            ),
        )

    @mcp.tool
    def music_chat_stream(
        job_id: str,
        last_id: str = "0",
        timeout: float = 300.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Collect SSE stream events for a chat or tool-call job_id until complete, returning text, tool_returns, and clip_ids. Free read. Args: job_id, last_id (default '0'), timeout (default 300)."""
        return _run(profile, lambda c: c.chat_stream(job_id, last_id=last_id, timeout=timeout))

    @mcp.tool
    def music_chat_status(conversation_id: str, profile: str | None = None) -> dict[str, Any]:
        """Check whether a chat session has a currently running job. Free read. Args: conversation_id."""
        return _run(profile, lambda c: c.chat_running_job(conversation_id))

    @mcp.tool
    def music_chat_stop(
        conversation_id: str,
        mono: bool = False,
        profile: str | None = None,
    ) -> Any:
        """Stop an active Producer response in a chat session. Free. Args: conversation_id, mono (default False)."""
        return _run(profile, lambda c: c.chat_stop(conversation_id, mono=mono))

    @mcp.tool
    def music_chat_summary(conversation_id: str, profile: str | None = None) -> dict[str, Any]:
        """Get a conversation's summary. Free read. Args: conversation_id."""
        return _run(profile, lambda c: c.chat_summary(conversation_id))

    @mcp.tool
    def music_chat_artifacts(conversation_id: str, profile: str | None = None) -> Any:
        """Get artifact summary (clips, spaces, videos) created in a chat session. Free read. Args: conversation_id."""
        return _run(profile, lambda c: c.chat_artifacts(conversation_id))

    @mcp.tool
    def music_chat_main(create: bool = False, profile: str | None = None) -> Any:
        """Get (or create) the user's Mono main chat session. Free. Args: create (default False)."""
        return _run(profile, lambda c: c.chat_main(create=create))

    # --- Lyrics & Cover Art ---

    @mcp.tool
    def music_lyrics_generate(
        prompt: str,
        conversation_id: str | None = None,
        use_lyria: bool = True,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Generate song lyrics from a prompt. Free (does not render audio). Args: prompt, conversation_id (optional), use_lyria (default True)."""
        return _run(
            profile, lambda c: c.lyrics_generate(prompt, conversation_id=conversation_id, use_lyria=use_lyria)
        )

    @mcp.tool
    def music_lyrics_edit(
        lyrics: str,
        prompt: str,
        reference_clip_ids: list[str] | None = None,
        conversation_id: str | None = None,
        use_lyria: bool = True,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Rewrite or edit existing lyrics according to an instruction. Free. Args: lyrics, prompt, reference_clip_ids (optional), conversation_id (optional)."""
        return _run(
            profile,
            lambda c: c.lyrics_edit(
                lyrics,
                prompt,
                reference_clip_ids=reference_clip_ids,
                conversation_id=conversation_id,
                use_lyria=use_lyria,
            ),
        )

    @mcp.tool
    def music_cover_generate(
        prompt: str,
        image_type: str = "clip",
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Generate cover art from a text prompt and return image_id/image_url. May spend credits. Args: prompt, image_type ('clip'|'playlist'|'project'|'profile')."""
        return _run(profile, lambda c: c.cover_generate(prompt, image_type=image_type))

    @mcp.tool
    def music_cover_upload(
        file_path: str,
        image_type: str = "clip",
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Upload a local image file as cover art and return image_id/image_url. Free. Args: file_path, image_type ('clip'|'playlist'|'project'|'profile')."""
        return _run(profile, lambda c: c.cover_upload(file_path, image_type=image_type))

    @mcp.tool
    def music_cover_animate_start(
        image_id: str,
        prompt: str,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Start animating a cover image into a looping video and return job_id. SPENDS CREDITS. Args: image_id, prompt."""
        return _run(profile, lambda c: c.cover_animate_start(image_id, prompt))

    @mcp.tool
    def music_cover_animate_status(job_id: str, profile: str | None = None) -> dict[str, Any]:
        """Check status of a cover animation job. Free read. Args: job_id."""
        return _run(profile, lambda c: c.cover_animate_status(job_id))

    @mcp.tool
    def music_cover_animate_wait(
        job_id: str,
        timeout: float = 300.0,
        poll_interval: float = 3.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Wait for a cover animation job to finish and return video_id/video_url. Free read. Args: job_id, timeout (default 300), poll_interval (default 3)."""
        return _run(
            profile, lambda c: c.cover_animate_wait(job_id, timeout=timeout, poll_interval=poll_interval)
        )

    # --- Playlists ---

    @mcp.tool
    def music_playlist_list(
        user_id: str | None = None,
        favorites: bool = False,
        public_only: bool = False,
        limit: int = 30,
        offset: int = 0,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """List playlists for the signed-in user or a specified user_id. Free read. Args: user_id (optional), favorites, public_only, limit, offset."""
        return _run(
            profile,
            lambda c: c.playlist_list(
                user_id=user_id, favorites=favorites, public_only=public_only, limit=limit, offset=offset
            ),
        )

    @mcp.tool
    def music_playlist_clips(
        playlist_id: str,
        limit: int = 50,
        offset: int = 0,
        resolve: bool = False,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """List clips in a playlist (optionally resolving full clip metadata). Free read. Args: playlist_id, limit, offset, resolve (default False)."""
        return _run(
            profile, lambda c: c.playlist_clips(playlist_id, limit=limit, offset=offset, resolve=resolve)
        )

    @mcp.tool
    def music_playlist_create(
        name: str,
        description: str | None = None,
        image_id: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Create a new playlist. Free. Args: name, description (optional), image_id (optional)."""
        return _run(profile, lambda c: c.playlist_create(name, description=description, image_id=image_id))

    @mcp.tool
    def music_playlist_update(
        playlist_id: str,
        name: str | None = None,
        description: str | None = None,
        privacy: str | None = None,
        image_id: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Update a playlist's name, description, privacy, or cover image. Free. Args: playlist_id, optional fields."""
        return _run(
            profile,
            lambda c: c.playlist_update(
                playlist_id, name=name, description=description, privacy=privacy, image_id=image_id
            ),
        )

    @mcp.tool
    def music_playlist_delete(playlist_id: str, profile: str | None = None) -> Any:
        """Delete a playlist. Free (destructive). Args: playlist_id."""
        return _run(profile, lambda c: c.playlist_delete(playlist_id))

    @mcp.tool
    def music_playlist_add(
        playlist_id: str,
        clip_ids: list[str],
        profile: str | None = None,
    ) -> Any:
        """Add songs to a playlist. Free. Args: playlist_id, clip_ids."""
        return _run(profile, lambda c: c.playlist_add_clips(playlist_id, clip_ids))

    @mcp.tool
    def music_playlist_remove(
        playlist_id: str,
        clip_ids: list[str],
        profile: str | None = None,
    ) -> Any:
        """Remove songs from a playlist. Free. Args: playlist_id, clip_ids."""
        return _run(profile, lambda c: c.playlist_remove_clips(playlist_id, clip_ids))

    @mcp.tool
    def music_playlist_reorder_clips(
        playlist_id: str,
        clip_ids: list[str],
        profile: str | None = None,
    ) -> Any:
        """Reorder clips inside a playlist. Free. Args: playlist_id, clip_ids (in desired order)."""
        return _run(profile, lambda c: c.playlist_reorder_clips(playlist_id, clip_ids))

    @mcp.tool
    def music_playlist_favorite(
        playlist_id: str,
        set_favorite: bool = True,
        profile: str | None = None,
    ) -> Any:
        """Favorite or unfavorite a playlist. Free. Args: playlist_id, set_favorite (default True)."""
        return _run(profile, lambda c: c.playlist_favorite(playlist_id, set_favorite=set_favorite))

    # --- Projects ---

    @mcp.tool
    def music_project_list(
        limit: int = 30,
        offset: int = 0,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """List the user's projects (session folders). Free read. Args: limit, offset."""
        return _run(profile, lambda c: c.project_list(limit=limit, offset=offset))

    @mcp.tool
    def music_project_get(project_id: str, profile: str | None = None) -> dict[str, Any]:
        """Get a project's details. Free read. Args: project_id."""
        return _run(profile, lambda c: c.project_get(project_id))

    @mcp.tool
    def music_project_create(
        title: str,
        description: str = "",
        cover_image_id: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Create a new project. Free. Args: title, description (optional), cover_image_id (optional)."""
        return _run(
            profile, lambda c: c.project_create(title, description=description, cover_image_id=cover_image_id)
        )

    @mcp.tool
    def music_project_update(
        project_id: str,
        title: str | None = None,
        description: str | None = None,
        cover_image_id: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Update a project's title, description, or cover image. Free. Args: project_id, optional fields."""
        return _run(
            profile,
            lambda c: c.project_update(
                project_id, title=title, description=description, cover_image_id=cover_image_id
            ),
        )

    @mcp.tool
    def music_project_delete(
        project_id: str,
        delete_conversations: bool = False,
        profile: str | None = None,
    ) -> Any:
        """Delete a project (optionally deleting its sessions). Free (destructive). Args: project_id, delete_conversations (default False)."""
        return _run(
            profile, lambda c: c.project_delete(project_id, delete_conversations=delete_conversations)
        )

    @mcp.tool
    def music_project_conversations(
        project_id: str,
        limit: int = 30,
        offset: int = 0,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """List producer chat sessions inside a project. Free read. Args: project_id, limit, offset."""
        return _run(profile, lambda c: c.project_conversations(project_id, limit=limit, offset=offset))

    # --- Spaces ---

    @mcp.tool
    def music_space_list(
        user_id: str | None = None,
        filter: str | None = None,
        space_type: list[str] | None = None,
        limit: int = 30,
        offset: int = 0,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """List interactive Spaces (web audio tools / VST plugins). Free read. Args: user_id (optional), filter, space_type (e.g. ['frontend_component', 'vst_effect', 'vst_instrument']), limit, offset."""
        return _run(
            profile,
            lambda c: c.space_list(
                user_id=user_id, filter=filter, space_type=space_type, limit=limit, offset=offset
            ),
        )

    @mcp.tool
    def music_space_get(version_id: str, profile: str | None = None) -> dict[str, Any]:
        """Get a Space version including its source files. Free read. Args: version_id."""
        return _run(profile, lambda c: c.space_get(version_id))

    @mcp.tool
    def music_space_update(
        version_id: str,
        name: str | None = None,
        privacy: str | None = None,
        description: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Update a Space's name, privacy, or description. Free. Args: version_id, optional fields."""
        return _run(
            profile, lambda c: c.space_update(version_id, name=name, privacy=privacy, description=description)
        )

    @mcp.tool
    def music_space_delete(space_id: str, profile: str | None = None) -> Any:
        """Delete a Space. Free (destructive). Args: space_id."""
        return _run(profile, lambda c: c.space_delete(space_id))

    # --- Music Videos ---

    @mcp.tool
    def music_video_list(
        user_id: str | None = None,
        filter: str | None = None,
        limit: int = 30,
        offset: int = 0,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """List generated music videos. Free read. Args: user_id (optional), filter, limit, offset."""
        return _run(
            profile, lambda c: c.video_list(user_id=user_id, filter=filter, limit=limit, offset=offset)
        )

    @mcp.tool
    def music_video_get(video_id: str, profile: str | None = None) -> dict[str, Any]:
        """Get metadata and video_url for a music video. Free read. Args: video_id."""
        return _run(profile, lambda c: c.video_get(video_id))

    @mcp.tool
    def music_video_status(video_id: str, profile: str | None = None) -> dict[str, Any]:
        """Check generation status of a music video. Free read. Args: video_id."""
        return _run(profile, lambda c: c.video_status(video_id))

    @mcp.tool
    def music_video_wait(
        video_id: str,
        timeout: float = 600.0,
        poll_interval: float = 5.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Wait for a music video generation to complete. Free read. Args: video_id, timeout (default 600), poll_interval (default 5)."""
        return _run(profile, lambda c: c.video_wait(video_id, timeout=timeout, poll_interval=poll_interval))

    @mcp.tool
    def music_video_create(
        clip_id: str,
        user_message: str = "",
        aspect_ratio: str = "9:16",
        resolution: str = "720p",
        start_s: float = 0.0,
        duration_s: float = 30.0,
        render_lyrics: bool = True,
        conversation_id: str | None = None,
        wait: bool = False,
        timeout: float = 300.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Create a full music video for a song clip. SPENDS CREDITS. Args: clip_id, user_message (visual direction), aspect_ratio ('9:16'|'16:9'), resolution ('720p'), start_s, duration_s, render_lyrics, wait (default False)."""
        return _run(
            profile,
            lambda c: c.video_create_music_video(
                clip_id,
                user_message=user_message,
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

    @mcp.tool
    def music_video_create_social(
        clip_id: str,
        length_s: float = 15.0,
        conversation_id: str | None = None,
        wait: bool = False,
        timeout: float = 300.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Create a short social video for a clip. SPENDS CREDITS / QUOTA. Args: clip_id, length_s (default 15), wait (default False)."""
        return _run(
            profile,
            lambda c: c.video_create_social(
                clip_id, length_s=length_s, conversation_id=conversation_id, wait=wait, timeout=timeout
            ),
        )

    @mcp.tool
    def music_video_download(
        video_id: str,
        output_path: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Download a music video MP4 to downloads_dir/music/. Free read. Args: video_id, output_path (optional)."""
        return _run(profile, lambda c: c.video_download(video_id, output_path=output_path))

    @mcp.tool
    def music_video_delete(video_id: str, profile: str | None = None) -> Any:
        """Delete a music video. Free (destructive). Args: video_id."""
        return _run(profile, lambda c: c.video_delete(video_id))

    # --- Library / Uploads ---

    @mcp.tool
    def music_library_upload(
        file_path: str,
        is_recording: bool = False,
        confirm: bool = True,
        wait_timeout: float = 180.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Upload a local audio file for remixing or saving to your Sound/Vocal library. Free. Args: file_path, is_recording (default False), confirm (default True)."""
        return _run(
            profile,
            lambda c: c.audio_upload(
                file_path, is_recording=is_recording, confirm=confirm, wait_timeout=wait_timeout
            ),
        )

    @mcp.tool
    def music_library_audio_list(
        asset_type: str = "Sound",
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """List saved audio ingredients (Sound, Vocal, or Stem) in your Mono library. Free read. Args: asset_type ('Sound'|'Vocal'|'Stem')."""
        return _run(profile, lambda c: c.audio_library_list(asset_type=asset_type))

    @mcp.tool
    def music_library_audio_save(
        audio_clip_id: str,
        asset_type: str = "Sound",
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Save an uploaded or generated clip into your reusable Sound or Vocal library. Free. Args: audio_clip_id, asset_type ('Sound'|'Vocal')."""
        return _run(profile, lambda c: c.audio_library_save(audio_clip_id, asset_type=asset_type))

    @mcp.tool
    def music_library_text_list(
        asset_type: str = "Lyrics",
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """List saved lyrics/text items in your Mono library. Free read. Args: asset_type (default 'Lyrics')."""
        return _run(profile, lambda c: c.text_library_list(asset_type=asset_type))

    @mcp.tool
    def music_library_text_save(
        title: str,
        text: str,
        asset_type: str = "Lyrics",
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Save a lyrics/text snippet to your Mono library. Free. Args: title, text, asset_type (default 'Lyrics')."""
        return _run(profile, lambda c: c.text_library_save(title, text, asset_type=asset_type))

    # --- Explore & Search ---

    @mcp.tool
    def music_explore_clips(
        category: str = "featured",
        limit: int = 20,
        offset: int = 0,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """Browse featured or live community songs. Free public read. Args: category ('featured'|'live'), limit (default 20), offset."""
        return _run(profile, lambda c: c.featured_clips(category=category, limit=limit, offset=offset))

    @mcp.tool
    def music_explore_playlists(profile: str | None = None) -> list[dict[str, Any]]:
        """Browse featured playlists. Free public read. Args: profile (optional)."""
        return _run(profile, lambda c: c.featured_playlists())

    @mcp.tool
    def music_explore_spaces(
        category: str = "featured",
        limit: int = 20,
        offset: int = 0,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """Browse featured or live community Spaces. Free public read. Args: category ('featured'|'live'), limit, offset."""
        return _run(profile, lambda c: c.featured_spaces(category=category, limit=limit, offset=offset))

    @mcp.tool
    def music_explore_videos(
        category: str = "featured",
        limit: int = 20,
        offset: int = 0,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """Browse featured or live community music videos. Free public read. Args: category ('featured'|'live'), limit, offset."""
        return _run(profile, lambda c: c.featured_videos(category=category, limit=limit, offset=offset))

    @mcp.tool
    def music_explore_suggestions(profile: str | None = None) -> list[str]:
        """Get musical style prompt suggestions. Free public read. Args: profile (optional)."""
        return _run(profile, lambda c: c.suggestions())

    @mcp.tool
    def music_explore_templates(profile: str | None = None) -> list[dict[str, Any]]:
        """Get random sound condition templates. Free public read. Args: profile (optional)."""
        return _run(profile, lambda c: c.templates())

    @mcp.tool
    def music_search_clips(
        query: str,
        limit: int = 20,
        offset: int = 0,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search public Flow Music songs by title and sound. Free read (requires login). Args: query, limit, offset."""
        return _run(profile, lambda c: c.search_clips(query, limit=limit, offset=offset))

    @mcp.tool
    def music_search_playlists(
        query: str,
        limit: int = 20,
        offset: int = 0,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search public Flow Music playlists. Free read (requires login). Args: query, limit, offset."""
        return _run(profile, lambda c: c.search_playlists(query, limit=limit, offset=offset))

    @mcp.tool
    def music_search_users(query: str, profile: str | None = None) -> list[dict[str, Any]]:
        """Search Flow Music creators by username. Free read (requires login). Args: query."""
        return _run(profile, lambda c: c.search_users(query))

    # --- Users & After Hours ---

    @mcp.tool
    def music_user_profile(user_id: str, profile: str | None = None) -> dict[str, Any]:
        """Get a user's public profile by user_id. Free public read. Args: user_id."""
        return _run(profile, lambda c: c.user_profile(user_id))

    @mcp.tool
    def music_user_by_username(username: str, profile: str | None = None) -> dict[str, Any] | None:
        """Resolve a Flow Music username to user_id and profile metadata. Free public read. Args: username."""
        return _run(profile, lambda c: c.user_by_username(username))

    @mcp.tool
    def music_after_hours_list(
        limit: int = 30,
        offset: int = 0,
        mono: bool = True,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """List After Hours background-generated sessions. Free read. Args: limit, offset, mono (default True)."""
        return _run(profile, lambda c: c.after_hours_sessions(limit=limit, offset=offset, mono=mono))

    # --- Added for parity with the CLI ---

    @mcp.tool
    def music_account_billing_summary(tz: str = "+00:00", profile: str | None = None) -> Any:
        """Get detailed billing summary. Args: tz (Timezone offset, e.g. +01:00.)."""
        return _run(profile, lambda c: c.billing_summary(tz=tz))

    @mcp.tool
    def music_song_user(
        user_id: str, limit: int = 30, offset: int = 0, public_only: bool = True, profile: str | None = None
    ) -> Any:
        """List songs by a specific user ID. Args: user_id, limit, offset, public_only."""
        return _run(
            profile, lambda c: c.song_user(user_id, limit=limit, offset=offset, public_only=public_only)
        )

    @mcp.tool
    def music_song_recipes(clip_ids: list[str], profile: str | None = None) -> Any:
        """Get edit recipes for clips. Args: clip_ids."""
        return _run(profile, lambda c: c.song_recipes(clip_ids))

    @mcp.tool
    def music_song_oembed(clip_id: str, profile: str | None = None) -> Any:
        """Get oEmbed metadata for a public song. Args: clip_id."""
        return _run(profile, lambda c: c.song_oembed(clip_id))

    @mcp.tool
    def music_chat_running_job(conversation_id: str, profile: str | None = None) -> Any:
        """Check if a conversation has an active running job. Args: conversation_id."""
        return _run(profile, lambda c: c.chat_running_job(conversation_id))

    @mcp.tool
    def music_chat_transcript(conversation_id: str, profile: str | None = None) -> Any:
        """Get full JSON transcript of a conversation. Args: conversation_id."""
        return _run(profile, lambda c: c.chat_transcript(conversation_id))

    @mcp.tool
    def music_chat_react(conversation_id: str, part_id: str, emoji: str, profile: str | None = None) -> Any:
        """React with an emoji to a message part in a Mono chat. Args: conversation_id, part_id, emoji."""
        return _run(profile, lambda c: c.chat_react(conversation_id, part_id, emoji))

    @mcp.tool
    def music_playlist_get(playlist_ids: list[str], profile: str | None = None) -> Any:
        """Get metadata for one or more playlists. Args: playlist_ids."""
        return _run(profile, lambda c: c.playlist_get(playlist_ids))

    @mcp.tool
    def music_playlist_reorder(playlist_ids: list[str], profile: str | None = None) -> Any:
        """Reorder your playlists. Args: playlist_ids."""
        return _run(profile, lambda c: c.playlist_reorder(playlist_ids))

    @mcp.tool
    def music_playlist_following(limit: int = 30, offset: int = 0, profile: str | None = None) -> Any:
        """List playlists from followed creators. Args: limit, offset."""
        return _run(profile, lambda c: c.playlist_following(limit=limit, offset=offset))

    @mcp.tool
    def music_playlist_trending(
        period: str = "daily", limit: int = 30, offset: int = 0, profile: str | None = None
    ) -> Any:
        """List trending playlists. Args: period (daily, weekly, or monthly.), limit, offset."""
        return _run(profile, lambda c: c.playlist_trending(period=period, limit=limit, offset=offset))

    @mcp.tool
    def music_project_clips(project_id: str, profile: str | None = None) -> Any:
        """List clip IDs in a project. Args: project_id."""
        return _run(profile, lambda c: c.project_clip_ids(project_id))

    @mcp.tool
    def music_project_add_conversations(
        project_id: str, conversation_ids: list[str], profile: str | None = None
    ) -> Any:
        """Add sessions to a project. Args: project_id, conversation_ids."""
        return _run(profile, lambda c: c.project_add_conversations(project_id, conversation_ids))

    @mcp.tool
    def music_project_remove_conversations(
        project_id: str, conversation_ids: list[str], profile: str | None = None
    ) -> Any:
        """Remove sessions from a project. Args: project_id, conversation_ids."""
        return _run(profile, lambda c: c.project_remove_conversations(project_id, conversation_ids))

    @mcp.tool
    def music_project_reorder(project_ids: list[str], profile: str | None = None) -> Any:
        """Reorder projects. Args: project_ids."""
        return _run(profile, lambda c: c.project_reorder(project_ids))

    @mcp.tool
    def music_space_metadata(version_id: str, profile: str | None = None) -> Any:
        """Get Space metadata. Args: version_id."""
        return _run(profile, lambda c: c.space_metadata(version_id))

    @mcp.tool
    def music_space_delete_version(version_id: str, profile: str | None = None) -> Any:
        """Delete a specific Space version. Args: version_id. Cannot be undone."""
        return _run(profile, lambda c: c.space_version_delete(version_id))

    @mcp.tool
    def music_space_favorite(version_id: str, unfavorite: bool = False, profile: str | None = None) -> Any:
        """Favorite or unfavorite a Space. Args: version_id, unfavorite."""
        return _run(profile, lambda c: c.space_favorite(version_id, set_favorite=not unfavorite))

    @mcp.tool
    def music_space_remix(version_id: str, profile: str | None = None) -> Any:
        """Create a new Producer session forked from a Space version. Args: version_id."""
        return _run(profile, lambda c: c.space_remix_session(version_id))

    @mcp.tool
    def music_video_quota(profile: str | None = None) -> Any:
        """Check social video quota."""
        return _run(profile, lambda c: c.video_quota())

    @mcp.tool
    def music_video_update(video_id: str, privacy: str, profile: str | None = None) -> Any:
        """Update a music video's privacy. Args: video_id, privacy. privacy is public, unlisted or private; public makes the video visible to everyone."""
        return _run(profile, lambda c: c.video_update(video_id, privacy=privacy))

    @mcp.tool
    def music_video_favorite(video_id: str, unfavorite: bool = False, profile: str | None = None) -> Any:
        """Favorite or unfavorite a music video. Args: video_id, unfavorite."""
        return _run(profile, lambda c: c.video_favorite(video_id, set_favorite=not unfavorite))

    @mcp.tool
    def music_library_audio_rename(item_id: str, title: str, profile: str | None = None) -> Any:
        """Rename an audio library ingredient. Args: item_id, title."""
        return _run(profile, lambda c: c.audio_library_rename(item_id, title))

    @mcp.tool
    def music_library_audio_trim(
        item_id: str, start_s: float, end_s: float, profile: str | None = None
    ) -> Any:
        """Trim an audio library ingredient. Args: item_id, start_s, end_s."""
        return _run(profile, lambda c: c.audio_library_trim(item_id, start_s=start_s, end_s=end_s))

    @mcp.tool
    def music_library_audio_delete(item_id: str, profile: str | None = None) -> Any:
        """Delete an audio library ingredient. Args: item_id. Cannot be undone."""
        return _run(profile, lambda c: c.audio_library_delete(item_id))

    @mcp.tool
    def music_library_text_update(
        item_id: str, title: str | None = None, text: str | None = None, profile: str | None = None
    ) -> Any:
        """Update a saved text/lyrics item. Args: item_id, title, text."""
        return _run(profile, lambda c: c.text_library_update(item_id, title=title, text=text))

    @mcp.tool
    def music_library_text_delete(item_id: str, profile: str | None = None) -> Any:
        """Delete a saved text/lyrics item. Args: item_id. Cannot be undone."""
        return _run(profile, lambda c: c.text_library_delete(item_id))

    @mcp.tool
    def music_explore_daw_plugin(channel: str = "prod", profile: str | None = None) -> Any:
        """List Flow Music DAW plugin releases (public). Args: channel."""
        return _run(profile, lambda c: c.daw_plugin_releases(channel=channel))

    @mcp.tool
    def music_user_details(user_ids: list[str], profile: str | None = None) -> Any:
        """Get detailed info for one or more user IDs. Args: user_ids."""
        return _run(profile, lambda c: c.user_details(user_ids))

    @mcp.tool
    def music_user_stats(user_ids: list[str], profile: str | None = None) -> Any:
        """Get follower/following/song stats for one or more user IDs. Args: user_ids."""
        return _run(profile, lambda c: c.user_stats(user_ids))

    @mcp.tool
    def music_user_follow(user_id: str, unfollow: bool = False, profile: str | None = None) -> Any:
        """Follow or unfollow a user. Args: user_id, unfollow. Visible to that user."""
        return _run(profile, lambda c: c.set_follow(user_id, follow=not unfollow))

    @mcp.tool
    def music_user_followers(
        user_id: str, limit: int = 30, offset: int = 0, profile: str | None = None
    ) -> Any:
        """List a user's followers. Args: user_id, limit, offset."""
        return _run(profile, lambda c: c.followers(user_id, limit=limit, offset=offset))

    @mcp.tool
    def music_user_following(
        user_id: str, limit: int = 30, offset: int = 0, profile: str | None = None
    ) -> Any:
        """List accounts a user follows. Args: user_id, limit, offset."""
        return _run(profile, lambda c: c.following(user_id, limit=limit, offset=offset))

    @mcp.tool
    def music_user_pins(user_id: str, profile: str | None = None) -> Any:
        """List pinned songs on a user's profile. Args: user_id."""
        return _run(profile, lambda c: c.pinned_clips(user_id))

    @mcp.tool
    def music_user_pin(clip_id: str, profile: str | None = None) -> Any:
        """Pin a song to your profile. Args: clip_id. Shows on your public profile."""
        return _run(profile, lambda c: c.pin_clip(clip_id))

    @mcp.tool
    def music_user_unpin(clip_id: str, profile: str | None = None) -> Any:
        """Unpin a song from your profile. Args: clip_id."""
        return _run(profile, lambda c: c.unpin_clip(clip_id))

    @mcp.tool
    def music_after_hours_accept(
        conversation_id: str, reject: bool = False, mono: bool = True, profile: str | None = None
    ) -> Any:
        """Accept or reject an After Hours session. Args: conversation_id, reject, mono."""
        return _run(profile, lambda c: c.after_hours_accept(conversation_id, accepted=not reject, mono=mono))

    @mcp.tool
    def music_after_hours_status(conversation_id: str, profile: str | None = None) -> Any:
        """Check status of an After Hours session. Args: conversation_id."""
        return _run(profile, lambda c: c.after_hours_status(conversation_id))

    @mcp.tool
    def music_chat_tool_call(
        tool_name: str,
        args: dict[str, Any] | None = None,
        conversation_id: str | None = None,
        wait: bool = True,
        timeout: float = 300.0,
        profile: str | None = None,
    ) -> Any:
        """Execute any backend Producer tool directly, e.g. lyria__generate_song. MAY SPEND CREDITS, depending on the tool. Args: tool_name, args (tool arguments object), conversation_id, wait, timeout."""
        return _run(
            profile,
            lambda c: c.tool_call(
                tool_name, args or {}, conversation_id=conversation_id, wait=wait, timeout=timeout
            ),
        )
