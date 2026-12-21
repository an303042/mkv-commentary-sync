from unittest.mock import patch

from core import output_plan as op
from core.mux import build_mkvmerge_command
from core.output_plan import MediaTrack


def _target():
    return [
        MediaTrack(0, "video", "H.264", "und", "", default=True, dimensions="1920x1080"),
        MediaTrack(1, "audio", "DTS", "eng", "English 5.1", default=True, channels=6),
        MediaTrack(2, "subtitles", "SRT", "eng", "English"),
        MediaTrack(3, "subtitles", "PGS", "heb", "Hebrew", forced=True),
    ]


def _commentary(track_id=2, name="Director Commentary"):
    return MediaTrack(track_id, "audio", "AC-3", "eng", name, default=True, channels=2)


def _keys(plan):
    return [e.key for e in plan]


def test_parse_identify_json_reads_all_track_types_and_flags():
    data = {"tracks": [
        {"id": 0, "type": "video", "codec": "AVC/H.264/MPEG-4p10",
         "properties": {"codec_id": "V_MPEG4/ISO/AVC", "pixel_dimensions": "1920x1080",
                        "default_track": True, "language": "und"}},
        {"id": 1, "type": "audio", "codec": "AC-3",
         "properties": {"codec_id": "A_AC3", "audio_channels": 2, "language": "eng",
                        "track_name": "Commentary", "flag_commentary": True}},
        {"id": 2, "type": "subtitles", "codec": "SubRip/SRT",
         "properties": {"codec_id": "S_TEXT/UTF8", "language": "heb", "forced_track": True}},
    ]}
    tracks = op.parse_identify_json(data)
    assert [t.type for t in tracks] == ["video", "audio", "subtitles"]
    assert tracks[0].codec == "H.264" and tracks[0].details == "1920x1080" and tracks[0].default
    assert tracks[1].codec == "AC-3" and tracks[1].commentary and tracks[1].details == "2ch"
    assert tracks[2].codec == "SRT" and tracks[2].forced


def test_default_plan_puts_source_audio_after_target_audio_not_default():
    plan = op.build_default_plan(_target(), [_commentary()])
    assert _keys(plan) == [(0, 0), (0, 1), (1, 2), (0, 2), (0, 3)]
    added = plan[2]
    assert added.from_source and not added.default and added.commentary


def test_sync_source_tracks_keeps_user_edits_and_position():
    plan = op.build_default_plan(_target(), [_commentary()])
    plan[2].name = "Renamed"
    op.move(plan, [2], -1)                      # commentary before English audio
    plan = op.sync_source_tracks(plan, [_commentary(), _commentary(3, "Cast commentary")])
    assert _keys(plan) == [(0, 0), (1, 2), (0, 1), (1, 3), (0, 2), (0, 3)]
    assert plan[1].name == "Renamed"
    plan = op.sync_source_tracks(plan, [_commentary(3, "Cast commentary")])
    assert _keys(plan) == [(0, 0), (0, 1), (1, 3), (0, 2), (0, 3)]


def test_set_default_is_exclusive_per_type():
    plan = op.build_default_plan(_target(), [_commentary()])
    op.set_default(plan, 2, True)
    assert [e.default for e in plan if e.type == "audio"] == [False, True]
    assert plan[0].default    # video untouched
    op.set_default(plan, 2, False)
    assert not any(e.default for e in plan if e.type == "audio")


def test_move_stops_at_edges_and_keeps_block_together():
    plan = op.build_default_plan(_target(), [])
    assert op.move(plan, [0, 1], -1) == [0, 1]
    assert op.move(plan, [2, 3], -1) == [1, 2]
    assert _keys(plan) == [(0, 0), (0, 2), (0, 3), (0, 1)]


def test_validate_plan_flags_bad_language_and_empty_output():
    plan = op.build_default_plan(_target(), [])
    plan[1].language = "english!"
    errors, _ = op.validate_plan(plan)
    assert any("language" in e for e in errors)
    for e in plan:
        e.keep = False
    errors, warnings = op.validate_plan(plan)
    assert "The output would have no tracks." in errors
    assert any("No video" in w for w in warnings)


def test_mkvmerge_command_follows_plan():
    plan = op.build_default_plan(_target(), [_commentary()])
    op.set_default(plan, 2, True)
    plan[2].name = "Director's Commentary"
    plan[3].keep = False                         # drop English subs
    op.move(plan, [4], -2)                       # Hebrew subs right after English audio
    with patch("core.mux.resolve_tool_path", return_value="mkvmerge"):
        cmd = build_mkvmerge_command("t.mkv", "s.mkv", [], 1500, "o.mkv", plan=plan)

    t_at, s_at = cmd.index("t.mkv"), cmd.index("s.mkv")
    target_opts, source_opts = cmd[3:t_at], cmd[t_at + 1:s_at]

    assert cmd[:3] == ["mkvmerge", "-o", "o.mkv"]
    # target: only the kept subtitle track, video/audio copied whole
    assert target_opts[:2] == ["--subtitle-tracks", "3"]
    assert "--video-tracks" not in target_opts and "--audio-tracks" not in target_opts
    pairs = list(zip(target_opts, target_opts[1:]))
    assert ("--default-track-flag", "1:0") in pairs      # English audio no longer default
    assert ("--forced-display-flag", "3:1") in pairs     # Hebrew stays forced
    assert ("--track-name", "2:English") not in pairs    # dropped track gets no options
    # source: sync + only the chosen audio, renamed, default
    assert source_opts[:2] == ["--sync", "2:1500"]
    assert ["--no-video", "--audio-tracks", "2", "--no-subtitles"] == source_opts[2:6]
    assert ["--track-name", "2:Director's Commentary"] == source_opts[6:8]
    assert ["--default-track-flag", "2:1"] == source_opts[10:12]
    assert ["--commentary-flag", "2:1"] == source_opts[14:16]
    assert cmd[-2:] == ["--track-order", "0:0,0:1,0:3,1:2"]


