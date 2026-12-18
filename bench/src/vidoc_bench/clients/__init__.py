"""适配器，每家一个。新接一个组合只加一个模块、在这里登记。"""

from vidoc_bench.clients.agy import Agy
from vidoc_bench.clients.base import Client
from vidoc_bench.clients.claude import Claude
from vidoc_bench.clients.codex import Codex
from vidoc_bench.clients.pi import Pi

CLIENTS: dict[str, Client] = {"claude": Claude(), "codex": Codex(), "agy": Agy(), "pi": Pi()}
