"""命令入口：vidoc 的一切操作都从这里进，人和 agent 用同一套命令。

程序、依赖、产物都在全局唯一的 ~/.vidoc/ 里（见 workspace）；处理流程见 pipeline。
命令不交互：会删东西的批量操作必须显式确认（--yes），出错时退出码非 0、原因写在 stderr。
"""

import argparse
import logging
import os
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from typing import Any

from vidoc import config, contract_io, dev, installer, pipeline, workspace
from vidoc.split.probe import contract as probe_contract
from vidoc.split.probe.contract import UnsupportedInput
from vidoc.split.sound import contract as sound_contract
from vidoc.split.speech.contract import Ask, LanguageUnknown, SpeechUnavailable, Supplies
from vidoc.timeline.ids import Span, SpanError, check_within, parse_span, span_text, timestamp
from vidoc.watch.audio.core import (
    Grid,
    GridError,
    Picture,
    Tempo,
    grid_note,
    parse_grid,
    speech_status,
    tempo_notes,
)
from vidoc.watch.detail.core import (
    CROP_HELP,
    SHEET_HELP,
    WAYS,
    Spec,
    SpecError,
    check_sheet,
    parse,
    parse_crop,
)
from vidoc.watch.index import contract as index_contract
from vidoc.watch.index import core as index_core
from vidoc.watch.index.layers import megabytes
from vidoc.watch.replay import contract as replay_contract