def test_mkvmerge_command_without_plan_is_unchanged():
    with patch("core.mux.resolve_tool_path", return_value="mkvmerge"):
        cmd = build_mkvmerge_command("t.mkv", "s.mkv", [2], 100, "o.mkv")
    assert cmd == ["mkvmerge", "-o", "o.mkv", "t.mkv", "--sync", "2:100",
                   "--audio-tracks", "2", "--no-video", "--no-subtitles", "s.mkv"]


# ── Source subtitles and offset adjustments ───────────────────────────────────────────────

def _source_sub(track_id, name="English", forced=False):
    return MediaTrack(track_id, "subtitles", "SRT", "eng", name, default=True, forced=forced)


def test_source_subtitles_go_after_target_subtitles_and_keep_forced():
    plan = op.build_default_plan(_target(), [_commentary(), _source_sub(5, "Commentary subs", forced=True)])
    assert _keys(plan) == [(0, 0), (0, 1), (1, 2), (0, 2), (0, 3), (1, 5)]
    sub = plan[-1]
    assert sub.forced and sub.commentary and not sub.default


def test_source_subtitles_land_at_end_when_target_has_none():
    target = [t for t in _target() if t.type != "subtitles"]
    plan = op.build_default_plan(target, [_source_sub(5)])
    assert _keys(plan) == [(0, 0), (0, 1), (1, 5)]


def test_source_video_is_never_added():
    video = MediaTrack(0, "video", "H.264", "und", "")
    plan = op.build_default_plan(_target(), [video])
    assert not any(e.from_source for e in plan)


def test_default_source_subtitle_ids_picks_commentary_subtitles_only():
    tracks = [_commentary(2), _source_sub(4, "English"), _source_sub(5, "Director's Commentary"),
              MediaTrack(6, "subtitles", "PGS", "eng", "", commentary=True)]
    assert op.default_source_subtitle_ids(tracks) == [5, 6]


def test_mkvmerge_command_syncs_each_source_track_with_its_adjustment():
    plan = op.build_default_plan(_target(), [_commentary(), _source_sub(5, forced=True)])
    plan[-1].extra_offset_ms = -250
    with patch("core.mux.resolve_tool_path", return_value="mkvmerge"):
        cmd = build_mkvmerge_command("t.mkv", "s.mkv", [], 1500, "o.mkv",
                                     drift_factor=1.001, source_duration_ms=1000, plan=plan)
    s_at = cmd.index("s.mkv")
    source_opts = cmd[cmd.index("t.mkv") + 1:s_at]
    assert source_opts[:4] == ["--sync", "2:1500,1001/1000", "--sync", "5:1250,1001/1000"]
    assert source_opts[4:9] == ["--no-video", "--audio-tracks", "2", "--subtitle-tracks", "5"]
    pairs = list(zip(source_opts, source_opts[1:]))
    assert ("--forced-display-flag", "5:1") in pairs
    assert cmd[-1] == "0:0,0:1,1:2,0:2,0:3,1:5"


def test_describe_plan_shows_total_sync_for_source_rows():
    plan = op.build_default_plan(_target(), [_source_sub(5)])
    plan[-1].extra_offset_ms = 300
    line = op.describe_plan(plan, offset_ms=-1000)[-1]
    assert "sync -700 ms incl. +300 ms adjustment" in line


# ── Subtitle lines lost to a negative shift ───────────────────────────────────

def test_lost_line_starts_uses_shift_and_stretch():
    from core.subtitle_check import lost_line_starts
    starts = [0.5, 1.0, 1.19, 1.2, 5.0]
    assert lost_line_starts(starts, -1200) == [0.5, 1.0, 1.19]
    assert lost_line_starts(starts, 500) == []
    # with a 1.25x stretch, 1.0 s -> 1.25 s, which survives a -1200 ms shift
    assert lost_line_starts(starts, -1200, factor=1.25) == [0.5]


def test_subtitle_start_times_asks_ffprobe_for_the_nth_subtitle_stream():
    from core import subtitle_check as sc
    with patch("core.subtitle_check.resolve_tool_path", return_value="ffprobe"), patch(
        "core.subtitle_check.subprocess.run"
    ) as run:
        run.return_value.returncode = 0
        run.return_value.stdout = "1.000000\n2.500000,\nN/A\n9.0\n"
        times = sc.subtitle_start_times("s.mkv", 2, until_s=3.0)
    args = run.call_args[0][0]
    assert args[args.index("-select_streams") + 1] == "s:2"
    assert times == [1.0, 2.5]
