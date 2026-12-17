"""步骤顺序（写死）与增量判断：输入指纹、参数、实现、代码都没变的步骤直接跳过。

每条命令都从取材出发。几条链各自按需跑：逐秒浏览（vidoc browse）是画面到主线图、补充图；声音
（vidoc audio）是音轨到声音图表；转写（vidoc speech）是音轨到句子。音频文件没有画面这条。看细节
（vidoc frame）和放大一段声音不在链里：agent 按需取，只要取材，也经这里调用。每条命令结束时按
视频目录里实际有的重写地图（index），命令输出末尾的状态也从它来。各步交出的结果（取出的图、
放大的一段）经这里交给命令入口打印：入口不直接碰步骤的外壳。
"""

import functools
import hashlib
import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import vidoc
from vidoc import contract_io
from vidoc.split.frames import contract as frames_contract
from vidoc.split.frames import step as frames_step
from vidoc.split.frames.impl import pyav_x264
from vidoc.split.probe import contract as probe_contract
from vidoc.split.probe import step as probe_step
from vidoc.split.probe.impl import local_file
from vidoc.split.sound import contract as sound_contract
from vidoc.split.sound import step as sound_step
from vidoc.split.sound.impl import pyav_wav
from vidoc.split.speech import contract as speech_contract
from vidoc.split.speech import step as speech_step
from vidoc.timeline.ids import Span
from vidoc.views import Views
from vidoc.watch.audio import contract as audio_contract
from vidoc.watch.audio import step as audio_step
from vidoc.watch.audio.core import Grid
from vidoc.watch.audio.impl import bands, chart, tempo
from vidoc.watch.audio.step import Zoomed as Zoomed
from vidoc.watch.detail import step as detail_step
from vidoc.watch.detail.core import Crop, Spec
from vidoc.watch.detail.step import Taken as Taken
from vidoc.watch.grid import contract as grid_contract
from vidoc.watch.grid import step as grid_step
from vidoc.watch.index import core as index_core
from vidoc.watch.index import step as index_step
from vidoc.watch.replay import contract as replay_contract
from vidoc.watch.replay import step as replay_step

log = logging.getLogger(__name__)

# 程序自用的文件都在视频目录的 .state/ 里；最上层只留给 AI 看的东西
STAMP_DIR = ".state/stamps"
DEFAULT_BUDGET = 3000
# 命令入口不引步骤的外壳：转写能选的引擎和默认的那个经这里给它
SPEECH_ENGINES = tuple(speech_step.ENGINES)
DEFAULT_SPEECH_ENGINE = speech_step.DEFAULT_ENGINE


@dataclass(frozen=True)
class Step:
    name: str
    output: str
    # 上游产物（相对作业目录）；它们的内容指纹进入本步的戳
    inputs: tuple[str, ...]
    impl: str
    run: Callable[[], object]


def probe(video: Path, fp: str, workdir: Path, *, picture: bool) -> probe_contract.Source:
    """取材：每条命令都从这里出发，产物写进 workdir。fp 是 video 的内容指纹，由调用方算好传入。
    picture：这条命令要画面，音频文件就停下（UnsupportedInput）。旧版留下的整片转写也在这里收进
    存档：转写之前就要认得出同样的请求，地图也要列得出它。"""
    _advance(workdir, fp, [_probe(video, fp, workdir)])
    _adopt(workdir)
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    if picture and not source.has_picture:
        raise probe_contract.UnsupportedInput(
            f"{video.name} 是音频文件，没有画面可拆；"
            "音频文件能用 vidoc info、vidoc audio、vidoc speech"
        )
    return source


def index(workdir: Path, guide: Path, command: str, *, fresh: bool) -> list[str]:
    """命令结束时：按视频目录里实际有的重写地图（guide 是 agent 的读法，地图开头指向它），
    给出命令输出的末尾。fresh：这条命令第一次碰这个视频。"""
    done = index_step.run(workdir, guide)
    return index_core.tail(command, fresh, done.video, done.have, str(done.readme))


def info(workdir: Path, guide: Path) -> list[str]:
    """vidoc info：基本信息，已有的、还没有的，地图在哪；地图也按现状重写。只要取材。"""
    done = index_step.run(workdir, guide)
    return index_core.info(done.video, done.have, str(done.readme))


def listing(workdir: Path) -> list[str]:
    """vidoc list 里这个视频的一段：原视频、片长、已有的。只读。"""
    return index_step.listing(workdir)