_VERBOSE = "打印每一步的日志；写在命令前后都行"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="vidoc",
        description="给 AI agent 一组看本地视频和音频的命令：基本信息、取原画面、逐秒浏览、"
        "声音图表、转写，按问题组合，彼此没有先后依赖；同一个视频的结果放在一个目录，配一份地图。"
        "程序和产物都在 ~/.vidoc/ 里。AI agent 怎么用：运行命令 vidoc skill。",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help=_VERBOSE)
    parser.add_argument(
        "--version", action="version", version=f"vidoc {version('vidoc')}", help="打印版本号"
    )
    # 每条命令也认 -v：写在命令前后都行。命令这一层不给默认值，免得盖掉写在前面的
    verbose = argparse.ArgumentParser(add_help=False)
    verbose.add_argument(
        "-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=_VERBOSE
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name: str, **kwargs: Any) -> argparse.ArgumentParser:
        return sub.add_parser(name, parents=[verbose], **kwargs)

    inf = command(
        "info", help="文件的基本信息：时长、画面、编码、全部音轨、内嵌字幕；只读文件头，不解码"
    )
    inf.add_argument("video", type=Path, help="本地视频文件或音频文件")
    for name, help_text in [
        (
            "browse",
            "逐秒浏览一个视频：每秒一格的主线图、一秒里有变化的另出补充图，地图最后多一张逐秒表",
        ),
        ("replay", "在 browse 之上，把 AI 看到的格子拼回视频，和原视频并排对比（验证用）"),
    ]:
        p = command(name, help=help_text)
        p.add_argument(
            "video",
            type=Path,
            help="本地视频文件：MP4、MOV、MKV、WebM、GIF 等，能解出画面就行；"
            "音频文件用 vidoc audio",
        )
        p.add_argument(
            "--budget", type=int, default=pipeline.DEFAULT_BUDGET,
            help=f"两张保留帧之间允许没被看到的新增信息量（字节），默认 {pipeline.DEFAULT_BUDGET}",
        )  # fmt: skip
    fr = command(
        "frame",
        help="从原视频取出画面看细节：某一格、某一刻的原尺寸画面，或一段时间的连续帧",
        # 写法逐行列出、不折行：自动折行会把 0:05-2 从短横线处断开
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="WHAT 的写法（可以写多个）：\n"
        + "\n".join(f"  {example:<12}{name}：{what}" for example, name, what in WAYS),
    )
    fr.add_argument("video", type=Path, help="本地视频文件；不必先 browse")
    fr.add_argument("what", nargs="+", metavar="WHAT", help="取什么，写法见下")
    fr.add_argument("--crop", metavar="左,上,右,下", help=CROP_HELP)
    fr.add_argument("--sheet", action="store_true", help=SHEET_HELP)
    au = command(
        "audio",
        help="按需看声音：对齐时间轴的音轨，每分钟一张声音图和一张逐秒表；可放大一段、标拍网格",
    )
    au.add_argument(
        "video", type=Path,
        help="本地视频文件（不必先 browse），或音频文件：MP3、WAV、M4A、FLAC 等，能解出声音就行",
    )  # fmt: skip
    au.add_argument(
        "spans", nargs="*", metavar="起..止",
        help="把这一段放大成一张图和一张表，如 0:44..0:50、1:02.5..1:03；可以写多个",
    )  # fmt: skip
    au.add_argument(
        "--grid", metavar="BPM@时间",
        help="在放大的每一段上标出你选定的拍网格：表里多一列\"拍\"、图上画拍线；写法和节拍候选"
        "打印的 BPM、第 0 拍一样，如 112.81@0:00.401",
    )  # fmt: skip
    sp = command(
        "speech",
        help="转写人声：时间对齐的句子，一句一行；声音图表里叠的是整片的转写",
    )
    sp.add_argument("video", type=Path, help="本地视频文件或音频文件（不必先 browse）")
    sp.add_argument(
        "spans", nargs="*", metavar="起..止",
        help="只转写这几段，各自从写的那一刻开始听，如 1:29..1:54；可以写多个；不写是整片",
    )  # fmt: skip
    sp.add_argument(
        "--engine", choices=pipeline.SPEECH_ENGINES,
        help="用哪个引擎；不写用 ~/.vidoc/config.toml 里 [speech] 的 engine，没设是 "
        f"{pipeline.DEFAULT_SPEECH_ENGINE}。whisper 在本机离线识别，第一次用时下载约 488 MB 的"
        "模型；doubao 把要听的音频传到豆包语音（火山引擎）识别，按时长计费，密钥放在 "
        "~/.vidoc/keys/doubao.env",
    )  # fmt: skip
    sp.add_argument(
        "--language", metavar="代码",
        help="按什么语言听，ISO 639 代码，如 zh、en、ko、ja；不写用 config.toml 里 [speech] "
        "的 language，没设由引擎自己定：whisper 听开头 30 秒认一种，doubao 按中英文和几种方言听",
    )  # fmt: skip
    command("list", help="列出处理过的视频：原视频、时长、已有的、占用、地图在哪")
    rm = command("rm", help="删掉指定视频的产物：给原视频路径，或 vidoc list 里的名字；原视频不动")
    rm.add_argument("targets", nargs="+", metavar="视频或名字")
    clean = command("clean", help="删掉全部视频的产物；不加 --yes 只列出会删什么")
    clean.add_argument("--yes", action="store_true", help="确认删除")
    inst = command("install", help="把 vidoc 装进 ~/.vidoc/；通常由安装命令 install.sh 调用")
    inst.add_argument("--from", dest="source", type=Path, required=True, help="vidoc 源码目录")
    command("update", help="从安装时的源码重装 vidoc")
    sk = command("skill", help="AI agent 的读法在哪；给一个目录，就把它装成那个客户端的全局 skill")
    sk.add_argument(
        "dir", nargs="?", type=Path,
        help="你所在客户端的全局 skill 目录；在里面建一个叫 vidoc 的软链，卸载时一并删掉",
    )  # fmt: skip
    un = command("uninstall", help="删掉整个 ~/.vidoc/（程序、全部产物、设置和密钥），去掉 PATH")
    un.add_argument("--yes", action="store_true", help="确认卸载")
    dv = command("dev", help="开发 vidoc 本身：门禁检查、发版；在 vidoc 源码目录里运行")
    dev_sub = dv.add_subparsers(dest="dev_command", required=True)
    chk = dev_sub.add_parser(
        "check", parents=[verbose],
        help="跑全部门禁：测试、lint、格式、类型、依赖规则；第一个没过就停下",
    )  # fmt: skip
    chk.add_argument(
        "--whisper", action="store_true",
        help="测试里连真模型转写一起跑：用 vidoc speech 下载的模型，以 macOS 的 say 合成人声",
    )  # fmt: skip
    rel = dev_sub.add_parser(
        "release", parents=[verbose],
        help="发版：核对分支与版本号，把 CHANGELOG.md 的「## 未发布」一节定为这一版，改版本号，"
        "跑全部门禁，再提交、打 tag、推送、建 GitHub Release",
    )  # fmt: skip
    rel.add_argument("new", metavar="X.Y.Z", help="新版本号，须比当前新")
    args = parser.parse_args(argv)

    _logging(args.verbose)
    root = workspace.home()
    try:
        match args.command:
            case "info":
                return _info(root, args.video)
            case "browse" | "replay":
                return _process(root, args.video, args.budget, args.command)
            case "frame":
                return _frame(root, args.video, args.what, args.crop, args.sheet)
            case "speech":
                ask = _speech_ask(root, args.engine, args.language)
                return _speech(root, args.video, args.spans, ask)
            case "audio":
                return _audio(root, args.video, args.spans, args.grid)
            case "list":
                return _list(root)
            case "rm":
                return _rm(root, args.targets)
            case "clean":
                return _clean(root, args.yes)
            case "install" | "update":
                return _install(root, args.source if args.command == "install" else None)
            case "skill":
                return _skill(root, args.dir)
            case "dev" if args.dev_command == "check":
                return _dev_check(root, args.whisper)
            case "dev":
                return _dev_release(args.new)
            case _:
                return _uninstall(root, args.yes)
    except _Stop as e:
        print(e, file=sys.stderr)
        return e.code
    except (SpecError, SpanError, GridError, LanguageUnknown, config.ConfigError) as e:
        # 写法不对，或指向视频里没有的时刻；设置文件写得不对
        print(e, file=sys.stderr)
        return 2
    except config.KeyUnavailable as e:
        # 云端引擎的密钥没放好：在动手之前停下，什么都没做
        print(e, file=sys.stderr)
        return 4


class _Stop(Exception):
    """命令到此为止：消息写到 stderr，code 是退出码。"""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def _info(root: Path, video: Path) -> int:
    video, fp, workdir = _open(root, video)
    with _products(workdir):
        with _checked(workdir):
            pipeline.probe(video, fp, workdir, picture=False)
        lines = pipeline.info(workdir, workspace.guide(root))
    print(video)
    for line in lines:
        print(line)
    return 0


def _process(root: Path, video: Path, budget: int, command: str) -> int:
    until = "replay" if command == "replay" else "grid"
    with _opened(root, video, "browse", picture=True) as o:
        pipeline.run(o.video, o.fp, o.workdir, budget, until)
        if not o.fresh:  # 第一次碰这个视频时，地图在哪写在收尾的概况里
            print(f"地图：{o.workdir / index_contract.FILE}")
        if until == "replay":
            _summarize(o.workdir)
    return 0


@dataclass
class _Opened:
    """认出的视频：原视频的绝对路径、内容指纹、产物目录、取材的结果。"""

    video: Path
    fp: str
    workdir: Path
    source: probe_contract.Source
    # 第一次碰这个视频（还没有地图）：收尾时给出概况，和全部层的有没有、代价
    fresh: bool
    # 有异常才有的提醒（如音频传到了云端），收尾时写在用时后面
    reminders: list[str] = field(default_factory=list)