def run(video: Path, fp: str, workdir: Path, budget: int, until: str) -> None:
    """把 video 的画面处理到 until 这一步（逐秒浏览到 grid，验证到 replay），产物写进 workdir。
    音频文件没有画面可拆，取材之后停下。"""
    probe(video, fp, workdir, picture=True)
    steps = [
        Step(
            "frames",
            frames_contract.FILE,
            (probe_contract.FILE,),
            f"{pyav_x264.NAME} budget={budget}",
            lambda: frames_step.run(workdir, budget),
        ),
        Step(
            "grid",
            grid_contract.FILE,
            (probe_contract.FILE, frames_contract.FILE),
            "pillow",
            lambda: grid_step.run(workdir),
        ),
        Step(
            "replay",
            replay_contract.FILE,
            (probe_contract.FILE, frames_contract.FILE, grid_contract.FILE),
            "pyav_compose",
            lambda: replay_step.run(workdir),
        ),
    ]
    names = [s.name for s in steps]
    if until not in names:
        raise ValueError(f"未知步骤 {until}，可选 {names}")
    _advance(workdir, fp, steps[: names.index(until) + 1])


@dataclass(frozen=True)
class Listened:
    """vidoc audio 的结果：图表的记录，和图表上叠的整片转写（没叠为空）。"""

    audio: audio_contract.Audio
    speech: speech_contract.Speech | None


def listen(video: Path, fp: str, workdir: Path) -> Listened:
    """vidoc audio：导出对齐时间轴的音轨，每分钟画声音图、排逐秒表。调用方先确认有音轨。

    转写过整片（vidoc speech）就把转写叠上，逐秒浏览过（vidoc browse）就把画面变化也叠上；不为
    它们先转写、先拆画面。叠什么由声音图表这一步定，它们变了图表就重画。"""
    steps = [
        _probe(video, fp, workdir),
        _sound(video, workdir),
        Step(
            "audio",
            # 做完的标志是第一分钟的表：audio/ 被删了，音轨重新导出后图表也重画
            audio_contract.minute_files(0)[1],
            (probe_contract.FILE, sound_contract.FILE, *audio_step.overlays(workdir)),
            f"{bands.NAME} {tempo.NAME} {chart.NAME}",
            lambda: audio_step.run(workdir),
        ),
    ]
    _advance(workdir, fp, steps)
    audio = contract_io.read(workdir / audio_contract.FILE, audio_contract.Audio)
    speech = workdir / speech_contract.FILE
    drawn = audio_contract.drawn(audio, workdir)
    return Listened(audio, contract_io.read(speech, speech_contract.Speech) if drawn else None)


def zoom(workdir: Path, spans: list[Span], grid: Grid | None) -> list[Zoomed]:
    """把一段声音放大，写了拍网格就标上拍：在 listen 之后。同样的一段（和同一张网格）是同一个
    文件，vidoc 和叠在上面的东西（音轨、整片转写、画面变化）都没变就直接返回。"""
    inputs = [sound_contract.FILE, *audio_step.overlays(workdir)]
    return audio_step.zoom(workdir, spans, grid, Views(workdir, _version(workdir, inputs)))


@dataclass(frozen=True)
class Transcript:
    """vidoc speech 的一份结果：转写出的句子，给 agent 读的全文在哪，是不是沿用了之前的。"""

    speech: speech_contract.Speech
    file: Path
    reused: bool


def transcribe(
    video: Path,
    fp: str,
    workdir: Path,
    supplies: Callable[[], speech_contract.Supplies],
    ask: speech_contract.Ask,
    spans: list[Span],
) -> list[Transcript]:
    """vidoc speech：转写整片（spans 为空），或只听这几段、各自从写的起点开始听，一段一份结果。
    调用方先确认有音轨。用 ask 选的引擎和语言；同样的请求转写过就沿用，同一段写了几遍只听一次；
    都转写过就不用密钥、不导出音轨。有要识别的才取 supplies（引擎要用的模型、密钥），在导出音轨
    之前：密钥没放好不必先导出。每听完一段就写出它的全文：中途失败（如断网）时，之前听完的都在，
    导出的音轨也留着，重跑时只补没听完的。整片的那一份叠进声音图表。"""
    written: list[Span | None] = [*spans] or [None]
    found = {span: speech_step.kept(workdir, ask, span) for span in dict.fromkeys(written)}
    done = {span: _transcript(workdir, span, x) for span, x in found.items() if x is not None}
    if missing := [span for span, x in found.items() if x is None]:
        ready = supplies()
        _advance(workdir, fp, [_probe(video, fp, workdir), _sound(video, workdir)])
        for span in missing:
            done[span] = _transcript(workdir, span, speech_step.run(workdir, ready, ask, span))
    return [done[span] for span in written]


def _transcript(workdir: Path, span: Span | None, x: speech_step.Transcribed) -> Transcript:
    """听完（或沿用）的一份：整片的叠进声音图表，全文写出来。"""
    if span is None:
        speech_step.use(workdir, x.speech)
    return Transcript(x.speech, audio_step.transcript(workdir, x.key, x.speech, span), x.reused)