@contextmanager
def _opened(root: Path, video: Path, command: str, *, picture: bool) -> Iterator[_Opened]:
    """看视频的命令都这样开头和收尾：认出视频、取材，交给命令做它的事；做完写用时和提醒，按视频
    目录里实际有的重写地图，给出和这条命令有关的状态（最多一行），第一次碰这个视频时换成全部层的
    有没有和代价。picture：这条命令要画面，音频文件就停下（退出码 2），不留下这次新建的目录。产物
    的记录坏了（被改过的）提示删掉重跑，退出码 3。中途停下的命令不收尾。"""
    started = time.monotonic()
    video, fp, workdir = _open(root, video)
    # 有地图就给过概况：目录在、地图不在，是上一条命令取材之后就停下了
    fresh = not (workdir / index_contract.FILE).exists()
    with _products(workdir):
        with _checked(workdir):
            source = pipeline.probe(video, fp, workdir, picture=picture)
        opened = _Opened(video, fp, workdir, source, fresh)
        yield opened
        print(f"用时 {_took(time.monotonic() - started)}")
        for reminder in opened.reminders:
            print(f"提醒：{reminder}")
        for line in pipeline.index(workdir, workspace.guide(root), command, fresh=fresh):
            print(line)


def _took(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f} 秒"
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} 分 {rest} 秒"


def _frame(root: Path, video: Path, texts: list[str], crop: str | None, sheet: bool) -> int:
    # 写法先全部核对：写错了不必先处理一遍视频
    specs = [parse(text) for text in texts]
    region = parse_crop(crop) if crop is not None else None
    if sheet:
        check_sheet(specs)
    with _opened(root, video, "frame", picture=True) as o:
        _taken(texts, specs, sheet, pipeline.take(o.video, o.workdir, specs, region, sheet))
    return 0


def _taken(texts: list[str], specs: list[Spec], sheet: bool, taken: list[pipeline.Taken]) -> None:
    """每取一张图一行：写法、精确时间（一段时间写首尾和取了几帧）、裁的框、图的路径。"""
    for t in taken:
        times = [timestamp(ms) for ms in t.shown]
        if isinstance(specs[t.specs[0]], Span):
            took = "全取" if len(times) == t.total else f"均匀取 {len(times)} 帧"
            desc = f"{times[0]} 至 {times[-1]}，共 {t.total} 帧，{took}"
        elif sheet:
            desc = f"拼成一张，{len(times)} 格：" + "、".join(times)
        else:
            desc = times[0]
        if t.box:
            (w, h), b = t.box.size, t.box
            desc += f"，裁 ({b.left},{b.top})–({b.right},{b.bottom})，{w}×{h} 像素"
        print(f"{' '.join(texts[i] for i in t.specs)} → {desc}  {t.file}")


def _speech_ask(root: Path, engine: str | None, language: str | None) -> Ask:
    """用哪个引擎、按什么语言听：命令里写了的为准，没写的用设置层的默认值，再没有就是内置的引擎、
    由引擎自己认语言。引擎认不认这个语言，动手之前核对。"""
    defaults = config.load(root).speech
    chosen = engine or defaults.engine or pipeline.DEFAULT_SPEECH_ENGINE
    if chosen not in pipeline.SPEECH_ENGINES:
        raise config.ConfigError(
            f"{workspace.config(root)} 里 speech.engine 写的 {chosen} 不是能用的引擎："
            f"{'、'.join(pipeline.SPEECH_ENGINES)}"
        )
    ask = Ask(engine=chosen, language=language or defaults.language)
    try:
        pipeline.check_speech(ask)
    except LanguageUnknown as e:
        if language is None:  # 语言来自设置文件：说清是哪里写的
            raise config.ConfigError(f"{workspace.config(root)} 里 speech.language：{e}") from e
        raise
    return ask


def _supplies(root: Path, ask: Ask) -> Supplies:
    """引擎要用的：模型放在哪；云端引擎的密钥从设置层取，没放好就停下（退出码 4）。真要识别时才
    调用：沿用之前的转写不必有密钥。"""
    need = pipeline.speech_key(ask.engine)
    secret = None if need is None else config.key(root, ask.engine, need.variable, need.source)
    return Supplies(models=workspace.models(root), key=secret)


def _speech(root: Path, video: Path, texts: list[str], ask: Ask) -> int:
    # 写法先全部核对：写错了不必先导出音轨
    spans = [parse_span(text) for text in texts]
    with _opened(root, video, "speech", picture=False) as o:
        for span in spans:
            check_within(span, o.source.duration_ms)
        if o.source.has_audio:
            _transcribe(root, o, texts, spans, ask)
        else:
            print(f"这个视频没有音轨：{o.video}")
    return 0


def _transcribe(root: Path, o: _Opened, texts: list[str], spans: list[Span], ask: Ask) -> None:
    """转写，一段一行：写法、句数和语言、是不是沿用的、全文在哪；传到云端识别了就提醒一句。"""
    try:
        done = pipeline.transcribe(
            o.video, o.fp, o.workdir, lambda: _supplies(root, ask), ask, spans
        )
    except SpeechUnavailable as e:
        # 导出的音轨留着：重跑同一条命令时跳过，只补转写
        raise _Stop(4, str(e)) from e
    for text, t in zip(texts or ["整片"], done, strict=True):
        texts_heard = [x.text for x in t.speech.sentences]
        status = speech_status(t.speech.engine, t.speech.language, texts_heard)
        kept = "（沿用之前同样的转写，没有重新识别）" if t.reused else ""
        print(f"{text} → {status}{kept}  {t.file}")
    cloud = pipeline.speech_cloud(ask.engine)
    if cloud is not None and not all(t.reused for t in done):
        o.reminders.append(f"已把要听的音频传到{cloud}识别")


def _audio(root: Path, video: Path, texts: list[str], grid_text: str | None) -> int:
    # 写法先全部核对：写错了不必先处理一遍视频
    spans = [parse_span(text) for text in texts]
    grid = parse_grid(grid_text) if grid_text is not None else None
    if grid is not None and not spans:
        raise GridError("--grid 标在放大的一段上：写上要放大的时间段，整分钟就写 0:00..1:00")
    # matplotlib 默认把字体缓存写进 ~/.matplotlib/：放进 ~/.vidoc/，随环境一起删
    os.environ["MPLCONFIGDIR"] = str(workspace.chart_cache(root))
    with _opened(root, video, "audio", picture=False) as o:
        for span in spans:
            check_within(span, o.source.duration_ms)
        if not o.source.has_audio:
            print(f"这个视频没有音轨：{o.video}")
            return 0
        _listened(o, spans, grid, texts, pipeline.listen(o.video, o.fp, o.workdir))
    return 0


def _listened(
    o: _Opened,
    spans: list[Span],
    grid: Grid | None,
    texts: list[str],
    listened: pipeline.Listened,
) -> None:
    """vidoc audio 的结果：音轨、整体响度、节拍候选、每分钟的图表、叠上的转写和画面变化，放大的
    每一段一行。叠不上的（还没转写、还没逐秒浏览）不在这里写，由状态那一行写。"""
    workdir, source, audio = o.workdir, o.source, listened.audio
    zoomed = pipeline.zoom(workdir, spans, grid)
    sound = contract_io.read(workdir / sound_contract.FILE, sound_contract.Sound)
    picture = Picture.of(source.has_picture, audio.picture)
    track = workdir / sound.track
    length = timestamp(source.duration_ms)
    if not source.has_picture:
        print(_audio_file(source))
    print(f"音轨：{track}（{sound.rate} Hz 单声道，{length}）")
    print(f"整体响度（EBU R128）：{_loudness(sound.loudness)}")
    whole = (
        None if audio.tempo is None else [Tempo(t.bpm, t.first_ms, t.strength) for t in audio.tempo]
    )
    print(f"全片{tempo_notes(whole)[0]}")
    first = audio.minutes[0]
    print(
        f"声音图和逐秒表：{workdir / first.chart}、{Path(first.table).name} 起，"
        f"共 {len(audio.minutes)} 分钟"
    )
    top = max(audio.minutes, key=lambda m: (m.loudest_db, -m.loudest_ms))
    print(f"最响：{timestamp(top.loudest_ms)}，{round(top.loudest_db)} dB")
    if (heard := listened.speech) is not None:
        print(speech_status(heard.engine, heard.language, [x.text for x in heard.sentences]))
    if picture is not Picture.NOT_TAKEN:
        print(picture.value)
    if grid is not None:
        print(grid_note(grid)[0])
    for text, z in zip(texts, zoomed, strict=True):
        print(f"{text} → {span_text(z.window)}，每行 {z.step_ms / 1000:g} 秒  {z.chart}  {z.table}")