def _adopt(workdir: Path) -> None:
    """旧版 vidoc 转写整片时只写 speech.json（叠在声音图表上）和转写那一步的增量戳，没有存档：
    按戳里记的请求存一份、写出全文，同样的请求沿用，不再识别（豆包也就不再上传、计费）。戳的
    实现一栏写着要求的语言（`language=ko`，没要求是"引擎自定"）；更早的版本还没有 --language，
    只写模型，是引擎自己定的。没有戳、读不了，就不知道当时按什么语言听的：不动它，地图照实写是
    旧版留下的，同样的请求重新识别。收进存档后旧戳删掉；同时跑的另一条命令可能已经收完、删了。"""
    stamp = workdir / STAMP_DIR / "speech.json"
    try:
        impl = json.loads(stamp.read_text(encoding="utf-8"))["impl"]
    except FileNotFoundError:
        return
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        log.warning("旧版转写的增量戳读不了，不知道当时的请求，整片转写不收进存档：%s", e)
        return
    _, said, asked = str(impl).rpartition(" language=")
    language = None if not said or asked == "引擎自定" else asked
    if (x := speech_step.adopt(workdir, language)) is not None:
        audio_step.transcript(workdir, x.key, x.speech, None)
        stamp.unlink(missing_ok=True)


def check_speech(ask: speech_contract.Ask) -> None:
    """选的引擎认不认给的语言：命令在动手之前核对。"""
    speech_step.check(ask)


def speech_key(engine: str) -> speech_contract.Key | None:
    """这个引擎要不要密钥、要哪一个：命令在动手之前从设置层取来。"""
    return speech_step.ENGINES[engine].KEY


def speech_cloud(engine: str) -> str | None:
    """这个引擎把要听的音频传到哪里识别；在本机识别的为空。"""
    return speech_step.ENGINES[engine].CLOUD


def _probe(video: Path, fp: str, workdir: Path) -> Step:
    """取材这一步：每条命令都从它出发。"""
    return Step(
        "probe",
        probe_contract.FILE,
        (),
        local_file.NAME,
        lambda: probe_step.run(video, fp, workdir),
    )


def _sound(video: Path, workdir: Path) -> Step:
    """导出对齐时间轴的音轨：声音图表和转写都从它出发。"""
    return Step(
        "sound",
        # 做完的标志是音轨本身：audio/ 被删了就重新导出
        sound_contract.TRACK,
        (probe_contract.FILE,),
        pyav_wav.NAME,
        lambda: sound_step.run(workdir, video),
    )


def _advance(workdir: Path, fp: str, steps: list[Step]) -> None:
    (workdir / STAMP_DIR).mkdir(parents=True, exist_ok=True)
    for step in steps:
        stamp = _stamp(workdir, step, fp)
        stamp_file = workdir / STAMP_DIR / f"{step.name}.json"
        if (
            (workdir / step.output).exists()
            and stamp_file.exists()
            and stamp_file.read_text() == stamp
        ):
            log.info("跳过 %s：输入、参数、实现都没变", step.name)
            continue
        log.info("运行 %s", step.name)
        stamp_file.unlink(missing_ok=True)  # 先作废旧戳：中途失败时下次必然重跑
        step.run()
        stamp_file.write_text(stamp)


def take(
    video: Path, workdir: Path, specs: list[Spec], crop: Crop | None, sheet: bool
) -> list[Taken]:
    """vidoc frame：从原视频取细节，只要取材。格子编号用现有的逐秒浏览结果，不按默认设置重算，
    才和 agent 读过的地图对得上（哪怕当时换过 --budget）。取到的帧一样就是同一个文件，vidoc 没变
    就直接返回；画法只看源码，和其他产物无关。"""
    return detail_step.run(workdir, video, specs, crop, sheet, Views(workdir, code_fingerprint()))


@functools.cache
def code_fingerprint() -> str:
    """vidoc 全部源码的指纹。

    任何代码改动都让所有步骤重跑：宁可多跑，也不拿旧代码的产物冒充新代码的。
    只按单步的源码算不够，步骤还依赖共享的编号规则、契约读写等代码。
    """
    root = Path(vidoc.__file__).parent
    h = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        h.update(path.relative_to(root).as_posix().encode())
        h.update(path.read_bytes())
    return h.hexdigest()


def _stamp(workdir: Path, step: Step, video_fp: str) -> str:
    inputs = {"video": video_fp} | _hashes(workdir, step.inputs)
    return json.dumps(
        {"inputs": inputs, "impl": step.impl, "code": code_fingerprint()}, sort_keys=True, indent=2
    )


def _version(workdir: Path, inputs: list[str]) -> str:
    """按需取的图的版本：源码和它依据的输入。"""
    return json.dumps(
        {"inputs": _hashes(workdir, inputs), "code": code_fingerprint()}, sort_keys=True, indent=2
    )


def _hashes(workdir: Path, names: Iterable[str]) -> dict[str, str]:
    return {name: contract_io.digest(workdir / name) for name in names}