def _audio_file(source: probe_contract.Source) -> str:
    """音频文件的技术信息写在结果的第一行：格式名和地图的"文件："行、音轨和地图里的音轨同一种
    写法；大小和码率同一个十进制口径。"""
    used = next(a for a in source.audio if a.index == source.sound_index)
    track = index_core.track_text(index_core.Track(**used.model_dump(exclude={"index"})))
    text = f"{source.container} · {track} · {megabytes(source.size_bytes)}"
    if len(source.audio) > 1:
        text += f"（共 {len(source.audio)} 条音轨，用第 {source.audio.index(used) + 1} 条）"
    return f"原文件：{text}"


def _loudness(measured: sound_contract.Loudness | None) -> str:
    """原始音轨按 EBU R128 测的结果，和 ffmpeg 的 ebur128 是同一个数。"""
    if measured is None:
        return "音轨不到 0.4 秒，测不出"
    peak = measured.true_peak_dbtp
    return f"{measured.integrated_lufs} LUFS，响度范围 {measured.range_lu} LU，" + (
        "没有真峰值（全是数字静音）" if peak is None else f"真峰值 {peak} dBTP"
    )


def _logging(verbose: bool) -> None:
    """不加 -v 只有要人知道的提醒（第一次下载模型、matplotlib 第一次建字体缓存），只打这句话；
    -v 时每一步都打，带时间、级别和模块名，排障用。"""
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s %(message)s" if verbose else "%(message)s",
    )


def _open(root: Path, video: Path) -> tuple[Path, str, Path]:
    """认出视频：原视频的绝对路径、内容指纹、这个视频的产物目录。"""
    if not video.is_file():
        raise _Stop(2, f"找不到文件：{video}")
    video = video.resolve()  # 地图里写原视频的绝对路径，换个目录也找得到
    fp = workspace.fingerprint(video)
    return video, fp, _video_dir(root, video, fp)


def _video_dir(root: Path, video: Path, fp: str) -> Path:
    """这个视频的产物目录：按内容指纹认，改了文件名、挪了位置都是同一个。"""
    videos = root / workspace.VIDEOS
    videos.mkdir(parents=True, exist_ok=True)
    return workspace.video_dir(videos, video.stem, fp)


@contextmanager
def _products(workdir: Path) -> Iterator[None]:
    """用这个视频的产物：契约文件坏了（被改过、没写完），提示删掉重跑，退出码 3。旧版 vidoc 留下的
    记录不走这里：流水线的步骤按新版重做，只读不重做的命令各自照常做、说清那一层再跑什么。"""
    try:
        yield
    except contract_io.ContractError as e:
        raise _Stop(3, f"{e}\n删掉这个视频的产物后重跑：vidoc rm {workdir.name}") from e


@contextmanager
def _checked(workdir: Path) -> Iterator[None]:
    """取材时输入不合格就停下（退出码 2），不留下这次新建的目录。"""
    fresh = not workdir.exists()
    try:
        yield
    except UnsupportedInput as e:
        if fresh and workdir.exists():
            workspace.remove(workdir)
        raise _Stop(2, f"输入不符合要求：{e}") from e


def _summarize(workdir: Path) -> None:
    r = contract_io.read(workdir / replay_contract.FILE, replay_contract.Report)
    print(f"对比视频：{workdir / replay_contract.DIR / r.video}")
    print(f"帧：原视频 {r.frame_count}，主帧 {r.main_frames}，断点 {r.break_frames}")
    print(f"图：{r.sheets} 张，约 {r.tokens} token（按 Claude 的图片计费估算）")
    kept, ai, main = r.ssim_kept, r.ssim_ai, r.ssim_ai_main_only
    print(
        f"相似度（SSIM 均值 / 最差 5%）：保留帧原图 {kept.mean:.3f} / {kept.p5:.3f}，"
        f"AI 看到的 {ai.mean:.3f} / {ai.p5:.3f}，只看主线图 {main.mean:.3f}"
    )
    print(f"最差时刻截图：{workdir / replay_contract.DIR}/worst_*.jpg")


def _list(root: Path) -> int:
    sized = [(d, workspace.size(d)) for d in workspace.video_dirs(root)]
    if not sized:
        print(f"还没有处理过视频（{root / workspace.VIDEOS} 下没有产物）")
        return 0
    total = megabytes(sum(s for _, s in sized))
    print(f"{root / workspace.VIDEOS}：{len(sized)} 个视频，共占 {total}")
    for d, size in sized:
        print()
        print(d.name)
        for line in _describe(d, size):
            print(f"  {line}")
    return 0


def _describe(video_dir: Path, size: int) -> list[str]:
    """一个视频的产物：原视频、片长、已有的、占多大，地图在哪。取材的记录是旧版留下的，在原视频
    上跑一条命令就重写，别的产物不用删；没有或坏了，说清能怎么删。"""
    redo = f"删掉重跑：vidoc rm {video_dir.name}"
    if not (video_dir / probe_contract.FILE).exists():
        return [f"没有 {probe_contract.FILE}（取材没做完）；{redo}", f"占用 {megabytes(size)}"]
    try:
        where, facts = pipeline.listing(video_dir)
    except contract_io.OldVersion:
        again = "在原视频上跑一条命令时按新版重写，如 vidoc info <原视频>"
        return [f"读不了的旧版记录：基本信息（{again}）", f"占用 {megabytes(size)}"]
    except contract_io.ContractError as e:
        return [f"{e}", redo]
    readme = video_dir / index_contract.FILE
    return [
        where,
        f"{facts} · 占用 {megabytes(size)}",
        *([f"地图：{readme}"] if readme.exists() else []),
    ]


def _rm(root: Path, targets: list[str]) -> int:
    """给 vidoc list 里的名字或原视频路径；有一个找不到就一个都不删。"""
    known = {d.name: d for d in workspace.video_dirs(root)}
    found: list[Path] = []
    unknown: list[str] = []
    for target in targets:
        work = _archive(root, known, target)
        if work is None:
            unknown.append(target)
        else:
            found.append(work)
    if unknown:
        print(f"没有这些视频的产物：{'、'.join(unknown)}；一个都没删。", file=sys.stderr)
        print(f"现有的：{'、'.join(known) or '（没有）'}", file=sys.stderr)
        return 1
    for work in dict.fromkeys(found):
        workspace.remove(work)
        print(f"已删除 {work}")
    return 0


def _archive(root: Path, known: dict[str, Path], target: str) -> Path | None:
    """名字直接对上；是文件就按内容指纹找，和 browse 认视频同一个办法，只找不建。"""
    if target in known:
        return known[target]
    video = Path(target)
    if not video.is_file():
        return None
    fp = workspace.fingerprint(video)
    work = workspace.video_dir(root / workspace.VIDEOS, video.stem, fp)
    return work if work.is_dir() else None


def _clean(root: Path, yes: bool) -> int:
    sized = [(d, workspace.size(d)) for d in workspace.video_dirs(root)]
    if not sized:
        print("没有可删的产物")
        return 0
    total = megabytes(sum(s for _, s in sized))
    if not yes:
        print(f"会删掉 {len(sized)} 个视频的产物，共 {total}（原视频不动）：")
        for d, _ in sized:
            print(f"  {d.name}")
        print("确认删除：vidoc clean --yes")
        return 1
    for d, _ in sized:
        workspace.remove(d)
    print(f"已删除 {len(sized)} 个视频的产物，释放 {total}")
    return 0


def _install(root: Path, source: Path | None) -> int:
    """source 为 None 时是升级：从安装时记下的源码重装。"""
    if source:
        print("安装 vidoc 和依赖（首次要下载 Python，约一分钟）...")
    else:
        print("升级 vidoc：从安装时的源码重装...")
    try:
        command = installer.install(root, source) if source else installer.update(root)
    except installer.InstallError as e:
        print(e, file=sys.stderr)
        return 1
    rc = installer.shell_rc()
    bin_dir = command.parent
    if rc is None:
        print(f'没认出你的 shell，请把这一行加进它的配置：export PATH="{bin_dir}:$PATH"')
    elif installer.add_path(rc, bin_dir):
        print(f"已在 {rc} 加上 PATH；新开一个终端生效")
    print(f"装好了：{command}（程序和产物都在 {root}）")
    if source:
        print(
            "想让 AI agent 自动想到用 vidoc，对它说："
            "运行命令 `vidoc skill`，按它的提示把 vidoc 装成你的全局 skill"
        )
    return 0


def _skill(root: Path, skills_dir: Path | None) -> int:
    if skills_dir is None:
        print(f"vidoc 的 skill（agent 的读法，vidoc update 时跟着更新）：{workspace.guide(root)}")
        links = installer.live_links(root)
        if links:
            print("已经装进：")
            for link in links:
                print(f"  {link}")
        else:
            print("还没有装进任何客户端。")
        print(
            "装成你所在客户端的全局 skill：vidoc skill <全局 skill 目录>。"
            "目录由你所在的客户端规定；vidoc 在里面建一个叫 vidoc 的软链指向上面这份，"
            "卸载时一并删掉。"
        )
        return 0
    try:
        link, created = installer.link_skill(root, skills_dir)
    except installer.InstallError as e:
        print(e, file=sys.stderr)
        return 1
    if created:
        print(f"已装好：{link} → {root / workspace.SKILL}；客户端可能要新开会话才会加载")
    else:
        print(f"已经装过：{link}")
    return 0


def _dev_check(root: Path, whisper: bool) -> int:
    try:
        source = dev.source_root(Path.cwd())
        dev.check(source, dev.whisper_model(root) if whisper else None)
    except dev.DevError as e:
        print(e, file=sys.stderr)
        return 1
    print("门禁全部通过")
    return 0


def _dev_release(new: str) -> int:
    try:
        tag = dev.release(dev.source_root(Path.cwd()), new)
    except dev.DevError as e:
        print(e, file=sys.stderr)
        return 1
    print(f"已发布 {tag}。本机的全局命令要用上新版：vidoc update")
    return 0


def _uninstall(root: Path, yes: bool) -> int:
    if not yes:
        dirs = workspace.video_dirs(root)
        stored = megabytes(sum(workspace.size(d) for d in dirs))
        print(f"会删掉整个 {root}：程序、依赖，以及 {len(dirs)} 个视频的产物（{stored}）；")
        for link in installer.live_links(root):
            print(f"会删掉 vidoc skill 建的软链：{link}")
        keys = workspace.keys(root)
        if keys.is_dir() and (held := sorted(p.name for p in keys.iterdir())):
            print(f"会删掉保存的密钥：{keys}（{'、'.join(held)}）")
        if workspace.config(root).exists():
            print(f"会删掉设置：{workspace.config(root)}")
        print("原视频不动，并从 shell 配置里去掉 vidoc 加的 PATH。确认卸载：vidoc uninstall --yes")
        return 1
    links = installer.live_links(root)
    try:
        installer.uninstall(root)
    except installer.InstallError as e:
        print(e, file=sys.stderr)
        return 1
    for link in links:
        print(f"已删掉软链：{link}")
    print(f"已卸载：删掉了 {root}，并去掉了 shell 配置里的 PATH")
    return 0


if __name__ == "__main__":
    sys.exit(main())
